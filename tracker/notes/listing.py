import asyncio
import dataclasses
from collections.abc import Coroutine
from typing import Any

from tracker.common import manticoresearch, pagination
from tracker.notes import schemas


async def search_notes_page(
    *,
    filters: manticoresearch.NotesFilter,
    params: pagination.PageParams,
) -> pagination.Page[manticoresearch.NoteHit]:
    return await _page(asked=filters, searched=filters, params=params)


async def search_corrected_notes_page(
    *,
    asked: manticoresearch.NotesFilter,
    corrected: manticoresearch.NotesFilter,
    params: pagination.PageParams,
) -> pagination.Page[manticoresearch.NoteHit]:
    """Get a page of the `corrected` notes; its token belongs to the `asked` filters."""
    return await _page(asked=asked, searched=corrected, params=params)


async def _page(
    *,
    asked: manticoresearch.NotesFilter,
    searched: manticoresearch.NotesFilter,
    params: pagination.PageParams,
) -> pagination.Page[manticoresearch.NoteHit]:
    request = pagination.page_request(
        params,
        default_order=pagination.Order.ASC,
        material_id=asked.material_id,
        query=asked.query,
        tags=asked.tags,
    )

    count_task = None
    async with asyncio.TaskGroup() as tg:
        search_task = tg.create_task(
            manticoresearch.search_page(
                searched,
                cursor=request.cursor,
                is_desc=request.order == pagination.Order.DESC,
                limit=request.page_size + 1,
            ),
        )
        # The first page counts its matches itself: only a later page needs the query.
        if request.cursor is not None:
            count_task = tg.create_task(manticoresearch.count(searched))

    found = search_task.result()
    hits, next_cursor = pagination.split_items(
        found.hits,
        request.page_size,
        cursor_of=lambda hit: hit.note.sort_key,
    )

    return pagination.Page(
        items=list(hits),
        next_token=request.next_token(next_cursor),
        total_count=await _total_count(searched, found, count_task),
    )


async def _total_count(
    filters: manticoresearch.NotesFilter,
    found: manticoresearch.SearchPage,
    count_task: asyncio.Task[int] | None,
) -> int:
    if count_task is not None:
        return count_task.result()
    if found.total_found is not None:
        return found.total_found
    return await manticoresearch.count(filters)


async def _corrected(
    filters: manticoresearch.NotesFilter,
) -> manticoresearch.NotesFilter | None:
    """Get the filters with the respelled query when it finds a note."""
    if not filters.query:
        return None

    query = await manticoresearch.respelled(filters.query)
    if not query:
        return None

    candidate = dataclasses.replace(filters, query=query)
    try:
        if not await manticoresearch.count(candidate):
            return None
    except manticoresearch.InvalidQueryException:
        return None

    return candidate


async def _with_chapters(
    page: Coroutine[Any, Any, pagination.Page[manticoresearch.NoteHit]],
    searched: manticoresearch.NotesFilter,
) -> dict[str, Any]:
    async with asyncio.TaskGroup() as tg:
        get_page_task = tg.create_task(page)
        get_chapters_task = tg.create_task(manticoresearch.distinct_chapters(searched))

    found = get_page_task.result()
    return {
        "notes": found.items,
        "total_count": found.total_count,
        "next_token": found.next_token,
        "chapters": get_chapters_task.result(),
    }


async def build_notes_search_result(
    *,
    search: schemas.SearchParams,
    params: pagination.PageParams,
) -> dict[str, Any]:
    """Search the notes; a query that finds nothing is searched as its correction."""
    filters = manticoresearch.NotesFilter(
        query=search.query,
        material_id=search.material_id,
        tags=frozenset(search.requested_tags()),
    )

    result = await _with_chapters(
        search_notes_page(filters=filters, params=params),
        filters,
    )
    if result["total_count"]:
        return {**result, "corrected_query": None}

    corrected = await _corrected(filters)
    if corrected is None:
        return {**result, "corrected_query": None}

    result = await _with_chapters(
        search_corrected_notes_page(
            asked=filters,
            corrected=corrected,
            params=params,
        ),
        corrected,
    )
    return {**result, "corrected_query": corrected.query}
