import datetime as dt
import json
from collections import defaultdict
from collections.abc import AsyncGenerator, Collection, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

import aiomysql
import sqlalchemy.sql as sa
from aiomysql.cursors import Cursor as MysqlCursor

from tracker.common import database, settings
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.models import models


class ManticoreException(Exception):
    pass


class Note(CustomBaseModel):
    """A row of the PostgreSQL `notes` table, as the index stores it."""

    note_id: UUID
    link_id: UUID | None = None
    material_id: UUID
    title: str | None = None
    content: str
    added_at: dt.datetime
    chapter: str
    page: int
    tags: list[str]
    is_deleted: bool
    note_number: int
    sort_key: str


@dataclass(frozen=True, slots=True)
class NotesFilter:
    query: str | None = None
    material_id: UUID | str | None = None
    tags: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    upserted: int
    deleted: int


type _Row = tuple[Any, ...]

# https://manual.manticoresearch.com/Searching/Full_text_matching/Escaping
_QUERY_SPECIAL_CHARACTERS = frozenset("!\"$'()-/<@\\^|~")

_COLUMNS: Final[tuple[str, ...]] = (
    "note_id",
    "link_id",
    "material_id",
    "title",
    "content",
    "added_at",
    "chapter",
    "page",
    "tags",
    "is_deleted",
    "note_number",
    "sort_key",
)
_COLUMNS_SQL: Final[str] = ", ".join(_COLUMNS)
_CONTENT_INDEX: Final[int] = _COLUMNS.index("content")

INSERT_QUERY = (
    f"INSERT INTO notes ({_COLUMNS_SQL}) "  # noqa: S608
    f"VALUES ({','.join(['%s'] * len(_COLUMNS))})"
)
DELETE_QUERY = "DELETE FROM notes WHERE note_id=%s"

# Only `content` is a full-text field: the title is stored, and not searched.
CREATE_TABLE_QUERY = """CREATE TABLE IF NOT EXISTS notes (
    note_id string,
    link_id string,
    material_id string,
    title string,
    content text,
    added_at timestamp,
    chapter string,
    page int,
    tags json,
    is_deleted bool,
    note_number int,
    sort_key string) morphology='lemmatize_ru_all, lemmatize_en_all'
"""

_TABLE_SCHEMA: Final[frozendict[str, str]] = frozendict(
    {
        "id": "bigint",
        "note_id": "string",
        "link_id": "string",
        "material_id": "string",
        "title": "string",
        "content": "text",
        "added_at": "timestamp",
        "chapter": "string",
        "page": "uint",
        "tags": "json",
        "is_deleted": "bool",
        "note_number": "uint",
        "sort_key": "string",
    },
)

# Manticore returns 20 rows unless told otherwise, and never more than max_matches.
MAX_CHAPTERS: Final[int] = 10_000
_SCAN_BATCH_SIZE: Final[int] = 1000

# limit=0: the whole content with the matches marked, and not a snippet of it
_HIGHLIGHTED_CONTENT: Final[str] = (
    "HIGHLIGHT({before_match='**',after_match='**',limit=0}, content)"
)


@asynccontextmanager
async def _cursor() -> AsyncGenerator[MysqlCursor]:
    try:
        new_session = await aiomysql.connect(
            host=settings.MANTICORE_MYSQL_HOST,
            port=settings.MANTICORE_MYSQL_PORT,
            db=settings.MANTICORE_MYSQL_DB_NAME,
        )
    except Exception as e:
        logger.exception("Manticore is unreachable")
        raise ManticoreException(e) from e

    try:
        async with new_session.cursor() as cur:
            # The default collation ignores case; the sort key is ordered as "C" does.
            await cur.execute("SET collation_connection = binary")
            yield cur
        await new_session.commit()
    except Exception as e:
        logger.exception("Manticore mysql error")

        await new_session.rollback()
        raise ManticoreException(e) from e
    finally:
        new_session.close()


def _get_note_stmt() -> sa.Select:
    return sa.select(*(models.Notes.c[column] for column in _COLUMNS))


async def _get_notes() -> list[Note]:
    """Every note of the database, the deleted ones included."""
    logger.debug("Getting all notes")
    stmt = _get_note_stmt()

    async with database.session() as ses:
        notes = [
            Note.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]

    logger.debug("%s notes got", len(notes))
    return notes


async def _get_note(*, note_id: UUID) -> Note | None:
    logger.debug("Getting note=%s", note_id)

    stmt = _get_note_stmt().where(models.Notes.c.note_id == note_id)

    async with database.session() as ses:
        if note := (await ses.execute(stmt)).one_or_none():
            return Note.model_validate(note, from_attributes=True)
    return None


