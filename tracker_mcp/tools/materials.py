import asyncio
import datetime as dt
from typing import Annotated, Any, Final, Literal
from urllib.parse import urlsplit
from uuid import UUID

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools.params import (
    ADDITIVE,
    DEFAULT_PAGE_SIZE,
    OVERWRITING,
    READ_ONLY,
    READ_ONLY_OPEN_WORLD,
    Author,
    MaterialType,
    NextToken,
    Order,
    PageSize,
    Tags,
    TitleQuery,
    ToolRegistry,
    page_params,
    tags_query,
)


_TITLES_PATHS: Final = {
    "all": "/materials/titles",
    "started": "/materials/read-titles",
    "reading": "/materials/reading-titles",
    "rereading": "/materials/rereading-titles",
    "with_cards": "/materials/with-cards-titles",
}
_PARSERS: Final = {
    "habr.com": "habr",
    "www.habr.com": "habr",
    "habr.ru": "habr",
    "www.habr.ru": "habr",
    "youtube.com": "youtube",
    "www.youtube.com": "youtube",
    "m.youtube.com": "youtube",
    "youtu.be": "youtube",
    "www.youtu.be": "youtube",
}

type Pages = Annotated[
    int,
    Field(ge=1, description="Pages of a book, or minutes of a lecture or a course"),
]


def _iso_date(day: dt.date | None) -> str | None:
    if day is None:
        return None
    return day.isoformat()


