import asyncio
import datetime
import logging
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import aiomysql
import pytest

from tracker.common import manticoresearch
from tracker.common.manticoresearch import Note, NoteHit, NotesFilter, SearchPage


NOTE_ID = UUID("018e9dbe-1d3d-7a5a-b437-9bfa65171b42")
OTHER_ID = UUID("1c2fc59d-5313-4615-9290-e8668abe2fc0")
MATERIAL_ID = UUID("7a1e3c52-0d6b-4c0f-9c50-0c4a7b1e2d3f")
ADDED_AT = datetime.datetime(2024, 1, 2, 3, 4, 5, 6)
# 2024-01-02 03:04:05 UTC, the fraction of a second is dropped
ADDED_AT_UNIX = 1_704_164_645
SORT_KEY = f"{MATERIAL_ID}$$0000000003$$0000000010$${NOTE_ID}"
SELECT_COLUMNS = (
    "id, link_id, material_id, title, content, added_at, chapter, page, tags, "
    "note_number, sort_key, links_count"
)
HIGHLIGHT = "HIGHLIGHT({before_match='\ue000',after_match='\ue001',limit=0}, content)"
SHOW_META = ("SHOW META",)
EMBEDDING_MODEL = "Xenova/all-MiniLM-L6-v2"
VECTOR = "0.5,-0.25,1e-05"


class _FakeConnection:
    def __init__(self, mocker) -> None:
        self.events: list[str] = []
        self.cur = mocker.Mock()
        self.cur.execute = mocker.AsyncMock()
        self.cur.executemany = mocker.AsyncMock()
        self.cur.fetchall = mocker.AsyncMock(return_value=[])
        self.cur.fetchone = mocker.AsyncMock(return_value=None)
        self.cursor_exit_error: Exception | None = None
        self.commit_error: Exception | None = None

    @asynccontextmanager
    async def _cursor(self):
        self.events.append("cursor")
        yield self.cur
        self.events.append("cursor closed")
        if self.cursor_exit_error:
            raise self.cursor_exit_error

    def cursor(self):
        return self._cursor()

    async def commit(self) -> None:
        self.events.append("commit")
        if self.commit_error:
            raise self.commit_error

    def close(self) -> None:
        self.events.append("close")


@pytest.fixture
def embedding_model(monkeypatch) -> None:
    """The index keeps the vectors of a model: the search by meaning is on."""
    monkeypatch.setattr(
        manticoresearch.settings,
        "MANTICORE_EMBEDDING_MODEL",
        EMBEDDING_MODEL,
    )


@pytest.fixture
def conn(mocker) -> _FakeConnection:
    conn = _FakeConnection(mocker)
    conn.connect = mocker.patch.object(
        manticoresearch.aiomysql,
        "connect",
        mocker.AsyncMock(return_value=conn),
    )
    return conn


def _note(**fields: Any) -> Note:
    values: dict[str, Any] = {
        "note_id": NOTE_ID,
        "link_id": OTHER_ID,
        "material_id": MATERIAL_ID,
        "title": "Заголовок",
        "content": "content",
        "added_at": ADDED_AT,
        "chapter": "3",
        "page": 10,
        "tags": ["b", "тег"],
        "note_number": 7,
        "sort_key": SORT_KEY,
        "links_count": 2,
    }
    return Note(**{**values, **fields})


def _stored_row(**columns: Any) -> tuple[Any, ...]:
    """A row as Manticore returns it."""
    values: dict[str, Any] = {
        "id": str(NOTE_ID),
        "link_id": str(OTHER_ID),
        "material_id": str(MATERIAL_ID),
        "title": "Заголовок",
        "content": "content",
        "added_at": ADDED_AT_UNIX,
        "chapter": "3",
        "page": 10,
        "tags": '["b","тег"]',
        "note_number": 7,
        "sort_key": SORT_KEY,
        "links_count": 2,
    }
    return tuple({**values, **columns}.values())


def _meta(total_found: int, relation: str = "eq") -> list[tuple[str, str]]:
    """The rows of SHOW META after a query."""
    return [
        ("total", "20"),
        ("total_found", str(total_found)),
        ("total_relation", relation),
        ("time", "0.000"),
    ]


def _executed(conn: _FakeConnection) -> list[tuple]:
    return [call.args for call in conn.cur.execute.await_args_list]


def _sql(statement: str) -> str:
    return " ".join(statement.split())


async def test_cursor_connects_with_settings_commits_and_closes(conn):
    async with manticoresearch._cursor() as cur:
        assert cur is conn.cur
        assert conn.events == ["cursor"]

    conn.connect.assert_awaited_once_with(
        host="127.0.0.1",
        port=1,
        db="Manticore",
        # the sort key is compared as "C" compares it
        init_command="SET collation_connection = binary",
        connect_timeout=5,
    )
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_cursor_closes_the_connection_and_wraps_error_of_the_block(conn):
    error = RuntimeError("unknown local table")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert exc_info.value.args == (error,)
    assert exc_info.value.__cause__ is error
    assert conn.events == ["cursor", "close"]


