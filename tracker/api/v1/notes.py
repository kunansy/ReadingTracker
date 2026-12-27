import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from tracker.cards import db as cards_db
from tracker.common import manticoresearch
from tracker.common.errors import ALREADY_EXISTS_RESPONSES, JSON_ERROR_RESPONSES
from tracker.common.theme import DEFAULT_THEME, Theme
from tracker.materials import db as materials_db
from tracker.notes import (
    db,
    schemas,
    search as notes_search,
)
from tracker.notes.listing import build_notes_search_result


router = APIRouter(prefix="/notes", tags=["notes-api"])

MAX_AUTOCOMPLETION_LIMIT = 50
MAX_SIMILAR_NOTES = 50
MAX_POSSIBLE_LINKS = 50


@router.get(
    "/meta",
    description="Dictionaries the notes pages need whatever the search is",
)
async def get_notes_meta(material_id: UUID | None = None) -> schemas.GetNotesMetaResponse:
    async with asyncio.TaskGroup() as tg:
        get_titles_task = tg.create_task(db.get_material_titles())
        get_tags_task = tg.create_task(db.get_sorted_tags(material_id=material_id))
        get_material_types_task = tg.create_task(db.get_material_types())
        get_material_notes_task = tg.create_task(db.get_all_notes_count())

    titles = get_titles_task.result()
    tags = get_tags_task.result()
    material_types = get_material_types_task.result()
    material_notes = get_material_notes_task.result()

    return schemas.GetNotesMetaResponse(
        titles=titles,
        tags=tags,
        material_types=material_types,
        material_notes=material_notes,
    )


@router.get("/graph")
async def notes_graph_json(
    material_id: UUID | None = None,
    theme: Theme = DEFAULT_THEME,
) -> schemas.GetNotesGraphResponse:
    get_material_notes_task = None
    async with asyncio.TaskGroup() as tg:
        get_notes_task = tg.create_task(db.get_notes())
        get_titles_task = tg.create_task(db.get_material_titles())
        if material_id:
            get_material_notes_task = tg.create_task(
                db.get_notes(material_id=material_id),
            )

    notes = get_notes_task.result()
    titles = get_titles_task.result()

    if material_id and get_material_notes_task:
        notes_dict = {note.note_id: note for note in notes}
        material_notes = {note.note_id for note in get_material_notes_task.result()}
        graph = db.create_material_graph(
            material_id=material_id,
            material_notes=material_notes,
            notes=notes_dict,
            highlight_color=db.GRAPH_PALETTES[theme].highlight,
        )
    else:
        graph = db.link_all_notes(notes)

    iframe_srcdoc = db.create_graphic(graph, theme=theme, height="80vh")
    return schemas.GetNotesGraphResponse(
        iframe_srcdoc=iframe_srcdoc,
        titles=titles,
        material_id=material_id,
    )


@router.get("/search")
async def notes_search_json(
    search: Annotated[schemas.SearchParams, Query()],
) -> schemas.SearchNotesResponse:
    if search.mode != schemas.SearchMode.FULLTEXT and not search.query:
        raise HTTPException(
            status_code=400,
            detail=f"The {search.mode} search needs a query",
        )

    if search.chapter is not None and search.material_id is None:
        raise HTTPException(
            status_code=400,
            detail="The search by chapter needs a material",
        )

    result = await build_notes_search_result(search)
    cards_counts = await cards_db.get_notes_cards_count(
        note_ids=[hit.note.note_id for hit in result.notes],
    )
    notes = [
        _search_item(hit, cards_count=cards_counts.get(hit.note.note_id, 0))
        for hit in result.notes
    ]

    return schemas.SearchNotesResponse(
        notes=notes,
        total_count=result.total_count,
        next_token=result.next_token,
        chapters=result.chapters,
        corrected_query=result.corrected_query,
    )


def _search_item(
    hit: manticoresearch.NoteHit,
    *,
    cards_count: int,
) -> schemas.SearchNotesItem:
    note = hit.note
    matched_words = list(hit.matched_words)
    return schemas.SearchNotesItem(
        note_id=note.note_id,
        material_id=note.material_id,
        title=note.title,
        content=note.content,
        matched_words=matched_words,
        tags=note.tags,
        link_id=note.link_id,
        chapter=note.chapter,
        chapter_int=note.chapter_int,
        page=note.page,
        links_count=note.links_count,
        cards_count=cards_count,
    )


async def _check_note_refs(*, material_id: UUID, link_id: UUID | None) -> None:
    link_lookup = [db.get_note(note_id=link_id)] if link_id else []
    await asyncio.gather(materials_db.get_material(material_id=material_id), *link_lookup)


@router.post(
    "/add",
    status_code=201,
    responses=ALREADY_EXISTS_RESPONSES,
)
async def add_note(note: schemas.AddNoteRequest) -> schemas.AddNoteResponse:
    await _check_note_refs(material_id=note.material_id, link_id=note.link_id)

    note_id = await db.insert_note(
        material_id=note.material_id,
        link_id=note.link_id,
        title=note.title,
        content=note.content,
        chapter=note.chapter,
        page=note.page,
        tags=note.tags,
    )
    await notes_search.sync_notes(note_id, note.link_id)
    return schemas.AddNoteResponse(note_id=note_id)


@router.patch("/{note_id}", status_code=204)
async def update_note(note_id: UUID, body: schemas.UpdateNoteRequest) -> None:
    current, _ = await asyncio.gather(
        db.get_note(note_id=note_id),
        _check_note_refs(material_id=body.material_id, link_id=body.link_id),
    )
    if body.link_id and await db.is_link_cyclic(note_id=note_id, link_id=body.link_id):
        raise HTTPException(status_code=400, detail="Link would create a cycle")

    await db.update_note(
        note_id=note_id,
        material_id=body.material_id,
        link_id=body.link_id,
        title=body.title,
        content=body.content,
        chapter=body.chapter,
        page=body.page,
        tags=body.tags,
    )
    await notes_search.sync_notes(note_id, body.link_id, current.link_id)


