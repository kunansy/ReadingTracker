import datetime as dt
from enum import StrEnum, auto
from uuid import UUID

from pydantic import Field, NonNegativeFloat, NonNegativeInt, PositiveInt

from tracker.common.schemas import CustomBaseModel, UtcDatetime
from tracker.models import enums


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
    achievements_count: NonNegativeInt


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


class MinMax(CustomBaseModel):
    log_id: UUID | str = ""
    material_id: UUID | str = ""
    material_title: str = ""
    count: int
    date: dt.date


class TrackerStatistics(CustomBaseModel):
    started_at: dt.date
    finished_at: dt.date
    duration: int
    active_days: int
    mean: float
    median: float
    pages_read: dict[enums.MaterialTypesEnum, int]
    materials_completed: dict[enums.MaterialTypesEnum, int]
    total_materials_completed: int
    max_log_record: MinMax | None
    duration_period: str
    total_pages_read: int


class GetSystemSummaryResponse(CustomBaseModel):
    tracker_statistics: TrackerStatistics | None


class TrendDay(_DayRecord):
    # A material was completed that day; only the reading trend marks it.
    has_completion: bool


class GetTrendResponse(CustomBaseModel):
    days: list[TrendDay]
    summary: SpanStatsResponse


class GetTotalReadResponse(CustomBaseModel):
    dates: list[dt.date]
    series: dict[enums.MaterialTypesEnum, list[int]]


class ProgressDay(CustomBaseModel):
    date: dt.date
    total: NonNegativeInt


class GetReadingProgressResponse(CustomBaseModel):
    pages: NonNegativeInt
    days: list[ProgressDay]


class OutlineShare(CustomBaseModel):
    material_type: enums.MaterialTypesEnum
    outlined: NonNegativeInt
    total: NonNegativeInt


class GetOutlineShareResponse(CustomBaseModel):
    items: list[OutlineShare]


class ActivityDay(CustomBaseModel):
    date: dt.date
    pages: NonNegativeInt
    notes: NonNegativeInt


class GetActivityCalendarResponse(CustomBaseModel):
    start: dt.date
    stop: dt.date
    # Only the days with something read or written.
    days: list[ActivityDay]


class OutlineCandidate(CustomBaseModel):
    material_id: UUID
    title: str
    material_type: enums.MaterialTypesEnum
    notes_count: NonNegativeInt
    completed_at: UtcDatetime


class GetOutlineCandidatesResponse(CustomBaseModel):
    items: list[OutlineCandidate]


class MonthDensity(CustomBaseModel):
    month: dt.date
    notes: NonNegativeInt
    pages: NonNegativeInt
    notes_per_100_pages: NonNegativeFloat


class TypeDensity(CustomBaseModel):
    material_type: enums.MaterialTypesEnum
    notes: NonNegativeInt
    pages: NonNegativeInt
    notes_per_100_pages: NonNegativeFloat


class GetNoteDensityResponse(CustomBaseModel):
    months: list[MonthDensity]
    by_type: list[TypeDensity]


class GetKnowledgeGrowthResponse(CustomBaseModel):
    dates: list[dt.date]
    notes: list[NonNegativeInt]
    links: list[NonNegativeInt]
    cards: list[NonNegativeInt]


class Streak(CustomBaseModel):
    current: NonNegativeInt
    longest: NonNegativeInt


class MonthRecord(CustomBaseModel):
    month: dt.date
    amount: NonNegativeInt


class ClosestMaterial(CustomBaseModel):
    material_id: UUID
    title: str
    remaining_pages: PositiveInt


class GetOverviewResponse(CustomBaseModel):
    today: dt.date
    pages_today: NonNegativeInt
    notes_today: NonNegativeInt
    reading_streak: Streak
    notes_streak: Streak
    pages_this_month: NonNegativeInt
    projected_pages: NonNegativeInt
    notes_this_month: NonNegativeInt
    best_notes_month: MonthRecord | None
    outline_ready: NonNegativeInt
    total_pages: NonNegativeInt
    total_notes: NonNegativeInt
    active_days: NonNegativeInt
    pages_goal: NonNegativeInt
    notes_goal: NonNegativeInt
    repeat_streak: Streak
    repeats_today: NonNegativeInt
    repeat_due: NonNegativeInt
    pages_last_7_days: NonNegativeInt
    pages_previous_7_days: NonNegativeInt
    notes_last_7_days: NonNegativeInt
    notes_previous_7_days: NonNegativeInt
    best_pages_month: MonthRecord | None
    closest_material: ClosestMaterial | None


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
