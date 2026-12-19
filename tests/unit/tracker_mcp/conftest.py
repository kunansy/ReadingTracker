from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from mcp import Client
from mcp.types import CallToolResult

from tracker_mcp.client import LOGIN_PATH, TrackerClient
from tracker_mcp.server import build_server


BASE_URL = "https://tracker.test"
USERNAME = "claude"
PASSWORD = "a-long-test-password"
SESSION_COOKIE = "__Host-tracker_session"


@dataclass
class FakeTracker:
    """Answers the REST calls from a table and records them."""

    requests: list[httpx.Request] = field(default_factory=list)
    _responses: dict[tuple[str, str], list[httpx.Response]] = field(default_factory=dict)

    def respond(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Queue a reply; the last queued reply of a route repeats."""
        response = httpx.Response(status, json=json, headers=headers)
        self._responses.setdefault((method, path), []).append(response)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = (request.method, request.url.path)

        if queued := self._responses.get(key):
            return queued.pop(0) if len(queued) > 1 else queued[0]
        if request.url.path == LOGIN_PATH:
            return httpx.Response(
                200,
                json={"username": USERNAME},
                headers={"set-cookie": f"{SESSION_COOKIE}=token; Path=/; Secure"},
            )
        return httpx.Response(200, json={})

    @property
    def logins(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == LOGIN_PATH]

    @property
    def calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path != LOGIN_PATH]


@pytest.fixture
def tracker() -> FakeTracker:
    return FakeTracker()


@pytest.fixture
def api(tracker: FakeTracker) -> TrackerClient:
    http = httpx.AsyncClient(
        base_url=BASE_URL,
        transport=httpx.MockTransport(tracker.handler),
    )
    return TrackerClient(http, username=USERNAME, password=PASSWORD)


async def call_tool(
    api: TrackerClient,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    is_read_only: bool = False,
) -> CallToolResult:
    async with Client(build_server(api, is_read_only=is_read_only)) as client:
        return await client.call_tool(name, arguments or {})
