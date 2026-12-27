import base64
import datetime
from typing import Any

import orjson
import pytest

from tests.unit.api import factories
from tracker.common import database, manticoresearch, pagination
from tracker.common.manticoresearch import NotesFilter
from tracker.notes import listing, schemas


ADDED_AT = datetime.datetime(2026, 1, 2, 3, 4, 5)


def _indexed(sort_key: str, **fields: Any) -> manticoresearch.NoteHit:
    values: dict[str, Any] = {
        "note_id": factories.NOTE_ID,
        "link_id": None,
        "material_id": factories.MATERIAL_ID,
        "title": None,
        "content": "Content #tag",
        "added_at": ADDED_AT,
        "chapter": "3",
        "page": 10,
        "tags": ["tag"],
        "note_number": 7,
        "sort_key": sort_key,
        "links_count": 0,
    }
    note = manticoresearch.Note(**{**values, **fields})
    return manticoresearch.NoteHit(note=note)


def _found(
    *hits: manticoresearch.NoteHit, total: int | None = 0
) -> manticoresearch.SearchPage:
    return manticoresearch.SearchPage(hits=list(hits), total_found=total)


def decode_token(token: str | None) -> dict[str, Any]:
    assert token is not None
    return orjson.loads(base64.urlsafe_b64decode(token.partition(".")[0]))


@pytest.fixture
def index(mocker):
    values = {
        "search_page": _found(),
        "count": 0,
        "distinct_chapters": {},
        "respelled": None,
    }
    return {
        name: mocker.patch.object(
            manticoresearch, name, mocker.AsyncMock(return_value=value)
        )
        for name, value in values.items()
    }


async def _page(
    filters: NotesFilter = NotesFilter(),  # noqa: B008
    params: pagination.PageParams | None = None,
) -> pagination.Page:
    return await listing.search_notes_page(
        filters=filters,
        params=params or pagination.PageParams(),
    )


async def test_search_notes_page_reads_one_row_more_than_the_page(index):
    await _page(params=pagination.PageParams(page_size=3))

    index["search_page"].assert_awaited_once_with(
        NotesFilter(),
        cursor=None,
        is_desc=False,
        limit=4,
    )
    index["count"].assert_not_awaited()


async def test_search_notes_page_passes_the_filters_and_the_order(index):
    filters = NotesFilter(
        query="war", material_id=factories.MATERIAL_ID, tags=frozenset({"a", "b"})
    )

    await _page(filters, params=pagination.PageParams(order=pagination.Order.DESC))

    index["search_page"].assert_awaited_once_with(
        filters,
        cursor=None,
        is_desc=True,
        limit=pagination.DEFAULT_PAGE_SIZE + 1,
    )
    index["count"].assert_not_awaited()


async def test_search_notes_page_that_fits_has_no_token(index):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)

    page = await _page(params=pagination.PageParams(page_size=2))

    assert len(page.items) == 2
    assert page.next_token is None
    assert page.total_count == 2


async def test_search_notes_page_token_anchors_on_the_extra_row(index):
    index["search_page"].return_value = _found(
        _indexed("a"), _indexed("b"), _indexed("c"), total=22
    )
    params = pagination.PageParams(page_size=2)

    page = await _page(NotesFilter(query="war"), params=params)

    assert len(page.items) == 2
    assert page.total_count == 22
    assert decode_token(page.next_token) == {
        "v": 1,
        "params": {
            "order": "asc",
            "max_items": "2",
            "material_id": "",
            "chapter": "",
            "has_chapter": "False",
            "query": "war",
            "tags": "",
        },
        "continue_from": {"cursor": "c"},
    }


async def test_search_notes_page_continues_from_the_cursor_of_the_token(index):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)
    first = await _page(params=pagination.PageParams(page_size=1))

    await _page(params=pagination.PageParams(page_size=1, next_token=first.next_token))

    assert index["search_page"].await_args.kwargs["cursor"] == "b"


