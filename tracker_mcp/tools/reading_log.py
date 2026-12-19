import datetime as dt
from typing import Annotated, Any
from uuid import UUID

from mcp.server import MCPServer
from pydantic import Field

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools.params import (
    ADDITIVE,
    DEFAULT_PAGE_SIZE,
    READ_ONLY,
    NextToken,
    Order,
    PageSize,
    page_params,
)


def register(mcp: MCPServer, api: TrackerClient) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def list_reading_log(
        *,
        material_id: UUID | None = None,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the reading log: pages read per day, of one material or of all."""
        return await api.get(
            "/reading_logs/",
            params={
                "material_id": str(material_id) if material_id else None,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @mcp.tool(annotations=ADDITIVE)
    async def log_reading(
        *,
        material_id: UUID,
        count: Annotated[int, Field(ge=1, description="Pages read that day")],
        date: dt.date,
    ) -> dict[str, Any]:
        """Record the pages read on a date for a material being read.

        The tracker keeps one record per material and date, and refuses a date in the
        future or before the start of the material, and more pages than remain.
        """
        return await api.post(
            "/reading_logs/",
            json={
                "material_id": str(material_id),
                "count": count,
                "date": date.isoformat(),
            },
        )