async def test_cursor_tells_a_query_syntax_error_from_a_failure(conn, tracker_log):
    error = aiomysql.ProgrammingError(
        1064, "table notes: P08: syntax error, unexpected $end near ''"
    )

    with pytest.raises(manticoresearch.InvalidQueryException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert exc_info.value.__cause__ is error
    assert conn.events == ["cursor", "close"]
    # the input of the user is not a failure of the application
    assert tracker_log(logging.ERROR) == []


@pytest.mark.parametrize(
    "error",
    [
        aiomysql.ProgrammingError(1064, "unknown local table(s) 'notes'"),
        RuntimeError("P08: not an error of Manticore"),
    ],
    ids=["another-manticore-error", "not-a-manticore-error"],
)
async def test_cursor_keeps_other_errors_a_failure(conn, tracker_log, error):
    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert type(exc_info.value) is manticoresearch.ManticoreException
    assert len(tracker_log(logging.ERROR)) == 1


async def test_cursor_closes_the_connection_when_commit_fails(conn):
    conn.commit_error = OSError("connection lost")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            pass

    assert exc_info.value.__cause__ is conn.commit_error
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_cursor_closes_the_connection_when_cursor_cannot_be_closed(conn):
    conn.cursor_exit_error = OSError("broken pipe")

    with pytest.raises(manticoresearch.ManticoreException):
        async with manticoresearch._cursor():
            pass

    assert conn.events == ["cursor", "cursor closed", "close"]


async def test_cursor_wraps_a_connection_failure(mocker):
    error = OSError("refused")
    mocker.patch.object(
        manticoresearch.aiomysql,
        "connect",
        mocker.AsyncMock(side_effect=error),
    )

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            pass

    assert exc_info.value.__cause__ is error


class _FakePool:
    def __init__(self, conn: _FakeConnection) -> None:
        self.conn = conn
        self.events: list[str] = []

    async def acquire(self) -> _FakeConnection:
        self.events.append("acquire")
        return self.conn

    async def release(self, conn: _FakeConnection) -> None:
        assert conn is self.conn
        self.events.append("release")

    def terminate(self) -> None:
        self.events.append("terminate")

    async def wait_closed(self) -> None:
        self.events.append("wait closed")


@pytest.fixture
def pool(mocker, conn) -> _FakePool:
    pool = _FakePool(conn)
    pool.create = mocker.patch.object(
        manticoresearch.aiomysql,
        "create_pool",
        mocker.AsyncMock(return_value=pool),
    )
    return pool


async def test_connection_pool_connects_nothing_until_it_is_asked(pool):
    async with manticoresearch.connection_pool():
        assert pool.events == []

    pool.create.assert_awaited_once_with(
        minsize=0,
        maxsize=0,
        pool_recycle=600,
        host="127.0.0.1",
        port=1,
        db="Manticore",
        init_command="SET collation_connection = binary",
        connect_timeout=5,
    )


async def test_cursor_returns_its_connection_to_the_pool(conn, pool):
    async with manticoresearch.connection_pool():
        async with manticoresearch._cursor() as cur:
            assert cur is conn.cur

        assert pool.events == ["acquire", "release"]
        assert conn.events == ["cursor", "cursor closed", "commit"]
        conn.connect.assert_not_awaited()

    assert pool.events == ["acquire", "release", "terminate", "wait closed"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (RuntimeError("boom"), manticoresearch.ManticoreException),
        (asyncio.CancelledError(), asyncio.CancelledError),
    ],
    ids=["error", "cancellation"],
)
async def test_cursor_does_not_reuse_a_connection_after_an_error(
    conn,
    pool,
    error,
    expected,
):
    async with manticoresearch.connection_pool():
        with pytest.raises(expected):
            async with manticoresearch._cursor():
                raise error

        assert conn.events == ["cursor", "close"]
        assert pool.events == ["acquire", "release"]


async def _never(**_) -> None:
    await asyncio.Event().wait()


async def test_cursor_does_not_wait_forever_for_the_pool(mocker, pool):
    mocker.patch.object(manticoresearch, "_CONNECT_TIMEOUT_SECONDS", 0.01)
    mocker.patch.object(pool, "acquire", _never)

    async with manticoresearch.connection_pool():
        with pytest.raises(manticoresearch.ManticoreException) as exc_info:
            async with asyncio.timeout(5), manticoresearch._cursor():
                pass

    assert isinstance(exc_info.value.__cause__, TimeoutError)


async def test_cursor_does_not_wait_forever_for_its_own_connection(mocker):
    mocker.patch.object(manticoresearch, "_CONNECT_TIMEOUT_SECONDS", 0.01)
    mocker.patch.object(manticoresearch.aiomysql, "connect", _never)

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with asyncio.timeout(5), manticoresearch._cursor():
            pass

    assert isinstance(exc_info.value.__cause__, TimeoutError)


async def test_cursor_connects_by_itself_after_the_pool_is_closed(conn, pool):
    with pytest.raises(RuntimeError, match="the application fails"):
        async with manticoresearch.connection_pool():
            raise RuntimeError("the application fails")

    async with manticoresearch._cursor():
        pass

    assert pool.events == ["terminate", "wait closed"]
    conn.connect.assert_awaited_once()


async def test_drop_table_executes_drop(conn):
    await manticoresearch._drop_table()

    assert _executed(conn) == [("DROP TABLE IF EXISTS notes",)]
    assert conn.events[-2:] == ["commit", "close"]


async def test_create_table_executes_create_with_morphology(conn):
    await manticoresearch._create_table()

    [[statement]] = _executed(conn)
    assert _sql(statement) == (
        "CREATE TABLE IF NOT EXISTS notes ( id uuid, link_id string, "
        "material_id string, title string, content text, added_at timestamp, "
        "chapter string, page int, tags json, note_number bigint, sort_key string, "
        "links_count int) morphology='lemmatize_ru_all, lemmatize_en_all' "
        "min_infix_len='2' index_exact_words='1'"
    )


async def test_create_table_adds_the_embedding_column_of_the_model(conn, embedding_model):
    await manticoresearch._create_table()

    [[statement]] = _executed(conn)
    assert _sql(statement) == (
        "CREATE TABLE IF NOT EXISTS notes ( id uuid, link_id string, "
        "material_id string, title string, content text, added_at timestamp, "
        "chapter string, page int, tags json, note_number bigint, sort_key string, "
        "links_count int, embedding float_vector knn_type='hnsw' "
        f"hnsw_similarity='cosine' model_name='{EMBEDDING_MODEL}' from='content') "
        "morphology='lemmatize_ru_all, lemmatize_en_all' "
        "min_infix_len='2' index_exact_words='1'"
    )


def test_replace_query_leaves_the_embedding_to_manticore(embedding_model):
    assert "embedding" not in manticoresearch.REPLACE_QUERY
    assert "embedding" not in manticoresearch._COLUMNS


