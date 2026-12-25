from typing import get_args

import annotated_types
import orjson
import pytest
from mcp import Client

from tests.unit.tracker_mcp.conftest import call_tool
from tests.unit.tracker_mcp.samples import (
    LINK_ID,
    MATERIAL,
    MATERIAL_ID,
    NOTE,
    NOTE_ID,
    REREAD_ID,
)
from tracker.api.v1 import notes as notes_api
from tracker.notes import schemas as notes_schemas
from tracker_mcp.tools import notes as notes_tools
from tracker_mcp.server import (
    INSTRUCTIONS,
    READ_ONLY_INSTRUCTIONS,
    SERVER_NAME,
    build_server,
)


READ_TOOLS = {
    "list_material_titles",
    "list_queue",
    "list_reading",
    "list_rereading",
    "list_reading_progress",
    "get_material_analytics",
    "list_completed",
    "list_repeat_queue",
    "get_material",
    "parse_material_link",
    "search_notes",
    "get_note",
    "get_note_links",
    "list_possible_note_links",
    "list_similar_notes",
    "list_tags",
    "list_reading_log",
    "list_cards",
    "get_tracker_statistics",
    "get_trend",
}
DESTRUCTIVE_TOOLS = {"update_material", "update_note", "delete_note"}
ADDITIVE_TOOLS = {
    "create_material",
    "start_material",
    "complete_material",
    "start_reread",
    "finish_reread",
    "outline_material",
    "repeat_material",
    "add_note",
    "restore_note",
    "log_reading",
    "create_card",
}

PAGE = {"page_size": "10"}


def _body(request):
    return orjson.loads(request.content)


def _query(request):
    return dict(request.url.params)


async def _tools(api, *, is_read_only=False):
    async with Client(build_server(api, is_read_only=is_read_only)) as client:
        return {tool.name: tool for tool in (await client.list_tools()).tools}


async def test_server_names_itself_and_explains_the_tracker(api):
    async with Client(build_server(api, is_read_only=False)) as client:
        name, instructions = client.server_info.name, client.instructions

    assert name == SERVER_NAME == "reading-tracker"
    assert instructions == INSTRUCTIONS
    assert "read-only" not in instructions


async def test_read_only_server_says_that_it_cannot_write(api):
    async with Client(build_server(api, is_read_only=True)) as client:
        instructions = client.instructions

    assert instructions == READ_ONLY_INSTRUCTIONS
    assert instructions.startswith(INSTRUCTIONS)
    assert instructions.endswith(
        "This server is read-only: it has no tools that change the tracker."
    )


async def test_read_only_server_has_only_the_tools_that_read(api):
    tools = await _tools(api, is_read_only=True)

    assert set(tools) == READ_TOOLS
    assert all(tool.annotations.read_only_hint is True for tool in tools.values())


@pytest.mark.parametrize("name", sorted(DESTRUCTIVE_TOOLS | ADDITIVE_TOOLS))
async def test_read_only_server_does_not_know_a_tool_that_writes(tracker, api, name):
    result = await call_tool(api, name, {}, is_read_only=True)

    assert result.is_error
    assert f"Unknown tool: {name}" in result.content[0].text
    assert tracker.requests == []


async def test_read_only_server_still_reads(tracker, api):
    tracker.respond("GET", "/api/v1/materials/titles", json={"items": {}})

    result = await call_tool(api, "list_material_titles", is_read_only=True)

    assert result.structured_content == {"items": {}}


async def test_listing_the_tools_does_not_touch_the_tracker(tracker, api):
    await _tools(api)

    assert tracker.requests == []


async def test_every_tool_is_read_only_destructive_or_additive(api):
    tools = await _tools(api)

    assert set(tools) == READ_TOOLS | DESTRUCTIVE_TOOLS | ADDITIVE_TOOLS
    for name, tool in tools.items():
        hints = tool.annotations
        assert hints.read_only_hint is (name in READ_TOOLS), name
        if name not in READ_TOOLS:
            assert hints.destructive_hint is (name in DESTRUCTIVE_TOOLS), name


async def test_every_tool_and_argument_is_described(api):
    tools = await _tools(api)

    for name, tool in tools.items():
        assert tool.description, name
        assert tool.input_schema.get("additionalProperties", True) is not None


