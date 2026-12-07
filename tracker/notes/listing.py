import asyncio
from typing import Any
from uuid import UUID

from tracker.common import manticoresearch, pagination
from tracker.notes import db, schemas


def highlight_snippets(
    notes: list[db.Note],
    search_results: dict[UUID, manticoresearch.SearchResult],
) -> None:
    for note in notes:
        result = search_results[note.note_id]
        note.highlight(result.replace_substring, result.snippet)


async def build_notes_search_result(
    *,
    search: schemas.SearchParams,
    params: pagination.PageParams,
) -> dict[str, Any]:
    material_id = search.material_id
    requested_tags = search.requested_tags()

    search_results = None
    if query := search.query:
        search_results = await manticoresearch.search(query)
    note_ids = search_results.keys() if search_results is not None else None

    async with asyncio.TaskGroup() as tg:
        get_notes_task = tg.create_task(
            db.search_notes_page(
                material_id=material_id,
                query=query,
                tags=requested_tags,
                note_ids=note_ids,
                params=params,
            ),
        )
        get_chapters_task = tg.create_task(
            db.get_distinct_chapters(
                material_id=material_id,
                tags=requested_tags,
                note_ids=note_ids,
            ),
        )

    page = get_notes_task.result()
    if search_results is not None:
        highlight_snippets(page.items, search_results)

    return {
        "notes": page.items,
        "total_count": page.total_count,
        "next_token": page.next_token,
        "chapters": get_chapters_task.result(),
    }