def test_replace_query_names_every_column_with_the_document_id():
    assert manticoresearch.REPLACE_QUERY == (
        f"REPLACE INTO notes ({SELECT_COLUMNS}) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    )


def test_to_row_holds_the_note_as_the_index_stores_it():
    assert manticoresearch._to_row(_note()) == (
        str(NOTE_ID),
        str(OTHER_ID),
        str(MATERIAL_ID),
        "Заголовок",
        "content",
        ADDED_AT_UNIX,
        "3",
        10,
        '["b","тег"]',
        7,
        SORT_KEY,
        2,
    )


def test_to_row_stores_missing_values_as_empty_strings():
    row = manticoresearch._to_row(
        _note(link_id=None, title=None, tags=[]),
    )

    assert (row[1], row[3], row[8]) == ("", "", "[]")


def test_columns_are_the_fields_of_the_note_with_the_document_id():
    assert manticoresearch._COLUMNS == (
        "id",
        *(field for field in Note.model_fields if field != "note_id"),
    )


@pytest.mark.parametrize(
    "fields",
    [{}, {"link_id": None, "title": None, "tags": []}, {"tags": ["с пробелом", "тег"]}],
    ids=["full", "missing-values", "cyrillic-tags"],
)
def test_from_row_restores_the_note_of_to_row(fields):
    note = _note(**fields)

    assert manticoresearch._from_row(manticoresearch._to_row(note)) == note


def test_note_keeps_added_at_at_the_precision_of_the_index():
    assert _note().added_at == ADDED_AT.replace(microsecond=0)


def test_note_without_a_title_equals_its_stored_document():
    note = _note(title="")

    assert note.title is None
    assert manticoresearch._from_row(manticoresearch._to_row(note)) == note


def test_from_row_restores_the_note_stored_by_manticore():
    assert manticoresearch._from_row(_stored_row()) == _note()


def test_from_row_reads_tags_in_any_json_format():
    assert manticoresearch._from_row(_stored_row(tags='["b", "тег"]')) == _note()


def test_from_row_restores_missing_values():
    note = manticoresearch._from_row(_stored_row(link_id="", title="", tags="[]"))

    assert (note.link_id, note.title, note.tags) == (None, None, [])


async def test_upsert_without_notes_does_not_connect(conn):
    await manticoresearch.upsert()

    conn.connect.assert_not_awaited()


async def test_upsert_replaces_the_documents_in_one_statement(conn):
    notes = [_note(), _note(note_id=OTHER_ID, note_number=8, content="Вторая")]

    await manticoresearch.upsert(*notes)

    assert [call.args for call in conn.cur.executemany.await_args_list] == [
        (manticoresearch.REPLACE_QUERY, [manticoresearch._to_row(note) for note in notes]),
    ]
    assert conn.connect.await_count == 1
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_upsert_rolls_back_when_the_replace_fails(conn):
    conn.cur.executemany.side_effect = OSError("connection lost")

    with pytest.raises(manticoresearch.ManticoreException):
        await manticoresearch.upsert(_note())

    assert conn.events == ["cursor", "close"]


async def test_delete_without_notes_does_not_connect(conn):
    await manticoresearch.delete()

    conn.connect.assert_not_awaited()


async def test_delete_removes_the_documents_by_their_id(conn):
    await manticoresearch.delete(NOTE_ID, OTHER_ID)

    assert [call.args for call in conn.cur.executemany.await_args_list] == [
        ("DELETE FROM notes WHERE id=%s", [(str(NOTE_ID),), (str(OTHER_ID),)]),
    ]
    assert conn.events[-2:] == ["commit", "close"]


@pytest.mark.parametrize(
    ("filters", "conditions", "args"),
    [
        (NotesFilter(), [], []),
        (NotesFilter(query=""), [], []),
        (NotesFilter(query="dog | cat"), ["MATCH(%s)"], ["dog | cat"]),
        (NotesFilter(material_id=MATERIAL_ID), ["material_id=%s"], [str(MATERIAL_ID)]),
        (
            NotesFilter(tags=frozenset({"b", "a"})),
            ["tags IN (%s)", "tags IN (%s)"],
            ["a", "b"],
        ),
        (NotesFilter(chapter="1.2"), ["chapter=%s"], ["1.2"]),
        (NotesFilter(chapter=""), ["chapter=%s"], [""]),
        (
            NotesFilter(
                query="q", material_id=MATERIAL_ID, chapter="3", tags=frozenset({"t"})
            ),
            ["MATCH(%s)", "material_id=%s", "chapter=%s", "tags IN (%s)"],
            ["q", str(MATERIAL_ID), "3", "t"],
        ),
    ],
    ids=[
        "none",
        "empty-query",
        "query",
        "material",
        "sorted-tags",
        "chapter",
        "no-chapter",
        "all",
    ],
)
def test_conditions_of_the_filter(filters, conditions, args):
    assert manticoresearch._conditions(filters) == (conditions, args)


@pytest.mark.parametrize(
    ("conditions", "where"),
    [([], ""), (["a=%s"], " WHERE a=%s"), (["a=%s", "b=%s"], " WHERE a=%s AND b=%s")],
    ids=["none", "one", "several"],
)
def test_where_joins_the_conditions(conditions, where):
    assert manticoresearch._where(conditions) == where


@pytest.mark.parametrize(
    ("cursor", "is_desc", "statement", "args"),
    [
        (
            None,
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes ORDER BY sort_key ASC LIMIT %s",
            (4,),
        ),
        (
            None,
            True,
            f"SELECT {SELECT_COLUMNS} FROM notes ORDER BY sort_key DESC LIMIT %s",
            (4,),
        ),
        (
            "key",
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE sort_key >= %s "
            "ORDER BY sort_key ASC LIMIT %s",
            ("key", 4),
        ),
        (
            "key",
            True,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE sort_key <= %s "
            "ORDER BY sort_key DESC LIMIT %s",
            ("key", 4),
        ),
        (
            "",
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE sort_key >= %s "
            "ORDER BY sort_key ASC LIMIT %s",
            ("", 4),
        ),
    ],
    ids=["first-asc", "first-desc", "next-asc", "next-desc", "empty-cursor"],
)
async def test_search_page_reads_from_the_cursor_inclusive(
    conn, cursor, is_desc, statement, args
):
    await manticoresearch.search_page(
        NotesFilter(),
        cursor=cursor,
        is_desc=is_desc,
        limit=4,
    )

    assert _executed(conn)[0] == (statement, args)


@pytest.mark.parametrize(
    ("meta", "expected"),
    [(_meta(21), 21), (_meta(0), 0), (_meta(21, "gte"), None), ([], None)],
    ids=["exact", "nothing", "lower-bound", "no-relation"],
)
async def test_search_page_without_a_cursor_takes_the_total_of_the_query(
    conn, meta, expected
):
    conn.cur.fetchall.side_effect = [[_stored_row()], meta]

    found = await manticoresearch.search_page(
        NotesFilter(),
        cursor=None,
        is_desc=False,
        limit=4,
    )

    assert found.total_found == expected
    assert _executed(conn)[1:] == [SHOW_META]
    assert conn.connect.await_count == 1


async def test_search_page_from_a_cursor_does_not_ask_for_the_total(conn):
    found = await manticoresearch.search_page(
        NotesFilter(),
        cursor="key",
        is_desc=False,
        limit=4,
    )

    assert found.total_found is None
    assert SHOW_META not in _executed(conn)


async def test_search_page_highlights_the_content_of_a_query(conn):
    await manticoresearch.search_page(
        NotesFilter(query="dog", tags=frozenset({"a"})),
        cursor="key",
        is_desc=False,
        limit=2,
    )

    [(statement, args)] = _executed(conn)
    assert statement == (
        f"SELECT {SELECT_COLUMNS}, {HIGHLIGHT} FROM notes "
        "WHERE MATCH(%s) AND tags IN (%s) AND sort_key >= %s "
        "ORDER BY sort_key ASC LIMIT %s"
    )
    assert args == ("dog", "a", "key", 2)


async def test_search_page_sends_the_user_values_as_parameters(conn):
    query = "x') OR 1=1; DROP TABLE notes; --"

    await manticoresearch.search_page(
        NotesFilter(query=query, tags=frozenset({query})),
        cursor=query,
        is_desc=False,
        limit=2,
    )

    [(statement, args)] = _executed(conn)
    assert query not in statement
    assert args == (query, query, query, 2)


async def test_search_page_maps_rows_to_notes(conn):
    conn.cur.fetchall.side_effect = [
        [
            _stored_row(),
            _stored_row(id=str(OTHER_ID), note_number=8, link_id="", title="", tags="[]"),
        ],
        _meta(2),
    ]

    found = await manticoresearch.search_page(
        NotesFilter(),
        cursor=None,
        is_desc=False,
        limit=3,
    )

    other = _note(note_id=OTHER_ID, note_number=8, link_id=None, title=None, tags=[])
    assert found == SearchPage(
        hits=[
            NoteHit(note=_note(), matched_words=()),
            NoteHit(note=other, matched_words=()),
        ],
        total_found=2,
    )


async def test_search_page_returns_the_stored_content_and_the_matched_words(conn):
    conn.cur.fetchall.side_effect = [
        [(*_stored_row(content="a `dog`"), "a `\ue000dog\ue001`")],
        _meta(1),
    ]

    found = await manticoresearch.search_page(
        NotesFilter(query="dog"),
        cursor=None,
        is_desc=False,
        limit=3,
    )

    assert found.hits == [NoteHit(note=_note(content="a `dog`"), matched_words=("dog",))]


@pytest.mark.parametrize(
    ("highlighted", "words"),
    [
        ("nothing here", ()),
        ("<Dogs> and <dog>, <Dogs>", ("Dogs", "dog")),
        ("<Собаки бегают> по <лесу>", ("Собаки", "бегают", "лесу")),
        ("a <dog**, **cat> b", ("dog", "cat")),
        ("the <dog's> <snake_case>", ("dog", "s", "snake", "case")),
        ("a <dog> b> <c", ("dog",)),
        ("a <b <dog> c", ("dog",)),
        ("<xⅣy>", ("x", "y")),
        ("<a① b>", ("a", "b")),
    ],
    ids=[
        "no-match",
        "repeats",
        "neighbours",
        "markup-between",
        "apostrophe-and-underscore",
        "unpaired-after",
        "unpaired-before",
        "roman-numeral",
        "circled-digit",
    ],
)
def test_matched_words(highlighted, words):
    marked = highlighted.replace("<", "\ue000").replace(">", "\ue001")

    assert manticoresearch._matched_words(marked) == words


async def test_search_page_wraps_an_invalid_row_of_the_index(conn):
    conn.cur.fetchall.return_value = [_stored_row(id="not-a-uuid")]

    with pytest.raises(manticoresearch.ManticoreException):
        await manticoresearch.search_page(
            NotesFilter(),
            cursor=None,
            is_desc=False,
            limit=3,
        )


async def test_count_is_exact_and_applies_the_filter(conn):
    conn.cur.fetchall.return_value = [(21,)]

    total = await manticoresearch.count(NotesFilter(query="dog", material_id=MATERIAL_ID))

    assert total == 21
    assert _executed(conn) == [
        (
            "SELECT COUNT(*) FROM notes WHERE MATCH(%s) AND material_id=%s",
            ["dog", str(MATERIAL_ID)],
        ),
    ]


async def test_distinct_chapters_groups_by_material_in_listing_order(conn):
    conn.cur.fetchall.return_value = [
        (str(MATERIAL_ID), ""),
        (str(MATERIAL_ID), "1.2"),
        (str(OTHER_ID), "1"),
    ]

    chapters = await manticoresearch.distinct_chapters(NotesFilter(query="dog"))

    assert chapters == {MATERIAL_ID: ["", "1.2"], OTHER_ID: ["1"]}
    assert _executed(conn) == [
        (
            "SELECT material_id, chapter FROM notes WHERE MATCH(%s) "
            "GROUP BY material_id, chapter WITHIN GROUP ORDER BY sort_key ASC "
            "ORDER BY sort_key ASC LIMIT %s OPTION max_matches=%s",
            ("dog", 10_000, 10_000),
        ),
    ]


@pytest.mark.parametrize(
    ("max_chapters", "warnings"),
    [(2, ["The chapters menu is cut to 2 chapters"]), (3, [])],
    ids=["cut", "whole"],
)
async def test_distinct_chapters_warns_when_the_menu_is_cut(
    conn, mocker, tracker_log, max_chapters, warnings
):
    mocker.patch.object(manticoresearch, "MAX_CHAPTERS", max_chapters)
    conn.cur.fetchall.return_value = [(str(MATERIAL_ID), "1"), (str(MATERIAL_ID), "2")]

    await manticoresearch.distinct_chapters(NotesFilter())

    assert [r.getMessage() for r in tracker_log(logging.WARNING)] == warnings


async def test_distinct_chapters_without_notes(conn):
    assert await manticoresearch.distinct_chapters(NotesFilter()) == {}

    [(statement, _)] = _executed(conn)
    assert statement.startswith("SELECT material_id, chapter FROM notes GROUP BY ")


async def test_count_without_filters_counts_every_document(conn):
    conn.cur.fetchall.return_value = [(3,)]

    assert await manticoresearch.count(NotesFilter()) == 3
    assert _executed(conn) == [("SELECT COUNT(*) FROM notes", [])]


@pytest.mark.parametrize(
    ("chapter", "expected"), [("12", 12), ("1.2", 12), ("", 0)], ids=["int", "dotted", "empty"]
)
def test_note_chapter_int(chapter, expected):
    assert _note(chapter=chapter).chapter_int == expected


@pytest.mark.parametrize(
    ("described", "expected"),
    [
        (dict(manticoresearch._TABLE_SCHEMA), None),
        ({"id": "bigint", "note_id": "string", "content": "text"}, "its columns differ"),
        (
            {
                **{k: v for k, v in manticoresearch._TABLE_SCHEMA.items() if k != "links_count"},
                "note_number": "uint",
            },
            "its columns differ",
        ),
        ({**manticoresearch._TABLE_SCHEMA, "is_deleted": "bool"}, "its columns differ"),
        ({**manticoresearch._TABLE_SCHEMA, "title": "text"}, "its columns differ"),
        ({**manticoresearch._TABLE_SCHEMA, "extra": "string"}, "its columns differ"),
        ({**manticoresearch._TABLE_SCHEMA, "id": "bigint", "note_id": "string"}, "its columns differ"),
    ],
    ids=[
        "same",
        "old",
        "first-iteration",
        "with-deleted",
        "another-type",
        "extra-column",
        "numbered-ids",
    ],
)
async def test_schema_difference_compares_the_described_table(conn, described, expected):
    conn.cur.fetchall.return_value = [
        (field, type_, "indexed stored" if type_ == "text" else "")
        for field, type_ in described.items()
    ]

    assert await manticoresearch._schema_difference() == expected
    assert _executed(conn) == [("DESC notes",)]


def _described(schema: dict[str, str]) -> list[tuple[str, str, str]]:
    return [(field, type_, "") for field, type_ in schema.items()]


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (EMBEDDING_MODEL, None),
        ("BAAI/bge-m3", f"its vectors are not of the model {EMBEDDING_MODEL}"),
    ],
    ids=["same-model", "another-model"],
)
async def test_schema_difference_compares_the_model_of_the_vectors(
    conn,
    embedding_model,
    model,
    expected,
):
    conn.cur.fetchall.return_value = _described(
        {**manticoresearch._TABLE_SCHEMA, "embedding": "float_vector"},
    )
    conn.cur.fetchone.return_value = (
        "notes",
        f"CREATE TABLE notes (\nembedding float_vector model_name='{model}' from='content')",
    )

    assert await manticoresearch._schema_difference() == expected
    assert _executed(conn) == [("DESC notes",), ("SHOW CREATE TABLE notes",)]