@pytest.mark.parametrize(
    ("scope", "path"),
    [
        ("all", "/api/v1/materials/titles"),
        ("started", "/api/v1/materials/read-titles"),
        ("reading", "/api/v1/materials/reading-titles"),
        ("rereading", "/api/v1/materials/rereading-titles"),
        ("with_cards", "/api/v1/materials/with-cards-titles"),
    ],
)
async def test_list_material_titles_reads_the_scope(tracker, api, scope, path):
    tracker.respond("GET", path, json={"items": {MATERIAL_ID: "Title"}})

    result = await call_tool(api, "list_material_titles", {"scope": scope})

    assert result.structured_content == {"items": {MATERIAL_ID: "Title"}}
    assert [r.url.path for r in tracker.calls] == [path]


async def test_list_material_titles_defaults_to_all(tracker, api):
    await call_tool(api, "list_material_titles")

    assert tracker.calls[0].url.path == "/api/v1/materials/titles"


@pytest.mark.parametrize(
    ("name", "path", "arguments", "query"),
    [
        ("list_queue", "/api/v1/materials/queue", {}, {}),
        (
            "list_queue",
            "/api/v1/materials/queue",
            {
                "material_type": "lecture",
                "tags": ["a", "b"],
                "title_query": "память мозг",
                "author": "Кандель",
            },
            {
                "material_type": "lecture",
                "tags_query": "a b",
                "title_query": "память мозг",
                "author": "Кандель",
            },
        ),
        ("list_reading", "/api/v1/materials/reading", {}, {}),
        ("list_rereading", "/api/v1/materials/rereading", {}, {}),
        ("list_completed", "/api/v1/materials/completed", {}, {}),
        (
            "list_completed",
            "/api/v1/materials/completed",
            {
                "material_type": "book",
                "is_outlined": False,
                "tags": ["a", "b"],
                "title_query": "память",
                "author": "Кандель",
            },
            {
                "material_type": "book",
                "is_outlined": "false",
                "tags_query": "a b",
                "title_query": "память",
                "author": "Кандель",
            },
        ),
        (
            "list_repeat_queue",
            "/api/v1/materials/repeat",
            {},
            {"only_outlined": "false"},
        ),
        (
            "list_repeat_queue",
            "/api/v1/materials/repeat",
            {"only_outlined": True},
            {"only_outlined": "true"},
        ),
        ("search_notes", "/api/v1/notes/search", {}, {"mode": "fulltext"}),
        (
            "search_notes",
            "/api/v1/notes/search",
            {"query": "word", "material_id": MATERIAL_ID, "tags": ["a"]},
            {
                "query": "word",
                "material_id": MATERIAL_ID,
                "tags_query": "a",
                "mode": "fulltext",
            },
        ),
        (
            "search_notes",
            "/api/v1/notes/search",
            {"query": "what it is about", "mode": "semantic"},
            {"query": "what it is about", "mode": "semantic"},
        ),
        (
            "search_notes",
            "/api/v1/notes/search",
            {"query": "a term", "mode": "hybrid"},
            {"query": "a term", "mode": "hybrid"},
        ),
        (
            "get_note_links",
            "/api/v1/notes/links",
            {"note_id": NOTE_ID},
            {"note_id": NOTE_ID},
        ),
        ("list_cards", "/api/v1/cards/", {}, {}),
        (
            "list_cards",
            "/api/v1/cards/",
            {"material_id": MATERIAL_ID},
            {"material_id": MATERIAL_ID},
        ),
    ],
)
async def test_listing_sends_its_filters_and_a_page_of_ten(
    tracker,
    api,
    name,
    path,
    arguments,
    query,
):
    reply = {"items": [1], "next_token": "next", "total_count": 11}
    tracker.respond("GET", path, json=reply)

    result = await call_tool(api, name, arguments)

    assert result.structured_content == reply
    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("GET", path)
    assert _query(request) == {**query, **PAGE}


@pytest.mark.parametrize(
    "name",
    [
        "list_queue",
        "list_reading",
        "list_rereading",
        "list_completed",
        "list_repeat_queue",
        "search_notes",
    ],
)
async def test_listing_passes_the_page_arguments(tracker, api, name):
    await call_tool(
        api,
        name,
        {"page_size": 100, "next_token": "token", "order": "asc"},
    )

    query = _query(tracker.calls[0])
    assert (query["page_size"], query["next_token"], query["order"]) == (
        "100",
        "token",
        "asc",
    )


LOGS_PATH = "/api/v1/reading_logs/"
TITLES_PATH = "/api/v1/materials/titles"


def _log(material_id: str) -> dict[str, object]:
    return {
        "log_id": LINK_ID,
        "material_id": material_id,
        "count": 3,
        "date": "2026-12-01",
        "reread_id": None,
    }


