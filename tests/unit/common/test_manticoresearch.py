import datetime
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from tests.unit.helpers import compile_sql
from tracker.common import manticoresearch
from tracker.common.manticoresearch import Note, NotesFilter, ReconcileReport


NOTE_ID = UUID("018e9dbe-1d3d-7a5a-b437-9bfa65171b42")
OTHER_ID = UUID("1c2fc59d-5313-4615-9290-e8668abe2fc0")
MATERIAL_ID = UUID("7a1e3c52-0d6b-4c0f-9c50-0c4a7b1e2d3f")
ADDED_AT = datetime.datetime(2024, 1, 2, 3, 4, 5, 6)
# 2024-01-02 03:04:05 UTC, the fraction of a second is dropped
ADDED_AT_UNIX = 1_704_164_645
SORT_KEY = f"{MATERIAL_ID}$$0000000003$$0000000010$${NOTE_ID}"
SELECT_COLUMNS = (
    "note_id, link_id, material_id, title, content, added_at, chapter, page, tags, "
    "is_deleted, note_number, sort_key"
)
HIGHLIGHT = "HIGHLIGHT({before_match='**',after_match='**',limit=0}, content)"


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

    async def rollback(self) -> None:
        self.events.append("rollback")

    def close(self) -> None:
        self.events.append("close")


@pytest.fixture
def conn(mocker) -> _FakeConnection:
    conn = _FakeConnection(mocker)
    conn.connect = mocker.patch.object(
        manticoresearch.aiomysql,
        "connect",
        mocker.AsyncMock(return_value=conn),
    )
    return conn


@pytest.fixture
def database_session(mocker):
    def _install(rows: list[SimpleNamespace]) -> list:
        executed = []

        async def _execute(stmt):
            executed.append(stmt)
            return SimpleNamespace(
                all=lambda: rows,
                one_or_none=lambda: rows[0] if rows else None,
            )

        @asynccontextmanager
        async def _session(**_kwargs):
            yield SimpleNamespace(execute=_execute)

        mocker.patch("tracker.common.database.session", _session)
        return executed

    return _install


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
        "is_deleted": False,
        "note_number": 7,
        "sort_key": SORT_KEY,
    }
    return Note(**{**values, **fields})


def _stored_row(**columns: Any) -> tuple[Any, ...]:
    """A row as Manticore returns it."""
    values: dict[str, Any] = {
        "note_id": str(NOTE_ID),
        "link_id": str(OTHER_ID),
        "material_id": str(MATERIAL_ID),
        "title": "Заголовок",
        "content": "content",
        "added_at": ADDED_AT_UNIX,
        "chapter": "3",
        "page": 10,
        "tags": '["b","тег"]',
        "is_deleted": 0,
        "note_number": 7,
        "sort_key": SORT_KEY,
    }
    return tuple({**values, **columns}.values())


def _executed(conn: _FakeConnection) -> list[tuple]:
    """Statements of the block, without the collation every connection sets first."""
    calls = [call.args for call in conn.cur.execute.await_args_list]
    assert calls[0] == ("SET collation_connection = binary",)
    return calls[1:]


def _sql(statement: str) -> str:
    return " ".join(statement.split())


async def test_cursor_connects_with_settings_commits_and_closes(conn):
    async with manticoresearch._cursor() as cur:
        assert cur is conn.cur
        assert conn.events == ["cursor"]
        # before any statement of the block: the sort key is compared as "C" compares it
        conn.cur.execute.assert_awaited_once_with("SET collation_connection = binary")

    conn.connect.assert_awaited_once_with(host="127.0.0.1", port=1, db="Manticore")
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_cursor_rolls_back_and_wraps_error_of_the_block(conn):
    error = RuntimeError("unknown local table")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert exc_info.value.args == (error,)
    assert exc_info.value.__cause__ is error
    assert conn.events == ["cursor", "rollback", "close"]


async def test_cursor_rolls_back_when_commit_fails(conn):
    conn.commit_error = OSError("connection lost")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            pass

    assert exc_info.value.__cause__ is conn.commit_error
    assert conn.events == ["cursor", "cursor closed", "commit", "rollback", "close"]


async def test_cursor_rolls_back_when_cursor_cannot_be_closed(conn):
    conn.cursor_exit_error = OSError("broken pipe")

    with pytest.raises(manticoresearch.ManticoreException):
        async with manticoresearch._cursor():
            pass

    assert conn.events == ["cursor", "cursor closed", "rollback", "close"]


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