async def _drop_table() -> None:
    query = "DROP TABLE IF EXISTS notes"

    async with _cursor() as cur:
        await cur.execute(query)


async def _create_table() -> None:
    async with _cursor() as cur:
        await cur.execute(CREATE_TABLE_QUERY)


def _to_unix_time(value: dt.datetime) -> int:
    # Manticore `timestamp` stores 0 for a datetime string; naive values are UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return int(value.timestamp())


def _from_unix_time(value: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(value, tz=dt.UTC).replace(tzinfo=None)


def _to_row(note: Note) -> _Row:
    return (
        str(note.note_id),
        str(note.link_id) if note.link_id else "",
        str(note.material_id),
        note.title or "",
        note.content,
        _to_unix_time(note.added_at),
        note.chapter,
        note.page,
        json.dumps(note.tags, ensure_ascii=False),
        int(note.is_deleted),
        note.note_number,
        note.sort_key,
    )


def _normalize(row: Sequence[Any]) -> _Row:
    """Shape a stored row as `_to_row` does: Manticore formats the JSON its own way."""
    values = dict(zip(_COLUMNS, row, strict=True))
    values["tags"] = json.dumps(json.loads(values["tags"]), ensure_ascii=False)
    values["is_deleted"] = int(values["is_deleted"])
    return tuple(values[column] for column in _COLUMNS)


def _from_row(row: Sequence[Any]) -> Note:
    values = dict(zip(_COLUMNS, row, strict=True))
    return Note(
        **{
            **values,
            "link_id": values["link_id"] or None,
            "title": values["title"] or None,
            "added_at": _from_unix_time(values["added_at"]),
            "tags": json.loads(values["tags"]),
        },
    )


async def _replace(cur: MysqlCursor, notes: Collection[Note]) -> None:
    # REPLACE needs the document id; the notes are addressed by `note_id`.
    await cur.executemany(DELETE_QUERY, [(str(note.note_id),) for note in notes])
    await cur.executemany(INSERT_QUERY, [_to_row(note) for note in notes])


async def upsert(*notes: Note) -> None:
    logger.debug("Upserting %s notes", len(notes))
    if not notes:
        return

    async with _cursor() as cur:
        await _replace(cur, notes)

    logger.debug("Notes upserted")


async def delete(note_id: UUID | str) -> None:
    logger.debug("Deleting note=%s", note_id)

    async with _cursor() as cur:
        await cur.execute(DELETE_QUERY, str(note_id))

    logger.debug("Note deleted")


async def sync_note(*, note_id: UUID) -> None:
    """Make the document of the note equal to its row in the database."""
    if note := await _get_note(note_id=note_id):
        await upsert(note)
    else:
        await delete(note_id)


def _escape_query(query: str) -> str:
    return "".join(
        f"\\{char}" if char in _QUERY_SPECIAL_CHARACTERS else char for char in query
    )


def _where(filters: NotesFilter) -> tuple[str, list[Any]]:
    conditions, args = ["is_deleted=0"], []

    if filters.query:
        conditions.insert(0, "MATCH(%s)")
        args.append(filters.query)
    if filters.material_id:
        conditions.append("material_id=%s")
        args.append(str(filters.material_id))
    for tag in sorted(filters.tags):
        conditions.append("tags IN (%s)")
        args.append(tag)

    return " AND ".join(conditions), args


async def search_page(
    filters: NotesFilter,
    *,
    cursor: str | None,
    is_desc: bool,
    limit: int,
) -> list[Note]:
    """Get notes in `sort_key` order from the `cursor` inclusive, matches highlighted."""
    logger.debug("Searching notes: %r", filters)

    where, args = _where(filters)
    if cursor is not None:
        where = f"{where} AND sort_key {'<=' if is_desc else '>='} %s"
        args.append(cursor)

    columns = list(_COLUMNS)
    if filters.query:
        columns[_CONTENT_INDEX] = _HIGHLIGHTED_CONTENT

    query = (
        f"SELECT {', '.join(columns)} FROM notes WHERE {where} "  # noqa: S608
        f"ORDER BY sort_key {'DESC' if is_desc else 'ASC'} LIMIT %s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (*args, limit))
        notes = [_from_row(row) for row in await cur.fetchall()]

    logger.debug("%s notes found", len(notes))
    return notes


async def count(filters: NotesFilter) -> int:
    where, args = _where(filters)
    # SHOW META reports an estimate; COUNT(*) is exact.
    query = f"SELECT COUNT(*) FROM notes WHERE {where}"  # noqa: S608

    async with _cursor() as cur:
        await cur.execute(query, args)
        [[total]] = await cur.fetchall()

    return int(total)


async def distinct_chapters(filters: NotesFilter) -> defaultdict[UUID, list[str]]:
    """Chapters of all found notes in listing order, to build the menu."""
    where, args = _where(filters)
    query = (
        f"SELECT material_id, chapter FROM notes WHERE {where} "  # noqa: S608
        "GROUP BY material_id, chapter WITHIN GROUP ORDER BY sort_key ASC "
        "ORDER BY sort_key ASC LIMIT %s OPTION max_matches=%s"
    )

    chapters: defaultdict[UUID, list[str]] = defaultdict(list)
    async with _cursor() as cur:
        await cur.execute(query, (*args, MAX_CHAPTERS, MAX_CHAPTERS))
        for material_id, chapter in await cur.fetchall():
            chapters[UUID(material_id)].append(chapter)

    return chapters


async def links_count(note_ids: Collection[UUID]) -> dict[UUID, int]:
    """How many not deleted notes link to each of the notes; absent means none."""
    if not note_ids:
        return {}

    placeholders = ",".join(["%s"] * len(note_ids))
    query = (
        "SELECT link_id, COUNT(*) FROM notes "  # noqa: S608
        f"WHERE link_id IN ({placeholders}) AND is_deleted=0 "
        "GROUP BY link_id LIMIT %s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (*(str(note_id) for note_id in note_ids), len(note_ids)))
        return {UUID(link_id): int(total) for link_id, total in await cur.fetchall()}


async def _has_expected_schema() -> bool:
    async with _cursor() as cur:
        await cur.execute("DESC notes")
        schema = {field: type_ for field, type_, *_ in await cur.fetchall()}

    return schema == _TABLE_SCHEMA


async def _get_stored() -> dict[str, list[_Row]]:
    """Every document by `note_id`; a list, as nothing keeps the `note_id` unique."""
    query = (
        f"SELECT id, {_COLUMNS_SQL} FROM notes "  # noqa: S608
        "WHERE id > %s ORDER BY id ASC LIMIT %s"
    )
    stored: defaultdict[str, list[_Row]] = defaultdict(list)
    last_id = 0

    async with _cursor() as cur:
        while True:
            await cur.execute(query, (last_id, _SCAN_BATCH_SIZE))
            rows = await cur.fetchall()
            for doc_id, *row in rows:
                stored[row[0]].append(_normalize(row))
                last_id = doc_id
            if len(rows) < _SCAN_BATCH_SIZE:
                return stored


async def reconcile() -> ReconcileReport:
    """Bring the index to the state of the database without emptying it."""
    logger.info("Reconciling manticore search")

    await _create_table()
    if not await _has_expected_schema():
        logger.info("The notes table has another schema, recreating it")
        await _drop_table()
        await _create_table()

    # The index first: a note written meanwhile is then in the database snapshot,
    # and is not taken for a document to delete.
    stored = await _get_stored()
    notes = {str(note.note_id): note for note in await _get_notes()}

    stale = [
        note for note_id, note in notes.items() if stored.get(note_id) != [_to_row(note)]
    ]
    extra = [(note_id,) for note_id in stored if note_id not in notes]

    if stale or extra:
        async with _cursor() as cur:
            if extra:
                await cur.executemany(DELETE_QUERY, extra)
            if stale:
                await _replace(cur, stale)

    report = ReconcileReport(upserted=len(stale), deleted=len(extra))
    logger.info(
        "Manticore search reconciled: %s notes upserted, %s deleted",
        report.upserted,
        report.deleted,
    )
    return report


async def autocompletion(*, query: str, limit: int = 5) -> list[str]:
    logger.debug("Searching autocompletions for: '%s'", query)

    db_query = """
    SELECT
       HIGHLIGHT({snippet_separator='',before_match='**',after_match='**'})
       FROM notes WHERE MATCH(%s) AND is_deleted=0 ORDER BY WEIGHT() DESC LIMIT %s
   """
    match = f"@content {_escape_query(query)}*"

    async with _cursor() as cur:
        await cur.execute(db_query, (match, limit))
        autocompletions = [row[0] for row in await cur.fetchall()]

    logger.debug("%s autocompletions found", len(autocompletions))
    return autocompletions


async def readiness() -> bool:
    query = "SHOW STATUS like 'uptime'"

    try:
        async with _cursor() as cur:
            await cur.execute(query)
            _, uptime = await cur.fetchone()
    except Exception as e:
        logger.warning("Fail checking ManticoreSearch readiness: %r", e)
        return False
    else:
        return uptime.isdigit() and int(uptime) >= 5  # noqa: PLR2004