def _material_id(number: int) -> str:
    return f"018f4e3a-0000-7000-8000-{number:012d}"


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        ({}, {}),
        ({"material_id": MATERIAL_ID}, {"material_id": MATERIAL_ID}),
        (
            {"from_date": "2026-11-20", "to_date": "2026-12-19"},
            {"from_date": "2026-11-20", "to_date": "2026-12-19"},
        ),
        (
            {"page_size": 100, "next_token": "token", "order": "asc"},
            {"page_size": "100", "next_token": "token", "order": "asc"},
        ),
    ],
    ids=["no filters", "material", "dates", "page"],
)
async def test_list_reading_log_sends_its_filters(tracker, api, arguments, query):
    tracker.respond("GET", LOGS_PATH, json={"items": [], "next_token": None})

    await call_tool(api, "list_reading_log", arguments)

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("GET", LOGS_PATH)
    assert _query(request) == {**PAGE, **query}


@pytest.mark.parametrize("is_read_only", [False, True])
async def test_list_reading_log_adds_the_titles_of_its_materials(
    tracker, api, is_read_only
):
    other_id = _material_id(9)
    page = {
        "items": [
            _log(MATERIAL_ID),
            _log(other_id),
            {**_log(MATERIAL_ID), "reread_id": REREAD_ID},
        ],
        "next_token": "next",
        "total_count": 11,
    }
    titles = {MATERIAL_ID: "Title", other_id: "Other"}
    tracker.respond("GET", LOGS_PATH, json=page)
    tracker.respond("GET", TITLES_PATH, json={"items": titles})

    result = await call_tool(api, "list_reading_log", is_read_only=is_read_only)

    assert result.structured_content == {**page, "titles": titles}
    logs, titles_call = tracker.calls
    assert titles_call.url.path == TITLES_PATH
    assert titles_call.url.params.get_list("material_ids") == [MATERIAL_ID, other_id]


async def test_list_reading_log_of_an_empty_page_asks_for_no_titles(tracker, api):
    page = {"items": [], "next_token": None, "total_count": 0}
    tracker.respond("GET", LOGS_PATH, json=page)

    result = await call_tool(api, "list_reading_log")

    assert result.structured_content == {**page, "titles": {}}
    assert [r.url.path for r in tracker.calls] == [LOGS_PATH]


async def test_list_reading_log_asks_for_titles_in_batches_of_fifty(tracker, api):
    material_ids = [_material_id(number) for number in range(51)]
    tracker.respond(
        "GET",
        LOGS_PATH,
        json={"items": [_log(id_) for id_ in material_ids], "next_token": None},
    )
    tracker.respond("GET", TITLES_PATH, json={"items": {material_ids[0]: "First"}})
    tracker.respond("GET", TITLES_PATH, json={"items": {material_ids[50]: "Last"}})

    result = await call_tool(api, "list_reading_log", {"page_size": 100})

    assert result.structured_content["titles"] == {
        material_ids[0]: "First",
        material_ids[50]: "Last",
    }
    batches = [r.url.params.get_list("material_ids") for r in tracker.calls[1:]]
    assert batches == [material_ids[:50], material_ids[50:]]


@pytest.mark.parametrize("page_size", [0, 101])
async def test_listing_refuses_a_page_size_out_of_range(tracker, api, page_size):
    result = await call_tool(api, "list_cards", {"page_size": page_size})

    assert result.is_error
    assert tracker.requests == []


@pytest.mark.parametrize(
    ("name", "arguments", "path"),
    [
        ("list_reading_progress", {}, "/api/v1/materials/reading/progress"),
        (
            "get_material_analytics",
            {"material_id": MATERIAL_ID},
            f"/api/v1/materials/{MATERIAL_ID}/analytics",
        ),
    ],
)
async def test_reading_numbers_are_read_from_their_own_routes(
    tracker, api, name, arguments, path
):
    tracker.respond("GET", path, json={"items": []})

    result = await call_tool(api, name, arguments)

    assert result.structured_content == {"items": []}
    assert _query(tracker.calls[0]) == {}


async def test_get_material_joins_the_material_and_its_progress(tracker, api):
    progress = {"material_pages": 100, "pages_read": 40, "read_days": 4}
    tracker.respond(
        "GET", f"/api/v1/materials/{MATERIAL_ID}", json={"material": MATERIAL}
    )
    tracker.respond(
        "GET",
        f"/api/v1/materials/{MATERIAL_ID}/completion-info",
        json=progress,
    )

    result = await call_tool(api, "get_material", {"material_id": MATERIAL_ID})

    assert result.structured_content == {"material": MATERIAL, "progress": progress}