def test_get_note_stmt_selects_every_note_with_the_deleted_ones():
    assert compile_sql(manticoresearch._get_note_stmt()) == (
        "SELECT notes.note_id, notes.link_id, notes.material_id, notes.title, "
        "notes.content, notes.added_at, notes.chapter, notes.page, notes.tags, "
        "notes.is_deleted, notes.note_number, notes.sort_key FROM notes"
    )


def _database_row(**fields: Any) -> SimpleNamespace:
    return SimpleNamespace(**_note(**fields).model_dump())


async def test_get_notes_maps_rows(database_session):
    executed = database_session(
        [_database_row(), _database_row(note_id=OTHER_ID, is_deleted=True)],
    )

    notes = await manticoresearch._get_notes()

    assert notes == [_note(), _note(note_id=OTHER_ID, is_deleted=True)]
    assert [compile_sql(stmt) for stmt in executed] == [
        compile_sql(manticoresearch._get_note_stmt()),
    ]


async def test_get_notes_of_empty_table(database_session):
    database_session([])

    assert await manticoresearch._get_notes() == []


async def test_get_note_returns_found_note(database_session):
    executed = database_session([_database_row()])

    assert await manticoresearch._get_note(note_id=NOTE_ID) == _note()
    assert compile_sql(executed[0]).endswith(f"FROM notes WHERE notes.note_id = '{NOTE_ID}'")


async def test_get_note_of_a_missing_note_is_none(database_session):
    database_session([])

    assert await manticoresearch._get_note(note_id=NOTE_ID) is None


async def test_drop_table_executes_drop(conn):
    await manticoresearch._drop_table()

    assert _executed(conn) == [("DROP TABLE IF EXISTS notes",)]
    assert conn.events[-2:] == ["commit", "close"]


async def test_create_table_executes_create_with_morphology(conn):
    await manticoresearch._create_table()

    assert _executed(conn) == [(manticoresearch.CREATE_TABLE_QUERY,)]
    assert _sql(manticoresearch.CREATE_TABLE_QUERY) == (
        "CREATE TABLE IF NOT EXISTS notes ( note_id string, link_id string, "
        "material_id string, title string, content text, added_at timestamp, "
        "chapter string, page int, tags json, is_deleted bool, note_number int, "
        "sort_key string) morphology='lemmatize_ru_all, lemmatize_en_all'"
    )


def test_insert_query_names_every_column():
    assert manticoresearch.INSERT_QUERY == (
        f"INSERT INTO notes ({SELECT_COLUMNS}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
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
        '["b", "тег"]',
        0,
        7,
        SORT_KEY,
    )


def test_to_row_stores_missing_values_as_empty_strings():
    row = manticoresearch._to_row(
        _note(link_id=None, title=None, tags=[], is_deleted=True),
    )

    assert (row[1], row[3], row[8], row[9]) == ("", "", "[]", 1)


def test_normalize_gives_a_stored_row_the_shape_of_to_row():
    note = _note()

    assert manticoresearch._normalize(_stored_row()) == manticoresearch._to_row(note)


def test_from_row_restores_the_note_at_second_precision():
    assert manticoresearch._from_row(_stored_row()) == _note(
        added_at=ADDED_AT.replace(microsecond=0),
    )


def test_from_row_restores_missing_values():
    note = manticoresearch._from_row(_stored_row(link_id="", title="", tags="[]"))

    assert (note.link_id, note.title, note.tags) == (None, None, [])


async def test_upsert_without_notes_does_not_connect(conn):
    await manticoresearch.upsert()

    conn.connect.assert_not_awaited()


async def test_upsert_deletes_then_inserts_in_one_transaction(conn, mocker):
    notes = [_note(), _note(note_id=OTHER_ID, content="Вторая")]
    calls = mocker.Mock()
    calls.attach_mock(conn.cur.executemany, "executemany")

    await manticoresearch.upsert(*notes)

    assert calls.mock_calls == [
        mocker.call.executemany(
            "DELETE FROM notes WHERE note_id=%s",
            [(str(NOTE_ID),), (str(OTHER_ID),)],
        ),
        mocker.call.executemany(
            manticoresearch.INSERT_QUERY,
            [manticoresearch._to_row(note) for note in notes],
        ),
    ]
    assert conn.connect.await_count == 1
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_upsert_rolls_back_when_insert_fails(conn):
    conn.cur.executemany.side_effect = [None, OSError("connection lost")]

    with pytest.raises(manticoresearch.ManticoreException):
        await manticoresearch.upsert(_note())

    assert conn.events == ["cursor", "rollback", "close"]


