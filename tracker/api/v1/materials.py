import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query

from tracker.api.clock import Today
from tracker.common import database
from tracker.common.errors import ALREADY_EXISTS_RESPONSES
from tracker.common.logger import logger
from tracker.common.pagination import PageParams
from tracker.materials import db, links, rereads, schemas
from tracker.models import enums
lazy from tracker.reading_log import db as logs_db


router = APIRouter(prefix="/materials", tags=["materials-api"])


@router.get("/queue")
async def list_materials_queue(
    search: Annotated[schemas.MaterialSearchParams, Query()],
    today: Today,
) -> schemas.ListMaterialsQueueResponse:
    page = await db.get_queue_page(
        material_type=search.material_type,
        tags=search.requested_tags(),
        title_query=search.title_query,
        author=search.author,
        today=today,
        params=search,
    )

    return schemas.ListMaterialsQueueResponse.model_validate(page, from_attributes=True)


@router.get("/reading")
async def list_reading_materials(
    params: Annotated[PageParams, Query()],
) -> schemas.ListReadingMaterialsResponse:
    page = await db.get_reading_page(params=params)
    return schemas.ListReadingMaterialsResponse.model_validate(page, from_attributes=True)


@router.get(
    "/reading/progress",
    description="Progress of every material being read now",
)
async def list_reading_progress() -> schemas.ListReadingProgressResponse:
    progress = await db.list_reading_progress()
    items = [
        schemas.ReadingProgressItem.model_validate(item, from_attributes=True)
        for item in progress
    ]
    return schemas.ListReadingProgressResponse(items=items)


@router.get("/completed")
async def list_completed_materials(
    search: Annotated[schemas.SearchParams, Query()],
) -> schemas.ListCompletedMaterialsResponse:
    page = await db.get_completed_page(
        material_type=search.material_type,
        is_outlined=search.is_outlined,
        tags=search.requested_tags(),
        title_query=search.title_query,
        author=search.author,
        params=search,
    )

    return schemas.ListCompletedMaterialsResponse.model_validate(
        page,
        from_attributes=True,
    )


@router.get("/repeat")
async def list_repeating_queue(
    params: Annotated[schemas.RepeatingQueueParams, Query()],
) -> schemas.ListRepeatingQueueResponse:
    page = await db.get_repeating_queue_page(
        is_outlined=params.only_outlined,
        params=params,
    )
    repeating_queue = [
        schemas.RepeatingQueueItem.model_validate(item, from_attributes=True)
        for item in page.items
    ]

    return schemas.ListRepeatingQueueResponse(
        repeating_queue=repeating_queue,
        next_token=page.next_token,
        total_count=page.total_count,
    )


@router.get(
    "/rereading",
    description="Completed materials being read once more",
)
async def list_rereading_materials(
    params: Annotated[PageParams, Query()],
) -> schemas.ListRereadingMaterialsResponse:
    page = await db.get_rereading_page(params=params)
    return schemas.ListRereadingMaterialsResponse.model_validate(
        page,
        from_attributes=True,
    )


@router.get("/authors")
async def get_authors() -> schemas.GetAuthorsResponse:
    authors = await db.get_authors()

    return schemas.GetAuthorsResponse(authors=authors)


@router.get("/tags")
async def get_tags() -> schemas.GetMaterialTagsResponse:
    tags = await db.get_material_tags()

    return schemas.GetMaterialTagsResponse(tags=tags)


@router.get(
    "/titles",
    description="List materials titles",
)
async def list_titles(
    material_ids: Annotated[
        list[UUID] | None,
        Query(
            max_length=schemas.MAX_TITLES_MATERIAL_IDS,
            description="Only these materials; every material when omitted",
        ),
    ] = None,
) -> schemas.ListMaterialTitlesResponse:
    items = await db.get_titles(material_ids=material_ids)
    return schemas.ListMaterialTitlesResponse(items=items)


@router.get(
    "/read-titles",
    description="List all started materials titles",
)
async def list_read_materials_titles() -> schemas.ListMaterialTitlesResponse:
    items = await db.get_read_material_titles()
    return schemas.ListMaterialTitlesResponse(items=items)


@router.get(
    "/reading-titles",
    description="List titles of materials reading now",
)
async def list_reading_materials_titles() -> schemas.ListMaterialTitlesResponse:
    items = await db.get_reading_material_titles()
    return schemas.ListMaterialTitlesResponse(items=items)


