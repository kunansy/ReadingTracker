import datetime as dt
from collections import defaultdict
from collections.abc import AsyncGenerator, Collection, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

import aiomysql
import orjson
from aiomysql.cursors import Cursor as MysqlCursor
from pydantic import field_validator

from tracker.common import settings, sort_keys
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel


class ManticoreException(Exception):
    pass


class InvalidQueryException(ManticoreException):
    """The full-text query of the user is not a valid Manticore query."""


class Note(CustomBaseModel):
    """A not deleted note; `note_number` is the id of its document."""

    note_id: UUID
    link_id: UUID | None = None
    material_id: UUID
    title: str | None = None
    content: str
    added_at: dt.datetime
    chapter: str
    page: int
    tags: list[str]
    note_number: int
    sort_key: str
    links_count: int

    @field_validator("added_at")
    @classmethod
    def _at_index_precision(cls, value: dt.datetime) -> dt.datetime:
        # The index keeps whole seconds: a note equals its own stored document.
        return value.replace(microsecond=0)

    @field_validator("title")
    @classmethod
    def _without_empty_title(cls, value: str | None) -> str | None:
        # The index keeps no NULL: a note without a title equals its own stored document.
        return value or None

    @property
    def chapter_int(self) -> int:
        return sort_keys.chapter_int(self.chapter)


@dataclass(frozen=True, slots=True)
class NoteHit:
    """A found note and its content to show: the matches are marked for a query."""

    note: Note
    content: str


@dataclass(frozen=True, slots=True)
class NotesFilter:
    query: str | None = None
    material_id: UUID | None = None
    tags: frozenset[str] = frozenset()


# https://manual.manticoresearch.com/Searching/Full_text_matching/Escaping
_QUERY_SPECIAL_CHARACTERS = frozenset("!\"$'()-/<@\\^|~")

# The fields of `Note`, the document id standing for `note_number`.
_COLUMNS: Final[tuple[str, ...]] = (
    "id",
    *(field for field in Note.model_fields if field != "note_number"),
)
_COLUMNS_SQL: Final[str] = ", ".join(_COLUMNS)

# The document id is the unique `note_number`, so one statement replaces the document.
REPLACE_QUERY = (
    f"REPLACE INTO notes ({_COLUMNS_SQL}) "  # noqa: S608
    f"VALUES ({','.join(['%s'] * len(_COLUMNS))})"
)
DELETE_BY_NOTE_ID_QUERY = "DELETE FROM notes WHERE note_id=%s"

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
    sort_key string,
    links_count int) morphology='lemmatize_ru_all, lemmatize_en_all'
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
        "sort_key": "string",
        "links_count": "uint",
    },
)

# Manticore returns 20 rows unless told otherwise, and never more than max_matches.
MAX_CHAPTERS: Final[int] = 10_000
_SCAN_BATCH_SIZE: Final[int] = 1000

# The code Manticore gives to an error of its full-text query parser.
_QUERY_SYNTAX_ERROR_CODE: Final[str] = "P08:"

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
        await new_session.rollback()
        if _is_query_syntax_error(e):
            logger.info("Invalid full-text query: %s", e)
            raise InvalidQueryException(e) from e

        logger.exception("Manticore mysql error")
        raise ManticoreException(e) from e
    finally:
        new_session.close()


def _is_query_syntax_error(error: Exception) -> bool:
    return isinstance(error, aiomysql.MySQLError) and _QUERY_SYNTAX_ERROR_CODE in str(
        error,
    )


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


def _column_value(note: Note, column: str) -> Any:
    match column:
        case "id":
            return note.note_number
        case "note_id" | "material_id":
            return str(getattr(note, column))
        case "link_id" | "title":
            value = getattr(note, column)
            return str(value) if value else ""
        case "added_at":
            return _to_unix_time(note.added_at)
        case "tags":
            return orjson.dumps(note.tags).decode()
        case _:
            return getattr(note, column)


def _to_row(note: Note) -> tuple[Any, ...]:
    return tuple(_column_value(note, column) for column in _COLUMNS)


def _from_row(row: Sequence[Any]) -> Note:
    values = dict(zip(_COLUMNS, row, strict=True))
    doc_id = values.pop("id")
    return Note(
        **{
            **values,
            "note_number": doc_id,
            "link_id": values["link_id"] or None,
            "title": values["title"] or None,
            "added_at": _from_unix_time(values["added_at"]),
            "tags": orjson.loads(values["tags"]),
        },
    )


async def upsert(*notes: Note) -> None:
    logger.debug("Upserting %s notes", len(notes))
    if not notes:
        return

    async with _cursor() as cur:
        await cur.executemany(REPLACE_QUERY, [_to_row(note) for note in notes])

    logger.debug("Notes upserted")


async def delete(*note_ids: UUID) -> None:
    logger.debug("Deleting notes=%s", note_ids)
    if not note_ids:
        return

    async with _cursor() as cur:
        await cur.executemany(
            DELETE_BY_NOTE_ID_QUERY,
            [(str(note_id),) for note_id in note_ids],
        )

    logger.debug("Notes deleted")


