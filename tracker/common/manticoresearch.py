import asyncio
import datetime as dt
import itertools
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


class SemanticSearchDisabledException(ManticoreException):
    """The index keeps no embeddings: no embedding model is set."""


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
    """A found note and the words of it that match the query, as they are written."""

    note: Note
    matched_words: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SearchPage:
    """Found notes; `total_found` counts every match when the page has no cursor."""

    hits: list[NoteHit]
    total_found: int | None


@dataclass(frozen=True, slots=True)
class NotesFilter:
    query: str | None = None
    material_id: UUID | None = None
    # The notes without a chapter have an empty one; None is any chapter.
    chapter: str | None = None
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
_CREATE_TABLE_TEMPLATE: Final[str] = """CREATE TABLE IF NOT EXISTS notes (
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
    links_count int{embedding})
    morphology='lemmatize_ru_all, lemmatize_en_all'
    min_infix_len='2'
    index_exact_words='1'
"""

# Manticore computes the vector itself from the content, on every insert of a document.
_EMBEDDING_COLUMN: Final[str] = "embedding"
_EMBEDDING_COLUMN_TEMPLATE: Final[str] = (
    ",\n    embedding float_vector knn_type='hnsw' hnsw_similarity='cosine' "
    "model_name='{model}' from='content'"
)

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

_EMBEDDING_TYPE: Final[str] = "float_vector"
# What a stored vector looks like: it is put into the statement of the similar notes.
_VECTOR_PATTERN: Final = re.compile(r"-?[0-9][0-9.eE+-]*(?:,-?[0-9][0-9.eE+-]*)*")
# The constant of Reciprocal Rank Fusion: how little the first places differ.
_RRF_K: Final[int] = 60
# Pages each ranking is read deep: a note just below the page of both rises into it.
_FUSION_DEPTH_FACTOR: Final[int] = 3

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

# Characters for private use: a note does not hold them, unlike any mark of Markdown.
_MATCH_START: Final[str] = "\ue000"
_MATCH_END: Final[str] = "\ue001"
_MATCH: Final = re.compile(
    rf"{_MATCH_START}([^{_MATCH_START}{_MATCH_END}]*+){_MATCH_END}",
)
# limit=0: the whole content with the matches marked, and not a snippet of it
_HIGHLIGHTED_CONTENT: Final[str] = (
    f"HIGHLIGHT({{before_match='{_MATCH_START}',after_match='{_MATCH_END}',limit=0}}, "
    "content)"
)


# The default collation ignores case; the sort key is ordered as "C" does.
_INIT_COMMAND: Final[str] = "SET collation_connection = binary"
_CONNECT_TIMEOUT_SECONDS: Final[int] = 5
# Below `sphinxql_timeout`, the 15 minutes Manticore keeps an idle connection.
_POOL_RECYCLE_SECONDS: Final[int] = 600

# Open while `connection_pool` is; absent in the CLI, which connects for every call.
_pool: aiomysql.Pool | None = None


def _connection_params() -> dict[str, Any]:
    return {
        "host": settings.MANTICORE_MYSQL_HOST,
        "port": settings.MANTICORE_MYSQL_PORT,
        "db": settings.MANTICORE_MYSQL_DB_NAME,
        "init_command": _INIT_COMMAND,
        "connect_timeout": _CONNECT_TIMEOUT_SECONDS,
    }


@asynccontextmanager
async def connection_pool() -> AsyncGenerator[None]:
    """Reuse the connections to Manticore until the block ends, which closes them.

    Nothing is connected on enter: Manticore may be down.
    """
    global _pool  # noqa: PLW0603

    # No upper limit: a waiter for a connection is not woken by the end of a broken one.
    pool = await aiomysql.create_pool(
        minsize=0,
        maxsize=0,
        pool_recycle=_POOL_RECYCLE_SECONDS,
        **_connection_params(),
    )
    _pool = pool
    try:
        yield
    finally:
        _pool = None
        pool.terminate()
        await pool.wait_closed()


@asynccontextmanager
async def _connection() -> AsyncGenerator[aiomysql.Connection]:
    pool = _pool
    try:
        # `connect_timeout` covers the TCP handshake alone, and the pool connects under
        # a lock every call needs: a server that never greets would stop them all.
        async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
            if pool is None:
                conn = await aiomysql.connect(**_connection_params())
            else:
                conn = await pool.acquire()
    except Exception as e:
        logger.exception("Manticore is unreachable")
        raise ManticoreException(e) from e

    is_reusable = False
    try:
        yield conn
        is_reusable = pool is not None
    finally:
        # Closed after an error: it may hold an open transaction or an unread answer.
        if not is_reusable:
            conn.close()
        if pool is not None:
            await pool.release(conn)


@asynccontextmanager
async def _cursor() -> AsyncGenerator[MysqlCursor]:
    async with _connection() as conn:
        try:
            async with conn.cursor() as cur:
                yield cur
            await conn.commit()
        except Exception as e:
            if _is_query_syntax_error(e):
                logger.info("Invalid full-text query: %s", e)
                raise InvalidQueryException(e) from e

            logger.exception("Manticore mysql error")
            raise ManticoreException(e) from e


