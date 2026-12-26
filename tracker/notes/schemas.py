import re
from enum import StrEnum, auto
from typing import Annotated
from uuid import UUID

from pydantic import (
    Field,
    NonNegativeInt,
    field_validator,
)

from tracker.common.pagination import PageResponse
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


PUNCTUATION_MAPPING = frozendict(
    {
        "--": "—",
        "–": "—",  # noqa: RUF001
        "<->": "↔",
        "->": "→",
        "<-": "←",
    },
)
UP_INDEX_PATTERN = re.compile(r"(\S)\^(\S+)(\s)")

LINK_PATTERN = re.compile(
    r"\[\[([0-9a-fA-F]{8}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{4}\b-[0-9a-fA-F]{12})\]\]",
)


def _replace_quotes(string: str) -> str:
    count = string.count('"')
    if count % 2 != 0:
        raise ValueError("Quotes are not balanced")

    for _ in range(count // 2):
        string = string.replace('"', "«", 1)
        string = string.replace('"', "»", 1)
    return string


def _up_first_letter(string: str) -> str:
    if not string or string[0].isupper():
        return string
    return f"{string[0].upper()}{string[1:]}"


def _replace_punctuation(string: str) -> str:
    for src, dst in PUNCTUATION_MAPPING.items():
        string = string.replace(f" {src} ", f" {dst} ")
    return string


def _replace_inf(string: str) -> str:
    return string.replace("\\inf", "∞")


def _replace_up_index(string: str) -> str:
    return UP_INDEX_PATTERN.sub(r"\1<sup>\2</sup>\3", string)


def _dereplace_lt(string: str) -> str:
    return re.sub(r"&lt;", "<", string)


def _dereplace_gt(string: str) -> str:
    return re.sub(r"&gt;", ">", string)


NOTES_FORMATTERS = (
    _replace_quotes,
    _up_first_letter,
    _replace_punctuation,
    _replace_up_index,
    _replace_inf,
)

NOTES_DEMARKERS = (
    _dereplace_lt,
    _dereplace_gt,
)


def demark_note(string: str) -> str:
    """To show the note in update form."""
    for formatter in NOTES_DEMARKERS:
        string = formatter(string)
    return string


type Chapter = Annotated[str, Field(max_length=MAX_CHAPTER_LENGTH)]
type NoteTitle = Annotated[str, Field(max_length=MAX_NOTE_TITLE_LENGTH)]
type NoteContent = Annotated[str, Field(max_length=MAX_NOTE_CONTENT_LENGTH)]


class _NoteBody(CustomBaseModel):
    """Formatting shared by the requests that write a note."""

    @field_validator("content", check_fields=False)
    def format_content(cls, content: str) -> str:
        for formatter in NOTES_FORMATTERS:
            content = formatter(content)
        return content

    @field_validator("content", check_fields=False)
    def fix_double_spaces(cls, content: str) -> str:
        return " ".join(word for word in content.split(" ") if word)

    # Declared last: the formatters above can lengthen what the field limit let in.
    @field_validator("content", check_fields=False)
    def check_formatted_length(cls, content: str) -> str:
        if len(content) > MAX_NOTE_CONTENT_LENGTH:
            msg = f"at most {MAX_NOTE_CONTENT_LENGTH} characters after formatting"
            raise ValueError(msg)
        return content


class AddNoteRequest(_NoteBody):
    material_id: UUID
    title: NoteTitle | None = None
    content: NoteContent
    tags: Tags = Field(default_factory=list)
    link_id: UUID | None = None
    chapter: Chapter = ""
    page: NonNegativeInt = 0


class AddNoteResponse(CustomBaseModel):
    note_id: UUID


class UpdateNoteRequest(_NoteBody):
    material_id: UUID
    link_id: UUID | None
    title: NoteTitle | None
    content: NoteContent
    tags: Tags = Field(default_factory=list)
    chapter: Chapter = ""
    page: NonNegativeInt = 0


class SearchMode(StrEnum):
    """How a query finds the notes: by its words, by its meaning or by both."""

    FULLTEXT = auto()
    SEMANTIC = auto()
    HYBRID = auto()


class SearchParams(TagsSearchParams):
    material_id: UUID | None = None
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

    @field_validator("autocompletions")
    def remove_new_lines(cls, autocompletions: list[str]) -> list[str]:
        return [
            variant.replace("<br/>", "")
            .replace("<br>", "")
            .replace("\n", "")
            .replace("\r", "")
            for variant in autocompletions
        ]


class NoteTagsResponse(CustomBaseModel):
    tags: list[str]


class GetNotesMetaResponse(CustomBaseModel):
    tags: list[str]
    titles: dict[UUID, str]
    material_types: dict[UUID, MaterialTypesEnum]
    material_notes: dict[UUID, int]


class GetNotesGraphResponse(CustomBaseModel):
    iframe_srcdoc: str
    titles: dict[UUID, str]
    material_id: UUID | None


class SearchNotesItem(CustomBaseModel):
    note_id: UUID
    material_id: UUID
    title: str | None
    content: str
    tags: list[str]
    link_id: UUID | None
    chapter: str
    chapter_int: int
    page: int
    links_count: int
    cards_count: NonNegativeInt


class SearchNotesResponse(PageResponse):
    notes: list[SearchNotesItem]
    chapters: dict[UUID, list[str]]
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


class GetNoteLinksItem(CustomBaseModel):
    note_id: UUID
    info: str = ""


class GetNoteLinksResponse(PageResponse):
    link_to: GetNoteLinksItem | None
    links_from: list[GetNoteLinksItem] | None
