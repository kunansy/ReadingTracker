import asyncio
import datetime as dt
from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from enum import StrEnum
from typing import Any, Final, cast
from uuid import UUID

import orjson
import sqlalchemy.sql as sa
from sqlalchemy import URL, inspect
from sqlalchemy.dialects.postgresql.dml import OnConflictClause
from sqlalchemy.engine import CursorResult, Result, Row
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    create_async_engine,
)
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.ddl import DropTable
lazy from alembic import command
lazy from alembic.config import Config

from tracker.common import settings
from tracker.common.logger import logger
from tracker.models import models


PG_UNIQUE_VIOLATION: Final[str] = "23505"
PG_READ_ONLY_TRANSACTION: Final[str] = "25006"
ALEMBIC_CONFIG: Final[str] = "alembic.ini"
BASELINE_REVISION: Final[str] = "0001"

# The columns of a table are not typed, so neither are the rows of a select of them.
type AnyRow = Row[*tuple[Any, ...]]
type AnySelect = sa.Select[*tuple[Any, ...]]


class DatabaseException(Exception):
    pass


class AlreadyExistsException(DatabaseException):
    def __init__(self, *args: object, existing_id: UUID | None = None) -> None:
        super().__init__(*args)
        self.existing_id = existing_id


class NotFoundException(DatabaseException):
    pass


class ConflictException(DatabaseException):
    pass


INVALID_NEXT_TOKEN_MSG: Final[str] = "Invalid nextToken"  # noqa: S105


class InvalidNextTokenException(DatabaseException):
    pass


READ_ONLY_MSG: Final[str] = (
    "The database is read-only for maintenance, try again in a minute"
)


class ReadOnlyException(DatabaseException):
    pass


def _json_serializer(value: object) -> str:
    return orjson.dumps(value).decode("utf8")


def create_engine(uri: URL | str) -> AsyncEngine:
    server_settings = {
        "application_name": "tracker",
        "timezone": "UTC",
        "statement_timeout": f"{settings.DB_STATEMENT_TIMEOUT}s",
        "idle_in_transaction_session_timeout": (
            f"{settings.DB_IDLE_IN_TRANSACTION_TIMEOUT}s"
        ),
    }
    return create_async_engine(
        uri,
        isolation_level=settings.DB_ISOLATION_LEVEL,
        pool_size=settings.DB_POOL_SIZE,
        pool_pre_ping=True,
        connect_args={
            "timeout": settings.DB_TIMEOUT,
            "server_settings": server_settings,
        },
        json_deserializer=orjson.loads,
        json_serializer=_json_serializer,
    )


engine = create_engine(settings.DB_URI)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def utc_today() -> dt.date:
    return utcnow().date()


def utc_midnight(date: dt.date) -> dt.datetime:
    return dt.datetime.combine(date, dt.time.min, dt.UTC)


def utc_wall_time(moment: sa.ColumnElement[Any]) -> sa.ColumnElement[dt.datetime]:
    """Get the UTC time without a zone, the same in a session of any time zone."""
    # Not a bound parameter: a GROUP BY would not match one with the other.
    return sa.func.timezone(sa.literal_column("'UTC'"), moment)


def utc_day(moment: sa.ColumnElement[Any]) -> sa.ColumnElement[dt.date]:
    return sa.func.date(utc_wall_time(moment))


def check_inserted_one(result: Result[Any], *, entity: str) -> None:
    rowcount = cast("CursorResult[Any]", result).rowcount
    if rowcount != 1:
        msg = f"{entity} insert affected {rowcount} rows, expected 1"
        logger.error(msg)
        raise DatabaseException(msg)


def check_not_existing(stored_id: UUID, *, new_id: UUID, entity: str) -> None:
    """Refuse a duplicate: `DO SELECT` has returned another row than the new one."""
    if stored_id != new_id:
        msg = f"{entity} already exists, id={stored_id}"
        logger.info(msg)
        raise AlreadyExistsException(msg, existing_id=stored_id)


def affected_rows(result: Result[Any]) -> int:
    return cast("CursorResult[Any]", result).rowcount


def check_updated_one(result: Result[Any], *, entity: str, entity_id: object) -> None:
    if affected_rows(result) != 1:
        msg = f"{entity} id={entity_id!r} not found"
        logger.info(msg)
        raise NotFoundException(msg)


def check_state_changed(result: Result[Any], *, msg: str) -> None:
    if affected_rows(result) != 1:
        logger.info(msg)
        raise ConflictException(msg)


class IsolationLevel(StrEnum):
    READ_UNCOMMITTED = "READ UNCOMMITTED"
    READ_COMMITTED = "READ COMMITTED"
    REPEATABLE_READ = "REPEATABLE READ"
    SERIALIZABLE = "SERIALIZABLE"


def _wrap_error(error: Exception, *, log_msg: str) -> DatabaseException:
    """Log the error and return the one to raise instead of it."""
    if getattr(getattr(error, "orig", None), "pgcode", None) == PG_READ_ONLY_TRANSACTION:
        logger.info("Write refused, the database is read-only")
        return ReadOnlyException(READ_ONLY_MSG)

    logger.error(log_msg, exc_info=error)
    return DatabaseException(error)


