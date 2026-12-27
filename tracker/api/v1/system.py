from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query

from tracker.achievements import (
    db as achievements_db,
    schemas as achievements_schemas,
    service as achievements,
)
from tracker.api.clock import Now, Today
from tracker.backup import client as backup_client
from tracker.common import workers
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


@router.get("/summary")
async def get_system_summary() -> schemas.GetSystemSummaryResponse:
    stat = await statistics.get_tracker_statistics()
    if stat is None:
        return schemas.GetSystemSummaryResponse(tracker_statistics=None)

    tracker_statistics = schemas.TrackerStatistics.model_validate(
        stat,
        from_attributes=True,
    )
    return schemas.GetSystemSummaryResponse(tracker_statistics=tracker_statistics)


@router.get("/analytics/overview")
async def get_analytics_overview(today: Today) -> schemas.GetOverviewResponse:
    overview = await analytics.get_overview(today=today)
    return schemas.GetOverviewResponse.model_validate(overview, from_attributes=True)


@router.get("/analytics/trend")
async def get_analytics_trend(
    r: Annotated[schemas.GetTrendRequest, Query()],
    today: Today,
) -> schemas.GetTrendResponse:
    trend = await analytics.get_trend(
        TREND_READERS[r.kind],
        span_size=r.last_days,
        today=today,
        marks_completions=r.kind is schemas.TrendKind.reading,
    )
    return schemas.GetTrendResponse.model_validate(trend, from_attributes=True)


@router.get("/analytics/total-read")
async def get_analytics_total_read(
    r: Annotated[schemas.GetTotalReadRequest, Query()],
    today: Today,
) -> schemas.GetTotalReadResponse:
    total_read = await analytics.get_span_total_read_statistics(
        span_size=r.last_days,
        today=today,
    )
    return schemas.GetTotalReadResponse.model_validate(total_read, from_attributes=True)


@router.get("/analytics/reading-progress")
async def get_analytics_reading_progress(
    r: Annotated[schemas.GetReadingProgressRequest, Query()],
) -> schemas.GetReadingProgressResponse:
    progress = await db.get_reading_progress(
        material_id=r.material_id,
        last_days=r.last_days,
    )
    return schemas.GetReadingProgressResponse.model_validate(
        progress,
        from_attributes=True,
    )


@router.get("/analytics/outline-share")
async def get_analytics_outline_share() -> schemas.GetOutlineShareResponse:
    shares = await db.get_outline_share()
    items = [
        schemas.OutlineShare.model_validate(share, from_attributes=True)
        for share in shares
    ]
    return schemas.GetOutlineShareResponse(items=items)


@router.get("/analytics/activity-calendar")
async def get_analytics_activity_calendar(
    today: Today,
) -> schemas.GetActivityCalendarResponse:
    activity = await db.get_activity_calendar(today=today)
    return schemas.GetActivityCalendarResponse.model_validate(
        activity,
        from_attributes=True,
    )


@router.get("/analytics/outline-candidates")
async def get_analytics_outline_candidates() -> schemas.GetOutlineCandidatesResponse:
    candidates = await db.list_outline_candidates()
    items = [
        schemas.OutlineCandidate.model_validate(candidate, from_attributes=True)
        for candidate in candidates
    ]
    return schemas.GetOutlineCandidatesResponse(items=items)


@router.get("/analytics/note-density")
async def get_analytics_note_density(
    r: Annotated[schemas.GetNoteDensityRequest, Query()],
    today: Today,
) -> schemas.GetNoteDensityResponse:
    density = await db.get_note_density(months=r.months, today=today)
    return schemas.GetNoteDensityResponse.model_validate(density, from_attributes=True)


@router.get("/analytics/knowledge-growth")
async def get_analytics_knowledge_growth(
    r: Annotated[schemas.GetKnowledgeGrowthRequest, Query()],
    today: Today,
) -> schemas.GetKnowledgeGrowthResponse:
    growth = await db.get_knowledge_growth(last_days=r.last_days, today=today)
    return schemas.GetKnowledgeGrowthResponse.model_validate(growth, from_attributes=True)


@router.get("/achievements")
async def get_achievements(
    today: Today,
) -> achievements_schemas.GetAchievementsResponse:
    state = await achievements.get_achievements(today=today)
    return achievements_schemas.GetAchievementsResponse.model_validate(
        state,
        from_attributes=True,
    )


@router.post("/achievements/award")
async def award_achievements(
    now: Now,
) -> achievements_schemas.GetAchievementsResponse:
    state = await achievements.award(now=now)
    return achievements_schemas.GetAchievementsResponse.model_validate(
        state,
        from_attributes=True,
    )


@router.post("/achievements/seen")
async def mark_achievements_seen(
    r: achievements_schemas.MarkAchievementsSeenRequest,
    now: Now,
) -> achievements_schemas.MarkAchievementsSeenResponse:
    achievement_ids = sorted(set(r.achievement_ids))
    await achievements_db.mark_seen(achievement_ids=achievement_ids, seen_at=now)
    seen = len(achievement_ids)
    return achievements_schemas.MarkAchievementsSeenResponse(seen=seen)


@router.post("/backup")
async def backup_api() -> schemas.BackupResponse:
    backup_id = await backup_client.backup()

    try:
        stat = await db.get_tables_analytics()
    except Exception:
        logger.error("Backup '%s' created, but its row counts failed", backup_id)
        raise
    return schemas.BackupResponse.model_validate(stat)


@router.post("/restore")
async def restore_api(background_tasks: BackgroundTasks) -> schemas.RestoreResponse:
    await backup_client.restore()

    # Other workers keep pooled connections to the replaced tables and types.
    try:
        response = schemas.RestoreResponse.model_validate(await db.get_tables_analytics())
    except Exception:
        workers.reload_workers()
        raise

    background_tasks.add_task(workers.reload_workers)
    return response