async def test_a_malformed_id_is_refused_before_any_request(tracker, api):
    result = await call_tool(api, "get_material", {"material_id": "../auth/logout"})

    assert result.is_error
    assert tracker.requests == []


@pytest.mark.parametrize(
    ("link", "parser"),
    [
        ("https://habr.com/ru/articles/1/", "habr"),
        ("https://www.habr.com/ru/articles/1/", "habr"),
        ("https://habr.ru/ru/articles/1/", "habr"),
        ("https://www.youtube.com/watch?v=abc", "youtube"),
        ("https://m.youtube.com/watch?v=abc", "youtube"),
        ("https://youtu.be/abc", "youtube"),
        ("https://www.youtu.be/abc", "youtube"),
        ("https://youtube.com/watch?v=abc", "youtube"),
        ("https://www.habr.ru/ru/articles/1/", "habr"),
    ],
)
async def test_parse_material_link_picks_the_parser_by_host(tracker, api, link, parser):
    path = f"/api/v1/materials/parse/{parser}"
    tracker.respond("POST", path, json={"title": "Parsed"})

    result = await call_tool(api, "parse_material_link", {"link": link})

    assert result.structured_content == {"title": "Parsed"}
    assert tracker.calls[0].url.path == path
    assert _body(tracker.calls[0]) == {"link": link}


@pytest.mark.parametrize(
    "link",
    [
        "https://example.test/",
        "https://habr.com.evil.test/",
        "https://www.m.youtube.com/watch?v=abc",
        "https://www.www.habr.com/ru/articles/1/",
        "",
        "http://[::1",
    ],
)
async def test_parse_material_link_refuses_another_host(tracker, api, link):
    result = await call_tool(api, "parse_material_link", {"link": link})

    assert result.is_error
    assert "Only Habr and YouTube links can be parsed" in result.content[0].text
    assert tracker.requests == []


async def test_create_material_sends_the_material(tracker, api):
    tracker.respond("POST", "/api/v1/materials/", json={"material_id": MATERIAL_ID})

    result = await call_tool(
        api,
        "create_material",
        {"title": "T", "authors": "A", "pages": 5, "material_type": "book"},
    )

    assert result.structured_content == {"material_id": MATERIAL_ID}
    assert _body(tracker.calls[0]) == {
        "title": "T",
        "authors": "A",
        "pages": 5,
        "material_type": "book",
        "tags": [],
        "link": None,
    }


async def test_create_material_refuses_an_unknown_type(tracker, api):
    result = await call_tool(
        api,
        "create_material",
        {"title": "T", "authors": "A", "pages": 5, "material_type": "podcast"},
    )

    assert result.is_error
    assert tracker.requests == []


@pytest.mark.parametrize(
    ("arguments", "changed"),
    [
        ({}, {}),
        ({"title": "New"}, {"title": "New"}),
        ({"authors": "New"}, {"authors": "New"}),
        ({"pages": 5}, {"pages": 5}),
        ({"material_type": "course"}, {"material_type": "course"}),
        ({"tags": ["new"]}, {"tags": ["new"]}),
        ({"tags": []}, {"tags": []}),
        ({"link": "https://new.test/"}, {"link": "https://new.test/"}),
        ({"clear_link": True}, {"link": None}),
    ],
)
async def test_update_material_changes_only_the_given_fields(
    tracker,
    api,
    arguments,
    changed,
):
    tracker.respond(
        "GET", f"/api/v1/materials/{MATERIAL_ID}", json={"material": MATERIAL}
    )
    tracker.respond("PATCH", f"/api/v1/materials/{MATERIAL_ID}", status=204)
    expected = {
        "material_id": MATERIAL_ID,
        "title": "Old title",
        "authors": "Old author",
        "pages": 100,
        "material_type": "book",
        "tags": ["old"],
        "link": "https://old.test/",
        **changed,
    }

    result = await call_tool(
        api,
        "update_material",
        {"material_id": MATERIAL_ID, **arguments},
    )

    assert [r.method for r in tracker.calls] == ["GET", "PATCH"]
    assert _body(tracker.calls[1]) == expected
    assert result.structured_content == expected


