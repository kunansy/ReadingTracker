"""The MCP tools against the real application, database and search."""

import datetime as dt
from typing import Any

import httpx
import pytest
from mcp import Client

from tracker.auth import db as auth_db, passwords
from tracker.common import database
from tracker.main import app
from tracker.materials import db as materials_db
from tracker_mcp.client import TrackerClient
from tracker_mcp.server import build_server


USERNAME = "claude"
PASSWORD = "correct horse battery staple"
MISSING_ID = "018f4e3a-0000-7000-8000-00000000dead"


@pytest.fixture(scope="module")
def password_hash() -> str:
    return passwords.Argon2Hasher().hash(PASSWORD)


@pytest.fixture
async def user(password_hash) -> None:
    await auth_db.add_user(
        username=USERNAME,
        password_hash=password_hash,
        is_read_only=False,
        created_at=database.utcnow(),
    )


def _api(password: str = PASSWORD) -> TrackerClient:
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return TrackerClient(http, username=USERNAME, password=password)


class Tools:
    def __init__(self, client: Client) -> None:
        self._client = client

    async def __call__(self, name: str, **arguments: Any) -> dict[str, Any]:
        result = await self._client.call_tool(name, arguments)
        assert not result.is_error, result.content
        return result.structured_content

    async def error(self, name: str, **arguments: Any) -> str:
        result = await self._client.call_tool(name, arguments)
        assert result.is_error
        return result.content[0].text


