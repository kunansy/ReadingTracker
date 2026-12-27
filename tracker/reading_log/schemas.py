import datetime as dt
from typing import Annotated
from uuid import UUID

from pydantic import Field, NonNegativeInt, PositiveInt

from tracker.common.pagination import PageParams, PageResponse
from tracker.common.schemas import CustomBaseModel


class ListReadingLogsParams(PageParams):
    material_id: UUID | None = None
    from_date: Annotated[dt.date | None, Field(description="First day, inclusive")] = None
    to_date: Annotated[dt.date | None, Field(description="Last day, inclusive")] = None


class _ListLogRecordItem(CustomBaseModel):
    log_id: UUID
    material_id: UUID
    # because of 'without material' notes
    count: NonNegativeInt
    date: dt.date
    # Null in the first reading.
    reread_id: UUID | None = None


class ListReadingLogsResponse(PageResponse):
    items: list[_ListLogRecordItem]


class CreateReadingLogsResponse(CustomBaseModel):
    log_id: UUID


class CreateReadingLogsRequest(CustomBaseModel):
    material_id: UUID
    count: PositiveInt
    date: dt.date


class GetReadingLogResponse(CustomBaseModel):
    reading_log: _ListLogRecordItem


class GetMaterialReadingNowResponse(CustomBaseModel):
    material_id: UUID | None