async def test_schema_difference_misses_the_embedding_column(conn, embedding_model):
    conn.cur.fetchall.return_value = _described(dict(manticoresearch._TABLE_SCHEMA))

    assert await manticoresearch._schema_difference() == "its columns differ"
    assert _executed(conn) == [("DESC notes",)]


async def test_schema_difference_refuses_vectors_when_no_model_is_set(conn):
    conn.cur.fetchall.return_value = _described(
        {**manticoresearch._TABLE_SCHEMA, "embedding": "float_vector"},
    )

    assert await manticoresearch._schema_difference() == "its columns differ"


def test_semantic_is_enabled_by_a_model(embedding_model):
    assert manticoresearch.is_semantic_enabled() is True


def test_semantic_is_disabled_without_a_model():
    assert manticoresearch.is_semantic_enabled() is False


async def test_semantic_page_asks_for_the_closest_notes(conn, embedding_model):
    conn.cur.fetchall.return_value = [_stored_row()]

    hits = await manticoresearch.semantic_page(NotesFilter(query="по смыслу"), limit=5)

    assert hits == [NoteHit(note=_note(), matched_words=())]
    assert _executed(conn) == [
        (
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE knn(embedding, %s, %s) LIMIT %s",
            (5, "по смыслу", 5),
        ),
    ]