async def test_a_material_goes_from_the_queue_to_completed_with_notes_and_cards(
    user,
    manticore,
):
    today = database.utc_today()
    started_at = (today - dt.timedelta(days=2)).isoformat()

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)

        material_id = (
            await tools(
                "create_material",
                title="The Book",
                authors="An Author",
                pages=30,
                material_type="book",
                tags=["python"],
            )
        )["material_id"]
        assert (await tools("list_material_titles"))["items"] == {material_id: "The Book"}
        queue = await tools("list_queue")
        assert [e["material_id"] for e in queue["items"]] == [material_id]

        updated = await tools("update_material", material_id=material_id, pages=20)
        assert updated["pages"] == 20
        assert updated["title"] == "The Book"
        assert updated["tags"] == ["python"]

        await tools("start_material", material_id=material_id, started_at=started_at)
        assert (await tools("list_material_titles", scope="reading"))["items"] == {
            material_id: "The Book",
        }
        await tools("log_reading", material_id=material_id, count=12, date=started_at)
        material = await tools("get_material", material_id=material_id)
        assert material["material"]["pages"] == 20
        assert material["progress"]["pages_read"] == 12
        assert material["progress"]["read_days"] == 1
        reading = await tools("list_reading")
        assert [
            (item["material_id"], item["started_at"]) for item in reading["items"]
        ] == [(material_id, f"{started_at}T00:00:00Z")]
        progress = await tools("list_reading_progress")
        assert progress["items"] == [
            {
                "material_id": material_id,
                "percent_completed": 60.0,
                "remaining_pages": 8,
                "remaining_days": 1,
            },
        ]
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["remaining_pages"] == 8
        log = await tools("list_reading_log", material_id=material_id)
        assert [(r["count"], r["date"]) for r in log["items"]] == [(12, started_at)]
        assert log["titles"] == {material_id: "The Book"}
        in_span = await tools("list_reading_log", from_date=started_at, to_date=started_at)
        assert [r["count"] for r in in_span["items"]] == [12]
        after = await tools("list_reading_log", from_date=today.isoformat())
        assert (after["items"], after["titles"]) == ([], {})
        assert "from_date is after to_date" in await tools.error(
            "list_reading_log", from_date=today.isoformat(), to_date=started_at
        )

        note_id = (
            await tools(
                "add_note",
                material_id=material_id,
                content="generators are lazy",
                tags=["python"],
                page=5,
            )
        )["note_id"]
        found = await tools("search_notes", query="generators")
        assert [n["note_id"] for n in found["notes"]] == [note_id]
        assert found["notes"][0]["content"] == "Generators are lazy"
        assert found["notes"][0]["matched_words"] == ["Generators"]
        assert (await tools("list_tags", kind="notes"))["tags"] == ["python"]
        assert (await tools("list_tags", kind="materials"))["tags"] == ["python"]

        second_note_id = (
            await tools(
                "add_note",
                material_id=material_id,
                content="iterators too",
                tags=["python"],
                link_id=note_id,
            )
        )["note_id"]
        possible = await tools("list_possible_note_links", note_id=note_id)
        assert [n["note_id"] for n in possible["items"]] == [second_note_id]
        # the note it already links to is left out
        possible = await tools("list_possible_note_links", note_id=second_note_id)
        assert possible["items"] == []
        links = await tools("get_note_links", note_id=note_id)
        assert [n["note_id"] for n in links["links_from"]] == [second_note_id]
        assert "HTTP 409: Note is linked from 1 notes" in await tools.error(
            "delete_note",
            note_id=note_id,
        )

        await tools("update_note", note_id=second_note_id, title="Iterators", clear_link=True)
        assert f"Note already exists, id={second_note_id}" in await tools.error(
            "add_note",
            material_id=material_id,
            content="a duplicate",
            title="Iterators",
        )
        note = (await tools("get_note", note_id=second_note_id))["note"]
        assert (note["title"], note["link_id"], note["content"], note["tags"]) == (
            "Iterators",
            None,
            "Iterators too",
            ["python"],
        )

        await tools("delete_note", note_id=second_note_id)
        assert (await tools("get_note", note_id=second_note_id))["note"]["is_deleted"]
        await tools("restore_note", note_id=second_note_id)
        assert not (await tools("get_note", note_id=second_note_id))["note"]["is_deleted"]

        card_id = (
            await tools(
                "create_card",
                material_id=material_id,
                note_id=note_id,
                question="Are generators lazy?",
                answer="Yes",
            )
        )["card_id"]
        cards = await tools("list_cards", material_id=material_id)
        assert [c["card_id"] for c in cards["items"]] == [card_id]

        assert "something is unread" in await tools.error(
            "complete_material",
            material_id=material_id,
        )
        await tools("log_reading", material_id=material_id, count=8, date=today.isoformat())
        await tools("complete_material", material_id=material_id, is_outlined=True)
        completed = await tools("list_completed", tags=["python"], is_outlined=True)
        assert [item["material_id"] for item in completed["items"]] == [
            material_id,
        ]
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["total"] == 20
        assert analytics["statistics"]["remaining_pages"] is None
        assert (await tools("list_queue"))["items"] == []

        await tools("repeat_material", material_id=material_id)

        statistics = (await tools("get_tracker_statistics"))["tracker_statistics"]
        assert statistics["total_pages_read"] == 20
        assert statistics["total_materials_completed"] == 1
        trend = await tools("get_trend", kind="reading", last_days=7)
        assert trend["summary"]["total"] == 20
        assert trend["summary"]["active_days"] == 2
        assert trend["summary"]["best_day"] == {"date": started_at, "amount": 12}
        assert set(trend) == {"kind", "last_days", "summary"}
        notes_trend = await tools("get_trend", kind="notes", last_days=7)
        assert notes_trend["summary"]["total"] == 2


async def _completed_material(tools: Tools, *, pages: int, day: dt.date) -> str:
    material_id = (
        await tools(
            "create_material",
            title="The Book",
            authors="An Author",
            pages=pages,
            material_type="book",
        )
    )["material_id"]
    await tools("start_material", material_id=material_id, started_at=day.isoformat())
    await tools("log_reading", material_id=material_id, count=pages, date=day.isoformat())
    await tools("complete_material", material_id=material_id, completed_at=day.isoformat())
    return material_id


