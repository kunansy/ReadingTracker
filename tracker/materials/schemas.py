import datetime as dt
import typing
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    Field,
    HttpUrl,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
    UrlConstraints,
)

from tracker.common.pagination import PageResponse
from tracker.common.schemas import (
    CustomBaseModel,
    MinMax,
    Tags,
    TagsSearchParams,
    UtcDatetime,
)
from tracker.models import enums, models
from tracker.models.enums import MaterialTypesEnum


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


class MaterialEstimate(CustomBaseModel):
    material: GetMaterialItem
    # The estimate chains the whole queue, so a searched queue carries none.
    will_be_started: dt.date | None = None
    will_be_completed: dt.date | None = None
    expected_duration: PositiveInt | None = None


class MaterialStatistics(CustomBaseModel):
    material: GetMaterialItem
    started_at: dt.date
    duration: int
    lost_time: NonNegativeInt
    total: int
    min_record: MinMax | None
    max_record: MinMax | None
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
    estimates: list[MaterialEstimate]
    mean: dict[MaterialTypesEnum, NonNegativeFloat]
    title_match: enums.TitleMatch | None = None


class ListReadingMaterialsResponse(PageResponse):
    statistics: list[MaterialStatistics]


class ListCompletedMaterialsResponse(PageResponse):
    statistics: list[MaterialStatistics]
    title_match: enums.TitleMatch | None = None


class GetCompletedMaterialResponse(CustomBaseModel):
    statistics: MaterialStatistics


class ListRepeatingQueueResponse(PageResponse):
    repeating_queue: list[RepeatingQueueItem]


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


class MaterialSearchParams(TagsSearchParams):
    material_type: enums.MaterialTypesEnum | Literal[""] | None = None
    title_query: Annotated[
        str | None,
        Field(max_length=MAX_SEARCH_TEXT_LENGTH, pattern=_NO_ZERO_BYTE),
    ] = None
    author: Annotated[
        str | None,
        Field(max_length=MAX_SEARCH_TEXT_LENGTH, pattern=_NO_ZERO_BYTE),
    ] = None

    def get_material_type(self) -> enums.MaterialTypesEnum | None:
        if isinstance(self.material_type, enums.MaterialTypesEnum):
            return self.material_type
        return None

    def get_title_query(self) -> str | None:
        return self.title_query or None

    def get_author(self) -> str | None:
        return self.author or None

    def has_filters(self) -> bool:
        return any(
            (
                self.get_material_type(),
                self.tags_query,
                self.get_title_query(),
                self.get_author(),
            ),
        )


class SearchParams(MaterialSearchParams):
    is_outlined: bool | None = None


class GetMaterialTagsResponse(CustomBaseModel):
    tags: list[str]


class GetAuthorsResponse(CustomBaseModel):
    authors: typing.Iterable[str]


class StartMaterialRequest(CustomBaseModel):
    started_at: dt.date | None = None


class CompleteMaterialRequest(CustomBaseModel):
    completed_at: dt.date | None = None
    is_outlined: bool = False


class ParseLinkRequest(CustomBaseModel):
    link: MaterialLink


class ListMaterialTitlesResponse(CustomBaseModel):
    items: dict[UUID, str]


class GetMaterialCompletionInfoResponse(CustomBaseModel):
    material_pages: NonNegativeInt
    material_type: enums.MaterialTypesEnum
    pages_read: NonNegativeInt
    read_days: NonNegativeInt
