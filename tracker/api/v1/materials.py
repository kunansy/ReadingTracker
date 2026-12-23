import asyncio
import datetime as dt
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from tracker.common import database
from tracker.common.logger import logger
from tracker.common.pagination import PageParams
from tracker.materials import db, links, schemas
from tracker.models import enums
lazy from tracker.reading_log import db as logs_db


router = APIRouter(prefix="/materials", tags=["materials-api"])


@router.get("/queue", response_model=schemas.ListMaterialsQueueResponse)
async def list_materials_queue(
    search: Annotated[schemas.MaterialSearchParams, Depends()],
    params: Annotated[PageParams, Depends()],
    today: Annotated[dt.date, Depends(database.utc_today)],
    start_date: dt.date | None = None,
):
    if search.has_filters():
        return await _search_materials_queue(search, params)

    async with asyncio.TaskGroup() as tg:
        estimates_task = tg.create_task(
            db.estimate_page(
                start_date=start_date or today,
                requested_start_date=start_date,
                params=params,
            ),
        )
        mean_task = tg.create_task(db.get_means())

    page = estimates_task.result()
    return {
        "estimates": page.items,
        "mean": mean_task.result(),
        "next_token": page.next_token,
        "total_count": page.total_count,
    }


async def _search_materials_queue(
    search: schemas.MaterialSearchParams,
    params: PageParams,
) -> dict[str, object]:
    async with asyncio.TaskGroup() as tg:
        page_task = tg.create_task(
            db.queue_page(
                material_type=search.get_material_type(),
                tags=search.requested_tags(),
                title_query=search.get_title_query(),
                author=search.get_author(),
                params=params,
            ),
        )
        mean_task = tg.create_task(db.get_means())

    page = page_task.result()
    return {
        "estimates": [{"material": material} for material in page.items],
        "mean": mean_task.result(),
        "next_token": page.next_token,
        "total_count": page.total_count,
        "title_match": page.title_match,
    }


@router.get("/reading", response_model=schemas.ListReadingMaterialsResponse)
async def list_reading_materials(params: Annotated[PageParams, Depends()]):
    page = await db.reading_statistics_page(params=params)
    return {
        "statistics": page.items,
        "next_token": page.next_token,
        "total_count": page.total_count,
    }


@router.get("/completed", response_model=schemas.ListCompletedMaterialsResponse)
async def list_completed_materials(
    search: Annotated[schemas.SearchParams, Depends()],
    params: Annotated[PageParams, Depends()],
):
    page = await db.completed_statistics_page(
        material_type=search.get_material_type(),
        is_outlined=search.is_outlined,
        tags=search.requested_tags(),
        title_query=search.get_title_query(),
        author=search.get_author(),
        params=params,
    )

    return {
        "statistics": page.items,
        "next_token": page.next_token,
        "total_count": page.total_count,
        "title_match": page.title_match,
    }


@router.get(
    "/completed/{material_id}",
    response_model=schemas.GetCompletedMaterialResponse,
)
async def get_completed_material(material_id: UUID):
    statistics = await db.get_completed_statistics(material_id=material_id)

    return {
        "statistics": statistics,
    }


@router.get("/repeat", response_model=schemas.ListRepeatingQueueResponse)
async def list_repeating_queue(
    params: Annotated[PageParams, Depends()],
    *,
    only_outlined: bool = False,
):
    page = await db.get_repeating_queue_page(is_outlined=only_outlined, params=params)

    return {
        "repeating_queue": page.items,
        "next_token": page.next_token,
        "total_count": page.total_count,
    }


@router.get("/authors", response_model=schemas.GetAuthorsResponse)
async def get_authors():
    authors = await db.get_authors()

    return {
        "authors": authors,
    }


@router.get("/tags", response_model=schemas.GetMaterialTagsResponse)
async def get_tags():
    tags = await db.get_material_tags()

    return {
        "tags": tags,
    }


@router.get(
    "/titles",
    response_model=schemas.ListMaterialTitlesResponse,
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
):
    titles = await db.get_titles(material_ids=material_ids)
    return {
        "items": titles,
    }


@router.get(
    "/read-titles",
    response_model=schemas.ListMaterialTitlesResponse,
    description="List all started materials titles",
)
async def list_read_materials_titles():
    items = await db.get_read_material_titles()
    return {
        "items": items,
    }


@router.get(
    "/reading-titles",
    response_model=schemas.ListMaterialTitlesResponse,
    description="List titles of materials reading now",
)
async def list_reading_materials_titles():
    items = await db.get_reading_material_titles()
    return {
        "items": items,
    }


@router.get(
    "/with-cards-titles",
    response_model=schemas.ListMaterialTitlesResponse,
    description="List titles of materials with cards",
)
async def list_materials_with_cards():
    items = await db.list_material_titles_with_cards()
    return {
        "items": items,
    }


@router.post("/parse/habr", response_model=schemas.ParsedMaterialResponse)
async def parse_habr(payload: schemas.ParseLinkRequest):
    link = payload.link
    if link.host not in links.HABR_HOSTS:
        raise HTTPException(detail="Invalid habr url", status_code=400)

    html = await db.get_html(str(link))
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


@router.post("/parse/youtube", response_model=schemas.ParsedMaterialResponse)
async def parse_youtube(payload: schemas.ParseLinkRequest):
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


@router.post("/", status_code=201, response_model=schemas.CreateMaterialResponse)
async def create_material(material: schemas.CreateMaterialRequest):
    material_id = await db.insert_material(
        title=material.title,
        authors=material.authors,
        pages=material.pages,
        material_type=material.material_type,
        tags=material.tags,
        link=links.canonical_link(material.link),
    )

    return {"material_id": material_id}


@router.get("/{material_id}", response_model=schemas.GetMaterialResponse)
async def get_material(material_id: UUID):
    material = await db.get_material(material_id=material_id)

    return {"material": material}


@router.patch("/{material_id}", status_code=204)
async def update_material(material_id: UUID, body: schemas.UpdateMaterialRequest):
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
):
    material = await db.get_material(material_id=material_id)
    if material.started_at is not None:
        raise HTTPException(status_code=400, detail="Material is already started")
    if body.started_at and body.started_at > database.utc_today():
        raise HTTPException(
            status_code=400,
            detail="Start date must not be in the future",
        )

    await db.start_material(material_id=material_id, started_at=body.started_at)


@router.post("/{material_id}/complete", status_code=204)
async def complete_material(
    material_id: UUID,
    body: Annotated[schemas.CompleteMaterialRequest, Body()],
):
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
async def outline_material(material_id: UUID):
    await db.outline_material(material_id=material_id)


@router.post("/{material_id}/repeat", status_code=204)
async def repeat_material(material_id: UUID):
    await db.get_material(material_id=material_id)
    await db.repeat_material(material_id=material_id)


@router.get(
    "/{material_id}/completion-info",
    response_model=schemas.GetMaterialCompletionInfoResponse,
)
async def get_material_completion_info(material_id: UUID):
    material = await db.get_material(material_id=material_id)
    reading_logs = await logs_db.list_log_records(material_id=material_id)

    return {
        "material_pages": material.pages,
        "material_type": material.material_type,
        "pages_read": sum(record.count for record in reading_logs),
        "read_days": len(reading_logs),
    }