async def test_update_material_does_not_write_when_the_material_is_missing(tracker, api):
    tracker.respond(
        "GET",
        f"/api/v1/materials/{MATERIAL_ID}",
        status=404,
        json={"detail": "NotFoundError: no material"},
    )

    result = await call_tool(
        api,
        "update_material",
        {"material_id": MATERIAL_ID, "title": "New"},
    )

    assert result.is_error
    assert "HTTP 404: NotFoundError: no material" in result.content[0].text
    assert [r.method for r in tracker.calls] == ["GET"]


@pytest.mark.parametrize(
    ("name", "arguments", "path", "body", "reply"),
    [
        ("start_material", {}, "start", {"started_at": None}, {"is_started": True}),
        (
            "start_material",
            {"started_at": "2026-12-01"},
            "start",
            {"started_at": "2026-12-01"},
            {"is_started": True},
        ),
        (
            "complete_material",
            {},
            "complete",
            {"completed_at": None, "is_outlined": False},
            {"is_completed": True},
        ),
        (
            "complete_material",
            {"completed_at": "2026-12-02", "is_outlined": True},
            "complete",
            {"completed_at": "2026-12-02", "is_outlined": True},
            {"is_completed": True},
        ),
        ("outline_material", {}, "outline", None, {"is_outlined": True}),
        ("repeat_material", {}, "repeat", None, {"is_repeated": True}),
    ],
)
async def test_material_transition_posts_to_its_route(
    tracker,
    api,
    name,
    arguments,
    path,
    body,
    reply,
):
    route = f"/api/v1/materials/{MATERIAL_ID}/{path}"
    tracker.respond("POST", route, status=204)

    result = await call_tool(api, name, {"material_id": MATERIAL_ID, **arguments})

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("POST", route)
    assert (_body(request) if request.content else None) == body
    assert result.structured_content == {"material_id": MATERIAL_ID, **reply}


async def test_a_refused_transition_is_a_tool_error_with_the_reason(tracker, api):
    tracker.respond(
        "POST",
        f"/api/v1/materials/{MATERIAL_ID}/complete",
        status=400,
        json={"detail": "Invalid pages count, something is unread"},
    )

    result = await call_tool(api, "complete_material", {"material_id": MATERIAL_ID})

    assert result.is_error
    assert result.structured_content is None
    assert result.content[0].text.endswith(
        "HTTP 400: Invalid pages count, something is unread",
    )


@pytest.mark.parametrize(
    ("arguments", "body"),
    [
        ({}, {"started_at": None}),
        ({"started_at": "2026-12-03"}, {"started_at": "2026-12-03"}),
    ],
)
async def test_start_reread_returns_the_id_of_the_reread(tracker, api, arguments, body):
    route = f"/api/v1/materials/{MATERIAL_ID}/rereads"
    tracker.respond("POST", route, json={"reread_id": REREAD_ID}, status=201)

    result = await call_tool(api, "start_reread", {"material_id": MATERIAL_ID, **arguments})

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("POST", route)
    assert _body(request) == body
    assert result.structured_content == {
        "material_id": MATERIAL_ID,
        "reread_id": REREAD_ID,
    }


@pytest.mark.parametrize(
    ("arguments", "body", "reply"),
    [
        ({}, {"completed_at": None}, {"is_deleted": True, "completed_at": None}),
        (
            {"completed_at": "2026-12-04"},
            {"completed_at": "2026-12-04"},
            {"is_deleted": False, "completed_at": "2026-12-04"},
        ),
    ],
    ids=["cancelled", "closed"],
)
async def test_finish_reread_tells_whether_the_reread_was_cancelled_or_closed(
    tracker, api, arguments, body, reply
):
    route = f"/api/v1/materials/{MATERIAL_ID}/rereads/complete"
    tracker.respond("POST", route, json=reply)

    result = await call_tool(api, "finish_reread", {"material_id": MATERIAL_ID, **arguments})

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("POST", route)
    assert _body(request) == body
    assert result.structured_content == {
        "material_id": MATERIAL_ID,
        "is_rereading": False,
        **reply,
    }


@pytest.mark.parametrize(
    ("name", "path", "status", "detail"),
    [
        ("start_reread", "rereads", 400, "Material already has an open reread"),
        ("start_reread", "rereads", 409, "Material already has an open reread"),
        ("start_reread", "rereads", 400, "Material is not completed"),
        ("finish_reread", "rereads/complete", 409, "Material has no open reread"),
        (
            "finish_reread",
            "rereads/complete",
            400,
            "Reread is not read to the end: pages reread 50, material pages 100",
        ),
    ],
)
async def test_a_refused_reread_is_a_tool_error_with_the_reason(
    tracker, api, name, path, status, detail
):
    tracker.respond(
        "POST",
        f"/api/v1/materials/{MATERIAL_ID}/{path}",
        status=status,
        json={"detail": detail},
    )

    result = await call_tool(api, name, {"material_id": MATERIAL_ID})

    assert result.is_error
    assert result.structured_content is None
    assert result.content[0].text.endswith(f"HTTP {status}: {detail}")