def _escape_query(query: str) -> str:
    return "".join(
        f"\\{char}" if char in _QUERY_SPECIAL_CHARACTERS else char for char in query
    )


def _conditions(filters: NotesFilter) -> tuple[list[str], list[Any]]:
    conditions: list[str] = []
    args: list[Any] = []

    if filters.query:
        conditions.append("MATCH(%s)")
        args.append(filters.query)
    if filters.material_id:
        conditions.append("material_id=%s")
        args.append(str(filters.material_id))
    for tag in sorted(filters.tags):
        conditions.append("tags IN (%s)")
        args.append(tag)

    return conditions, args


def _where(conditions: Sequence[str]) -> str:
    return f" WHERE {' AND '.join(conditions)}" if conditions else ""


async def search_page(
    filters: NotesFilter,
    *,
    cursor: str | None,
    is_desc: bool,
    limit: int,
) -> list[NoteHit]:
    """Get notes in `sort_key` order from the `cursor` inclusive, matches highlighted."""
    logger.debug("Searching notes: %r", filters)

    conditions, args = _conditions(filters)
    if cursor is not None:
        conditions.append(f"sort_key {'<=' if is_desc else '>='} %s")
        args.append(cursor)

    columns = _COLUMNS_SQL
    if filters.query:
        columns = f"{columns}, {_HIGHLIGHTED_CONTENT}"

    query = (
        f"SELECT {columns} FROM notes{_where(conditions)} "  # noqa: S608
        f"ORDER BY sort_key {'DESC' if is_desc else 'ASC'} LIMIT %s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (*args, limit))
        hits = [_to_hit(row) for row in await cur.fetchall()]

    logger.debug("%s notes found", len(hits))
    return hits


def _to_hit(row: Sequence[Any]) -> NoteHit:
    note = _from_row(row[: len(_COLUMNS)])
    content = row[len(_COLUMNS)] if len(row) > len(_COLUMNS) else note.content
    return NoteHit(note=note, content=content)


async def count(filters: NotesFilter) -> int:
    conditions, args = _conditions(filters)
    # SHOW META reports an estimate; COUNT(*) is exact.
    query = f"SELECT COUNT(*) FROM notes{_where(conditions)}"  # noqa: S608

    async with _cursor() as cur:
        await cur.execute(query, args)
        [[total]] = await cur.fetchall()

    return int(total)


async def distinct_chapters(filters: NotesFilter) -> defaultdict[UUID, list[str]]:
    """Chapters of all found notes in listing order, to build the menu."""
    conditions, args = _conditions(filters)
    query = (
        f"SELECT material_id, chapter FROM notes{_where(conditions)} "  # noqa: S608
        "GROUP BY material_id, chapter WITHIN GROUP ORDER BY sort_key ASC "
        "ORDER BY sort_key ASC LIMIT %s OPTION max_matches=%s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (*args, MAX_CHAPTERS, MAX_CHAPTERS))
        rows = await cur.fetchall()

    if len(rows) == MAX_CHAPTERS:
        logger.warning("The chapters menu is cut to %s chapters", MAX_CHAPTERS)

    chapters: defaultdict[UUID, list[str]] = defaultdict(list)
    for material_id, chapter in rows:
        chapters[UUID(material_id)].append(chapter)

    return chapters


async def _has_expected_schema() -> bool:
    async with _cursor() as cur:
        await cur.execute("DESC notes")
        schema = {field: type_ for field, type_, *_ in await cur.fetchall()}

    return schema == _TABLE_SCHEMA


async def _get_stored() -> dict[int, Note]:
    """Every document of the index by its id."""
    query = (
        f"SELECT {_COLUMNS_SQL} FROM notes "  # noqa: S608
        "WHERE id > %s ORDER BY id ASC LIMIT %s"
    )
    stored: dict[int, Note] = {}
    last_id = 0

    async with _cursor() as cur:
        while True:
            await cur.execute(query, (last_id, _SCAN_BATCH_SIZE))
            rows = await cur.fetchall()
            for row in rows:
                note = _from_row(row)
                last_id = note.note_number
                stored[last_id] = note
            if len(rows) < _SCAN_BATCH_SIZE:
                return stored


async def find_differing(notes: Collection[Note]) -> frozenset[UUID]:
    """Ids of the notes whose documents differ from `notes`: stale, missing or extra.

    Creates the table, and anew when its schema is another; the documents are not changed.
    """
    await _create_table()
    if not await _has_expected_schema():
        logger.info("The notes table has another schema, recreating it")
        await _drop_table()
        await _create_table()

    stored = await _get_stored()
    expected = {note.note_number: note for note in notes}

    stale = {
        note.note_id for doc_id, note in expected.items() if stored.get(doc_id) != note
    }
    extra = {note.note_id for doc_id, note in stored.items() if doc_id not in expected}

    return frozenset(stale | extra)


async def autocompletion(*, query: str, limit: int = 5) -> list[str]:
    logger.debug("Searching autocompletions for: '%s'", query)

    db_query = """
    SELECT
       HIGHLIGHT({snippet_separator='',before_match='**',after_match='**'})
       FROM notes WHERE MATCH(%s) ORDER BY WEIGHT() DESC LIMIT %s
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