async def test_semantic_page_applies_the_material_and_the_tags(conn, embedding_model):
    filters = NotesFilter(query="q", material_id=MATERIAL_ID, tags=frozenset({"b", "a"}))

    await manticoresearch.semantic_page(filters, limit=3)

    assert _executed(conn) == [
        (
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE knn(embedding, %s, %s) "
            "AND material_id=%s AND tags IN (%s) AND tags IN (%s) LIMIT %s",
            (3, "q", str(MATERIAL_ID), "a", "b", 3),
        ),
    ]


@pytest.mark.parametrize(
    "search",
    [
        lambda: manticoresearch.semantic_page(NotesFilter(query="q"), limit=5),
        lambda: manticoresearch.hybrid_page(NotesFilter(query="q"), limit=5),
        lambda: manticoresearch.similar(NOTE_ID, limit=5),
    ],
    ids=["semantic", "hybrid", "similar"],
)
async def test_search_by_meaning_is_refused_without_a_model(conn, search):
    with pytest.raises(manticoresearch.SemanticSearchDisabledException):
        await search()

    conn.connect.assert_not_awaited()


def _hit(note_id: UUID, *matched_words: str) -> NoteHit:
    return NoteHit(note=_note(note_id=note_id), matched_words=matched_words)


THIRD_ID = UUID("5b1f1a52-6a0e-4c1b-8d41-6d0b6f5c2a11")


def test_fused_puts_first_the_note_of_both_rankings():
    matched = [_hit(NOTE_ID), _hit(OTHER_ID, "content")]
    closest = [_hit(THIRD_ID), _hit(OTHER_ID)]

    fused = manticoresearch._fused(matched, closest)

    assert [hit.note.note_id for hit in fused] == [OTHER_ID, NOTE_ID, THIRD_ID]
    # the note of both rankings is shown as the first of them gives it
    assert fused[0].matched_words == ("content",)


def test_fused_keeps_the_order_of_a_single_ranking():
    ranking = [_hit(NOTE_ID), _hit(OTHER_ID), _hit(THIRD_ID)]

    assert manticoresearch._fused(ranking, []) == ranking
    assert manticoresearch._fused([], ranking) == ranking


def test_fused_of_nothing():
    assert manticoresearch._fused([], []) == []


