"""Every REST call a tool makes must fit the OpenAPI schema the tracker serves."""

import json
import re
from typing import Any

import httpx
import jsonschema
import pytest
from mcp import Client

from tests.unit.tracker_mcp.conftest import call_tool
from tests.unit.tracker_mcp.samples import SAMPLES
from tracker.api.v1 import materials as materials_api
from tracker.main import app
from tracker.materials import schemas as materials_schemas
from tracker_mcp.server import build_server
from tracker_mcp.tools import materials as materials_tools, reading_log as log_tools


def _without_patterns(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _without_patterns(v) for k, v in node.items() if k != "pattern"}
    if isinstance(node, list):
        return [_without_patterns(item) for item in node]
    return node


# The tag pattern uses \p{L}, which the `re` module behind jsonschema cannot compile.
SPEC = _without_patterns(app.openapi())


def _operation(request: httpx.Request) -> dict[str, Any]:
    method, path = request.method.lower(), request.url.path
    if path in SPEC["paths"]:
        return SPEC["paths"][path][method]

    for template, operations in SPEC["paths"].items():
        pattern = re.sub(r"\{[^/]+\}", "[^/]+", template)
        if re.fullmatch(pattern, path) and method in operations:
            return operations[method]
    raise AssertionError(f"{request.method} {path} is not in the OpenAPI schema")


def _check_query(request: httpx.Request, operation: dict[str, Any]) -> None:
    declared = {
        parameter["name"]
        for parameter in operation.get("parameters", [])
        if parameter["in"] == "query"
    }
    assert set(request.url.params.keys()) <= declared


def _check_body(request: httpx.Request, operation: dict[str, Any]) -> None:
    if "requestBody" not in operation:
        assert not request.content
        return

    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    jsonschema.validate(
        json.loads(request.content),
        {**schema, "components": SPEC["components"]},
    )


async def test_every_tool_has_a_sample(api):
    async with Client(build_server(api, is_read_only=False)) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools.tools} == set(SAMPLES)


@pytest.mark.parametrize("name", sorted(SAMPLES))
async def test_tool_calls_fit_the_openapi_schema(tracker, api, name):
    sample = SAMPLES[name]
    for reply in sample.replies:
        tracker.respond(reply.method, reply.path, json=reply.json)

    result = await call_tool(api, name, sample.arguments)

    assert not result.is_error, result.content
    assert tracker.calls
    for request in tracker.calls:
        operation = _operation(request)
        _check_query(request, operation)
        _check_body(request, operation)


def test_a_call_outside_the_schema_is_reported():
    request = httpx.Request("GET", "https://tracker.test/api/v1/missing")

    with pytest.raises(AssertionError, match="is not in the OpenAPI schema"):
        _operation(request)


def test_the_parsers_cover_the_hosts_the_tracker_parses():
    youtube_hosts = materials_api.YOUTUBE_WATCH_HOSTS | materials_api.YOUTUBE_SHORT_HOSTS
    parsers = materials_tools._PARSERS

    def hosts_of(parser: str) -> set[str]:
        return {host for host, name in parsers.items() if name == parser}

    assert set(parsers.values()) == {"habr", "youtube"}
    assert hosts_of("habr") == materials_api.HABR_HOSTS
    assert hosts_of("youtube") == youtube_hosts


def test_a_batch_of_titles_is_the_most_ids_the_tracker_takes():
    assert log_tools.TITLES_BATCH_SIZE == 50
    assert materials_schemas.MAX_TITLES_MATERIAL_IDS == 50
