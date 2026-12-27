import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from tests.unit.helpers import compile_sql, make_material, midnight, uid
from tests.unit.materials.helpers import fake_session_factory
from tracker.common import database, pagination
from tracker.materials import db
from tracker.models import enums


MATERIAL_COLUMNS = (
    "SELECT materials.material_id, materials.title, materials.authors, materials.pages, "
    "materials.material_type, materials.tags, materials.link, materials.added_at, "
    "materials.is_outlined, materials.started_at, materials.completed_at, materials.sort_key"
)
READING_MATERIALS = (
    f"{MATERIAL_COLUMNS} FROM materials "
    "WHERE materials.started_at IS NOT NULL AND materials.completed_at IS NULL"
)


def test_queued_materials_are_not_started_ordered_by_sort_key():
    sql = compile_sql(db._get_queue_stmt())

    assert sql == (
        f"{MATERIAL_COLUMNS} FROM materials "
        "WHERE materials.started_at IS NULL ORDER BY materials.sort_key"
    )


def test_reading_materials_are_read_in_a_stable_order():
    sql = compile_sql(db._get_reading_materials_stmt())

    assert sql == f"{READING_MATERIALS} ORDER BY materials.sort_key"


def test_last_log_dates_are_grouped_by_the_material():
    sql = compile_sql(db._get_last_log_dates_stmt([uid(1), uid(2)]))

    assert sql == (
        "SELECT reading_log.material_id, max(reading_log.date) AS last_date "
        f"FROM reading_log WHERE reading_log.material_id IN ('{uid(1)}', '{uid(2)}') "
        "GROUP BY reading_log.material_id"
    )


def test_completed_materials_without_filters():
    sql = compile_sql(db._get_completed_materials_stmt())

    assert sql == (
        f"{MATERIAL_COLUMNS} FROM materials "
        "WHERE materials.completed_at IS NOT NULL ORDER BY materials.completed_at"
    )


@pytest.mark.parametrize(
    ("filters", "expected_where"),
    [
        (
            {"material_type": enums.MaterialTypesEnum.lecture},
            "materials.material_type = 'lecture'",
        ),
        ({"is_outlined": True}, "materials.is_outlined = true"),
        ({"is_outlined": False}, "materials.is_outlined = false"),
    ],
    ids=["type", "outlined", "not-outlined"],
)
def test_completed_materials_filters(filters, expected_where):
    sql = compile_sql(db._get_completed_materials_stmt(**filters))

    assert sql == (
        f"{MATERIAL_COLUMNS} FROM materials "
        f"WHERE materials.completed_at IS NOT NULL AND {expected_where} "
        "ORDER BY materials.completed_at"
    )


def _compile_params(stmt):
    compiled = stmt.compile(dialect=postgresql.dialect())
    return " ".join(str(compiled).split()), compiled.params


@pytest.mark.parametrize(
    ("tags", "expected"),
    [({"sql"}, ["sql"]), ({"b", "a", "c"}, ["a", "b", "c"])],
    ids=["one-tag", "sorted-tags"],
)
def test_completed_materials_filter_by_tags_with_jsonb_containment(tags, expected):
    sql, params = _compile_params(db._get_completed_materials_stmt(tags=tags))

    assert sql.endswith(
        "WHERE materials.completed_at IS NOT NULL "
        "AND materials.tags @> %(tags_1)s::JSONB ORDER BY materials.completed_at",
    )
    assert params == {"tags_1": expected}


def test_completed_materials_all_filters():
    sql, params = _compile_params(
        db._get_completed_materials_stmt(
            material_type=enums.MaterialTypesEnum.book,
            is_outlined=False,
            tags={"a"},
        ),
    )

    assert sql.endswith(
        "WHERE materials.completed_at IS NOT NULL "
        "AND materials.material_type = %(material_type_1)s::VARCHAR "
        "AND materials.is_outlined = false "
        "AND materials.tags @> %(tags_1)s::JSONB ORDER BY materials.completed_at",
    )
    assert params == {"material_type_1": enums.MaterialTypesEnum.book, "tags_1": ["a"]}


def test_completed_materials_filter_by_a_part_of_the_authors():
    sql, params = _compile_params(db._get_completed_materials_stmt(author="50%_x/"))

    assert sql.endswith(
        "WHERE materials.completed_at IS NOT NULL "
        "AND (materials.authors ILIKE '%%' || %(authors_1)s::VARCHAR || '%%' ESCAPE '/') "
        "ORDER BY materials.completed_at",
    )
    assert params == {"authors_1": "50/%/_x//"}