def test_fused_prefers_a_higher_place_to_a_lower_one():
    matched = [_hit(NOTE_ID), _hit(OTHER_ID)]
    closest = [_hit(THIRD_ID)]

    fused = manticoresearch._fused(matched, closest)

    # the first places tie and keep the order of the rankings; the second place is last
    assert [hit.note.note_id for hit in fused] == [NOTE_ID, THIRD_ID, OTHER_ID]


async def test_hybrid_page_fuses_the_words_and_the_meaning(mocker, embedding_model):
    filters = NotesFilter(query="q", material_id=MATERIAL_ID)
    matched = mocker.patch.object(
        manticoresearch,
        "_most_relevant",
        mocker.AsyncMock(return_value=[_hit(NOTE_ID), _hit(OTHER_ID)]),
    )
    closest = mocker.patch.object(
        manticoresearch,
        "semantic_page",
        mocker.AsyncMock(return_value=[_hit(OTHER_ID), _hit(THIRD_ID)]),
    )

    hits = await manticoresearch.hybrid_page(filters, limit=2)

    assert [hit.note.note_id for hit in hits] == [OTHER_ID, NOTE_ID]
    matched.assert_awaited_once_with(filters, limit=6)
    closest.assert_awaited_once_with(filters, limit=6)


async def test_hybrid_page_finds_the_note_below_the_page_of_both_rankings(
    mocker,
    embedding_model,
):
    mocker.patch.object(
        manticoresearch,
        "_most_relevant",
        mocker.AsyncMock(side_effect=lambda _, *, limit: [_hit(NOTE_ID), _hit(THIRD_ID)][:limit]),
    )
    mocker.patch.object(
        manticoresearch,
        "semantic_page",
        mocker.AsyncMock(side_effect=lambda _, *, limit: [_hit(OTHER_ID), _hit(THIRD_ID)][:limit]),
    )

    hits = await manticoresearch.hybrid_page(NotesFilter(query="q"), limit=1)

    # the second place of both rankings outweighs the first place of one of them
    assert [hit.note.note_id for hit in hits] == [THIRD_ID]


async def test_hybrid_page_searches_an_invalid_query_by_its_meaning(
    mocker,
    embedding_model,
):
    filters = NotesFilter(query='"unbalanced')
    mocker.patch.object(
        manticoresearch,
        "_most_relevant",
        mocker.AsyncMock(side_effect=manticoresearch.InvalidQueryException("syntax")),
    )
    closest = [_hit(OTHER_ID), _hit(THIRD_ID)]
    mocker.patch.object(
        manticoresearch,
        "semantic_page",
        mocker.AsyncMock(return_value=closest),
    )

    assert await manticoresearch.hybrid_page(filters, limit=2) == closest


async def test_hybrid_page_fails_when_the_search_by_words_fails(
    mocker,
    embedding_model,
):
    mocker.patch.object(
        manticoresearch,
        "_most_relevant",
        mocker.AsyncMock(side_effect=manticoresearch.ManticoreException("down")),
    )
    mocker.patch.object(
        manticoresearch,
        "semantic_page",
        mocker.AsyncMock(return_value=[]),
    )

    with pytest.raises(ExceptionGroup) as raised:
        await manticoresearch.hybrid_page(NotesFilter(query="q"), limit=2)

    assert raised.group_contains(manticoresearch.ManticoreException)


async def test_hybrid_page_fails_when_the_search_by_meaning_fails(
    mocker,
    embedding_model,
):
    mocker.patch.object(
        manticoresearch,
        "_most_relevant",
        mocker.AsyncMock(return_value=[]),
    )
    mocker.patch.object(
        manticoresearch,
        "semantic_page",
        mocker.AsyncMock(side_effect=manticoresearch.ManticoreException("down")),
    )

    with pytest.raises(ExceptionGroup) as raised:
        await manticoresearch.hybrid_page(NotesFilter(query="q"), limit=2)

    assert raised.group_contains(manticoresearch.ManticoreException)


async def test_most_relevant_orders_the_matches_by_weight(conn):
    conn.cur.fetchall.return_value = [(*_stored_row(), "\ue000content\ue001")]

    hits = await manticoresearch._most_relevant(
        NotesFilter(query="q", material_id=MATERIAL_ID),
        limit=4,
    )

    assert hits == [NoteHit(note=_note(), matched_words=("content",))]
    assert _executed(conn) == [
        (
            f"SELECT {SELECT_COLUMNS}, {HIGHLIGHT} FROM notes WHERE MATCH(%s) "
            "AND material_id=%s ORDER BY WEIGHT() DESC, sort_key ASC LIMIT %s",
            ("q", str(MATERIAL_ID), 4),
        ),
    ]


async def test_similar_searches_by_the_stored_vector_of_the_note(conn, embedding_model):
    conn.cur.fetchone.return_value = (VECTOR,)
    conn.cur.fetchall.return_value = [_stored_row(id=str(OTHER_ID))]

    notes = await manticoresearch.similar(NOTE_ID, limit=3)

    assert notes == [_note(note_id=OTHER_ID)]
    assert _executed(conn) == [
        ("SELECT embedding FROM notes WHERE id=%s", (str(NOTE_ID),)),
        (
            f"SELECT {SELECT_COLUMNS} FROM notes "
            f"WHERE knn(embedding, %s, ({VECTOR})) AND id != %s LIMIT %s",
            (4, str(NOTE_ID), 3),
        ),
    ]


async def test_similar_leaves_out_the_skipped_notes(conn, embedding_model):
    conn.cur.fetchone.return_value = (VECTOR,)
    conn.cur.fetchall.return_value = []

    await manticoresearch.similar(NOTE_ID, limit=3, skip_ids=[OTHER_ID])

    assert _executed(conn)[1] == (
        f"SELECT {SELECT_COLUMNS} FROM notes "
        f"WHERE knn(embedding, %s, ({VECTOR})) AND id != %s AND id != %s LIMIT %s",
        (5, str(NOTE_ID), str(OTHER_ID), 3),
    )


@pytest.mark.parametrize(
    ("stored", "logged"),
    [
        (None, f"Note={NOTE_ID} is not in the search index"),
        (("",), f"Note={NOTE_ID} has no vector in the search index"),
    ],
    ids=["no-document", "no-vector"],
)
async def test_similar_of_a_note_the_index_does_not_hold(
    conn,
    embedding_model,
    tracker_log,
    stored,
    logged,
):
    conn.cur.fetchone.return_value = stored

    assert await manticoresearch.similar(NOTE_ID, limit=3) == []
    assert len(_executed(conn)) == 1
    [record] = tracker_log(logging.WARNING)
    assert record.getMessage() == logged