@pytest.mark.parametrize("name", ["start_reread", "finish_reread"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"material_id": "not-an-id"},
        {"material_id": MATERIAL_ID, "started_at": "yesterday", "completed_at": "soon"},
    ],
)
async def test_a_reread_refuses_a_bad_id_or_date(tracker, api, name, arguments):
    result = await call_tool(api, name, arguments)

    assert result.is_error
    assert tracker.requests == []


async def test_get_note_reads_the_note(tracker, api):
    tracker.respond("GET", f"/api/v1/notes/{NOTE_ID}", json={"note": NOTE})

    result = await call_tool(api, "get_note", {"note_id": NOTE_ID})

    assert result.structured_content == {"note": NOTE}


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        ({"note_id": NOTE_ID}, {"note_id": NOTE_ID, "limit": "20"}),
        ({"note_id": NOTE_ID, "limit": 3}, {"note_id": NOTE_ID, "limit": "3"}),
    ],
    ids=["default-limit", "limit"],
)
async def test_list_possible_note_links_asks_for_the_note(tracker, api, arguments, query):
    tracker.respond("GET", "/api/v1/notes/possible-links", json={"items": []})

    result = await call_tool(api, "list_possible_note_links", arguments)

    assert result.structured_content == {"items": []}
    assert _query(tracker.calls[0]) == query


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        ({"note_id": NOTE_ID}, {"note_id": NOTE_ID, "limit": "10"}),
        ({"note_id": NOTE_ID, "limit": 3}, {"note_id": NOTE_ID, "limit": "3"}),
    ],
    ids=["default-limit", "limit"],
)
async def test_list_similar_notes_asks_for_the_closest_notes(
    tracker, api, arguments, query
):
    reply = {"items": [{"note_id": NOTE_ID, "content": "closest"}]}
    tracker.respond("GET", "/api/v1/notes/similar", json=reply)

    result = await call_tool(api, "list_similar_notes", arguments)

    assert result.structured_content == reply
    assert _query(tracker.calls[0]) == query


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("search_notes", {"mode": "fuzzy"}),
        ("list_similar_notes", {"note_id": NOTE_ID, "limit": 0}),
        ("list_similar_notes", {"note_id": NOTE_ID, "limit": 51}),
        ("list_possible_note_links", {"note_id": NOTE_ID, "limit": 0}),
        ("list_possible_note_links", {"note_id": NOTE_ID, "limit": 51}),
    ],
)
async def test_search_by_meaning_refuses_invalid_arguments(tracker, api, name, arguments):
    result = await call_tool(api, name, arguments)

    assert result.is_error
    assert tracker.calls == []


@pytest.mark.parametrize(
    ("arguments", "path", "query"),
    [
        ({"kind": "notes"}, "/api/v1/notes/tags", {}),
        (
            {"kind": "notes", "material_id": MATERIAL_ID},
            "/api/v1/notes/tags",
            {"material_id": MATERIAL_ID},
        ),
        ({"kind": "materials"}, "/api/v1/materials/tags", {}),
    ],
)
async def test_list_tags_reads_the_tags_of_the_kind(tracker, api, arguments, path, query):
    tracker.respond("GET", path, json={"tags": ["a"]})

    result = await call_tool(api, "list_tags", arguments)

    assert result.structured_content == {"tags": ["a"]}
    assert tracker.calls[0].url.path == path
    assert _query(tracker.calls[0]) == query


async def test_list_tags_refuses_a_material_for_the_tags_of_materials(tracker, api):
    result = await call_tool(
        api, "list_tags", {"kind": "materials", "material_id": MATERIAL_ID}
    )

    assert result.is_error
    assert "material_id applies to the tags of notes only" in result.content[0].text
    assert tracker.requests == []


