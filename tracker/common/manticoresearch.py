import datetime as dt
import re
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
    """A not deleted note; `note_id` is the id of its document."""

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
class SearchPage:
    """Found notes; `total_found` counts every match when the page has no cursor."""

    hits: list[NoteHit]
    total_found: int | None


@dataclass(frozen=True, slots=True)
class NotesFilter:
    query: str | None = None
    material_id: UUID | None = None
    tags: frozenset[str] = frozenset()


# https://manual.manticoresearch.com/Searching/Full_text_matching/Escaping
_QUERY_SPECIAL_CHARACTERS = frozenset("!\"$'()-/<@\\^|~")

# The fields of `Note`, the document id standing for `note_id`.
_COLUMNS: Final[tuple[str, ...]] = (
    "id",
    *(field for field in Note.model_fields if field != "note_id"),
)
_COLUMNS_SQL: Final[str] = ", ".join(_COLUMNS)

# The document id is the `note_id`, so one statement replaces the document.
REPLACE_QUERY = (
    f"REPLACE INTO notes ({_COLUMNS_SQL}) "  # noqa: S608
    f"VALUES ({','.join(['%s'] * len(_COLUMNS))})"
)
DELETE_BY_NOTE_ID_QUERY = "DELETE FROM notes WHERE id=%s"

# Only `content` is a full-text field: the title is stored, and not searched.
# min_infix_len lets a query end with `*`; index_exact_words lets it complete a word form.
CREATE_TABLE_QUERY = """CREATE TABLE IF NOT EXISTS notes (
    id uuid,
    link_id string,
    material_id string,
    title string,
    content text,
    added_at timestamp,
    chapter string,
    page int,
    tags json,
    note_number bigint,
    sort_key string,
    links_count int)
    morphology='lemmatize_ru_all, lemmatize_en_all'
    min_infix_len='2'
    index_exact_words='1'
"""

_TABLE_SCHEMA: Final[frozendict[str, str]] = frozendict(
    {
        "id": "uuid",
        "link_id": "string",
        "material_id": "string",
        "title": "string",
        "content": "text",
        "added_at": "timestamp",
        "chapter": "string",
        "page": "uint",
        "tags": "json",
        "note_number": "bigint",
        "sort_key": "string",
        "links_count": "uint",
    },
)

# Manticore returns 20 rows unless told otherwise, and never more than max_matches.
MAX_CHAPTERS: Final[int] = 10_000
_SCAN_BATCH_SIZE: Final[int] = 1000

# SHOW META tells an exact total_found from a lower bound of it.
_EXACT_TOTAL_RELATION: Final[str] = "eq"

# The code Manticore gives to an error of its full-text query parser.
_QUERY_SYNTAX_ERROR_CODE: Final[str] = "P08:"

# CALL SUGGEST offers a word this many edits away; a short word is another word sooner.
_MAX_EDITS: Final[int] = 2
_MAX_EDITS_OF_A_SHORT_WORD: Final[int] = 1
_SHORT_WORD_LENGTH: Final[int] = 4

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
            return str(note.note_id)
        case "material_id":
            return str(note.material_id)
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
    note_id = values.pop("id")
    return Note(
        **{
            **values,
            "note_id": note_id,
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
) -> SearchPage:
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

    total_found = None
    async with _cursor() as cur:
        await cur.execute(query, (*args, limit))
        hits = [_to_hit(row) for row in await cur.fetchall()]
        # The cursor condition is a part of the query: its matches are not all of them.
        if cursor is None:
            total_found = await _total_found(cur)

    logger.debug("%s notes found", len(hits))
    return SearchPage(hits=hits, total_found=total_found)


async def _total_found(cur: MysqlCursor) -> int | None:
    """Count the matches of the last query; None when Manticore only bounds them."""
    await cur.execute("SHOW META")
    meta = dict(await cur.fetchall())

    if meta.get("total_relation") != _EXACT_TOTAL_RELATION:
        return None
    return int(meta["total_found"])


def _to_hit(row: Sequence[Any]) -> NoteHit:
    note = _from_row(row[: len(_COLUMNS)])
    content = row[len(_COLUMNS)] if len(row) > len(_COLUMNS) else note.content
    return NoteHit(note=note, content=content)


async def count(filters: NotesFilter) -> int:
    conditions, args = _conditions(filters)
    query = f"SELECT COUNT(*) FROM notes{_where(conditions)}"  # noqa: S608

    async with _cursor() as cur:
        await cur.execute(query, args)
        [[total]] = await cur.fetchall()

    return int(total)


def _max_edits(word: str) -> int:
    if len(word) <= _SHORT_WORD_LENGTH:
        return _MAX_EDITS_OF_A_SHORT_WORD
    return _MAX_EDITS


async def respelled(query: str) -> str | None:
    """Replace the words no note has with the closest words of the notes.

    None when nothing is replaced. The result is not checked: it may find nothing.
    """
    async with _cursor() as cur:
        await cur.execute("CALL KEYWORDS(%s, 'notes', 1 AS stats)", (query,))
        keywords = await cur.fetchall()
        # A word has several forms in the index: it is known when any of them is found.
        known = {word for _, word, _, docs, _ in keywords if int(docs)}
        unknown = dict.fromkeys(word for _, word, *_ in keywords if word not in known)

        suggested: dict[str, str] = {}
        for word in unknown:
            await cur.execute(
                "CALL SUGGEST(%s, 'notes', 1 AS limit, %s AS max_edits)",
                (word, _max_edits(word)),
            )
            if suggestion := await cur.fetchone():
                suggested[word] = suggestion[0]

    if not suggested:
        return None

    words = "|".join(re.escape(word) for word in suggested)
    corrected = re.sub(
        rf"(?<!\w)(?:{words})(?!\w)",
        lambda found: suggested[found[0].lower()],
        query,
        flags=re.IGNORECASE,
    )
    if corrected == query:
        return None
    return corrected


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


async def _get_stored() -> dict[UUID, Note]:
    """Every document of the index by the id of its note."""
    # A uuid document id has no order to scan by; the sort key is unique too.
    query = (
        f"SELECT {_COLUMNS_SQL} FROM notes "  # noqa: S608
        "WHERE sort_key > %s ORDER BY sort_key ASC LIMIT %s"
    )
    stored: dict[UUID, Note] = {}
    last_key = ""

    async with _cursor() as cur:
        while True:
            await cur.execute(query, (last_key, _SCAN_BATCH_SIZE))
            rows = await cur.fetchall()
            for row in rows:
                note = _from_row(row)
                last_key = note.sort_key
                stored[note.note_id] = note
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
    expected = {note.note_id: note for note in notes}

    stale = {note_id for note_id, note in expected.items() if stored.get(note_id) != note}

    return frozenset(stale | (stored.keys() - expected.keys()))


async def autocompletion(*, query: str, limit: int = 5) -> list[str]:
    logger.debug("Searching autocompletions for: '%s'", query)

    # Manticore 32.1.3 highlights nothing in a uuid table unless it selects the field too.
    db_query = """
    SELECT
       HIGHLIGHT({snippet_separator='',before_match='**',after_match='**'}), content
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
