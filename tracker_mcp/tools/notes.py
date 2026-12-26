from typing import Annotated, Any, Final, Literal
from uuid import UUID

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools.params import (
    ADDITIVE,
    DEFAULT_PAGE_SIZE,
    OVERWRITING,
    READ_ONLY,
    NextToken,
    Order,
    PageSize,
    Tags,
    ToolRegistry,
    page_params,
    tags_query,
)


_TAGS_PATHS: Final = {"notes": "/notes/tags", "materials": "/materials/tags"}

type Page = Annotated[
    int,
    Field(ge=0, description="Page of the material the note is about"),
]
type SearchMode = Annotated[
    Literal["fulltext", "semantic", "hybrid"],
    Field(
        description=(
            "fulltext finds the notes that hold the words of the query. "
            "semantic finds the notes closest to the query by meaning, whatever "
            "their words are. hybrid ranks the notes by both."
        ),
    ),
]
type SimilarNotesLimit = Annotated[int, Field(ge=1, le=50)]
type PossibleLinksLimit = Annotated[int, Field(ge=1, le=50)]
type LinkId = Annotated[
    UUID | None,
    Field(description="Id of the note this one continues (Zettelkasten link)"),
]


def register(tools: ToolRegistry, api: TrackerClient) -> None:  # noqa: C901
    @tools.tool(annotations=READ_ONLY)
    async def search_notes(
        *,
        query: str | None = None,
        material_id: UUID | None = None,
        tags: Tags | None = None,
        mode: SearchMode = "fulltext",
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """Search the notes: by query, by material and by tags.

        Every filter is optional; without any it lists all notes. A note must carry
        every given tag. The content is Markdown as it is stored; matched_words are
        the words of it that match the query, empty for a note found by meaning only;
        for a phrase they are its separate words, not the places it was found at.
        A query that finds nothing is searched with its typos fixed: corrected_query
        then holds the query the notes belong to. Keep passing the query as it was.

        Use the mode semantic when the words of the note are not known, only what it
        is about, and hybrid when the query may hold an exact term too. Both need a
        query and return the page_size best notes, the best first: there is no next
        page, order is not applied, total_count is the number of the returned notes,
        a typo is not fixed.
        """
        return await api.get(
            "/notes/search",
            params={
                "query": query,
                "mode": mode,
                "material_id": str(material_id) if material_id else None,
                "tags_query": tags_query(tags),
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=READ_ONLY)
    async def get_note(note_id: UUID) -> dict[str, Any]:
        """Get a note with its full content; is_deleted is true for a hidden one."""
        return await api.get(f"/notes/{note_id}")

    @tools.tool(annotations=READ_ONLY)
    async def get_note_links(
        *,
        note_id: UUID,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """Get the note a note links to and the page of the notes that link to it."""
        return await api.get(
            "/notes/links",
            params={
                "note_id": str(note_id),
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_possible_note_links(
        *,
        note_id: UUID,
        limit: PossibleLinksLimit = 20,
    ) -> dict[str, Any]:
        """List the notes sharing tags with a note, the most shared tags first.

        The note it already links to is left out.
        """
        return await api.get(
            "/notes/possible-links",
            params={"note_id": str(note_id), "limit": limit},
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_similar_notes(
        *,
        note_id: UUID,
        limit: SimilarNotesLimit = 10,
    ) -> dict[str, Any]:
        """List the notes closest to a note by meaning, the closest first.

        They may share no tag and no word with the note: use it to find the notes
        about the same thing, for example the ones worth linking. The note it
        already links to is left out.
        """
        return await api.get(
            "/notes/similar",
            params={"note_id": str(note_id), "limit": limit},
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_tags(
        *,
        kind: Literal["notes", "materials"],
        material_id: Annotated[
            UUID | None,
            Field(description="For notes only: put the tags of this material first"),
        ] = None,
    ) -> dict[str, Any]:
        """List the tags in use. Reuse them when writing instead of inventing new ones."""
        if material_id and kind != "notes":
            raise ToolError("material_id applies to the tags of notes only")
        return await api.get(
            _TAGS_PATHS[kind],
            params={"material_id": str(material_id) if material_id else None},
        )

    @tools.tool(annotations=ADDITIVE)
    async def add_note(
        *,
        material_id: UUID,
        content: str,
        title: str | None = None,
        tags: Tags | None = None,
        link_id: LinkId = None,
        chapter: str = "",
        page: Page = 0,
    ) -> dict[str, Any]:
        """Add a note to a material.

        The content is Markdown. HTML is not a format: any tag is shown as text. A line
        break is shown as it is typed. Write code in backticks (name the language of a
        block: python, rust, cpp and latex are highlighted), a poem as a quote ('> ').
        Write a formula, an index too, in the LaTeX of KaTeX: $10^{25}$ or $$...$$. The
        page shows the source of a formula that defines macros or holds links.

        The tracker stores the content as it is given, except that it trims it,
        capitalizes the first character (not a letter after '**', '"' or '> ', and
        not a link) and collapses repeated spaces outside code, indentation and the
        gap after a list marker.
        Quotes, arrows and dashes become typographic only on display and never in
        code or after a backslash: write "a", ->, -- as they are.
        """
        return await api.post(
            "/notes/add",
            json={
                "material_id": str(material_id),
                "content": content,
                "title": title,
                "tags": tags or [],
                "link_id": str(link_id) if link_id else None,
                "chapter": chapter,
                "page": page,
            },
        )

    @tools.tool(annotations=OVERWRITING)
    async def update_note(
        *,
        note_id: UUID,
        content: str | None = None,
        title: str | None = None,
        tags: Tags | None = None,
        link_id: LinkId = None,
        material_id: UUID | None = None,
        chapter: str | None = None,
        page: Page | None = None,
        clear_title: bool = False,
        clear_link: bool = False,
    ) -> dict[str, Any]:
        """Change the given fields of a note; an omitted field keeps its value.

        tags replaces the whole list. clear_title and clear_link remove the title
        and the link. The format of the content is described in add_note.
        """
        if clear_title and title is not None:
            raise ToolError("Give either title or clear_title, not both")
        if clear_link and link_id is not None:
            raise ToolError("Give either link_id or clear_link, not both")
        current = (await api.get(f"/notes/{note_id}"))["note"]
        changes = {
            "content": content,
            "title": title,
            "tags": tags,
            "link_id": str(link_id) if link_id else None,
            "material_id": str(material_id) if material_id else None,
            "chapter": chapter,
            "page": page,
        }
        body = {
            name: current[name] if value is None else value
            for name, value in changes.items()
        }
        if clear_title:
            body["title"] = None
        if clear_link:
            body["link_id"] = None

        await api.patch(f"/notes/{note_id}", json=body)
        return {"note_id": str(note_id), **body}

    @tools.tool(annotations=OVERWRITING)
    async def delete_note(note_id: UUID) -> dict[str, Any]:
        """Hide a note; restore_note brings it back.

        A hidden note is left out of the searches and the lists; get_note still
        returns it. The tracker refuses to hide a note while other notes link to it.
        """
        await api.delete(f"/notes/{note_id}")
        return {"note_id": str(note_id), "is_deleted": True}

    @tools.tool(annotations=ADDITIVE)
    async def restore_note(note_id: UUID) -> dict[str, Any]:
        """Bring a deleted note back."""
        await api.post(f"/notes/{note_id}/restore")
        return {"note_id": str(note_id), "is_deleted": False}
