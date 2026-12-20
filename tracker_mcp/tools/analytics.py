from typing import Annotated, Any, Final, Literal

from pydantic import Field

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools.params import READ_ONLY, ToolRegistry


_TREND_PATH: Final = "/system/analytics/trend"

MAX_TREND_DAYS: Final[int] = 3650

type TrendKind = Literal[
    "reading",
    "notes",
    "completed_materials",
    "repeated_materials",
    "outlined_materials",
]


def register(tools: ToolRegistry, api: TrackerClient) -> None:
    @tools.tool(annotations=READ_ONLY)
    async def get_tracker_statistics() -> dict[str, Any]:
        """Get the statistics of the whole tracker.

        It holds the first and last day of reading, pages read and materials completed
        per material type, mean and median pages per day, active days and the record.
        """
        return await api.get("/system/summary")

    @tools.tool(annotations=READ_ONLY)
    async def get_trend(
        *,
        kind: TrendKind,
        last_days: Annotated[
            int,
            Field(ge=1, le=MAX_TREND_DAYS, description="Length of the span in days"),
        ] = 7,
    ) -> dict[str, Any]:
        """Summarize the last days: total, mean, median, active days and the best day.

        kind: pages read, notes written, or materials completed, repeated or outlined
        per day. Values of the single days are not available. An outlined material
        without notes is not counted.
        """
        trend = await api.get(_TREND_PATH, params={"kind": kind, "last_days": last_days})
        return {"kind": kind, "last_days": last_days, "summary": trend["summary"]}