async def test_a_reread_logged_to_the_end_is_finished_and_counted(user):
    today = database.utc_today()
    completed_at = today - dt.timedelta(days=3)
    reread_started_at = (today - dt.timedelta(days=2)).isoformat()
    yesterday = (today - dt.timedelta(days=1)).isoformat()

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        material_id = await _completed_material(tools, pages=20, day=completed_at)
        assert "HTTP 400" in await tools.error(
            "log_reading", material_id=material_id, count=1, date=yesterday
        )

        started = await tools(
            "start_reread", material_id=material_id, started_at=reread_started_at
        )
        reread_id = started["reread_id"]
        assert started["material_id"] == material_id
        assert "HTTP 400: Material already has an open reread" in await tools.error(
            "start_reread", material_id=material_id
        )
        assert (await tools("list_material_titles", scope="rereading"))["items"] == {
            material_id: "The Book",
        }

        await tools(
            "log_reading", material_id=material_id, count=12, date=reread_started_at
        )
        rereading = await tools("list_rereading")
        assert [
            (item["reread_id"], item["material_id"], item["started_at"])
            for item in rereading["items"]
        ] == [(reread_id, material_id, reread_started_at)]
        assert rereading["items"][0]["pages_read"] == 12
        assert rereading["items"][0]["percent_read"] == 60.0
        material = await tools("get_material", material_id=material_id)
        assert material["progress"]["pages_read"] == 12
        assert material["progress"]["read_days"] == 1
        assert material["progress"]["reread_id"] == reread_id
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["rereads_count"] == 0

        await tools("log_reading", material_id=material_id, count=8, date=yesterday)

        assert (await tools("list_rereading"))["items"] == []
        assert (await tools("list_material_titles", scope="rereading"))["items"] == {}
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["rereads_count"] == 1
        assert analytics["statistics"]["percent_completed"] == 100.0
        assert analytics["statistics"]["total"] == 20
        log = await tools("list_reading_log", material_id=material_id, order="asc")
        assert [(r["count"], r["reread_id"]) for r in log["items"]] == [
            (20, None),
            (12, reread_id),
            (8, reread_id),
        ]
        assert "HTTP 409: Material has no open reread" in await tools.error(
            "finish_reread", material_id=material_id
        )
        statistics = (await tools("get_tracker_statistics"))["tracker_statistics"]
        assert statistics["total_pages_read"] == 40


async def test_a_reread_takes_no_record_on_a_day_the_material_is_logged(user):
    today = database.utc_today()
    yesterday = today - dt.timedelta(days=1)

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        material_id = await _completed_material(tools, pages=10, day=yesterday)
        await tools("start_reread", material_id=material_id, started_at=yesterday.isoformat())

        refusal = await tools.error(
            "log_reading", material_id=material_id, count=10, date=yesterday.isoformat()
        )
        assert f"HTTP 400: Material already has a record on {yesterday}" in refusal
        assert (await tools("list_rereading"))["items"][0]["pages_read"] == 0

        # the reread ends today, and the next one may start the same day
        await tools("log_reading", material_id=material_id, count=10, date=today.isoformat())
        await tools("start_reread", material_id=material_id, started_at=today.isoformat())
        refusal = await tools.error(
            "log_reading", material_id=material_id, count=1, date=today.isoformat()
        )
        assert f"HTTP 400: Material already has a record on {today}" in refusal


async def test_a_reread_over_the_shortened_material_is_not_finished_by_hand(user):
    today = database.utc_today()
    yesterday = today - dt.timedelta(days=1)

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        material_id = await _completed_material(
            tools, pages=100, day=today - dt.timedelta(days=2)
        )
        await tools("start_reread", material_id=material_id, started_at=yesterday.isoformat())
        await tools(
            "log_reading", material_id=material_id, count=50, date=yesterday.isoformat()
        )

        await tools("update_material", material_id=material_id, pages=40)

        rereading = (await tools("list_rereading"))["items"]
        assert [(item["pages"], item["pages_read"]) for item in rereading] == [(40, 50)]
        assert rereading[0]["percent_read"] == 125.0
        material = await tools("get_material", material_id=material_id)
        assert material["progress"]["pages_read"] == 50
        assert "HTTP 400: There are more pages than the reread remains" in await tools.error(
            "log_reading", material_id=material_id, count=1, date=today.isoformat()
        )

        refusal = await tools.error("finish_reread", material_id=material_id)

        assert (
            "HTTP 400: Reread is not read to the end: pages reread 50, material pages 40"
        ) in refusal
        assert [item["reread_id"] for item in (await tools("list_rereading"))["items"]] == [
            rereading[0]["reread_id"],
        ]
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["rereads_count"] == 0