@pytest.mark.parametrize(
    ("arguments", "body"),
    [
        (
            {},
            {"title": None, "tags": [], "link_id": None, "chapter": "", "page": 0},
        ),
        (
            {
                "title": "Title",
                "tags": ["a"],
                "link_id": LINK_ID,
                "chapter": "2",
                "page": 3,
            },
            {
                "title": "Title",
                "tags": ["a"],
                "link_id": LINK_ID,
                "chapter": "2",
                "page": 3,
            },
        ),
    ],
)
async def test_add_note_sends_the_note(tracker, api, arguments, body):
    tracker.respond("POST", "/api/v1/notes/add", json={"note_id": NOTE_ID})

    result = await call_tool(
        api,
        "add_note",
        {"material_id": MATERIAL_ID, "content": "Content", **arguments},
    )

    assert result.structured_content == {"note_id": NOTE_ID}
    assert _body(tracker.calls[0]) == {
        "material_id": MATERIAL_ID,
        "content": "Content",
        **body,
    }


@pytest.mark.parametrize(
    ("arguments", "changed"),
    [
        ({}, {}),
        ({"content": "New"}, {"content": "New"}),
        ({"title": "New"}, {"title": "New"}),
        ({"tags": ["new"]}, {"tags": ["new"]}),
        ({"tags": []}, {"tags": []}),
        ({"link_id": MATERIAL_ID}, {"link_id": MATERIAL_ID}),
        ({"material_id": LINK_ID}, {"material_id": LINK_ID}),
        ({"chapter": ""}, {"chapter": ""}),
        ({"page": 0}, {"page": 0}),
        ({"clear_title": True}, {"title": None}),
        ({"clear_link": True}, {"link_id": None}),
    ],
)
async def test_update_note_changes_only_the_given_fields(
    tracker, api, arguments, changed
):
    tracker.respond("GET", f"/api/v1/notes/{NOTE_ID}", json={"note": NOTE})
    tracker.respond("PATCH", f"/api/v1/notes/{NOTE_ID}", status=204)
    expected = {
        "content": "Old content",
        "title": "Old title",
        "tags": ["old"],
        "link_id": LINK_ID,
        "material_id": MATERIAL_ID,
        "chapter": "1",
        "page": 7,
        **changed,
    }

    result = await call_tool(api, "update_note", {"note_id": NOTE_ID, **arguments})

    assert [r.method for r in tracker.calls] == ["GET", "PATCH"]
    assert _body(tracker.calls[1]) == expected
    assert result.structured_content == {"note_id": NOTE_ID, **expected}


async def test_delete_note_hides_the_note(tracker, api):
    tracker.respond("DELETE", f"/api/v1/notes/{NOTE_ID}", status=204)

    result = await call_tool(api, "delete_note", {"note_id": NOTE_ID})

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("DELETE", f"/api/v1/notes/{NOTE_ID}")
    assert result.structured_content == {"note_id": NOTE_ID, "is_deleted": True}


async def test_delete_note_reports_the_notes_that_link_to_it(tracker, api):
    tracker.respond(
        "DELETE",
        f"/api/v1/notes/{NOTE_ID}",
        status=409,
        json={"detail": "Note is linked from 2 notes"},
    )

    result = await call_tool(api, "delete_note", {"note_id": NOTE_ID})

    assert result.is_error
    assert "HTTP 409: Note is linked from 2 notes" in result.content[0].text


async def test_restore_note_brings_the_note_back(tracker, api):
    route = f"/api/v1/notes/{NOTE_ID}/restore"
    tracker.respond("POST", route, status=204)

    result = await call_tool(api, "restore_note", {"note_id": NOTE_ID})

    request = tracker.calls[0]
    assert (request.method, request.url.path) == ("POST", route)
    assert result.structured_content == {"note_id": NOTE_ID, "is_deleted": False}


async def test_log_reading_sends_the_record(tracker, api):
    tracker.respond("POST", "/api/v1/reading_logs/", json={"log_id": NOTE_ID}, status=201)

    result = await call_tool(
        api,
        "log_reading",
        {"material_id": MATERIAL_ID, "count": 12, "date": "2026-12-01"},
    )

    assert result.structured_content == {"log_id": NOTE_ID}
    assert _body(tracker.calls[0]) == {
        "material_id": MATERIAL_ID,
        "count": 12,
        "date": "2026-12-01",
    }


@pytest.mark.parametrize(
    "arguments",
    [{"count": 0, "date": "2026-12-01"}, {"count": 1, "date": "yesterday"}],
)
async def test_log_reading_refuses_a_bad_count_or_date(tracker, api, arguments):
    result = await call_tool(
        api, "log_reading", {"material_id": MATERIAL_ID, **arguments}
    )

    assert result.is_error
    assert tracker.requests == []


