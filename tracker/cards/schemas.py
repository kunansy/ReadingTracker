from uuid import UUID

from pydantic import Field

from tracker.common.pagination import PageParams, PageResponse
from tracker.common.schemas import CustomBaseModel, UtcDatetime
from tracker.models import enums
from tracker.models.models import MAX_CARD_TEXT_LENGTH


class ListCardsParams(PageParams):
    material_id: UUID | None = None
    note_id: UUID | None = None


class _ListCardsItem(CustomBaseModel):
    card_id: UUID
    note_id: UUID
    material_id: UUID
    question: str
    answer: str | None
    added_at: UtcDatetime
    note_title: str | None
    note_content: str
    note_chapter: str
    note_page: int
    material_title: str
    material_authors: str
    material_type: enums.MaterialTypesEnum


class ListCardsResponse(PageResponse):
    items: list[_ListCardsItem]


class CreateCardRequest(CustomBaseModel):
    material_id: UUID
    note_id: UUID
    question: str = Field(min_length=1, max_length=MAX_CARD_TEXT_LENGTH)
    answer: str | None = Field(default=None, max_length=MAX_CARD_TEXT_LENGTH)


class CreateCardResponse(CustomBaseModel):
    card_id: UUID


class ListNotesWithCardsResponse(CustomBaseModel):
    items: list[UUID]