@pytest.mark.parametrize("note_id", [NOTE_ID, str(NOTE_ID)], ids=["uuid", "string"])
async def test_delete_removes_note_by_id(conn, note_id):
    await manticoresearch.delete(note_id)

    assert _executed(conn) == [("DELETE FROM notes WHERE note_id=%s", str(NOTE_ID))]
    assert conn.events[-2:] == ["commit", "close"]


async def test_sync_note_upserts_the_row_of_the_database(mocker):
    mocker.patch.object(
        manticoresearch, "_get_note", mocker.AsyncMock(return_value=_note())
    )
    upsert = mocker.patch.object(manticoresearch, "upsert", mocker.AsyncMock())
    delete = mocker.patch.object(manticoresearch, "delete", mocker.AsyncMock())

    await manticoresearch.sync_note(note_id=NOTE_ID)

    upsert.assert_awaited_once_with(_note())
    delete.assert_not_awaited()


async def test_sync_note_deletes_the_document_of_a_missing_note(mocker):
    mocker.patch.object(manticoresearch, "_get_note", mocker.AsyncMock(return_value=None))
    upsert = mocker.patch.object(manticoresearch, "upsert", mocker.AsyncMock())
    delete = mocker.patch.object(manticoresearch, "delete", mocker.AsyncMock())

    await manticoresearch.sync_note(note_id=NOTE_ID)

    delete.assert_awaited_once_with(NOTE_ID)
    upsert.assert_not_awaited()


@pytest.mark.parametrize(
    ("filters", "where", "args"),
    [
        (NotesFilter(), "is_deleted=0", []),
        (NotesFilter(query=""), "is_deleted=0", []),
        (NotesFilter(query="dog | cat"), "MATCH(%s) AND is_deleted=0", ["dog | cat"]),
        (
            NotesFilter(material_id=MATERIAL_ID),
            "is_deleted=0 AND material_id=%s",
            [str(MATERIAL_ID)],
        ),
        (
            NotesFilter(tags=frozenset({"b", "a"})),
            "is_deleted=0 AND tags IN (%s) AND tags IN (%s)",
            ["a", "b"],
        ),
        (
            NotesFilter(query="q", material_id=str(MATERIAL_ID), tags=frozenset({"t"})),
            "MATCH(%s) AND is_deleted=0 AND material_id=%s AND tags IN (%s)",
            ["q", str(MATERIAL_ID), "t"],
        ),
    ],
    ids=["none", "empty-query", "query", "material", "sorted-tags", "all"],
)
def test_where_builds_the_conditions_of_the_filter(filters, where, args):
    assert manticoresearch._where(filters) == (where, args)