@router.get(
    "/rereading-titles",
    description="List titles of completed materials being read once more",
)
async def list_rereading_materials_titles() -> schemas.ListMaterialTitlesResponse:
    items = await db.get_rereading_material_titles()
    return schemas.ListMaterialTitlesResponse(items=items)


@router.get(
    "/with-cards-titles",
    description="List titles of materials with cards",
)
async def list_materials_with_cards() -> schemas.ListMaterialTitlesResponse:
    items = await db.list_material_titles_with_cards()
    return schemas.ListMaterialTitlesResponse(items=items)


@router.post("/parse/habr")
async def parse_habr(payload: schemas.ParseLinkRequest) -> schemas.ParsedMaterialResponse:
    link = payload.link
    if link.host not in links.HABR_HOSTS:
        raise HTTPException(detail="Invalid habr url", status_code=400)

    page_url = links.habr_page_url(link)
    html = await db.get_html(page_url)
    try:
        article_info = db.parse_habr(html)
    except ValueError as e:
        logger.error("Failed to parse habr, link=%s, e=%r", link, e)
        raise HTTPException(detail=str(e), status_code=400) from None

    return schemas.ParsedMaterialResponse(
        title=article_info.title,
        authors=article_info.authors,
        type=enums.MaterialTypesEnum.article,
        link=link,
        duration=None,
    )


@router.post("/parse/youtube")
async def parse_youtube(
    payload: schemas.ParseLinkRequest,
) -> schemas.ParsedMaterialResponse:
    link = payload.link
    host = link.host
    if host in links.YOUTUBE_WATCH_HOSTS:
        if not (video_id := dict(link.query_params()).get("v")):
            raise HTTPException(detail="Invalid YouTube url", status_code=400)
    elif host in links.YOUTUBE_SHORT_HOSTS:
        video_id = (link.path or "").replace("/", "")
    else:
        raise HTTPException(detail="Invalid YouTube url", status_code=400)

    try:
        video_info = await db.parse_youtube(video_id)
    except ValueError as e:
        logger.error("Failed to parse YouTube, link=%s, e=%r", link, e)
        raise HTTPException(detail=str(e), status_code=400) from None

    video_link = links.youtube_link(video_id)
    return schemas.ParsedMaterialResponse(
        title=video_info.title,
        authors=video_info.authors,
        duration=video_info.duration,
        type=enums.MaterialTypesEnum.lecture,
        link=video_link,
    )


@router.post(
    "/",
    status_code=201,
    responses=ALREADY_EXISTS_RESPONSES,
)
async def create_material(
    material: schemas.CreateMaterialRequest,
) -> schemas.CreateMaterialResponse:
    material_id = await db.insert_material(
        title=material.title,
        authors=material.authors,
        pages=material.pages,
        material_type=material.material_type,
        tags=material.tags,
        link=links.canonical_link(material.link),
    )

    return schemas.CreateMaterialResponse(material_id=material_id)


@router.get("/{material_id}")
async def get_material(material_id: UUID) -> schemas.GetMaterialResponse:
    material = await db.get_material(material_id=material_id)
    item = schemas.GetMaterialItem.model_validate(material, from_attributes=True)

    return schemas.GetMaterialResponse(material=item)


@router.get(
    "/{material_id}/analytics",
    description="Statistics of a material being read or completed",
)
async def get_material_analytics(
    material_id: UUID,
    today: Today,
) -> schemas.GetMaterialAnalyticsResponse:
    stat = await db.get_material_statistics(material_id=material_id, today=today)
    statistics = schemas.MaterialStatistics.model_validate(stat, from_attributes=True)
    return schemas.GetMaterialAnalyticsResponse(statistics=statistics)


@router.patch("/{material_id}", status_code=204)
async def update_material(material_id: UUID, body: schemas.UpdateMaterialRequest) -> None:
    if material_id != body.material_id:
        raise HTTPException(status_code=400, detail="material_id mismatch")

    await db.update_material(
        material_id=body.material_id,
        title=body.title,
        authors=body.authors,
        pages=body.pages,
        material_type=body.material_type,
        tags=body.tags,
        link=links.canonical_link(body.link),
    )


@router.post("/{material_id}/start", status_code=204)
async def start_material(
    material_id: UUID,
    body: Annotated[schemas.StartMaterialRequest, Body()],
    today: Today,
) -> None:
    material = await db.get_material(material_id=material_id)
    if material.started_at is not None:
        raise HTTPException(status_code=400, detail="Material is already started")
    if body.started_at and body.started_at > today:
        raise HTTPException(
            status_code=400,
            detail="Start date must not be in the future",
        )

    await db.start_material(material_id=material_id, started_at=body.started_at)