def test_queued_materials_all_filters():
    sql, params = _compile_params(
        db._get_queue_stmt(
            material_type=enums.MaterialTypesEnum.book,
            tags={"b", "a"},
            author="Knuth",
        ),
    )

    assert sql.endswith(
        "WHERE materials.started_at IS NULL "
        "AND materials.material_type = %(material_type_1)s::VARCHAR "
        "AND materials.tags @> %(tags_1)s::JSONB "
        "AND (materials.authors ILIKE '%%' || %(authors_1)s::VARCHAR || '%%' ESCAPE '/') "
        "ORDER BY materials.sort_key",
    )
    assert params == {
        "material_type_1": enums.MaterialTypesEnum.book,
        "tags_1": ["a", "b"],
        "authors_1": "Knuth",
    }


@pytest.mark.parametrize(
    "filters",
    [{"material_type": None}, {"tags": set()}, {"author": None}, {"author": ""}],
    ids=["no-type", "empty-tags", "no-author", "empty-author"],
)
def test_queued_materials_empty_filter_is_not_applied(filters):
    assert compile_sql(db._get_queue_stmt(**filters)) == compile_sql(
        db._get_queue_stmt(),
    )


def test_title_has_words_requires_every_word_in_any_order():
    stmt = db._title_has_words(db._get_queue_stmt(), " мир  100%\tвойна ")

    sql, params = _compile_params(stmt)

    assert sql.endswith(
        "WHERE materials.started_at IS NULL "
        "AND (materials.title ILIKE '%%' || %(title_1)s::VARCHAR || '%%' ESCAPE '/') "
        "AND (materials.title ILIKE '%%' || %(title_2)s::VARCHAR || '%%' ESCAPE '/') "
        "AND (materials.title ILIKE '%%' || %(title_3)s::VARCHAR || '%%' ESCAPE '/') "
        "ORDER BY materials.sort_key",
    )
    assert params == {"title_1": "мир", "title_2": "100/%", "title_3": "война"}


def test_title_is_similar_compares_the_whole_query_with_the_threshold():
    stmt = db._title_is_similar(db._get_queue_stmt(), "войан и мир")

    sql, params = _compile_params(stmt)

    assert sql.endswith(
        "WHERE materials.started_at IS NULL "
        "AND word_similarity(%(word_similarity_1)s::VARCHAR, materials.title) "
        ">= %(word_similarity_2)s ORDER BY materials.sort_key",
    )
    assert params == {"word_similarity_1": "войан и мир", "word_similarity_2": 0.4}


class _ExistsSession:
    def __init__(self, *, is_found: bool) -> None:
        self._is_found = is_found
        self.statements: list = []

    async def scalar(self, stmt):
        self.statements.append(stmt)
        return self._is_found


def _first_page():
    return pagination.page_request(
        pagination.PageParams(), default_order=pagination.Order.DESC
    )


def _next_page(**continue_from):
    request = _first_page()
    token = request.next_token("cursor", **continue_from)
    return pagination.page_request(
        pagination.PageParams(next_token=token), default_order=pagination.Order.DESC
    )


async def test_title_match_is_words_when_a_title_has_every_word(mocker):
    session = _ExistsSession(is_found=True)
    mocker.patch.object(database, "session", fake_session_factory(session))
    scope = db._get_queue_stmt()

    title_match = await db._resolve_title_match(scope, "война мир", _first_page())

    assert title_match is enums.TitleMatch.words
    [exists_stmt] = session.statements
    sql, params = _compile_params(exists_stmt)
    assert sql == (
        "SELECT EXISTS (SELECT materials.material_id, materials.title, materials.authors, "
        "materials.pages, materials.material_type, materials.tags, materials.link, "
        "materials.added_at, materials.is_outlined, materials.started_at, "
        "materials.completed_at, materials.sort_key FROM materials "
        "WHERE materials.started_at IS NULL "
        "AND (materials.title ILIKE '%%' || %(title_1)s::VARCHAR || '%%' ESCAPE '/') "
        "AND (materials.title ILIKE '%%' || %(title_2)s::VARCHAR || '%%' ESCAPE '/')) "
        "AS anon_1"
    )
    assert params == {"title_1": "война", "title_2": "мир"}