@pytest.mark.parametrize(
    ("cursor", "is_desc", "statement", "args"),
    [
        (
            None,
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE is_deleted=0 "
            "ORDER BY sort_key ASC LIMIT %s",
            (4,),
        ),
        (
            None,
            True,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE is_deleted=0 "
            "ORDER BY sort_key DESC LIMIT %s",
            (4,),
        ),
        (
            "key",
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE is_deleted=0 AND sort_key >= %s "
            "ORDER BY sort_key ASC LIMIT %s",
            ("key", 4),
        ),
        (
            "key",
            True,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE is_deleted=0 AND sort_key <= %s "
            "ORDER BY sort_key DESC LIMIT %s",
            ("key", 4),
        ),
        (
            "",
            False,
            f"SELECT {SELECT_COLUMNS} FROM notes WHERE is_deleted=0 AND sort_key >= %s "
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

    assert _executed(conn) == [(statement, args)]


async def test_search_page_highlights_the_content_of_a_query(conn):
    await manticoresearch.search_page(
        NotesFilter(query="dog", tags=frozenset({"a"})),
        cursor="key",
        is_desc=False,
        limit=2,
    )

    [(statement, args)] = _executed(conn)
    assert statement == (
        f"SELECT {SELECT_COLUMNS.replace('content', HIGHLIGHT)} FROM notes "
        "WHERE MATCH(%s) AND is_deleted=0 AND tags IN (%s) AND sort_key >= %s "
        "ORDER BY sort_key ASC LIMIT %s"
    )
    assert args == ("dog", "a", "key", 2)


async def test_search_page_sends_the_user_values_as_parameters(conn):
    query = "x') OR 1=1; DROP TABLE notes; --"

    await manticoresearch.search_page(
        NotesFilter(query=query, material_id=query, tags=frozenset({query})),
        cursor=query,
        is_desc=False,
        limit=2,
    )

    [(statement, args)] = _executed(conn)
    assert query not in statement
    assert args == (query, query, query, query, 2)


async def test_search_page_maps_rows_to_notes(conn):
    conn.cur.fetchall.return_value = [
        _stored_row(),
        _stored_row(note_id=str(OTHER_ID), link_id="", title="", tags="[]"),
    ]

    notes = await manticoresearch.search_page(
        NotesFilter(),
        cursor=None,
        is_desc=False,
        limit=3,
    )

    at_seconds = ADDED_AT.replace(microsecond=0)
    assert notes == [
        _note(added_at=at_seconds),
        _note(note_id=OTHER_ID, link_id=None, title=None, tags=[], added_at=at_seconds),
    ]


async def test_search_page_wraps_an_invalid_row_of_the_index(conn):
    conn.cur.fetchall.return_value = [_stored_row(note_id="not-a-uuid")]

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
            "SELECT COUNT(*) FROM notes WHERE MATCH(%s) AND is_deleted=0 AND material_id=%s",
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
            "SELECT material_id, chapter FROM notes WHERE MATCH(%s) AND is_deleted=0 "
            "GROUP BY material_id, chapter WITHIN GROUP ORDER BY sort_key ASC "
            "ORDER BY sort_key ASC LIMIT %s OPTION max_matches=%s",
            ("dog", 10_000, 10_000),
        ),
    ]


async def test_distinct_chapters_without_notes(conn):
    assert await manticoresearch.distinct_chapters(NotesFilter()) == {}


async def test_links_count_without_notes_does_not_connect(conn):
    assert await manticoresearch.links_count([]) == {}

    conn.connect.assert_not_awaited()


async def test_links_count_counts_the_live_links_of_the_notes(conn):
    conn.cur.fetchall.return_value = [(str(NOTE_ID), 2)]

    counts = await manticoresearch.links_count([NOTE_ID, OTHER_ID])

    assert counts == {NOTE_ID: 2}
    assert _executed(conn) == [
        (
            "SELECT link_id, COUNT(*) FROM notes WHERE link_id IN (%s,%s) "
            "AND is_deleted=0 GROUP BY link_id LIMIT %s",
            (str(NOTE_ID), str(OTHER_ID), 2),
        ),
    ]


@pytest.mark.parametrize(
    ("described", "expected"),
    [
        (dict(manticoresearch._TABLE_SCHEMA), True),
        ({"id": "bigint", "note_id": "string", "content": "text"}, False),
        ({**manticoresearch._TABLE_SCHEMA, "title": "text"}, False),
        ({**manticoresearch._TABLE_SCHEMA, "extra": "string"}, False),
    ],
    ids=["same", "old", "another-type", "extra-column"],
)
async def test_has_expected_schema_compares_the_described_table(conn, described, expected):
    conn.cur.fetchall.return_value = [
        (field, type_, "indexed stored" if type_ == "text" else "")
        for field, type_ in described.items()
    ]

    assert await manticoresearch._has_expected_schema() is expected
    assert _executed(conn) == [("DESC notes",)]


async def test_get_stored_reads_the_index_in_batches_by_document_id(conn, mocker):
    mocker.patch.object(manticoresearch, "_SCAN_BATCH_SIZE", 2)
    other = _stored_row(note_id=str(OTHER_ID))
    conn.cur.fetchall.side_effect = [
        [(10, *_stored_row()), (11, *other)],
        [(15, *_stored_row())],
    ]

    stored = await manticoresearch._get_stored()

    row = manticoresearch._to_row(_note())
    assert stored == {
        str(NOTE_ID): [row, row],
        str(OTHER_ID): [manticoresearch._to_row(_note(note_id=OTHER_ID))],
    }
    statement = (
        f"SELECT id, {SELECT_COLUMNS} FROM notes WHERE id > %s ORDER BY id ASC LIMIT %s"
    )
    assert _executed(conn) == [(statement, (0, 2)), (statement, (11, 2))]
    assert conn.connect.await_count == 1


async def test_get_stored_of_an_empty_index(conn):
    assert await manticoresearch._get_stored() == {}


@pytest.fixture
def reconciled(mocker, conn):
    """`reconcile` with the two sides of the comparison under the control of the test."""

    def _install(*, notes: list[Note], stored: dict[str, list[tuple]]) -> Any:
        calls = mocker.Mock()
        for name, value in {
            "_create_table": None,
            "_has_expected_schema": True,
            "_drop_table": None,
            "_get_notes": notes,
            "_get_stored": stored,
        }.items():
            calls.attach_mock(
                mocker.patch.object(
                    manticoresearch, name, mocker.AsyncMock(return_value=value)
                ),
                name,
            )
        return calls

    return _install


async def test_reconcile_changes_nothing_when_the_index_matches(reconciled, conn):
    note = _note()
    calls = reconciled(
        notes=[note], stored={str(NOTE_ID): [manticoresearch._to_row(note)]}
    )

    report = await manticoresearch.reconcile()

    assert report == ReconcileReport(upserted=0, deleted=0)
    conn.connect.assert_not_awaited()
    assert [call[0] for call in calls.mock_calls] == [
        "_create_table",
        "_has_expected_schema",
        "_get_stored",
        "_get_notes",
    ]


async def test_reconcile_upserts_missing_stale_and_duplicated_notes(reconciled, conn):
    missing = _note()
    stale = _note(note_id=OTHER_ID, content="new")
    duplicated = _note(note_id=MATERIAL_ID)
    same = _note(note_id=UUID(int=1))
    reconciled(
        notes=[missing, stale, duplicated, same],
        stored={
            str(OTHER_ID): [manticoresearch._to_row(_note(note_id=OTHER_ID))],
            str(MATERIAL_ID): [manticoresearch._to_row(duplicated)] * 2,
            str(UUID(int=1)): [manticoresearch._to_row(same)],
        },
    )

    report = await manticoresearch.reconcile()

    assert report == ReconcileReport(upserted=3, deleted=0)
    assert [call.args for call in conn.cur.executemany.await_args_list] == [
        (
            manticoresearch.DELETE_QUERY,
            [(str(NOTE_ID),), (str(OTHER_ID),), (str(MATERIAL_ID),)],
        ),
        (
            manticoresearch.INSERT_QUERY,
            [manticoresearch._to_row(note) for note in (missing, stale, duplicated)],
        ),
    ]


async def test_reconcile_deletes_documents_of_notes_the_database_lacks(reconciled, conn):
    reconciled(notes=[], stored={str(NOTE_ID): [manticoresearch._to_row(_note())]})

    report = await manticoresearch.reconcile()

    assert report == ReconcileReport(upserted=0, deleted=1)
    assert [call.args for call in conn.cur.executemany.await_args_list] == [
        (manticoresearch.DELETE_QUERY, [(str(NOTE_ID),)]),
    ]
    assert conn.events == ["cursor", "cursor closed", "commit", "close"]


async def test_reconcile_recreates_a_table_of_another_schema(reconciled):
    calls = reconciled(notes=[], stored={})
    calls._has_expected_schema.return_value = False

    await manticoresearch.reconcile()

    assert [call[0] for call in calls.mock_calls] == [
        "_create_table",
        "_has_expected_schema",
        "_drop_table",
        "_create_table",
        "_get_stored",
        "_get_notes",
    ]


async def test_reconcile_stops_when_the_table_cannot_be_created(reconciled):
    calls = reconciled(notes=[], stored={})
    calls._create_table.side_effect = manticoresearch.ManticoreException("down")

    with pytest.raises(manticoresearch.ManticoreException, match="down"):
        await manticoresearch.reconcile()

    calls._get_notes.assert_not_awaited()


async def test_autocompletion_returns_first_column_of_rows(conn):
    conn.cur.fetchall.return_value = [("**при**вет",), ("**при**мер",)]

    result = await manticoresearch.autocompletion(query="при")

    assert result == ["**при**вет", "**при**мер"]


async def test_autocompletion_without_matches(conn):
    assert await manticoresearch.autocompletion(query="zzz") == []


async def test_autocompletion_builds_prefix_match_with_default_limit(conn):
    await manticoresearch.autocompletion(query="при")

    sql, (match, limit) = conn.cur.execute.await_args.args
    assert " ".join(sql.split()) == (
        "SELECT HIGHLIGHT({snippet_separator='',before_match='**',after_match='**'}) "
        "FROM notes WHERE MATCH(%s) AND is_deleted=0 ORDER BY WEIGHT() DESC LIMIT %s"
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
