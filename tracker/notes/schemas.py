import re
from enum import StrEnum, auto
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    Field,
    NonNegativeInt,
    field_validator,
)

from tracker.common import sort_keys
from tracker.common.pagination import PageParams, PageResponse
from tracker.common.schemas import (
    MAX_SEARCH_QUERY_LENGTH,
    CustomBaseModel,
    Tags,
    TagsSearchParams,
    UtcDatetime,
)
from tracker.models.enums import MaterialTypesEnum
from tracker.models.models import (
    MAX_CHAPTER_LENGTH,
    MAX_NOTE_CONTENT_LENGTH,
    MAX_NOTE_TITLE_LENGTH,
)
from tracker.notes.text import normalize_content


LINK_PATTERN = re.compile(
    r"\[\[([0-9a-fA-F]{8}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{12})\]\]",
)


def _check_chapter_digits(chapter: str) -> str:
    if not sort_keys.is_chapter_within_width(chapter):
        raise ValueError(f"A chapter holds at most {sort_keys.INT_WIDTH} digits")
    return chapter


type Chapter = Annotated[
    str,
    Field(max_length=MAX_CHAPTER_LENGTH),
    AfterValidator(_check_chapter_digits),
]
# Not a `type` alias: the field stays an inline integer in the OpenAPI document.
Page = Annotated[int, Field(ge=0, le=sort_keys.MAX_PAGE)]
type NoteTitle = Annotated[str, Field(max_length=MAX_NOTE_TITLE_LENGTH)]
type NoteContent = Annotated[str, Field(max_length=MAX_NOTE_CONTENT_LENGTH)]


class _NoteBody(CustomBaseModel):
    """Normalization shared by the requests that write a note."""

    @field_validator("content", check_fields=False)
    def format_content(cls, content: str) -> str:
        return normalize_content(content)


class AddNoteRequest(_NoteBody):
    material_id: UUID
    title: NoteTitle | None = None
    content: NoteContent
    tags: Tags = Field(default_factory=list)
    link_id: UUID | None = None
    chapter: Chapter = ""
    page: Page = 0


class AddNoteResponse(CustomBaseModel):
    note_id: UUID


class UpdateNoteRequest(_NoteBody):
    material_id: UUID
    link_id: UUID | None
    title: NoteTitle | None
    content: NoteContent
    tags: Tags = Field(default_factory=list)
    chapter: Chapter = ""
    page: Page = 0


class SearchMode(StrEnum):
    """How a query finds the notes: by its words, by its meaning or by both."""

    FULLTEXT = auto()
    SEMANTIC = auto()
    HYBRID = auto()


class SearchParams(PageParams, TagsSearchParams):
    material_id: UUID | None = None
    chapter: Annotated[
        Chapter | None,
        Field(
            description=(
                "A chapter of the material, exactly as the notes have it; "
                "empty for the notes without a chapter. Needs material_id."
            ),
        ),
    ] = None
    query: Annotated[str | None, Field(max_length=MAX_SEARCH_QUERY_LENGTH)] = None
    mode: Annotated[
        SearchMode,
        Field(
            description=(
                "fulltext: the notes with the words of the query, in the listing order, "
                "paged and counted. semantic: the page_size notes closest to the query "
                "by meaning. hybrid: the page_size best notes by words and by meaning. "
                "semantic and hybrid need a query, have no next page and ignore order."
            ),
        ),
    ] = SearchMode.FULLTEXT


class NoteJson(CustomBaseModel):
    note_id: UUID
    link_id: UUID | None
    material_id: UUID
    title: str | None
    content: str
    added_at: UtcDatetime
    chapter: str
    page: int
    tags: list[str]
    is_deleted: bool
    note_number: int
    links_count: int
    cards_count: NonNegativeInt


class GetNoteResponse(CustomBaseModel):
    note: NoteJson


class AutocompletionResponse(CustomBaseModel):
    autocompletions: list[str]


class NoteTagsResponse(CustomBaseModel):
    tags: list[str]


class GetNotesMetaResponse(CustomBaseModel):
    tags: list[str]
    titles: dict[UUID, str]
    material_types: dict[UUID, MaterialTypesEnum]
    material_notes: dict[UUID, int]


class GraphNode(CustomBaseModel):
    note_id: UUID
    material_id: UUID
    material_title: str | None = Field(
        description="Null for a material added while the graph was being read",
    )
    label: str = Field(description="The start of the content without its markup")
    content: str
    note_number: int
    links_count: int = Field(description="How many notes link to this one")
    is_focus: bool = Field(description="The note the graph is built from")
    is_other_material: bool = Field(
        description="In the graph of one material, a note of another one",
    )


class GraphEdge(CustomBaseModel):
    """The note `source` links to the note `target`."""

    source: UUID
    target: UUID


class NotesGraph(CustomBaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class GetNotesGraphResponse(CustomBaseModel):
    graph: NotesGraph
    titles: dict[UUID, str]
    material_id: UUID | None


class SearchNotesItem(CustomBaseModel):
    note_id: UUID
    material_id: UUID
    title: str | None
    content: str
    matched_words: list[str] = Field(
        description=(
            "The words of the content that match the query, as they are written there; "
            "for a phrase, its separate words and not their places; "
            "empty without a query and for a note found by meaning only"
        ),
    )
    tags: list[str]
    link_id: UUID | None
    chapter: str
    chapter_int: int
    page: int
    links_count: int
    cards_count: NonNegativeInt


class SearchNotesResponse(PageResponse):
    notes: list[SearchNotesItem]
    chapters: dict[UUID, list[str]] = Field(
        description=(
            "Every chapter of the found notes in the listing order, whatever chapter "
            "is asked for; empty without material_id. For a ranking, every chapter of "
            "the material with the tags, whatever the query is"
        ),
    )
    corrected_query: str | None = Field(
        default=None,
        description="The query searched instead of the asked one, which found nothing",
    )


class ListSimilarNotesItem(CustomBaseModel):
    note_id: UUID
    material_id: UUID
    title: str | None
    content: str
    tags: list[str]
    chapter: str
    page: int


class ListSimilarNotesResponse(CustomBaseModel):
    items: list[ListSimilarNotesItem]


class ListPossibleLinksItem(CustomBaseModel):
    note_id: UUID
    material_id: UUID
    title: str | None
    content: str
    tags: list[str]


class ListPossibleNoteLinksResponse(CustomBaseModel):
    items: list[ListPossibleLinksItem]


class GetNoteLinksParams(PageParams):
    note_id: UUID


class GetNoteLinksItem(CustomBaseModel):
    note_id: UUID
    info: str = ""


class GetNoteLinksResponse(PageResponse):
    link_to: GetNoteLinksItem | None
    links_from: list[GetNoteLinksItem] | None