def _is_query_syntax_error(error: Exception) -> bool:
    return isinstance(error, aiomysql.MySQLError) and _QUERY_SYNTAX_ERROR_CODE in str(
        error,
    )


async def _drop_table() -> None:
    query = "DROP TABLE IF EXISTS notes"

    async with _cursor() as cur:
        await cur.execute(query)


def is_semantic_enabled() -> bool:
    return bool(settings.MANTICORE_EMBEDDING_MODEL)


def _require_semantic() -> None:
    if not is_semantic_enabled():
        raise SemanticSearchDisabledException("No embedding model is set")


def _create_table_query() -> str:
    embedding = ""
    if is_semantic_enabled():
        embedding = _EMBEDDING_COLUMN_TEMPLATE.format(
            model=settings.MANTICORE_EMBEDDING_MODEL,
        )
    return _CREATE_TABLE_TEMPLATE.format(embedding=embedding)


def _table_schema() -> dict[str, str]:
    if not is_semantic_enabled():
        return dict(_TABLE_SCHEMA)
    return {**_TABLE_SCHEMA, _EMBEDDING_COLUMN: _EMBEDDING_TYPE}


async def _create_table() -> None:
    async with _cursor() as cur:
        await cur.execute(_create_table_query())


def _to_unix_time(value: dt.datetime) -> int:
    # Manticore `timestamp` stores 0 for a datetime string; naive values are UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.UTC)
    return int(value.timestamp())