@router.post("/{material_id}/complete", status_code=204)
async def complete_material(
    material_id: UUID,
    body: Annotated[schemas.CompleteMaterialRequest, Body()],
) -> None:
    try:
        await db.is_completion_request_valid(
            material_id=material_id,
            completed_at=body.completed_at,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    await db.complete_material(
        material_id=material_id,
        completed_at=body.completed_at,
        is_outlined=body.is_outlined,
    )


@router.post("/{material_id}/outline", status_code=204)
async def outline_material(material_id: UUID) -> None:
    await db.outline_material(material_id=material_id)


@router.post("/{material_id}/repeat", status_code=204)
async def repeat_material(material_id: UUID) -> None:
    await db.get_material(material_id=material_id)
    await db.repeat_material(material_id=material_id)


@router.post(
    "/{material_id}/rereads",
    status_code=201,
    description="Start reading a completed material once more",
)
async def start_reread(
    material_id: UUID,
    body: Annotated[schemas.StartRereadRequest, Body()],
    today: Today,
) -> schemas.StartRereadResponse:
    material, material_rereads = await asyncio.gather(
        db.get_material(material_id=material_id),
        db.list_rereads(material_id=material_id),
    )

    started_at = body.started_at or today
    material_completed_at = None
    if material.completed_at is not None:
        material_completed_at = material.completed_at.date()
    has_open_reread = db.find_open_reread(material_rereads) is not None
    last_reread_completed_at = db.get_last_reread_completion(material_rereads)
    try:
        rereads.check_start(
            material_completed_at=material_completed_at,
            has_open_reread=has_open_reread,
            last_reread_completed_at=last_reread_completed_at,
            started_at=started_at,
            today=today,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None

    try:
        reread_id = await db.start_reread(material_id=material_id, started_at=started_at)
    except database.AlreadyExistsException:
        # a reread opened since the check above: `uix_rereads_open` refused this one
        raise HTTPException(
            status_code=409,
            detail="Material already has an open reread",
        ) from None
    return schemas.StartRereadResponse(reread_id=reread_id)


@router.post(
    "/{material_id}/rereads/complete",
    description=(
        "Complete the open reread read to the end; one without records is deleted, "
        "and one read partly or over the material pages is refused"
    ),
)
async def complete_reread(
    material_id: UUID,
    body: Annotated[schemas.CompleteRereadRequest, Body()],
    today: Today,
) -> schemas.CompleteRereadResponse:
    reread = await db.get_open_reread(material_id=material_id)
    if reread is None:
        raise HTTPException(status_code=409, detail="Material has no open reread")

    material, records = await asyncio.gather(
        db.get_material(material_id=material_id),
        logs_db.list_reread_records(reread_id=reread.reread_id),
    )
    completed_at = body.completed_at or today
    last_record_date = max((record.date for record in records), default=None)
    pages_read = sum(record.count for record in records)
    try:
        rereads.check_completion(
            last_record_date=last_record_date,
            pages=material.pages,
            pages_read=pages_read,
            completed_at=completed_at,
            today=today,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None

    if not records:
        await db.delete_open_reread(reread_id=reread.reread_id)
        return schemas.CompleteRereadResponse(is_deleted=True, completed_at=None)

    await db.complete_reread(reread_id=reread.reread_id, completed_at=completed_at)
    return schemas.CompleteRereadResponse(is_deleted=False, completed_at=completed_at)


@router.get(
    "/{material_id}/completion-info",
    description="Pages read in the first reading, or in the reread while one is open",
)
async def get_material_completion_info(
    material_id: UUID,
) -> schemas.GetMaterialCompletionInfoResponse:
    material, reread = await asyncio.gather(
        db.get_material(material_id=material_id),
        db.get_open_reread(material_id=material_id),
    )
    reread_id = None
    if reread is None:
        reading_logs = await logs_db.list_first_reading_records(material_id=material_id)
    else:
        reread_id = reread.reread_id
        reading_logs = await logs_db.list_reread_records(reread_id=reread_id)
    pages_read = sum(record.count for record in reading_logs)
    read_days = len(reading_logs)

    return schemas.GetMaterialCompletionInfoResponse(
        material_pages=material.pages,
        material_type=material.material_type,
        pages_read=pages_read,
        read_days=read_days,
        reread_id=reread_id,
    )
