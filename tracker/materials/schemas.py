import datetime as dt
import typing
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    HttpUrl,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
    UrlConstraints,
)

from tracker.common.pagination import PageParams, PageResponse
from tracker.common.schemas import (
    CustomBaseModel,
    Tags,
    TagsSearchParams,
    UtcDatetime,
)
from tracker.models import enums, models


# A hundred ids would not fit the request line that gunicorn takes by default.
MAX_TITLES_MATERIAL_IDS: typing.Final[int] = 50


class GetMaterialItem(CustomBaseModel):
    material_id: UUID
    title: str
    authors: str
    pages: NonNegativeInt
    material_type: enums.MaterialTypesEnum
    tags: list[str]
    link: HttpUrl | None = None
    added_at: UtcDatetime
    is_outlined: bool
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    sort_key: str


class QueueItem(GetMaterialItem):
    started_at: None
    completed_at: None
    # The reading as if it started today; null when the type has no mean
    # or one that rounds to zero.
    expected_mean: PositiveInt | None = None
    expected_duration: PositiveInt | None = None
    expected_completion_date: dt.date | None = None


class ReadingItem(GetMaterialItem):
    started_at: UtcDatetime
    completed_at: None


class CompletedItem(GetMaterialItem):
    started_at: UtcDatetime
    completed_at: UtcDatetime


class ReadingProgressItem(CustomBaseModel):
    material_id: UUID
    # Over 100 when more pages are logged than the material has.
    percent_completed: NonNegativeFloat
    remaining_pages: NonNegativeInt
    # Null when the pace is zero.
    remaining_days: NonNegativeInt | None


class MaterialStatistics(CustomBaseModel):
    material: GetMaterialItem
    started_at: dt.date
    duration: int
    lost_time: NonNegativeInt
    total: int
    mean: NonNegativeInt
    notes_count: NonNegativeInt
    remaining_pages: NonNegativeInt | None = None
    remaining_days: NonNegativeInt | None = None
    completed_at: dt.date | None = None
    total_reading_duration: str | None = None
    # date when the material would be completed
    # according to mean read pages count
    would_be_completed: dt.date | None = None
    percent_completed: float
    # Completed rereads of a completed material.
    rereads_count: NonNegativeInt


class RereadingItem(CustomBaseModel):
    reread_id: UUID
    material_id: UUID
    title: str
    authors: str
    material_type: enums.MaterialTypesEnum
    pages: NonNegativeInt
    started_at: dt.date
    pages_read: NonNegativeInt
    percent_read: NonNegativeFloat


class RepeatingQueueItem(CustomBaseModel):
    material_id: UUID
    title: str
    pages: NonNegativeInt
    material_type: enums.MaterialTypesEnum
    is_outlined: bool
    notes_count: NonNegativeInt
    cards_count: NonNegativeInt
    repeats_count: NonNegativeInt
    completed_at: UtcDatetime | None
    last_repeated_at: UtcDatetime | None
    priority_days: int
    priority_months: float


class ListMaterialsQueueResponse(PageResponse):
    items: list[QueueItem]
    title_match: enums.TitleMatch | None = None


class ListReadingMaterialsResponse(PageResponse):
    items: list[ReadingItem]


class ListReadingProgressResponse(CustomBaseModel):
    items: list[ReadingProgressItem]


class GetMaterialAnalyticsResponse(CustomBaseModel):
    statistics: MaterialStatistics


class ListCompletedMaterialsResponse(PageResponse):
    items: list[CompletedItem]
    title_match: enums.TitleMatch | None = None


class ListRepeatingQueueResponse(PageResponse):
    repeating_queue: list[RepeatingQueueItem]


class ListRereadingMaterialsResponse(PageResponse):
    items: list[RereadingItem]


class GetMaterialResponse(CustomBaseModel):
    material: GetMaterialItem


type MaterialLink = Annotated[
    HttpUrl,
    UrlConstraints(max_length=models.MAX_MATERIAL_LINK_LENGTH),
]


class CreateMaterialRequest(CustomBaseModel):
    title: str = Field(min_length=1, max_length=models.MAX_MATERIAL_TITLE_LENGTH)
    authors: str = Field(min_length=1, max_length=models.MAX_MATERIAL_AUTHORS_LENGTH)
    pages: PositiveInt
    material_type: enums.MaterialTypesEnum
    tags: Tags = Field(default_factory=list)
    link: MaterialLink | None = None


class CreateMaterialResponse(CustomBaseModel):
    material_id: UUID


class UpdateMaterialRequest(CreateMaterialRequest):
    material_id: UUID


class ParsedMaterialResponse(CustomBaseModel):
    authors: str
    title: str
    type: str
    link: HttpUrl
    duration: int | None = None


# The token of the next page repeats the search, and its length is limited.
MAX_SEARCH_TEXT_LENGTH: typing.Final[int] = 100
# Postgres refuses a zero byte in a text value.
_NO_ZERO_BYTE: typing.Final[str] = r"^[^\x00]*$"


def _empty_to_none(value: object) -> object:
    if value == "":
        return None
    return value


# Not `type`: a PEP 695 alias becomes a component of the OpenAPI document.
MaterialTypeFilter = Annotated[
    enums.MaterialTypesEnum | None,
    BeforeValidator(
        _empty_to_none,
        json_schema_input_type=enums.MaterialTypesEnum | Literal[""] | None,
    ),
]
# After the constraints: the model strips a blank text to an empty one first.
SearchText = Annotated[
    str | None,
    Field(max_length=MAX_SEARCH_TEXT_LENGTH, pattern=_NO_ZERO_BYTE),
    AfterValidator(_empty_to_none),
]


class MaterialSearchParams(PageParams, TagsSearchParams):
    material_type: MaterialTypeFilter = None
    title_query: SearchText = None
    author: SearchText = None


class SearchParams(MaterialSearchParams):
    is_outlined: bool | None = None


class RepeatingQueueParams(PageParams):
    only_outlined: bool = False


class GetMaterialTagsResponse(CustomBaseModel):
    tags: list[str]


class GetAuthorsResponse(CustomBaseModel):
    authors: list[str]


class StartMaterialRequest(CustomBaseModel):
    started_at: dt.date | None = None


class CompleteMaterialRequest(CustomBaseModel):
    completed_at: dt.date | None = None
    is_outlined: bool = False


class StartRereadRequest(CustomBaseModel):
    started_at: dt.date | None = None


class StartRereadResponse(CustomBaseModel):
    reread_id: UUID


class CompleteRereadRequest(CustomBaseModel):
    completed_at: dt.date | None = None


class CompleteRereadResponse(CustomBaseModel):
    # A reread without records is deleted instead of being completed.
    is_deleted: bool
    completed_at: dt.date | None


class ParseLinkRequest(CustomBaseModel):
    link: MaterialLink


class ListMaterialTitlesResponse(CustomBaseModel):
    items: dict[UUID, str]


class GetMaterialCompletionInfoResponse(CustomBaseModel):
    material_pages: NonNegativeInt
    material_type: enums.MaterialTypesEnum
    pages_read: NonNegativeInt
    read_days: NonNegativeInt
    # The open reread the progress is of; null in the first reading.
    reread_id: UUID | None