@pytest.mark.parametrize(
    "vector",
    ["0.5) OR 1=1 --", "0.5,,0.1", "abc", "0.5, 0.1", "(0.5)"],
)
async def test_similar_refuses_a_vector_that_is_not_numbers(conn, embedding_model, vector):
    conn.cur.fetchone.return_value = (vector,)

    with pytest.raises(manticoresearch.ManticoreException, match="invalid vector"):
        await manticoresearch.similar(NOTE_ID, limit=3)

    assert len(_executed(conn)) == 1


async def test_get_stored_reads_the_index_in_batches_by_sort_key(conn, mocker):
    mocker.patch.object(manticoresearch, "_SCAN_BATCH_SIZE", 2)
    conn.cur.fetchall.side_effect = [
        [_stored_row(sort_key="a"), _stored_row(id=str(OTHER_ID), sort_key="b")],
        [_stored_row(id=str(MATERIAL_ID), sort_key="c")],
    ]

    stored = await manticoresearch._get_stored()

    assert stored == {
        NOTE_ID: _note(sort_key="a"),
        OTHER_ID: _note(note_id=OTHER_ID, sort_key="b"),
        MATERIAL_ID: _note(note_id=MATERIAL_ID, sort_key="c"),
    }
    statement = (
        f"SELECT {SELECT_COLUMNS} FROM notes "
        "WHERE sort_key > %s ORDER BY sort_key ASC LIMIT %s"
    )
    assert _executed(conn) == [(statement, ("", 2)), (statement, ("b", 2))]
    assert conn.connect.await_count == 1


async def test_get_stored_of_an_empty_index(conn):
    assert await manticoresearch._get_stored() == {}


@pytest.fixture
def reconciled(mocker, conn):
    """`find_differing` with the two sides of the comparison under the control of the test."""

    def _install(*, notes: list[Note], stored: dict[UUID, Note]) -> Any:
        calls = mocker.Mock()
        for name, value in {
            "_create_table": None,
            "_schema_difference": None,
            "_drop_table": None,
            "_get_stored": stored,
        }.items():
            calls.attach_mock(
                mocker.patch.object(
                    manticoresearch, name, mocker.AsyncMock(return_value=value)
                ),
                name,
            )
        calls.notes = notes
        return calls

    return _install


async def test_find_differing_finds_nothing_when_the_index_matches(reconciled, conn):
    note = _note()
    calls = reconciled(notes=[note], stored={NOTE_ID: note})

    assert await manticoresearch.find_differing(calls.notes) == frozenset()
    conn.connect.assert_not_awaited()
    assert [call[0] for call in calls.mock_calls] == [
        "_create_table",
        "_schema_difference",
        "_get_stored",
    ]


async def test_find_differing_finds_missing_and_stale_notes(reconciled, conn):
    missing = _note()
    stale = _note(note_id=OTHER_ID, content="new")
    recounted = _note(note_id=MATERIAL_ID, links_count=5)
    renumbered = _note(note_id=UUID(int=2), note_number=8)
    same = _note(note_id=UUID(int=1))
    calls = reconciled(
        notes=[missing, stale, recounted, renumbered, same],
        stored={
            OTHER_ID: _note(note_id=OTHER_ID),
            MATERIAL_ID: _note(note_id=MATERIAL_ID),
            UUID(int=2): _note(note_id=UUID(int=2)),
            UUID(int=1): manticoresearch._from_row(manticoresearch._to_row(same)),
        },
    )

    differing = await manticoresearch.find_differing(calls.notes)

    assert differing == {NOTE_ID, OTHER_ID, MATERIAL_ID, UUID(int=2)}


async def test_find_differing_finds_documents_of_notes_the_database_lacks(reconciled):
    calls = reconciled(
        notes=[], stored={NOTE_ID: _note(), OTHER_ID: _note(note_id=OTHER_ID)}
    )

    assert await manticoresearch.find_differing(calls.notes) == {NOTE_ID, OTHER_ID}


async def test_find_differing_does_not_change_the_documents(reconciled, conn):
    calls = reconciled(notes=[_note()], stored={OTHER_ID: _note(note_id=OTHER_ID)})

    await manticoresearch.find_differing(calls.notes)

    conn.connect.assert_not_awaited()


async def test_find_differing_recreates_a_table_of_another_schema(reconciled, tracker_log):
    calls = reconciled(notes=[], stored={})
    calls._schema_difference.return_value = "its columns differ"

    await manticoresearch.find_differing(calls.notes)

    messages = [record.getMessage() for record in tracker_log(logging.INFO)]
    assert "The notes table is recreated: its columns differ" in messages
    assert [call[0] for call in calls.mock_calls] == [
        "_create_table",
        "_schema_difference",
        "_drop_table",
        "_create_table",
        "_get_stored",
    ]


async def test_find_differing_stops_when_the_table_cannot_be_created(reconciled):
    calls = reconciled(notes=[], stored={})
    calls._create_table.side_effect = manticoresearch.ManticoreException("down")

    with pytest.raises(manticoresearch.ManticoreException, match="down"):
        await manticoresearch.find_differing(calls.notes)

    calls._get_stored.assert_not_awaited()


async def test_autocompletion_returns_first_column_of_rows(conn):
    conn.cur.fetchall.return_value = [("привет", "привет, мир"), ("пример", "пример")]

    result = await manticoresearch.autocompletion(query="при")

    assert result == ["привет", "пример"]


async def test_autocompletion_without_matches(conn):
    assert await manticoresearch.autocompletion(query="zzz") == []


async def test_autocompletion_builds_prefix_match_with_default_limit(conn):
    await manticoresearch.autocompletion(query="при")

    sql, (match, limit) = conn.cur.execute.await_args.args
    assert " ".join(sql.split()) == (
        "SELECT HIGHLIGHT({snippet_separator='',before_match='',after_match=''}), "
        "content FROM notes WHERE MATCH(%s) ORDER BY WEIGHT() DESC LIMIT %s"
    )
    assert match == "@content при*"
    assert limit == 5