async def test_a_material_is_reread_a_second_and_a_third_time(user):
    today = database.utc_today()

    def ago(days: int) -> str:
        return (today - dt.timedelta(days=days)).isoformat()

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)

        async def rereads_count() -> int:
            analytics = await tools("get_material_analytics", material_id=material_id)
            assert analytics["statistics"]["percent_completed"] == 100.0
            assert analytics["statistics"]["total"] == 20
            return analytics["statistics"]["rereads_count"]

        material_id = await _completed_material(
            tools, pages=20, day=today - dt.timedelta(days=9)
        )

        first = (await tools("start_reread", material_id=material_id, started_at=ago(8)))[
            "reread_id"
        ]
        await tools("log_reading", material_id=material_id, count=20, date=ago(8))
        assert await rereads_count() == 1
        assert (await tools("list_rereading"))["items"] == []

        refusal = await tools.error("start_reread", material_id=material_id, started_at=ago(9))
        assert "HTTP 400: Start date must not be before the end of the last reread" in refusal
        # the day the first reread ended is allowed, but its record takes the day
        second = (await tools("start_reread", material_id=material_id, started_at=ago(8)))[
            "reread_id"
        ]
        assert second != first
        refusal = await tools.error(
            "log_reading", material_id=material_id, count=5, date=ago(8)
        )
        assert f"HTTP 400: Material already has a record on {ago(8)}" in refusal

        await tools("log_reading", material_id=material_id, count=5, date=ago(7))
        rereading = (await tools("list_rereading"))["items"]
        assert [
            (item["reread_id"], item["pages_read"], item["percent_read"]) for item in rereading
        ] == [(second, 5, 25.0)]
        progress = (await tools("get_material", material_id=material_id))["progress"]
        assert (progress["pages_read"], progress["read_days"], progress["reread_id"]) == (
            5,
            1,
            second,
        )
        refusal = await tools.error("finish_reread", material_id=material_id)
        assert (
            "HTTP 400: Reread is not read to the end: pages reread 5, material pages 20"
        ) in refusal
        assert await rereads_count() == 1
        await tools("log_reading", material_id=material_id, count=15, date=ago(6))
        assert await rereads_count() == 2

        await tools("start_reread", material_id=material_id)
        cancelled = await tools("finish_reread", material_id=material_id)
        assert cancelled == {
            "material_id": material_id,
            "is_rereading": False,
            "is_deleted": True,
            "completed_at": None,
        }
        assert await rereads_count() == 2

        third = (await tools("start_reread", material_id=material_id, started_at=ago(5)))[
            "reread_id"
        ]
        # the whole material fits the reread, whatever the earlier ones read
        await tools("log_reading", material_id=material_id, count=20, date=ago(5))
        assert await rereads_count() == 3
        assert (await tools("list_rereading"))["items"] == []
        progress = (await tools("get_material", material_id=material_id))["progress"]
        assert (progress["pages_read"], progress["read_days"], progress["reread_id"]) == (
            20,
            1,
            None,
        )

        log = await tools("list_reading_log", material_id=material_id, order="asc")
        assert [(r["count"], r["reread_id"]) for r in log["items"]] == [
            (20, None),
            (20, first),
            (5, second),
            (15, second),
            (20, third),
        ]
        statistics = (await tools("get_tracker_statistics"))["tracker_statistics"]
        assert statistics["total_pages_read"] == 80


async def test_finishing_a_reread_without_records_removes_it(user):
    today = database.utc_today()

    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        material_id = await _completed_material(
            tools, pages=10, day=today - dt.timedelta(days=1)
        )
        await tools("start_reread", material_id=material_id)
        rereading = await tools("list_rereading")
        assert [item["pages_read"] for item in rereading["items"]] == [0]

        finished = await tools("finish_reread", material_id=material_id)

        assert finished == {
            "material_id": material_id,
            "is_rereading": False,
            "is_deleted": True,
            "completed_at": None,
        }
        assert (await tools("list_rereading"))["items"] == []
        analytics = await tools("get_material_analytics", material_id=material_id)
        assert analytics["statistics"]["rereads_count"] == 0
        log = await tools("list_reading_log", material_id=material_id)
        assert [r["reread_id"] for r in log["items"]] == [None]
        # the removed reread does not stand in the way of a new one
        await tools("start_reread", material_id=material_id)