@asynccontextmanager
async def session(
    *,
    isolation_level: IsolationLevel | None = None,
    **kwargs: Any,
) -> AsyncGenerator[AsyncSession]:
    """Open a session, at `isolation_level` instead of the level of the engine."""
    bind = engine
    if isolation_level:
        bind = engine.execution_options(isolation_level=isolation_level.value)
    new_session = AsyncSession(**kwargs, bind=bind)
    try:
        yield new_session
        await new_session.commit()
    except IntegrityError as e:
        if getattr(e.orig, "pgcode", None) == PG_UNIQUE_VIOLATION:
            # Only the constraint: the driver message quotes the conflicting row.
            diag = getattr(e.orig, "diag", None)
            logger.info(
                "Unique violation, constraint=%r",
                getattr(diag, "constraint_name", None),
            )
            raise AlreadyExistsException("The record already exists") from None

        await new_session.rollback()
        raise DatabaseException(e) from e
    except DatabaseException:
        await new_session.rollback()
        raise
    except Exception as e:
        wrapped = _wrap_error(e, log_msg="Error with the session")

        await new_session.rollback()
        raise wrapped from e
    finally:
        await new_session.close()


@asynccontextmanager
async def transaction(**kwargs: Any) -> AsyncGenerator[AsyncSession]:
    async with session(**kwargs) as ses, ses.begin():
        yield ses


@asynccontextmanager
async def _bare_connection(bind: AsyncEngine) -> AsyncGenerator[AsyncConnection]:
    # Only the errors of the database are wrapped: an error of the block is kept.
    try:
        async with bind.connect() as conn:
            yield conn
    except (SQLAlchemyError, OSError) as e:
        raise _wrap_error(e, log_msg="Error with the connection") from e


def connection(
    *,
    isolation_level: IsolationLevel | None = None,
) -> AbstractAsyncContextManager[AsyncConnection]:
    """Open a connection, at `isolation_level` instead of the level of the engine."""
    bind = engine
    if isolation_level:
        bind = engine.execution_options(isolation_level=isolation_level.value)
    return _bare_connection(bind)


def autocommit_connection() -> AbstractAsyncContextManager[AsyncConnection]:
    """Open a connection outside any transaction: each statement commits on its own."""
    return _bare_connection(engine.execution_options(isolation_level="AUTOCOMMIT"))


async def readiness() -> bool:
    logger.log(5, "Checking the database is alive")

    stmt = sa.text("SELECT 1 + 1 = 2")
    try:
        async with session() as ses:
            return bool(await ses.scalar(stmt))
    except Exception as e:
        logger.warning("Fail checking PostgreSQL readiness: %r", e)
        return False


@compiles(DropTable, "postgresql")
def _compile_drop_table(element, compiler, **kwargs: Any) -> str:  # noqa: ANN001, ARG001
    return f"{compiler.visit_drop_table(element)} CASCADE"


# Remove once SQLAlchemy has on_conflict_do_select: sqlalchemy/sqlalchemy#13812.
class OnConflictDoSelect(OnConflictClause):
    """`ON CONFLICT ... DO SELECT` of PostgreSQL 19; the insert must have a RETURNING."""

    inherit_cache = True

    def __init__(self, **target: Any) -> None:
        super().__init__(**target)
        if self.constraint_target is None and self.inferred_target_elements is None:
            raise ValueError("DO SELECT needs a conflict target")


@compiles(OnConflictDoSelect, "postgresql")
def _compile_on_conflict_do_select(element, compiler, **kwargs: Any) -> str:  # noqa: ANN001
    do_nothing = compiler.visit_on_conflict_do_nothing(element, **kwargs)
    return f"{do_nothing.removesuffix('DO NOTHING')}DO SELECT"


async def _is_unversioned_db() -> bool:
    # A separate engine: the caller runs its own event loop, and the
    # gunicorn master must not hand pooled connections to forked workers.
    migration_engine = create_async_engine(settings.DB_URI)
    try:
        async with migration_engine.connect() as conn:
            tables = await conn.run_sync(
                lambda sync_conn: set(inspect(sync_conn).get_table_names()),
            )
    finally:
        await migration_engine.dispose()

    return "alembic_version" not in tables and models.Materials.name in tables


def migrate_db() -> None:
    """Upgrade the schema to head; a database created before Alembic is stamped first.

    Must be called outside a running event loop, alembic env.py starts its own.
    """
    config = Config(ALEMBIC_CONFIG)
    if asyncio.run(_is_unversioned_db()):
        logger.info("Database has no alembic version, stamping %s", BASELINE_REVISION)
        command.stamp(config, BASELINE_REVISION)

    command.upgrade(config, "head")
    logger.info("Database migrated to head")


async def create_db() -> None:
    await asyncio.to_thread(migrate_db)
