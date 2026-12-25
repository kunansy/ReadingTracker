import datetime as dt
import itertools
from typing import Annotated, Any, Final
from uuid import UUID

from pydantic import Field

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


TITLES_BATCH_SIZE: Final[int] = 50

type Day = Annotated[dt.date | None, Field(description="A day, inclusive")]


async def _titles(api: TrackerClient, material_ids: list[str]) -> dict[str, str]:
    titles: dict[str, str] = {}
    for batch in itertools.batched(material_ids, TITLES_BATCH_SIZE, strict=False):
        reply = await api.get("/materials/titles", params={"material_ids": list(batch)})
        titles |= reply["items"]
    return titles


def register(tools: ToolRegistry, api: TrackerClient) -> None:
    @tools.tool(annotations=READ_ONLY)
    async def list_reading_log(
        *,
        material_id: UUID | None = None,
        from_date: Day = None,
        to_date: Day = None,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the reading log: pages read per day, of one material or of all.

        from_date and to_date keep the days of a span. The records hold the id of
        their material; titles maps the ids of the page to the titles, and holds
        no id of a material deleted since. reread_id is null in a record of the first
        reading, and the id of the reread in a record of reading the material once more.
        """
        page = await api.get(
            "/reading_logs/",
            params={
                "material_id": str(material_id) if material_id else None,
                "from_date": from_date.isoformat() if from_date else None,
                "to_date": to_date.isoformat() if to_date else None,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )
        material_ids = list(dict.fromkeys(item["material_id"] for item in page["items"]))
        return {**page, "titles": await _titles(api, material_ids)}

    @tools.tool(annotations=ADDITIVE)
    async def log_reading(
        *,
        material_id: UUID,
        count: Annotated[int, Field(ge=1, description="Pages read that day")],
        date: dt.date,
    ) -> dict[str, Any]:
        """Record the pages read on a date for a material being read or reread.

        A record of a completed material goes to its open reread, which start_reread
        opens; the record that reads the reread to the end finishes it. A completed
        material without an open reread is refused: call start_reread first.
        The tracker keeps one record per material and date, and refuses a date in the
        future, before the start of the material or of the reread, and more pages than
        remain.
        """
        return await api.post(
            "/reading_logs/",
            json={
                "material_id": str(material_id),
                "count": count,
                "date": date.isoformat(),
            },
        )