async def test_title_match_falls_back_to_similar_when_no_title_has_the_words(mocker):
    session = _ExistsSession(is_found=False)
    mocker.patch.object(database, "session", fake_session_factory(session))
    scope = db._get_completed_materials_stmt()

    title_match = await db._resolve_title_match(scope, "войан", _first_page())

    assert title_match is enums.TitleMatch.similar


@pytest.mark.parametrize(
    ("title_match", "is_found"),
    [(enums.TitleMatch.similar, True), (enums.TitleMatch.words, False)],
    ids=["similar-though-words-appeared", "words-though-they-are-gone"],
)
async def test_title_match_of_a_next_page_follows_the_token(mocker, title_match, is_found):
    session = _ExistsSession(is_found=is_found)
    mocker.patch.object(database, "session", fake_session_factory(session))
    scope = db._get_queue_stmt()

    resolved = await db._resolve_title_match(
        scope, "война", _next_page(title_match=title_match.value)
    )

    assert resolved is title_match
    assert session.statements == []


@pytest.mark.parametrize(
    "continue_from", [{}, {"title_match": "fuzzy"}], ids=["no-match", "unknown-match"]
)
async def test_title_match_rejects_a_token_without_a_known_match(mocker, continue_from):
    session = _ExistsSession(is_found=True)
    mocker.patch.object(database, "session", fake_session_factory(session))

    with pytest.raises(database.InvalidNextTokenException, match=r"^Invalid nextToken$"):
        await db._resolve_title_match(
            db._get_queue_stmt(), "война", _next_page(**continue_from)
        )

    assert session.statements == []


@pytest.mark.parametrize("title_query", [None, ""], ids=["none", "empty"])
async def test_title_match_without_a_query_asks_nothing(mocker, title_query):
    session = _ExistsSession(is_found=True)
    mocker.patch.object(database, "session", fake_session_factory(session))
    scope = db._get_queue_stmt()

    assert await db._resolve_title_match(scope, title_query, _first_page()) is None
    assert session.statements == []


@pytest.mark.parametrize(
    ("title_match", "builder"),
    [
        (enums.TitleMatch.words, db._title_has_words),
        (enums.TitleMatch.similar, db._title_is_similar),
    ],
    ids=["words", "similar"],
)
def test_filter_title_builds_the_statement_of_the_match(title_match, builder):
    scope = db._get_queue_stmt()

    stmt = db._filter_title(scope, "война мир", title_match)

    assert _compile_params(stmt) == _compile_params(builder(scope, "война мир"))


@pytest.mark.parametrize(
    ("title_query", "title_match"),
    [(None, None), ("", None), ("война", None), (None, enums.TitleMatch.words)],
    ids=["no-query", "empty-query", "no-match", "match-without-query"],
)
def test_filter_title_keeps_the_statement_without_a_query_or_a_match(
    title_query, title_match
):
    scope = db._get_queue_stmt()

    assert db._filter_title(scope, title_query, title_match) is scope


@pytest.mark.parametrize(
    ("title_match", "expected"),
    [
        (None, {}),
        (enums.TitleMatch.words, {"title_match": "words"}),
        (enums.TitleMatch.similar, {"title_match": "similar"}),
    ],
    ids=["no-match", "words", "similar"],
)
def test_title_match_token(title_match, expected):
    assert db._title_match_token(title_match) == expected


@pytest.mark.parametrize(
    "filters",
    [
        {"material_type": None},
        {"is_outlined": None},
        {"tags": None},
        {"tags": set()},
        {"author": None},
    ],
    ids=["no-type", "no-outlined", "no-tags", "empty-tags", "no-author"],
)
def test_completed_materials_empty_filter_is_not_applied(filters):
    assert compile_sql(db._get_completed_materials_stmt(**filters)) == compile_sql(
        db._get_completed_materials_stmt(),
    )