@pytest.mark.parametrize(
    "limit", [1, 0, -1, 10**9], ids=["one", "zero", "negative", "huge"]
)
async def test_autocompletion_passes_limit_unchecked_current_behaviour(conn, limit):
    await manticoresearch.autocompletion(query="a", limit=limit)

    _, (_, argument) = conn.cur.execute.await_args.args
    assert argument == limit


async def test_autocompletion_sends_user_query_as_parameter(conn):
    query = "x') OR 1=1; DROP TABLE notes; --"

    await manticoresearch.autocompletion(query=query)

    sql, *_ = conn.cur.execute.await_args.args
    assert query not in sql


@pytest.mark.parametrize(
    ("query", "match"),
    [
        ("dog's", "@content dog\\'s*"),
        ("a-b (c)", "@content a\\-b \\(c\\)*"),
        ('!"$/<@^|~', '@content \\!\\"\\$\\/\\<\\@\\^\\|\\~*'),
        ("back\\slash", "@content back\\\\slash*"),
        ("при", "@content при*"),
    ],
    ids=["quote", "operators", "every-other-special", "backslash", "plain"],
)
async def test_autocompletion_escapes_the_query_syntax(conn, query, match):
    await manticoresearch.autocompletion(query=query)

    _, (sent, _) = conn.cur.execute.await_args.args
    assert sent == match


@pytest.mark.parametrize(
    ("word", "edits"),
    [("до", 1), ("мост", 1), ("мосты", 2), ("достопримечательность", 2)],
    ids=["two-letters", "at-the-short-length", "over-the-short-length", "long"],
)
def test_max_edits_are_fewer_for_a_short_word(word, edits):
    assert manticoresearch._max_edits(word) == edits


def _keywords(*words: tuple[str, str, int]) -> list[tuple[str, str, str, str, str]]:
    """The rows of CALL KEYWORDS with stats: a row per form of a word of the query."""
    return [
        (str(position), word, form, str(docs), str(docs))
        for position, (word, form, docs) in enumerate(words, start=1)
    ]


async def test_respelled_replaces_the_words_no_note_has(conn):
    conn.cur.fetchall.return_value = _keywords(
        ("сабака", "сабак", 0),
        ("сабака", "=сабака", 0),
        ("бегают", "бегать", 3),
        ("бегают", "=бегают", 0),
        ("forst", "forst", 0),
    )
    conn.cur.fetchone.side_effect = [("собака", "1", "2"), ("forest", "1", "1")]

    respelled = await manticoresearch.respelled('Сабака | бегают -"forst"')

    assert respelled == 'собака | бегают -"forest"'
    assert _executed(conn) == [
        ("CALL KEYWORDS(%s, 'notes', 1 AS stats)", ('Сабака | бегают -"forst"',)),
        ("CALL SUGGEST(%s, 'notes', 1 AS limit, %s AS max_edits)", ("сабака", 2)),
        ("CALL SUGGEST(%s, 'notes', 1 AS limit, %s AS max_edits)", ("forst", 2)),
    ]
    assert conn.connect.await_count == 1


async def test_respelled_replaces_a_word_and_not_a_part_of_another(conn):
    conn.cur.fetchall.return_value = _keywords(("кот", "кот", 0), ("котлета", "котлета", 1))
    conn.cur.fetchone.return_value = ("кит", "1", "1")

    assert await manticoresearch.respelled("кот котлета кот") == "кит котлета кит"
    assert conn.cur.fetchone.await_count == 1


@pytest.mark.parametrize(
    ("keywords", "suggestion"),
    [
        (_keywords(("собака", "собака", 2), ("собака", "=собака", 0)), None),
        (_keywords(("кошка", "кошка", 0)), None),
        ([], None),
        (_keywords(("запрос", "запрос", 0)), ("запрос", "0", "1")),
    ],
    ids=[
        "every-word-is-known",
        "nothing-is-suggested",
        "no-words",
        "the-word-itself-is-suggested",
    ],
)
async def test_respelled_is_nothing_without_a_replacement(conn, keywords, suggestion):
    conn.cur.fetchall.return_value = keywords
    conn.cur.fetchone.return_value = suggestion

    assert await manticoresearch.respelled("запрос") is None


async def test_respelled_sends_the_query_as_a_parameter(conn):
    query = "x') OR 1=1; DROP TABLE notes; --"

    await manticoresearch.respelled(query)

    [(statement, args)] = _executed(conn)
    assert query not in statement
    assert args == (query,)


@pytest.mark.parametrize(
    ("added_at", "expected"),
    [
        (ADDED_AT, ADDED_AT_UNIX),
        (ADDED_AT.replace(tzinfo=datetime.UTC), ADDED_AT_UNIX),
        (
            datetime.datetime(
                2024, 1, 2, 6, 4, 5, tzinfo=datetime.timezone(datetime.timedelta(hours=3))
            ),
            ADDED_AT_UNIX,
        ),
    ],
    ids=["naive-is-utc", "utc", "other-zone"],
)
def test_to_unix_time(added_at, expected):
    assert manticoresearch._to_unix_time(added_at) == expected


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (("uptime", "0"), False),
        (("uptime", "4"), False),
        (("uptime", "5"), True),
        (("uptime", "6"), True),
        (("uptime", "86400"), True),
        (("uptime", ""), False),
        (("uptime", "N/A"), False),
        (("uptime", "-5"), False),
        (("uptime", "5.5"), False),
    ],
    ids=[
        "zero",
        "below",
        "at-threshold",
        "above",
        "day",
        "empty",
        "text",
        "negative",
        "float",
    ],
)
async def test_readiness_depends_on_uptime(conn, row, expected):
    conn.cur.fetchone.return_value = row

    assert await manticoresearch.readiness() is expected

    assert _executed(conn) == [("SHOW STATUS like 'uptime'",)]


async def test_readiness_is_false_when_status_is_missing(conn):
    conn.cur.fetchone.return_value = None

    assert await manticoresearch.readiness() is False


async def test_readiness_is_false_when_query_fails(conn):
    conn.cur.execute.side_effect = OSError("connection lost")

    assert await manticoresearch.readiness() is False


async def test_readiness_is_false_when_manticore_is_unreachable(mocker):
    mocker.patch.object(
        manticoresearch.aiomysql,
        "connect",
        mocker.AsyncMock(side_effect=OSError("refused")),
    )

    assert await manticoresearch.readiness() is False
