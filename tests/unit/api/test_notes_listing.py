import base64
import datetime
import json
from typing import Any

import pytest

from tests.unit.api import factories
from tracker.common import database, manticoresearch, pagination
from tracker.common.manticoresearch import NotesFilter
from tracker.notes import listing, schemas


ADDED_AT = datetime.datetime(2026, 1, 2, 3, 4, 5)


def _indexed(sort_key: str, **fields: Any) -> manticoresearch.Note:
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
        "is_deleted": False,
        "note_number": 7,
        "sort_key": sort_key,
    }
    return manticoresearch.Note(**{**values, **fields})


def decode_token(token: str | None) -> dict[str, Any]:
    assert token is not None
    return json.loads(base64.urlsafe_b64decode(token.partition(".")[0]))


@pytest.fixture
def index(mocker):
    values = {"search_page": [], "count": 0, "distinct_chapters": {}, "links_count": {}}
    return {
        name: mocker.patch.object(
            manticoresearch, name, mocker.AsyncMock(return_value=value)
        )
        for name, value in values.items()
    }


async def _page(**kwargs: Any) -> pagination.Page:
    arguments = {"material_id": None, "query": None, "tags": set(), **kwargs}
    arguments.setdefault("params", pagination.PageParams())
    return await listing.search_notes_page(**arguments)


async def test_search_notes_page_reads_one_row_more_than_the_page(index):
    await _page(params=pagination.PageParams(page_size=3))

    index["search_page"].assert_awaited_once_with(
        NotesFilter(),
        cursor=None,
        is_desc=False,
        limit=4,
    )
    index["count"].assert_awaited_once_with(NotesFilter())


async def test_search_notes_page_passes_the_filters_and_the_order(index):
    await _page(
        material_id=factories.MATERIAL_ID,
        query="war",
        tags={"b", "a"},
        params=pagination.PageParams(order=pagination.Order.DESC),
    )

    filters = NotesFilter(
        query="war", material_id=factories.MATERIAL_ID, tags=frozenset({"a", "b"})
    )
    index["search_page"].assert_awaited_once_with(
        filters,
        cursor=None,
        is_desc=True,
        limit=pagination.DEFAULT_PAGE_SIZE + 1,
    )
    index["count"].assert_awaited_once_with(filters)


async def test_search_notes_page_that_fits_has_no_token(index):
    index["search_page"].return_value = [_indexed("a"), _indexed("b")]
    index["count"].return_value = 2

    page = await _page(params=pagination.PageParams(page_size=2))

    assert len(page.items) == 2
    assert page.next_token is None
    assert page.total_count == 2


async def test_search_notes_page_token_anchors_on_the_extra_row(index):
    index["search_page"].return_value = [_indexed("a"), _indexed("b"), _indexed("c")]
    index["count"].return_value = 22
    params = pagination.PageParams(page_size=2)

    page = await _page(query="war", params=params)

    assert len(page.items) == 2
    assert page.total_count == 22
    assert decode_token(page.next_token) == {
        "v": 1,
        "params": {
            "order": "asc",
            "max_items": "2",
            "material_id": "",
            "query": "war",
            "tags": "",
        },
        "continue_from": {"cursor": "c"},
    }


async def test_search_notes_page_continues_from_the_cursor_of_the_token(index):
    index["search_page"].return_value = [_indexed("a"), _indexed("b")]
    first = await _page(params=pagination.PageParams(page_size=1))

    await _page(params=pagination.PageParams(page_size=1, next_token=first.next_token))

    assert index["search_page"].await_args.kwargs["cursor"] == "b"


async def test_search_notes_page_rejects_a_token_of_another_search(index):
    index["search_page"].return_value = [_indexed("a"), _indexed("b")]
    first = await _page(params=pagination.PageParams(page_size=1))
    for mock in index.values():
        mock.reset_mock()

    with pytest.raises(database.InvalidNextTokenException, match="^Invalid nextToken$"):
        await _page(
            query="other",
            params=pagination.PageParams(page_size=1, next_token=first.next_token),
        )

    for mock in index.values():
        mock.assert_not_awaited()


async def test_search_notes_page_maps_the_notes_with_their_links_count(index):
    linked = _indexed("a", title="Заголовок", link_id=factories.OTHER_NOTE_ID)
    plain = _indexed("b", note_id=factories.OTHER_NOTE_ID, content="**war**")
    index["search_page"].return_value = [linked, plain]
    index["links_count"].return_value = {factories.OTHER_NOTE_ID: 2}

    page = await _page()

    assert page.items == [
        factories.note(
            title="Заголовок", link_id=factories.OTHER_NOTE_ID, links_count=0
        ),
        factories.note(
            note_id=factories.OTHER_NOTE_ID, content="**war**", links_count=2
        ),
    ]
    index["links_count"].assert_awaited_once_with(
        [factories.NOTE_ID, factories.OTHER_NOTE_ID]
    )


async def test_search_notes_page_does_not_count_the_links_of_the_extra_row(index):
    index["search_page"].return_value = [
        _indexed("a"),
        _indexed("b", note_id=factories.OTHER_NOTE_ID),
    ]

    await _page(params=pagination.PageParams(page_size=1))

    index["links_count"].assert_awaited_once_with([factories.NOTE_ID])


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
    }
    search_notes_page.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        query="war",
        tags={"a", "b"},
        params=params,
    )
    index["distinct_chapters"].assert_awaited_once_with(
        NotesFilter(
            query="war", material_id=factories.MATERIAL_ID, tags=frozenset({"a", "b"})
        )
    )


@pytest.mark.parametrize("query", [None, ""], ids=["none", "empty"])
async def test_build_notes_search_result_without_a_query(index, query):
    result = await listing.build_notes_search_result(
        search=schemas.SearchParams(query=query), params=pagination.PageParams()
    )

    assert result == {"notes": [], "total_count": 0, "next_token": None, "chapters": {}}
    index["search_page"].assert_awaited_once_with(
        NotesFilter(query=query),
        cursor=None,
        is_desc=False,
        limit=pagination.DEFAULT_PAGE_SIZE + 1,
    )


async def test_build_notes_search_result_fails_when_the_search_engine_fails(index):
    index["search_page"].side_effect = manticoresearch.ManticoreException("down")

    with pytest.raises(ExceptionGroup) as exc_info:
        await listing.build_notes_search_result(
            search=schemas.SearchParams(query="war"), params=pagination.PageParams()
        )

    assert exc_info.group_contains(manticoresearch.ManticoreException, match="down")