def _register_rereads(tools: ToolRegistry, api: TrackerClient) -> None:
    @tools.tool(annotations=READ_ONLY)
    async def list_rereading(
        *,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the completed materials being read once more, with their open rereads.

        Every item carries the id and the start date of the reread, and the pages and
        the percent read in it. A reread leaves the list when it is finished.
        """
        return await api.get(
            "/materials/rereading",
            params=page_params(page_size=page_size, next_token=next_token, order=order),
        )

    @tools.tool(annotations=ADDITIVE)
    async def start_reread(
        *,
        material_id: UUID,
        started_at: dt.date | None = None,
    ) -> dict[str, Any]:
        """Start reading a completed material once more; started_at is today if omitted.

        The reply holds the id of the reread. A material has one open reread at most.
        The tracker refuses a date in the future, before the completion of the material
        or before the end of its last reread. Log the reread with log_reading.
        """
        reread = await api.post(
            f"/materials/{material_id}/rereads",
            json={"started_at": _iso_date(started_at)},
        )
        return {"material_id": str(material_id), **reread}

    @tools.tool(annotations=ADDITIVE)
    async def finish_reread(
        *,
        material_id: UUID,
        completed_at: dt.date | None = None,
    ) -> dict[str, Any]:
        """Cancel the open reread of a material that has no records, or close a read one.

        A reread without records is deleted and is not counted: is_deleted is true and
        completed_at is null. A reread read exactly to the end is closed on
        completed_at, today when omitted; the record that reads a reread to the end
        closes it itself, so this is needed only after the pages of the material were
        changed. The tracker refuses with HTTP 400 a reread read partly or over the
        pages of the material: it stays open until log_reading reads it to the end.
        It also refuses a date in the future or before the last record of the reread.
        """
        reply = await api.post(
            f"/materials/{material_id}/rereads/complete",
            json={"completed_at": _iso_date(completed_at)},
        )
        return {"material_id": str(material_id), "is_rereading": False, **reply}


def register(tools: ToolRegistry, api: TrackerClient) -> None:  # noqa: C901
    _register_rereads(tools, api)

    @tools.tool(annotations=READ_ONLY)
    async def list_material_titles(
        *,
        scope: Literal["all", "started", "reading", "rereading", "with_cards"] = "all",
    ) -> dict[str, Any]:
        """Map material ids to titles. Use it to find the id of a material by its name.

        scope: all materials, the started ones (reading or completed), the ones being
        read now, the completed ones being read once more, or the ones that have cards.
        """
        return await api.get(_TITLES_PATHS[scope])

    @tools.tool(annotations=READ_ONLY)
    async def list_queue(
        *,
        material_type: MaterialType | None = None,
        tags: Tags | None = None,
        title_query: TitleQuery = None,
        author: Author = None,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the materials not started yet, in reading order.

        Every item carries what to expect of the material if it is started today: the
        mean amount per day of its type, the duration in days and the completion date.
        The mean is rounded to a whole amount, and the days are counted with it. All of
        them are null when nothing of the type has been read or the mean rounds to
        zero. The materials do not affect each other. A material must carry every given
        tag to match. title_match is similar when no title has every word of
        title_query, and the titles alike are listed instead.
        """
        return await api.get(
            "/materials/queue",
            params={
                "material_type": material_type,
                "tags_query": tags_query(tags),
                "title_query": title_query,
                "author": author,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_reading(
        *,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the materials being read now, the last started first.

        How far each of them is: list_reading_progress. The reading statistics of one
        of them: get_material_analytics.
        """
        return await api.get(
            "/materials/reading",
            params=page_params(page_size=page_size, next_token=next_token, order=order),
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_reading_progress() -> dict[str, Any]:
        """List how far every material being read is: percent, remaining pages and days.

        The remaining days are null when the pace of a material rounds to zero.
        """
        return await api.get("/materials/reading/progress")

    @tools.tool(annotations=READ_ONLY)
    async def list_completed(
        *,
        material_type: MaterialType | None = None,
        is_outlined: bool | None = None,
        tags: Tags | None = None,
        title_query: TitleQuery = None,
        author: Author = None,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the completed materials, the last completed first.

        The reading statistics of one of them: get_material_analytics.

        A material must carry every given tag to match. title_match is similar when
        no title has every word of title_query, and the titles alike are listed instead.
        """
        return await api.get(
            "/materials/completed",
            params={
                "material_type": material_type,
                "is_outlined": is_outlined,
                "tags_query": tags_query(tags),
                "title_query": title_query,
                "author": author,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=READ_ONLY)
    async def list_repeat_queue(
        *,
        only_outlined: bool = False,
        page_size: PageSize = DEFAULT_PAGE_SIZE,
        next_token: NextToken = None,
        order: Order = None,
    ) -> dict[str, Any]:
        """List the completed materials that are due for a repeat, most overdue first.

        Every item carries the counts of notes, cards and repeats, the date of the
        last repeat and the priority.
        """
        return await api.get(
            "/materials/repeat",
            params={
                "only_outlined": only_outlined,
                **page_params(page_size=page_size, next_token=next_token, order=order),
            },
        )

    @tools.tool(annotations=READ_ONLY)
    async def get_material(material_id: UUID) -> dict[str, Any]:
        """Get a material and its reading progress: pages read and days of reading.

        While a reread of the material is open, the progress is of the reread and
        reread_id holds its id; reread_id is null in the first reading.
        """
        material, progress = await asyncio.gather(
            api.get(f"/materials/{material_id}"),
            api.get(f"/materials/{material_id}/completion-info"),
        )
        return {**material, "progress": progress}

    @tools.tool(annotations=READ_ONLY)
    async def get_material_analytics(material_id: UUID) -> dict[str, Any]:
        """Get the reading statistics of a material being read or completed.

        The statistics hold pages read, mean per day, lost days and the count of notes.
        They are of the first reading: a reread changes none of them, and a completed
        material stays at 100 percent. rereads_count is how many times the material
        was read once more to the end; an open reread is not counted.
        The remaining pages and days and the expected completion date are null for
        a completed material. The remaining days and the date are also null when the
        pace rounds to zero.
        """
        return await api.get(f"/materials/{material_id}/analytics")

    @tools.tool(annotations=READ_ONLY_OPEN_WORLD)
    async def parse_material_link(link: str) -> dict[str, Any]:
        """Read the title, the authors and the duration behind a Habr or YouTube link.

        The reply is a draft for create_material; nothing is saved.
        """
        try:
            host = urlsplit(link).hostname or ""
        except ValueError:
            host = ""
        if not (parser := _PARSERS.get(host)):
            raise ToolError("Only Habr and YouTube links can be parsed")
        return await api.post(f"/materials/parse/{parser}", json={"link": link})

    @tools.tool(annotations=ADDITIVE)
    async def create_material(
        *,
        title: str,
        authors: str,
        pages: Pages,
        material_type: MaterialType,
        tags: Tags | None = None,
        link: str | None = None,
    ) -> dict[str, Any]:
        """Add a material to the end of the reading queue."""
        return await api.post(
            "/materials/",
            json={
                "title": title,
                "authors": authors,
                "pages": pages,
                "material_type": material_type,
                "tags": tags or [],
                "link": link,
            },
        )

    @tools.tool(annotations=OVERWRITING)
    async def update_material(
        *,
        material_id: UUID,
        title: str | None = None,
        authors: str | None = None,
        pages: Pages | None = None,
        material_type: MaterialType | None = None,
        tags: Tags | None = None,
        link: str | None = None,
        clear_link: bool = False,
    ) -> dict[str, Any]:
        """Change the given fields of a material; an omitted field keeps its value.

        tags replaces the whole list. clear_link removes the link.
        """
        if clear_link and link is not None:
            raise ToolError("Give either link or clear_link, not both")
        current = (await api.get(f"/materials/{material_id}"))["material"]
        changes = {
            "title": title,
            "authors": authors,
            "pages": pages,
            "material_type": material_type,
            "tags": tags,
            "link": link,
        }
        body = {
            "material_id": str(material_id),
            **{
                name: current[name] if value is None else value
                for name, value in changes.items()
            },
        }
        if clear_link:
            body["link"] = None

        await api.patch(f"/materials/{material_id}", json=body)
        return body

    @tools.tool(annotations=ADDITIVE)
    async def start_material(
        *,
        material_id: UUID,
        started_at: dt.date | None = None,
    ) -> dict[str, Any]:
        """Move a queued material to reading; started_at is today when omitted."""
        await api.post(
            f"/materials/{material_id}/start",
            json={"started_at": started_at.isoformat() if started_at else None},
        )
        return {"material_id": str(material_id), "is_started": True}

    @tools.tool(annotations=ADDITIVE)
    async def complete_material(
        *,
        material_id: UUID,
        completed_at: dt.date | None = None,
        is_outlined: bool = False,
    ) -> dict[str, Any]:
        """Mark a material being read as completed; completed_at is today when omitted.

        The tracker refuses it until the reading log covers every page of the material.
        """
        await api.post(
            f"/materials/{material_id}/complete",
            json={
                "completed_at": completed_at.isoformat() if completed_at else None,
                "is_outlined": is_outlined,
            },
        )
        return {"material_id": str(material_id), "is_completed": True}

    @tools.tool(annotations=ADDITIVE)
    async def outline_material(material_id: UUID) -> dict[str, Any]:
        """Mark a material as outlined: its notes are written in full."""
        await api.post(f"/materials/{material_id}/outline")
        return {"material_id": str(material_id), "is_outlined": True}

    @tools.tool(annotations=ADDITIVE)
    async def repeat_material(material_id: UUID) -> dict[str, Any]:
        """Record that a completed material was repeated today."""
        await api.post(f"/materials/{material_id}/repeat")
        return {"material_id": str(material_id), "is_repeated": True}
