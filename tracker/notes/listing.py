import asyncio
from typing import Any
from uuid import UUID

from tracker.common import manticoresearch, pagination
from tracker.notes import db, schemas


def _to_note(note: manticoresearch.Note, *, links_count: int) -> db.Note:
    return db.Note(**note.model_dump(exclude={"sort_key"}), links_count=links_count)


async def search_notes_page(
    *,
    material_id: UUID | str | None,
    query: str | None,
    tags: set[str],
    params: pagination.PageParams,
) -> pagination.Page[db.Note]:
    request = pagination.page_request(
        params,
        default_order=pagination.Order.ASC,
        material_id=material_id,
        query=query,
        tags=tags,
    )
    filters = manticoresearch.NotesFilter(
        query=query,
        material_id=material_id,
        tags=frozenset(tags),
    )

    async with asyncio.TaskGroup() as tg:
        get_notes_task = tg.create_task(
            manticoresearch.search_page(
                filters,
                cursor=request.cursor,
                is_desc=request.order == pagination.Order.DESC,
                limit=request.page_size + 1,
            ),
        )
        count_task = tg.create_task(manticoresearch.count(filters))

    notes, next_cursor = pagination.split_items(
        get_notes_task.result(),
        request.page_size,
        cursor_of=lambda note: note.sort_key,
    )
    links_count = await manticoresearch.links_count([note.note_id for note in notes])

    return pagination.Page(
        items=[
            _to_note(note, links_count=links_count.get(note.note_id, 0)) for note in notes
        ],
        next_token=request.next_token(next_cursor),
        total_count=count_task.result(),
    )


async def build_notes_search_result(
    *,
    search: schemas.SearchParams,
    params: pagination.PageParams,
) -> dict[str, Any]:
    material_id = search.material_id
    requested_tags = search.requested_tags()

    async with asyncio.TaskGroup() as tg:
        get_notes_task = tg.create_task(
            search_notes_page(
                material_id=material_id,
                query=search.query,
                tags=requested_tags,
                params=params,
            ),
        )
        get_chapters_task = tg.create_task(
            manticoresearch.distinct_chapters(
                manticoresearch.NotesFilter(
                    query=search.query,
                    material_id=material_id,
                    tags=frozenset(requested_tags),
                ),
            ),
        )

    page = get_notes_task.result()
    return {
        "notes": page.items,
        "total_count": page.total_count,
        "next_token": page.next_token,
        "chapters": get_chapters_task.result(),
    }
