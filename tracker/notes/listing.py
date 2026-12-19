import asyncio
from typing import Any

from tracker.common import manticoresearch, pagination
from tracker.notes import schemas


async def search_notes_page(
    *,
    filters: manticoresearch.NotesFilter,
    params: pagination.PageParams,
) -> pagination.Page[manticoresearch.NoteHit]:
    request = pagination.page_request(
        params,
        default_order=pagination.Order.ASC,
        material_id=filters.material_id,
        query=filters.query,
        tags=filters.tags,
    )

    async with asyncio.TaskGroup() as tg:
        get_hits_task = tg.create_task(
            manticoresearch.search_page(
                filters,
                cursor=request.cursor,
                is_desc=request.order == pagination.Order.DESC,
                limit=request.page_size + 1,
            ),
        )
        count_task = tg.create_task(manticoresearch.count(filters))

    hits, next_cursor = pagination.split_items(
        get_hits_task.result(),
        request.page_size,
        cursor_of=lambda hit: hit.note.sort_key,
    )

    return pagination.Page(
        items=list(hits),
        next_token=request.next_token(next_cursor),
        total_count=count_task.result(),
    )


async def build_notes_search_result(
    *,
    search: schemas.SearchParams,
    params: pagination.PageParams,
) -> dict[str, Any]:
    filters = manticoresearch.NotesFilter(
        query=search.query,
        material_id=search.material_id,
        tags=frozenset(search.requested_tags()),
    )

    async with asyncio.TaskGroup() as tg:
        get_hits_task = tg.create_task(search_notes_page(filters=filters, params=params))
        get_chapters_task = tg.create_task(manticoresearch.distinct_chapters(filters))

    page = get_hits_task.result()
    return {
        "notes": page.items,
        "total_count": page.total_count,
        "next_token": page.next_token,
        "chapters": get_chapters_task.result(),
    }
