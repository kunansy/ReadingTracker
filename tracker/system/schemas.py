import datetime as dt
from enum import StrEnum, auto
from uuid import UUID

from pydantic import Field, NonNegativeFloat, NonNegativeInt

from tracker.common.schemas import CustomBaseModel
from tracker.reading_log.statistics import TrackerStatistics
from tracker.system import db, trends


MAX_SPAN_DAYS = 3650
MAX_DENSITY_MONTHS = 60
DEFAULT_DENSITY_MONTHS = 12


class TrendKind(StrEnum):
    reading = auto()
    notes = auto()
    completed_materials = auto()
    repeated_materials = auto()
    outlined_materials = auto()


class TablesCountResponse(CustomBaseModel):
    materials_count: NonNegativeInt
    reading_log_count: NonNegativeInt
    notes_count: NonNegativeInt
    cards_count: NonNegativeInt
    repeats_count: NonNegativeInt
    note_repeats_history_count: NonNegativeInt
    users_count: NonNegativeInt


class BackupResponse(TablesCountResponse):
    pass


class RestoreResponse(TablesCountResponse):
    pass


class _DayRecord(CustomBaseModel):
    date: dt.date
    amount: NonNegativeInt


class SpanStatsResponse(CustomBaseModel):
    total: NonNegativeInt
    active_days: NonNegativeInt
    mean: NonNegativeFloat
    median: NonNegativeFloat
    typical_day: NonNegativeFloat
    best_day: _DayRecord | None


class GetSystemSummaryResponse(CustomBaseModel):
    tracker_statistics: TrackerStatistics | None


class TrendDay(_DayRecord):
    # A material was completed that day; only the reading trend marks it.
    has_completion: bool


class GetTrendResponse(CustomBaseModel):
    days: list[TrendDay]
    summary: SpanStatsResponse


class GetTotalReadResponse(trends.TotalRead):
    pass


class GetReadingProgressResponse(db.ReadingProgress):
    pass


class GetOutlineShareResponse(CustomBaseModel):
    items: list[db.OutlineShare]


class GetActivityCalendarResponse(db.ActivityCalendar):
    pass


class GetOutlineCandidatesResponse(CustomBaseModel):
    items: list[db.OutlineCandidate]


class GetNoteDensityResponse(db.NoteDensity):
    pass


class GetKnowledgeGrowthResponse(db.KnowledgeGrowth):
    pass


class _SpanRequest(CustomBaseModel):
    last_days: int = Field(ge=1, le=MAX_SPAN_DAYS)


class GetTrendRequest(_SpanRequest):
    kind: TrendKind


class GetTotalReadRequest(_SpanRequest):
    pass


class GetKnowledgeGrowthRequest(_SpanRequest):
    pass


class GetReadingProgressRequest(_SpanRequest):
    material_id: UUID


class GetNoteDensityRequest(CustomBaseModel):
    months: int = Field(DEFAULT_DENSITY_MONTHS, ge=1, le=MAX_DENSITY_MONTHS)
