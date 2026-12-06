import datetime
from uuid import UUID

from pydantic import NonNegativeFloat, NonNegativeInt, PositiveInt

from tracker.common.schemas import CustomBaseModel
from tracker.reading_log.statistics import TrackerStatistics


class _SpanStats(CustomBaseModel):
    total: int
    median: float
    mean: float
    lost_count: int
    zero_days: int
    would_be_total: int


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


class GetImageResponse(CustomBaseModel):
    image: str


class GetSystemSummaryRequest(CustomBaseModel):
    last_days: PositiveInt


class _MinMaxRecord(CustomBaseModel):
    date: datetime.date
    amount: NonNegativeInt


class _SpanStatsResponse(CustomBaseModel):
    total: NonNegativeInt
    would_be_total: NonNegativeInt
    zero_days: NonNegativeInt
    mean: NonNegativeFloat
    median: NonNegativeFloat
    max_record: _MinMaxRecord
    min_record: _MinMaxRecord


class GetSystemSummaryResponse(CustomBaseModel):
    tracker_statistics: TrackerStatistics | None
    reading_trend: _SpanStatsResponse
    notes_trend: _SpanStatsResponse
    completed_materials_trend: _SpanStatsResponse
    repeated_materials_trend: _SpanStatsResponse
    outlined_materials_trend: _SpanStatsResponse


class GetReadingProgressGraphicRequest(CustomBaseModel):
    material_id: UUID
    last_days: PositiveInt


class GetReadingTrendGraphicRequest(CustomBaseModel):
    last_days: PositiveInt


class GetNotesTrendGraphicRequest(CustomBaseModel):
    last_days: PositiveInt


class GetCompletedMaterialsTrendGraphicRequest(CustomBaseModel):
    last_days: PositiveInt


class GetRepeatedMaterialsTrendGraphicRequest(CustomBaseModel):
    last_days: PositiveInt


class GetOutlinedMaterialsTrendGraphicRequest(CustomBaseModel):
    last_days: PositiveInt


class GetTotalReadGraphicRequest(CustomBaseModel):
    last_days: PositiveInt