@router.get("/autocompletion")
async def get_autocompletion(
    query: str,
    limit: Annotated[int, Query(ge=1, le=MAX_AUTOCOMPLETION_LIMIT)] = 10,
) -> schemas.AutocompletionResponse:
    autocompletions = await manticoresearch.autocompletion(query=query, limit=limit)

    return schemas.AutocompletionResponse(autocompletions=autocompletions)


@router.get("/tags")
async def get_note_tags(material_id: UUID | None = None) -> schemas.NoteTagsResponse:
    tags = await db.get_sorted_tags(material_id=material_id)

    return schemas.NoteTagsResponse(tags=tags)


@router.get(
    "/possible-links",
    description=(
        "The notes sharing tags with the note, the most shared tags first; "
        "the note it links to is left out"
    ),
)
async def list_possible_note_links(
    note_id: UUID,
    limit: Annotated[int, Query(ge=1, le=MAX_POSSIBLE_LINKS)] = 20,
) -> schemas.ListPossibleNoteLinksResponse:
    note = await db.get_note(note_id=note_id)
    exclude_ids = {note_id}
    if note.link_id:
        exclude_ids.add(note.link_id)

    possible_links = await db.get_possible_links(
        note_tags=set(note.tags),
        exclude_ids=exclude_ids,
        limit=limit,
    )

    items = [
        schemas.ListPossibleLinksItem.model_validate(link, from_attributes=True)
        for link in possible_links
    ]

    return schemas.ListPossibleNoteLinksResponse(items=items)


@router.get(
    "/similar",
    description=(
        "The notes closest to the note by meaning, the closest first; "
        "the note it links to is left out"
    ),
)
async def list_similar_notes(
    note_id: UUID,
    limit: Annotated[int, Query(ge=1, le=MAX_SIMILAR_NOTES)] = 10,
) -> schemas.ListSimilarNotesResponse:
    note = await db.get_note(note_id=note_id)
    skip_ids = []
    if note.link_id:
        skip_ids.append(note.link_id)

    similar = await manticoresearch.similar(note_id, limit=limit, skip_ids=skip_ids)

    items = [
        schemas.ListSimilarNotesItem.model_validate(item, from_attributes=True)
        for item in similar
    ]

    return schemas.ListSimilarNotesResponse(items=items)


@router.get(
    "/links-network",
    response_class=HTMLResponse,
    responses=JSON_ERROR_RESPONSES,
)
async def get_note_links_network(
    note_id: UUID,
    theme: Theme = DEFAULT_THEME,
) -> HTMLResponse:
    await db.get_note(note_id=note_id)
    # TODO: try to refactor without full listing
    notes = {note.note_id: note for note in await db.get_notes()}
    graph = db.link_notes(
        note_id=note_id,
        notes=notes,
        color=db.GRAPH_PALETTES[theme].highlight,
    )
    page = db.create_graphic(graph, theme=theme)
    return HTMLResponse(page)


@router.get("/links")
async def get_note_links(
    params: Annotated[schemas.GetNoteLinksParams, Query()],
) -> schemas.GetNoteLinksResponse:
    note = await db.get_note(note_id=params.note_id)

    get_link_to_task = None
    async with asyncio.TaskGroup() as tg:
        get_links_from_task = tg.create_task(
            db.get_links_from_page(note_id=params.note_id, params=params),
        )
        if note.link_id:
            get_link_to_task = tg.create_task(db.get_note(note_id=note.link_id))

    page = get_links_from_task.result()
    links_from = [
        schemas.GetNoteLinksItem.model_validate(link, from_attributes=True)
        for link in page.items
    ]
    link_to = None
    if get_link_to_task:
        link_to = schemas.GetNoteLinksItem.model_validate(
            get_link_to_task.result(),
            from_attributes=True,
        )

    return schemas.GetNoteLinksResponse(
        links_from=links_from,
        link_to=link_to,
        next_token=page.next_token,
        total_count=page.total_count,
    )


@router.get(
    "/{note_id}",
    description="The note, a deleted one included: is_deleted tells them apart",
)
async def get_note(note_id: UUID) -> schemas.GetNoteResponse:
    async with asyncio.TaskGroup() as tg:
        get_note_task = tg.create_task(db.get_note_or_deleted(note_id=note_id))
        get_cards_count_task = tg.create_task(cards_db.get_cards_count(note_id=note_id))

    note = get_note_task.result()
    cards_count = get_cards_count_task.result()
    item = schemas.NoteJson(
        note_id=note.note_id,
        link_id=note.link_id,
        material_id=note.material_id,
        title=note.title,
        content=note.content,
        added_at=note.added_at,
        chapter=note.chapter,
        page=note.page,
        tags=note.tags,
        is_deleted=note.is_deleted,
        note_number=note.note_number,
        links_count=note.links_count,
        cards_count=cards_count,
    )
    return schemas.GetNoteResponse(note=item)


@router.delete("/{note_id}", status_code=204)
async def delete_note(note_id: UUID) -> None:
    if links_count := await db.count_links_to(note_id=note_id):
        raise HTTPException(
            status_code=409,
            detail=f"Note is linked from {links_count} notes",
        )

    note = await db.delete_note(note_id=note_id)
    await notes_search.sync_notes(note.note_id, note.link_id)


@router.post("/{note_id}/restore", status_code=204)
async def restore_note(note_id: UUID) -> None:
    note = await db.restore_note(note_id=note_id)
    await notes_search.sync_notes(note.note_id, note.link_id)