@pytest.mark.parametrize("answer", [None, "A"])
async def test_create_card_sends_the_card(tracker, api, answer):
    tracker.respond("POST", "/api/v1/cards/", json={"card_id": LINK_ID}, status=201)
    arguments = {"material_id": MATERIAL_ID, "note_id": NOTE_ID, "question": "Q?"}
    if answer:
        arguments["answer"] = answer

    result = await call_tool(api, "create_card", arguments)

    assert result.structured_content == {"card_id": LINK_ID}
    assert _body(tracker.calls[0]) == {
        "material_id": MATERIAL_ID,
        "note_id": NOTE_ID,
        "question": "Q?",
        "answer": answer,
    }


async def test_get_tracker_statistics_reads_the_summary(tracker, api):
    reply = {"tracker_statistics": {"duration": 10}}
    tracker.respond("GET", "/api/v1/system/summary", json=reply)

    result = await call_tool(api, "get_tracker_statistics")

    assert result.structured_content == reply


TREND_ROUTE = "/api/v1/system/analytics/trend"


@pytest.mark.parametrize(
    "kind",
    ["reading", "notes", "completed_materials", "repeated_materials", "outlined_materials"],
)
async def test_get_trend_returns_the_summary_without_the_days(tracker, api, kind):
    days = [{"date": "2026-12-01", "amount": 7, "has_completion": False}] * 30
    tracker.respond("GET", TREND_ROUTE, json={"days": days, "summary": {"total": 7}})

    result = await call_tool(api, "get_trend", {"kind": kind, "last_days": 30})

    assert result.structured_content == {
        "kind": kind,
        "last_days": 30,
        "summary": {"total": 7},
    }
    assert "has_completion" not in result.content[0].text
    assert tracker.calls[0].url.path == TREND_ROUTE
    assert _query(tracker.calls[0]) == {"kind": kind, "last_days": "30"}


async def test_get_trend_refuses_an_unknown_kind(tracker, api):
    result = await call_tool(api, "get_trend", {"kind": "cards", "last_days": 7})

    assert result.is_error
    assert tracker.requests == []


async def test_get_trend_spans_a_week_by_default(tracker, api):
    tracker.respond("GET", TREND_ROUTE, json={"days": [], "summary": {}})

    await call_tool(api, "get_trend", {"kind": "notes"})

    assert _query(tracker.calls[0]) == {"kind": "notes", "last_days": "7"}


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        (
            "update_material",
            {"material_id": MATERIAL_ID, "link": "https://new.test/", "clear_link": True},
            "Give either link or clear_link, not both",
        ),
        (
            "update_note",
            {"note_id": NOTE_ID, "title": "New", "clear_title": True},
            "Give either title or clear_title, not both",
        ),
        (
            "update_note",
            {"note_id": NOTE_ID, "link_id": LINK_ID, "clear_link": True},
            "Give either link_id or clear_link, not both",
        ),
    ],
)
async def test_update_refuses_a_value_together_with_its_clear_flag(
    tracker,
    api,
    name,
    arguments,
    message,
):
    result = await call_tool(api, name, arguments)

    assert result.is_error
    assert result.content[0].text.endswith(message)
    assert tracker.requests == []


@pytest.mark.parametrize("last_days", [0, 3651])
async def test_get_trend_refuses_a_span_out_of_range(tracker, api, last_days):
    result = await call_tool(api, "get_trend", {"kind": "notes", "last_days": last_days})

    assert result.is_error
    assert tracker.requests == []


async def test_get_trend_accepts_ten_years(tracker, api):
    tracker.respond("GET", TREND_ROUTE, json={"days": [], "summary": {}})

    result = await call_tool(api, "get_trend", {"kind": "notes", "last_days": 3650})

    assert not result.is_error


def test_search_modes_of_the_tool_are_the_modes_of_the_api():
    modes, _ = get_args(notes_tools.SearchMode.__value__)

    assert set(get_args(modes)) == {mode.value for mode in notes_schemas.SearchMode}


def test_similar_notes_limit_of_the_tool_is_the_limit_of_the_api():
    _, field = get_args(notes_tools.SimilarNotesLimit.__value__)

    assert annotated_types.Ge(1) in field.metadata
    assert annotated_types.Le(notes_api.MAX_SIMILAR_NOTES) in field.metadata


def test_possible_links_limit_of_the_tool_is_the_limit_of_the_api():
    _, field = get_args(notes_tools.PossibleLinksLimit.__value__)

    assert annotated_types.Ge(1) in field.metadata
    assert annotated_types.Le(notes_api.MAX_POSSIBLE_LINKS) in field.metadata