async def test_search_notes_page_from_a_cursor_counts_the_matches_apart(index):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)
    first = await _page(
        NotesFilter(query="war"), params=pagination.PageParams(page_size=1)
    )
    index["search_page"].return_value = _found(_indexed("b"), total=None)
    index["count"].return_value = 2

    page = await _page(
        NotesFilter(query="war"),
        params=pagination.PageParams(page_size=1, next_token=first.next_token),
    )

    assert page.total_count == 2
    index["count"].assert_awaited_once_with(NotesFilter(query="war"))


async def test_search_notes_page_counts_apart_what_the_index_only_bounds(index):
    index["search_page"].return_value = _found(_indexed("a"), total=None)
    index["count"].return_value = 5000

    page = await _page()

    assert page.total_count == 5000
    index["count"].assert_awaited_once_with(NotesFilter())


async def test_search_notes_page_rejects_a_token_of_another_search(index):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)
    first = await _page(params=pagination.PageParams(page_size=1))
    for mock in index.values():
        mock.reset_mock()

    with pytest.raises(database.InvalidNextTokenException, match=r"^Invalid nextToken$"):
        await _page(
            NotesFilter(query="other"),
            params=pagination.PageParams(page_size=1, next_token=first.next_token),
        )

    for mock in index.values():
        mock.assert_not_awaited()


@pytest.mark.parametrize(
    ("chapter", "other"),
    [("1", "2"), ("1", None), (None, ""), ("", None)],
    ids=["another", "all-after-one", "no-chapter-after-all", "all-after-no-chapter"],
)
async def test_search_notes_page_rejects_a_token_of_another_chapter(
    index, chapter, other
):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)
    first = await _page(
        NotesFilter(material_id=factories.MATERIAL_ID, chapter=chapter),
        params=pagination.PageParams(page_size=1),
    )

    with pytest.raises(database.InvalidNextTokenException, match=r"^Invalid nextToken$"):
        await _page(
            NotesFilter(material_id=factories.MATERIAL_ID, chapter=other),
            params=pagination.PageParams(page_size=1, next_token=first.next_token),
        )


async def test_search_notes_page_returns_the_documents_of_the_index(index):
    linked = _indexed("a", title="Заголовок", link_id=factories.OTHER_NOTE_ID)
    plain = _indexed(
        "b", note_id=factories.OTHER_NOTE_ID, content="**war**", links_count=2
    )
    index["search_page"].return_value = _found(linked, plain, total=2)

    page = await _page()

    assert page.items == [linked, plain]


async def test_search_notes_page_reads_the_index_once_per_page(index):
    index["search_page"].return_value = _found(_indexed("a"), _indexed("b"), total=2)

    await _page(params=pagination.PageParams(page_size=1))

    assert [mock.await_count for mock in index.values()] == [1, 0, 0, 0]


async def test_build_notes_search_result_joins_the_page_and_the_chapters(mocker, index):
    note = factories.note()
    search_notes_page = mocker.patch.object(
        listing,
        "search_notes_page",
        mocker.AsyncMock(
            return_value=pagination.Page(items=[note], next_token="next", total_count=21)
        ),
    )
    index["distinct_chapters"].return_value = {factories.MATERIAL_ID: ["1", "2"]}
    params = pagination.PageParams(page_size=1)

    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(
            material_id=factories.MATERIAL_ID, query="war", tags_query=" b  a b "
        ),
        params=params,
    )

    assert result == {
        "notes": [note],
        "total_count": 21,
        "next_token": "next",
        "chapters": {factories.MATERIAL_ID: ["1", "2"]},
        "corrected_query": None,
    }
    index["respelled"].assert_not_awaited()
    filters = NotesFilter(
        query="war", material_id=factories.MATERIAL_ID, tags=frozenset({"a", "b"})
    )
    search_notes_page.assert_awaited_once_with(filters=filters, params=params)
    index["distinct_chapters"].assert_awaited_once_with(filters)


@pytest.mark.parametrize("query", [None, ""], ids=["none", "empty"])
async def test_build_notes_search_result_without_a_query(index, query):
    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(query=query), params=pagination.PageParams()
    )

    assert result == {
        "notes": [],
        "total_count": 0,
        "next_token": None,
        "chapters": {},
        "corrected_query": None,
    }
    index["respelled"].assert_not_awaited()
    index["search_page"].assert_awaited_once_with(
        NotesFilter(query=query),
        cursor=None,
        is_desc=False,
        limit=pagination.DEFAULT_PAGE_SIZE + 1,
    )


