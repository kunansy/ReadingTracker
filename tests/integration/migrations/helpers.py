"""Alembic and schema helpers for the migration tests."""

import asyncio
import datetime
import uuid
from pathlib import Path
from typing import Any

import sqlalchemy.sql as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, inspect
from sqlalchemy.engine import Connection

from tests.integration import helpers
from tracker.common import database
from tracker.models import models


REPO_ROOT = Path(__file__).resolve().parents[3]
ALEMBIC_INI = str(REPO_ROOT / "alembic.ini")
HEAD_REVISION = "0026"
ADDED_AT = datetime.datetime(2024, 1, 1, 10, 20, 30, tzinfo=datetime.UTC)


def moment_columns() -> dict[str, list[str]]:
    """Every column of the model that holds a moment, by its table."""
    columns = {
        table.name: [
            column.name for column in table.columns if isinstance(column.type, DateTime)
        ]
        for table in models.metadata.sorted_tables
    }
    return {table: names for table, names in columns.items() if names}


def naive_utc(moment: datetime.datetime | None) -> datetime.datetime | None:
    """The moment as the columns held it before the revision 0024."""
    if moment is None:
        return None
    return moment.replace(tzinfo=None)


def alembic_config(**kwargs: Any) -> Config:
    return Config(ALEMBIC_INI, **kwargs)


async def alembic_upgrade(revision: str) -> None:
    # env.py calls asyncio.run(), which needs a thread without a running loop
    await asyncio.to_thread(command.upgrade, alembic_config(), revision)
    # pooled connections cache statements prepared against the previous schema
    await database.engine.dispose()


async def alembic_downgrade(revision: str) -> None:
    await asyncio.to_thread(command.downgrade, alembic_config(), revision)
    await database.engine.dispose()


async def current_revision() -> str | None:
    if not await helpers.scalar("SELECT to_regclass('alembic_version')"):
        return None
    return await helpers.scalar("SELECT version_num FROM alembic_version")


async def drop_everything() -> None:
    async with database.engine.begin() as conn:
        await conn.execute(sa.text("DROP SCHEMA public CASCADE"))
        await conn.execute(sa.text("CREATE SCHEMA public"))
    # pooled connections cache statements prepared against the dropped tables
    await database.engine.dispose()


async def reset_schema_to_head() -> None:
    """Leave the database as the session fixture made it: migrated to head, empty tables."""
    await drop_everything()
    await database.create_db()
    await database.engine.dispose()


async def schema_snapshot() -> dict[str, Any]:
    """Columns, indexes and unique constraints of every table, to compare two schemas."""

    def snapshot(sync_conn) -> dict[str, Any]:
        inspector = inspect(sync_conn)
        return {
            table: {
                "columns": {
                    column["name"]: (str(column["type"]), column["nullable"])
                    for column in inspector.get_columns(table)
                },
                "indexes": {
                    index["name"]: (tuple(index["column_names"]), index["unique"])
                    for index in inspector.get_indexes(table)
                },
                "unique": {
                    constraint["name"]: tuple(constraint["column_names"])
                    for constraint in inspector.get_unique_constraints(table)
                },
            }
            for table in sorted(inspector.get_table_names())
        }

    async with database.engine.connect() as conn:
        return await conn.run_sync(snapshot)


def next_note_number(conn: Connection) -> int:
    return (conn.scalar(sa.text("SELECT max(note_number) FROM notes")) or 0) + 1


def insert_note(
    conn: Connection,
    content: str,
    *,
    note_id: uuid.UUID | None = None,
    is_deleted: bool = False,
) -> uuid.UUID:
    note_id = note_id or uuid.uuid4()
    conn.execute(
        models.Notes.insert().values(
            note_id=note_id,
            note_number=next_note_number(conn),
            material_id=uuid.uuid4(),
            content=content,
            chapter="1",
            page=1,
            tags=[],
            is_deleted=is_deleted,
            sort_key=str(note_id),
        ),
    )
    return note_id


def insert_card(conn: Connection, question: str, answer: str | None) -> uuid.UUID:
    card_id = uuid.uuid4()
    conn.execute(
        models.Cards.insert().values(
            card_id=card_id,
            material_id=uuid.uuid4(),
            note_id=uuid.uuid4(),
            question=question,
            answer=answer,
            added_at=ADDED_AT,
            sort_key=str(card_id),
        ),
    )
    return card_id


def notes(conn: Connection) -> dict[uuid.UUID, str]:
    rows = conn.execute(sa.text("SELECT note_id, content FROM notes"))
    return {row.note_id: row.content for row in rows}


def cards(conn: Connection) -> dict[uuid.UUID, tuple[str, str | None]]:
    rows = conn.execute(sa.text("SELECT card_id, question, answer FROM cards"))
    return {row.card_id: (row.question, row.answer) for row in rows}
