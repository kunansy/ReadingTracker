from typing import Annotated

from fastapi import APIRouter, BackgroundTasks
from fastapi.params import Depends

from tracker.achievements import (
    db as achievements_db,
    schemas as achievements_schemas,
    service as achievements,
)
from tracker.backup import client as backup_client
from tracker.common import database, workers
from tracker.common.logger import logger
from tracker.reading_log import statistics
from tracker.system import analytics, db, schemas


TREND_READERS: dict[schemas.TrendKind, analytics.AmountsReader] = {
    schemas.TrendKind.reading: db.get_pages_by_day,
    schemas.TrendKind.notes: db.get_notes_by_day,
    schemas.TrendKind.completed_materials: db.get_completed_materials_by_day,
    schemas.TrendKind.repeated_materials: db.get_repeated_materials_by_day,
    schemas.TrendKind.outlined_materials: db.get_outlined_materials_by_day,
}


router = APIRouter(prefix="/system", tags=["system-api"])


@router.get("/summary", response_model=schemas.GetSystemSummaryResponse)
async def get_system_summary():
    return {"tracker_statistics": await statistics.get_tracker_statistics()}


@router.get("/analytics/overview", response_model=schemas.GetOverviewResponse)
async def get_analytics_overview():
    return await analytics.get_overview(today=database.utc_today())


@router.get("/analytics/trend", response_model=schemas.GetTrendResponse)
async def get_analytics_trend(r: Annotated[schemas.GetTrendRequest, Depends()]):
    return await analytics.get_trend(
        TREND_READERS[r.kind],
        span_size=r.last_days,
        today=database.utc_today(),
        marks_completions=r.kind is schemas.TrendKind.reading,
    )


@router.get("/analytics/total-read", response_model=schemas.GetTotalReadResponse)
async def get_analytics_total_read(
    r: Annotated[schemas.GetTotalReadRequest, Depends()],
):
    return await analytics.get_span_total_read_statistics(
        span_size=r.last_days,
        today=database.utc_today(),
    )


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
    return await db.get_activity_calendar(today=database.utc_today())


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
    return await db.get_note_density(months=r.months, today=database.utc_today())


@router.get(
    "/analytics/knowledge-growth",
    response_model=schemas.GetKnowledgeGrowthResponse,
)
async def get_analytics_knowledge_growth(
    r: Annotated[schemas.GetKnowledgeGrowthRequest, Depends()],
):
    return await db.get_knowledge_growth(
        last_days=r.last_days,
        today=database.utc_today(),
    )


@router.get(
    "/achievements",
    response_model=achievements_schemas.GetAchievementsResponse,
)
async def get_achievements():
    return await achievements.get_achievements(today=database.utc_today())


@router.post(
    "/achievements/award",
    response_model=achievements_schemas.GetAchievementsResponse,
)
async def award_achievements():
    return await achievements.award(now=database.utcnow())


@router.post(
    "/achievements/seen",
    response_model=achievements_schemas.MarkAchievementsSeenResponse,
)
async def mark_achievements_seen(
    r: achievements_schemas.MarkAchievementsSeenRequest,
):
    achievement_ids = sorted(set(r.achievement_ids))
    await achievements_db.mark_seen(
        achievement_ids=achievement_ids,
        seen_at=database.utcnow(),
    )
    return {"seen": len(achievement_ids)}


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