async def test_build_notes_search_result_without_a_material_reads_no_chapters(index):
    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(query="war", tags_query="a"),
        params=pagination.PageParams(),
    )

    assert result["chapters"] == {}
    index["distinct_chapters"].assert_not_awaited()


@pytest.mark.parametrize("chapter", ["2", ""], ids=["chapter", "no-chapter"])
async def test_build_notes_search_result_of_a_chapter_keeps_the_other_chapters(
    index, chapter
):
    index["distinct_chapters"].return_value = {factories.MATERIAL_ID: ["", "1", "2"]}

    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(material_id=factories.MATERIAL_ID, chapter=chapter),
        params=pagination.PageParams(),
    )

    assert result["chapters"] == {factories.MATERIAL_ID: ["", "1", "2"]}
    assert index["search_page"].await_args.args[0] == NotesFilter(
        material_id=factories.MATERIAL_ID, chapter=chapter
    )
    index["distinct_chapters"].assert_awaited_once_with(
        NotesFilter(material_id=factories.MATERIAL_ID)
    )


async def test_build_notes_search_result_fails_when_the_search_engine_fails(index):
    index["search_page"].side_effect = manticoresearch.ManticoreException("down")

    with pytest.raises(ExceptionGroup) as exc_info:
        await listing.build_notes_search_result(
            search=schemas.SearchParams(query="war"), params=pagination.PageParams()
        )

    assert exc_info.group_contains(manticoresearch.ManticoreException, match="down")


async def _result(query: str, params: pagination.PageParams | None = None) -> dict[str, Any]:
    return await listing.build_notes_search_result(
        search=schemas.SearchParams(query=query),
        params=params or pagination.PageParams(),
    )


async def test_a_query_that_finds_nothing_is_searched_as_its_correction(index):
    index["search_page"].side_effect = [_found(), _found(_indexed("a"), total=1)]
    index["respelled"].return_value = "привет"
    index["count"].return_value = 1
    index["distinct_chapters"].side_effect = [{}, {factories.MATERIAL_ID: ["3"]}]

    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(query="превет", material_id=factories.MATERIAL_ID),
        params=pagination.PageParams(),
    )

    assert result == {
        "notes": [_indexed("a")],
        "total_count": 1,
        "next_token": None,
        "chapters": {factories.MATERIAL_ID: ["3"]},
        "corrected_query": "привет",
    }
    index["respelled"].assert_awaited_once_with("превет")
    assert [call.args[0].query for call in index["search_page"].await_args_list] == [
        "превет",
        "привет",
    ]
    assert [call.args[0].query for call in index["distinct_chapters"].await_args_list] == [
        "превет",
        "привет",
    ]


async def test_a_correction_keeps_the_other_filters(index):
    index["search_page"].side_effect = [_found(), _found(_indexed("a"), total=1)]
    index["respelled"].return_value = "привет"
    index["count"].return_value = 1

    await listing.build_notes_search_result(
        search=schemas.SearchParams(
            query="превет", material_id=factories.MATERIAL_ID, tags_query="a"
        ),
        params=pagination.PageParams(),
    )

    assert index["search_page"].await_args.args[0] == NotesFilter(
        query="привет", material_id=factories.MATERIAL_ID, tags=frozenset({"a"})
    )


async def test_a_correction_that_is_an_invalid_query_is_not_searched(index):
    index["respelled"].return_value = "(broken"
    index["count"].side_effect = manticoresearch.InvalidQueryException("P08: syntax error")

    result = await _result("asked")

    assert result["corrected_query"] is None
    assert index["search_page"].await_count == 1


@pytest.mark.parametrize(
    ("respelled", "matches"), [(None, 0), ("other", 0)], ids=["none", "empty-too"]
)
async def test_a_query_without_a_working_correction_finds_nothing(
    index, respelled, matches
):
    index["respelled"].return_value = respelled
    index["count"].return_value = matches

    result = await _result("asked")

    assert result == {
        "notes": [],
        "total_count": 0,
        "next_token": None,
        "chapters": {},
        "corrected_query": None,
    }
    assert index["search_page"].await_count == 1


