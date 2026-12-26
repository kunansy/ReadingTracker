from typing import Any
from uuid import UUID

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools.params import (
    ADDITIVE,
    DEFAULT_PAGE_SIZE,
    READ_ONLY,
    NextToken,
    Order,
    PageSize,
    ToolRegistry,
    page_params,
)


def register(tools: ToolRegistry, api: TrackerClient) -> None:
    @tools.tool(annotations=READ_ONLY)
    async def list_cards(
        *,
        material_id: UUID | None = None,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the repetition cards with their notes, of one material or of all."""
        return await api.get(
            "/cards/",
            params={
                "material_id": str(material_id) if material_id else None,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=ADDITIVE)
    async def create_card(
        *,
        material_id: UUID,
        note_id: UUID,
        question: str,
        answer: str | None = None,
    ) -> dict[str, Any]:
        """Add a repetition card to a note; the note must belong to the material.

        The question and the answer are Markdown in the format described in add_note.
        They are stored as given, only trimmed.
        """
        return await api.post(
            "/cards/",
            json={
                "material_id": str(material_id),
                "note_id": str(note_id),
                "question": question,
                "answer": answer,
            },
        )