@pytest.mark.parametrize("is_outlined", [True, False], ids=["outlined-only", "all"])
def test_repeating_queue_statement(is_outlined, frozen_now):
    stmt, repeat_at = db._get_repeating_queue_stmt(is_outlined=is_outlined)

    sql = compile_sql(stmt)
    last_seen = (
        "date(timezone('UTC', "
        "coalesce(repeats_stat.last_repeated_at, materials.completed_at)))"
    )
    where = (
        "WHERE materials.completed_at IS NOT NULL "
        "AND NOT (materials.is_outlined AND coalesce(notes_stat.notes_count, 0) = 0) "
        f"AND '{frozen_now.date().isoformat()}' - {last_seen} "
        ">= 30 * (coalesce(repeats_stat.repeats_count, 0) + 1)"
    )
    if is_outlined:
        where += " AND materials.is_outlined"
    assert sql.endswith(where)
    assert "FROM notes WHERE NOT notes.is_deleted GROUP BY notes.material_id" in sql
    assert "ORDER BY" not in sql
    assert compile_sql(repeat_at) == (
        f"{last_seen} + 30 * CAST(coalesce(repeats_stat.repeats_count, 0) AS INTEGER)"
    )


class _ExecutingSession:
    def __init__(self, mocker, first: object) -> None:
        result = mocker.Mock()
        result.first.return_value = first
        self.execute = mocker.AsyncMock(return_value=result)


@pytest.fixture
def executed(mocker):
    def _install(first: object) -> _ExecutingSession:
        session = _ExecutingSession(mocker, first)
        mocker.patch.object(database, "session", fake_session_factory(session))
        return session

    return _install


async def test_last_material_started_returns_the_first_row(executed):
    session = executed(SimpleNamespace(material_id=uid(4)))

    assert await db.get_last_material_started() == uid(4)
    assert compile_sql(session.execute.await_args.args[0]).endswith("LIMIT 1")


async def test_last_material_started_is_none_when_nothing_is_read(executed):
    executed(None)

    assert await db.get_last_material_started() is None


async def test_last_material_started_is_ordered_by_the_start_date(executed):
    session = executed(None)

    await db.get_last_material_started()

    sql = compile_sql(session.execute.await_args.args[0])
    assert sql == f"{READING_MATERIALS} ORDER BY materials.started_at DESC LIMIT 1"


@pytest.fixture
def tags_in_db(mocker):
    def _install(tags: list[str]):
        session = SimpleNamespace(scalars=mocker.AsyncMock(return_value=iter(tags)))
        mocker.patch.object(database, "session", fake_session_factory(session))
        return session

    return _install


async def test_material_tags_are_unnested_deduplicated_and_sorted_by_code_point_in_sql(
    tags_in_db,
):
    session = tags_in_db(["go", "python"])

    assert await db.get_material_tags() == ["go", "python"]
    assert compile_sql(session.scalars.await_args.args[0]) == (
        'SELECT DISTINCT jsonb_array_elements_text(materials.tags) COLLATE "C" AS tag '
        "FROM materials ORDER BY tag"
    )


async def test_reading_materials_are_parsed_from_the_reading_statement(mocker):
    material = make_material(started_at=midnight(-1))
    result = SimpleNamespace(all=lambda: [SimpleNamespace(**material.model_dump())])
    no_logs = SimpleNamespace(all=list)
    session = mocker.Mock(execute=mocker.AsyncMock(side_effect=[result, no_logs]))
    mocker.patch.object(database, "session", fake_session_factory(session))

    materials = await db.get_reading_materials()

    assert materials == [material]
    [stmt, logs_stmt] = [call.args[0] for call in session.execute.await_args_list]
    assert compile_sql(stmt) == compile_sql(db._get_reading_materials_stmt())
    assert compile_sql(logs_stmt) == compile_sql(
        db._get_last_log_dates_stmt([material.material_id]),
    )


def test_to_material_ignores_computed_columns_and_keeps_strings_as_stored():
    stored = make_material(title="  Title  ")
    row = SimpleNamespace(**stored.model_dump(), cursor=None)

    material = db._to_material(row)

    assert material == make_material(title="  Title  ")


@pytest.mark.parametrize(
    ("completed_at", "value"),
    [(datetime.date(2026, 3, 10), "'2026-03-10'"), (None, "NULL")],
    ids=["completes", "keeps-open"],
)
def test_complete_reread_statement_touches_only_an_open_reread(completed_at, value):
    sql = compile_sql(db.complete_reread_stmt(reread_id=uid(1), completed_at=completed_at))

    assert sql == (
        f"UPDATE rereads SET completed_at={value} "
        f"WHERE rereads.reread_id = '{uid(1)}' AND rereads.completed_at IS NULL"
    )