async def test_a_failure_of_the_correction_fails_the_search(index):
    index["respelled"].side_effect = manticoresearch.ManticoreException("down")

    with pytest.raises(manticoresearch.ManticoreException, match="down"):
        await _result("asked")


async def test_the_token_of_a_corrected_page_belongs_to_the_asked_query(index):
    index["search_page"].side_effect = [
        _found(),
        _found(_indexed("a"), _indexed("b"), total=2),
        _found(),
        _found(_indexed("b"), total=None),
    ]
    index["respelled"].return_value = "привет"
    index["count"].side_effect = [1, 0, 1, 2]
    params = pagination.PageParams(page_size=1)

    first = await _result("превет", params)
    second = await _result(
        "превет", pagination.PageParams(page_size=1, next_token=first["next_token"])
    )

    assert decode_token(first["next_token"])["params"]["query"] == "превет"
    assert (second["notes"], second["total_count"], second["corrected_query"]) == (
        [_indexed("b")],
        2,
        "привет",
    )
    last = index["search_page"].await_args
    assert (last.args[0].query, last.kwargs["cursor"]) == ("привет", "b")


@pytest.fixture
def ranked(mocker):
    """The searches that rank the notes by relevance."""
    return {
        name: mocker.patch.object(
            manticoresearch, name, mocker.AsyncMock(return_value=[])
        )
        for name in ("semantic_page", "hybrid_page")
    }


@pytest.mark.parametrize(
    ("mode", "searched", "skipped"),
    [
        (schemas.SearchMode.SEMANTIC, "semantic_page", "hybrid_page"),
        (schemas.SearchMode.HYBRID, "hybrid_page", "semantic_page"),
    ],
)
async def test_a_search_by_relevance_returns_the_best_notes_of_one_page(
    index, ranked, mode, searched, skipped
):
    first = _indexed("b", content="first")
    second = _indexed("a", note_id=factories.OTHER_NOTE_ID, content="second")
    ranked[searched].return_value = [first, second]
    index["distinct_chapters"].return_value = {factories.MATERIAL_ID: ["1", "2"]}

    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(
            query="по смыслу",
            material_id=factories.MATERIAL_ID,
            chapter="2",
            tags_query="b a",
            mode=mode,
        ),
        params=pagination.PageParams(page_size=7),
    )

    assert result == {
        "notes": [first, second],
        "total_count": 2,
        "next_token": None,
        "chapters": {factories.MATERIAL_ID: ["1", "2"]},
        "corrected_query": None,
    }
    ranked[searched].assert_awaited_once_with(
        NotesFilter(
            query="по смыслу",
            material_id=factories.MATERIAL_ID,
            chapter="2",
            tags=frozenset({"a", "b"}),
        ),
        limit=7,
    )
    ranked[skipped].assert_not_awaited()
    index["distinct_chapters"].assert_awaited_once_with(
        NotesFilter(material_id=factories.MATERIAL_ID, tags=frozenset({"a", "b"}))
    )
    for name in ("search_page", "count", "respelled"):
        index[name].assert_not_awaited()


@pytest.mark.parametrize("mode", [schemas.SearchMode.SEMANTIC, schemas.SearchMode.HYBRID])
async def test_a_search_by_relevance_has_no_next_page(index, ranked, mode):
    with pytest.raises(database.InvalidNextTokenException, match=r"^Invalid nextToken$"):
        await listing.build_notes_search_result(
            search=schemas.SearchParams(query="q", mode=mode),
            params=pagination.PageParams(next_token="anything"),
        )

    for search in ranked.values():
        search.assert_not_awaited()


async def test_a_search_by_relevance_is_not_corrected(index, ranked):
    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(query="мыр", mode=schemas.SearchMode.SEMANTIC),
        params=pagination.PageParams(),
    )

    assert result["notes"] == []
    assert result["corrected_query"] is None
    index["respelled"].assert_not_awaited()