async def test_pages_of_a_listing_are_walked_with_the_next_token(user):
    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        for number in range(3):
            await tools(
                "create_material",
                title=f"Book {number}",
                authors="An Author",
                pages=10,
                material_type="book",
            )

        first = await tools("list_queue", page_size=2)
        second = await tools("list_queue", page_size=2, next_token=first["next_token"])

        titles = [e["title"] for e in first["items"] + second["items"]]
        assert sorted(titles) == ["Book 0", "Book 1", "Book 2"]
        assert second["next_token"] is None
        assert "HTTP 400: Invalid nextToken" in await tools.error(
            "list_queue",
            page_size=1,
            next_token=first["next_token"],
        )


async def test_a_missing_material_is_reported_to_the_model(user):
    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)

        assert "HTTP 404: NotFoundError" in await tools.error(
            "get_material",
            material_id=MISSING_ID,
        )
        assert "HTTP 404: NotFoundError" in await tools.error(
            "update_material",
            material_id=MISSING_ID,
            title="New",
        )


async def test_a_wrong_password_is_reported_and_tried_once(user, mocker):
    verify = mocker.spy(passwords, "verify")

    async with Client(
        build_server(_api(password="a wrong password"), is_read_only=False)
    ) as client:
        tools = Tools(client)

        first = await tools.error("list_queue")
        second = await tools.error("list_reading")

    assert "HTTP 401: Login to the tracker failed: Invalid username or password" in first
    assert "refused the credentials of the MCP server" in second
    assert verify.await_count == 1


async def test_the_tracker_refuses_the_writes_of_a_read_only_user(user, mocker):
    get_html = mocker.patch.object(
        materials_db, "get_html", mocker.AsyncMock(return_value="<html></html>")
    )
    async with Client(build_server(_api(), is_read_only=False)) as client:
        tools = Tools(client)
        material_id = (
            await tools(
                "create_material",
                title="The Book",
                authors="An Author",
                pages=10,
                material_type="book",
            )
        )["material_id"]
        await auth_db.set_read_only(username=USERNAME, is_read_only=True)

        refusals = [
            await tools.error(
                "add_note", material_id=material_id, content="A note", page=1
            ),
            await tools.error("update_material", material_id=material_id, pages=20),
            await tools.error("start_material", material_id=material_id),
        ]
        queue = await tools("list_queue")
        parsed = await tools.error(
            "parse_material_link", link="https://habr.com/ru/articles/1/"
        )

        await auth_db.set_read_only(username=USERNAME, is_read_only=False)
        await tools("start_material", material_id=material_id)

    assert all("HTTP 403: Read-only user" in refusal for refusal in refusals)
    assert [e["pages"] for e in queue["items"]] == [10]
    # The parser has run and refused the page: the request was not stopped as a write.
    get_html.assert_awaited_once_with("https://habr.com/ru/articles/1/")
    assert "HTTP 400" in parsed


async def test_a_read_only_server_reads_as_a_read_only_user(user):
    await auth_db.set_read_only(username=USERNAME, is_read_only=True)

    async with Client(build_server(_api(), is_read_only=True)) as client:
        tools = Tools(client)

        assert (await tools("list_queue"))["items"] == []
        log = await tools("list_reading_log", from_date="2026-01-01")
        assert (log["items"], log["titles"]) == ([], {})
        assert (await tools("list_rereading"))["items"] == []
        assert "Unknown tool: start_reread" in await tools.error(
            "start_reread", material_id=MISSING_ID
        )
        assert "Unknown tool: add_note" in await tools.error(
            "add_note", material_id=MISSING_ID, content="A note"
        )
