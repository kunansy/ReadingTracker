import asyncio
import datetime as dt
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks
from fastapi.params import Depends

from tracker.backup import client as backup_client
from tracker.common import database, workers
from tracker.common.logger import logger
from tracker.reading_log import (
    db as logs_db,
    statistics,
)
from tracker.system import analytics, db, schemas, trends


TREND_STATISTICS: dict[
    schemas.TrendKind,
    Callable[..., Coroutine[Any, Any, trends.SpanStatistics]],
] = {
    schemas.TrendKind.reading: trends.get_span_reading_statistics,
    schemas.TrendKind.notes: trends.get_span_notes_statistics,
    schemas.TrendKind.completed_materials: trends.get_span_completed_materials_statistics,
    schemas.TrendKind.repeated_materials: trends.get_span_repeated_materials_statistics,
    schemas.TrendKind.outlined_materials: trends.get_span_outlined_materials_statistics,
}


router = APIRouter(prefix="/system", tags=["system-api"])


@router.get("/summary", response_model=schemas.GetSystemSummaryResponse)
async def get_system_summary():
    return {"tracker_statistics": await statistics.get_tracker_statistics()}


async def _completion_days(kind: schemas.TrendKind) -> set[dt.date]:
    if kind is not schemas.TrendKind.reading:
        return set()
    return {
        completed_at.date()
        for completed_at in (await logs_db.get_completion_dates()).values()
    }


@router.get("/analytics/overview", response_model=analytics.Overview)
async def get_analytics_overview():
    async with asyncio.TaskGroup() as tg:
        pages_task = tg.create_task(db.get_pages_by_day())
        notes_task = tg.create_task(db.get_notes_by_day())
        outline_ready_task = tg.create_task(db.count_outline_ready())

    return analytics.build_overview(
        pages=pages_task.result(),
        notes=notes_task.result(),
        outline_ready=outline_ready_task.result(),
        today=database.utc_today(),
    )


@router.get("/analytics/trend", response_model=schemas.GetTrendResponse)
async def get_analytics_trend(r: Annotated[schemas.GetTrendRequest, Depends()]):
    async with asyncio.TaskGroup() as tg:
        stat_task = tg.create_task(TREND_STATISTICS[r.kind](span_size=r.last_days))
        completion_days_task = tg.create_task(_completion_days(r.kind))
    stat, completion_days = stat_task.result(), completion_days_task.result()

    return {
        "days": [
            {
                "date": day.date,
                "amount": day.amount,
                "has_completion": day.date in completion_days,
            }
            for day in stat.data
        ],
        "summary": stat,
    }


@router.get("/analytics/total-read", response_model=schemas.GetTotalReadResponse)
async def get_analytics_total_read(
    r: Annotated[schemas.GetTotalReadRequest, Depends()],
):
    return await trends.get_span_total_read_statistics(span_size=r.last_days)


@router.get(
    "/analytics/reading-progress",
    response_model=schemas.GetReadingProgressResponse,
)
async def get_analytics_reading_progress(
    r: Annotated[schemas.GetReadingProgressRequest, Depends()],
):
    return await db.get_reading_progress(
        material_id=r.material_id,
        last_days=r.last_days,
    )


@router.get("/analytics/outline-share", response_model=schemas.GetOutlineShareResponse)
async def get_analytics_outline_share():
    return {"items": await db.get_outline_share()}


@router.get(
    "/analytics/activity-calendar",
    response_model=schemas.GetActivityCalendarResponse,
)
async def get_analytics_activity_calendar():
    return await db.get_activity_calendar()


@router.get(
    "/analytics/outline-candidates",
    response_model=schemas.GetOutlineCandidatesResponse,
)
async def get_analytics_outline_candidates():
    return {"items": await db.list_outline_candidates()}


@router.get("/analytics/note-density", response_model=schemas.GetNoteDensityResponse)
async def get_analytics_note_density(
    r: Annotated[schemas.GetNoteDensityRequest, Depends()],
):
    return await db.get_note_density(months=r.months)


@router.get(
    "/analytics/knowledge-growth",
    response_model=schemas.GetKnowledgeGrowthResponse,
)
async def get_analytics_knowledge_growth(
    r: Annotated[schemas.GetKnowledgeGrowthRequest, Depends()],
):
    return await db.get_knowledge_growth(last_days=r.last_days)


@router.post("/backup", response_model=schemas.BackupResponse)
async def backup_api():
    backup_id = await backup_client.backup()

    try:
        stat = await db.get_tables_analytics()
    except Exception:
        logger.error("Backup '%s' created, but its row counts failed", backup_id)
        raise
    return schemas.BackupResponse.model_validate(stat)


@router.post("/restore", response_model=schemas.RestoreResponse)
async def restore_api(background_tasks: BackgroundTasks):
    await backup_client.restore()

    # Other workers keep pooled connections to the replaced tables and types.
    try:
        response = schemas.RestoreResponse.model_validate(await db.get_tables_analytics())
    except Exception:
        workers.reload_workers()
        raise

    background_tasks.add_task(workers.reload_workers)
    return response