def _from_unix_time(value: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(value, tz=dt.UTC).replace(tzinfo=None)


def _column_value(note: Note, column: str) -> object:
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
    attribute_conditions, attribute_args = _attribute_conditions(filters)

    return [*conditions, *attribute_conditions], [*args, *attribute_args]


def _attribute_conditions(filters: NotesFilter) -> tuple[list[str], list[Any]]:
    """Get the conditions on the attributes of a note, without the query."""
    conditions: list[str] = []
    args: list[Any] = []

    if filters.material_id:
        conditions.append("material_id=%s")
        args.append(str(filters.material_id))
    if filters.chapter is not None:
        conditions.append("chapter=%s")
        args.append(filters.chapter)
    for tag in sorted(filters.tags):
        conditions.append("tags IN (%s)")
        args.append(tag)

    return conditions, args


def _hit_columns(filters: NotesFilter) -> str:
    """Get the columns of a hit: the note, and its content with the matches marked."""
    if not filters.query:
        return _COLUMNS_SQL
    return f"{_COLUMNS_SQL}, {_HIGHLIGHTED_CONTENT}"


def _where(conditions: Sequence[str]) -> str:
    return f" WHERE {' AND '.join(conditions)}" if conditions else ""


async def search_page(
    filters: NotesFilter,
    *,
    cursor: str | None,
    is_desc: bool,
    limit: int,
) -> SearchPage:
    """Get notes in `sort_key` order from the `cursor` inclusive, with their matches."""
    logger.debug("Searching notes: %r", filters)

    conditions, args = _conditions(filters)
    if cursor is not None:
        conditions.append(f"sort_key {'<=' if is_desc else '>='} %s")
        args.append(cursor)

    query = (
        f"SELECT {_hit_columns(filters)} FROM notes{_where(conditions)} "  # noqa: S608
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


def _is_word_char(char: str) -> bool:
    r"""Tell a letter or a decimal digit: `[\p{L}\p{Nd}]` of the frontend."""
    return char.isalpha() or char.isdecimal()


def _matched_words(highlighted: str) -> tuple[str, ...]:
    """Get the marked words without repeats: neighbouring matches share one mark."""
    words: list[str] = []
    for match in _MATCH.findall(highlighted):
        for is_word, chars in itertools.groupby(match, _is_word_char):
            if is_word:
                words.append("".join(chars))
    return tuple(dict.fromkeys(words))


def _to_hit(row: Sequence[Any]) -> NoteHit:
    note = _from_row(row[: len(_COLUMNS)])
    if len(row) == len(_COLUMNS):
        return NoteHit(note=note)

    matched_words = _matched_words(row[len(_COLUMNS)])
    return NoteHit(note=note, matched_words=matched_words)


async def semantic_page(filters: NotesFilter, *, limit: int) -> list[NoteHit]:
    """Get the notes closest to the query by meaning, the closest first.

    No relevance cut-off: the nearest notes are returned however far they are.
    """
    _require_semantic()
    logger.debug("Searching notes by meaning: %r", filters)

    conditions, args = _attribute_conditions(filters)
    query = (
        f"SELECT {_COLUMNS_SQL} FROM notes"  # noqa: S608
        f"{_where([f'knn({_EMBEDDING_COLUMN}, %s, %s)', *conditions])} LIMIT %s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (limit, filters.query, *args, limit))
        hits = [_to_hit(row) for row in await cur.fetchall()]

    logger.debug("%s notes found by meaning", len(hits))
    return hits


async def _most_relevant(filters: NotesFilter, *, limit: int) -> list[NoteHit]:
    """Get the notes that match the query with their matches, the best match first."""
    conditions, args = _conditions(filters)
    query = (
        f"SELECT {_hit_columns(filters)} FROM notes{_where(conditions)} "  # noqa: S608
        "ORDER BY WEIGHT() DESC, sort_key ASC LIMIT %s"
    )

    async with _cursor() as cur:
        await cur.execute(query, (*args, limit))
        return [_to_hit(row) for row in await cur.fetchall()]


async def _most_relevant_of_valid(
    filters: NotesFilter,
    *,
    limit: int,
) -> list[NoteHit]:
    """Get the notes that match the query, none when the query is not a valid one.

    A question is not written in the query syntax: its meaning is still searched.
    """
    try:
        return await _most_relevant(filters, limit=limit)
    except InvalidQueryException:
        logger.info("The query=%r is searched by meaning only", filters.query)
        return []


def _fused(*rankings: Sequence[NoteHit]) -> list[NoteHit]:
    """Merge the rankings into one by Reciprocal Rank Fusion.

    A note of several rankings is kept as the first of them gives it.
    """
    scores: defaultdict[UUID, float] = defaultdict(float)
    hits: dict[UUID, NoteHit] = {}

    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.note.note_id] += 1 / (_RRF_K + rank)
            hits.setdefault(hit.note.note_id, hit)

    # The sort is stable: equal scores keep the order of the rankings.
    return sorted(hits.values(), key=lambda hit: -scores[hit.note.note_id])


async def hybrid_page(filters: NotesFilter, *, limit: int) -> list[NoteHit]:
    """Get the notes found by the words or by the meaning of the query, the best first.

    The two searches are fused here: Manticore does not merge the two
    places of one document of a table with uuid ids.
    """
    _require_semantic()

    depth = limit * _FUSION_DEPTH_FACTOR
    async with asyncio.TaskGroup() as tg:
        matched_task = tg.create_task(_most_relevant_of_valid(filters, limit=depth))
        closest_task = tg.create_task(semantic_page(filters, limit=depth))

    return _fused(matched_task.result(), closest_task.result())[:limit]


async def similar(
    note_id: UUID,
    *,
    limit: int,
    skip_ids: Collection[UUID] = (),
) -> list[Note]:
    """Get the notes closest by meaning to the note, the closest first.

    The notes of skip_ids are left out. Nothing for a note the index does not hold.
    """
    _require_semantic()
    logger.debug("Searching notes similar to note=%s", note_id)

    async with _cursor() as cur:
        await cur.execute(
            f"SELECT {_EMBEDDING_COLUMN} FROM notes WHERE id=%s",  # noqa: S608
            (str(note_id),),
        )
        stored = await cur.fetchone()
        if stored is None:
            logger.warning("Note=%s is not in the search index", note_id)
            return []
        if not stored[0]:
            logger.warning("Note=%s has no vector in the search index", note_id)
            return []

        vector = stored[0]
        if not _VECTOR_PATTERN.fullmatch(vector):
            raise ManticoreException(f"Note={note_id} has an invalid vector")

        # Not by the document id: `knn` embeds a uuid as if it were a text to search by.
        # A vector cannot be a parameter; the pattern above leaves only numbers in it.
        left_out = [str(note_id), *(str(skip_id) for skip_id in skip_ids)]
        skip = " AND id != %s" * len(left_out)
        query = (
            f"SELECT {_COLUMNS_SQL} FROM notes "  # noqa: S608
            f"WHERE knn({_EMBEDDING_COLUMN}, %s, ({vector})){skip} LIMIT %s"
        )
        # The notes left out are among the closest ones: the note itself always is.
        await cur.execute(query, (limit + len(left_out), *left_out, limit))
        notes = [_from_row(row) for row in await cur.fetchall()]

    logger.debug("%s similar notes found", len(notes))
    return notes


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


async def _schema_difference() -> str | None:
    """How the notes table differs from the expected one; None when it does not."""
    async with _cursor() as cur:
        await cur.execute("DESC notes")
        schema = {field: type_ for field, type_, *_ in await cur.fetchall()}
        if schema != _table_schema():
            return "its columns differ"
        if not is_semantic_enabled():
            return None

        # The vectors of another model are not comparable with the ones of this model.
        await cur.execute("SHOW CREATE TABLE notes")
        _, statement = await cur.fetchone()

    model = settings.MANTICORE_EMBEDDING_MODEL
    if f"model_name='{model}'" in statement:
        return None
    return f"its vectors are not of the model {model}"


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
    if difference := await _schema_difference():
        logger.info("The notes table is recreated: %s", difference)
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
       HIGHLIGHT({snippet_separator='',before_match='',after_match=''}), content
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
