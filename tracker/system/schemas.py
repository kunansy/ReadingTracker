import datetime as dt
from uuid import UUID

from pydantic import NonNegativeFloat, NonNegativeInt, PositiveInt

from tracker.common.schemas import CustomBaseModel
from tracker.common.theme import DEFAULT_THEME, Theme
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


class _MinMaxRecord(CustomBaseModel):
    date: dt.date
    amount: NonNegativeInt


class SpanStatsResponse(CustomBaseModel):
    total: NonNegativeInt
    would_be_total: NonNegativeInt
    zero_days: NonNegativeInt
    mean: NonNegativeFloat
    median: NonNegativeFloat
    max_record: _MinMaxRecord
    min_record: _MinMaxRecord


class GetSystemSummaryResponse(CustomBaseModel):
    tracker_statistics: TrackerStatistics | None


class GetTrendGraphicResponse(GetImageResponse):
    summary: SpanStatsResponse


class _GraphicRequest(CustomBaseModel):
    last_days: PositiveInt
    theme: Theme = DEFAULT_THEME


class GetReadingProgressGraphicRequest(_GraphicRequest):
    material_id: UUID


class GetReadingTrendGraphicRequest(_GraphicRequest):
    pass


class GetNotesTrendGraphicRequest(_GraphicRequest):
    pass


class GetCompletedMaterialsTrendGraphicRequest(_GraphicRequest):
    pass


class GetRepeatedMaterialsTrendGraphicRequest(_GraphicRequest):
    pass


class GetOutlinedMaterialsTrendGraphicRequest(_GraphicRequest):
    pass


class GetTotalReadGraphicRequest(_GraphicRequest):
    pass
