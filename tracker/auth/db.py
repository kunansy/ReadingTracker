import datetime as dt
from dataclasses import dataclass
from uuid import UUID

import sqlalchemy.sql as sa

from tracker.common import database
from tracker.common.logger import logger
from tracker.models import models


@dataclass(frozen=True, slots=True)
class User:
    user_id: UUID
    username: str
    password_hash: str
    session_version: int


@dataclass(frozen=True, slots=True)
class SessionState:
    session_version: int
    is_read_only: bool


async def find_user(*, username: str) -> User | None:
    stmt = sa.select(
        models.Users.c.user_id,
        models.Users.c.username,
        models.Users.c.password_hash,
        models.Users.c.session_version,
    ).where(models.Users.c.username == username)

    async with database.session() as ses:
        row = (await ses.execute(stmt)).one_or_none()

    if row is None:
        return None
    return User(
        user_id=UUID(str(row.user_id)),
        username=row.username,
        password_hash=row.password_hash,
        session_version=row.session_version,
    )


async def get_session_state(*, user_id: UUID) -> SessionState | None:
    stmt = sa.select(
        models.Users.c.session_version,
        models.Users.c.is_read_only,
    ).where(models.Users.c.user_id == user_id)

    async with database.session() as ses:
        row = (await ses.execute(stmt)).one_or_none()

    if row is None:
        return None
    return SessionState(
        session_version=row.session_version,
        is_read_only=row.is_read_only,
    )


async def add_user(
    *,
    username: str,
    password_hash: str,
    is_read_only: bool,
    created_at: dt.datetime,
) -> UUID:
    user_id = models.generate_id()
    stmt = models.Users.insert().values(
        user_id=user_id,
        username=username,
        password_hash=password_hash,
        is_read_only=is_read_only,
        created_at=created_at,
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_inserted_one(result, entity="User")

    logger.info("User %r added", username)
    return UUID(user_id)


async def set_password(*, username: str, password_hash: str) -> None:
    stmt = (
        models.Users.update()
        .where(models.Users.c.username == username)
        .values(
            password_hash=password_hash,
            session_version=models.Users.c.session_version + 1,
        )
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_updated_one(result, entity="User", entity_id=username)

    logger.info("Password of user %r changed, its sessions are closed", username)


async def set_read_only(*, username: str, is_read_only: bool) -> None:
    stmt = (
        models.Users.update()
        .where(models.Users.c.username == username)
        .values(is_read_only=is_read_only)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_updated_one(result, entity="User", entity_id=username)

    logger.info("User %r is read-only: %s", username, is_read_only)


async def revoke_sessions(*, user_id: UUID, session_version: int) -> None:
    stmt = (
        models.Users.update()
        .where(models.Users.c.user_id == user_id)
        .where(models.Users.c.session_version == session_version)
        .values(session_version=models.Users.c.session_version + 1)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    # No row means the version already moved on: these sessions are closed, nothing to do.
    if database.affected_rows(result) == 1:
        logger.info("Sessions of user id=%s revoked", user_id)
    else:
        logger.info("Sessions of user id=%s were already revoked", user_id)
