import asyncio
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any, Final

import httpx
from mcp.server.mcpserver.exceptions import ToolError


API_PREFIX: Final[str] = "/api/v1"
LOGIN_PATH: Final[str] = f"{API_PREFIX}/auth/login"
REQUEST_TIMEOUT_SECONDS: Final[float] = 30.0
_MAX_DETAIL_LENGTH: Final[int] = 500

type Params = Mapping[str, str | int | bool | Sequence[str] | None]


class TrackerError(ToolError):
    """A refusal of the tracker; the calling model reads it as the tool error."""

    def __init__(self, detail: str, *, status: int | None = None) -> None:
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status}: {detail}" if status else detail)


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json()["detail"]
    except ValueError, KeyError, TypeError:
        detail = response.text
    return str(detail)[:_MAX_DETAIL_LENGTH]


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise TrackerError(
            "The reply is not a JSON object; check that TRACKER_URL is the tracker",
            status=response.status_code,
        )
    return body


class TrackerClient:
    """Calls the REST API of the tracker and keeps its session cookie in memory.

    The cookie lives in the jar of the given client, so the client must not be shared.
    """

    def __init__(self, http: httpx.AsyncClient, *, username: str, password: str) -> None:
        self._http = http
        self._username = username
        self._password = password
        self._login_lock = asyncio.Lock()
        self._logins = 0
        self._are_credentials_refused = False

    async def get(self, path: str, *, params: Params | None = None) -> dict[str, Any]:
        return await self._call("GET", path, params=params)

    async def post(
        self,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self._call("POST", path, json=json)

    async def patch(self, path: str, *, json: dict[str, Any]) -> dict[str, Any]:
        return await self._call("PATCH", path, json=json)

    async def delete(self, path: str) -> dict[str, Any]:
        return await self._call("DELETE", path)

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: Params | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        query = {
            name: value for name, value in (params or {}).items() if value is not None
        }

        async def send() -> httpx.Response:
            return await self._send(
                method,
                f"{API_PREFIX}{path}",
                params=query,
                json=json,
            )

        if not self._logins:
            await self._login(seen_logins=0)

        seen_logins = self._logins
        response = await send()
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            await self._login(seen_logins=seen_logins)
            response = await send()
            if response.status_code == HTTPStatus.UNAUTHORIZED:
                # A Secure cookie is never sent back over http://, not even to localhost.
                raise TrackerError(
                    "The tracker refused the session it has just issued; over http:// "
                    "it must run with AUTH_COOKIE_SECURE=false",
                    status=HTTPStatus.UNAUTHORIZED,
                )

        if not response.is_success:
            raise TrackerError(_detail(response), status=response.status_code)
        if response.status_code == HTTPStatus.NO_CONTENT:
            return {}
        return _json_object(response)

    async def _login(self, *, seen_logins: int) -> None:
        async with self._login_lock:
            # A concurrent call has logged in while this one waited for the lock.
            if self._logins != seen_logins:
                return
            # Every further attempt would count towards the login ban of the tracker.
            if self._are_credentials_refused:
                raise TrackerError(
                    "The tracker refused the credentials of the MCP server; "
                    "fix them and restart the server",
                    status=HTTPStatus.UNAUTHORIZED,
                )

            response = await self._send(
                "POST",
                LOGIN_PATH,
                json={"username": self._username, "password": self._password},
            )
            if not response.is_success:
                self._are_credentials_refused = (
                    response.status_code == HTTPStatus.UNAUTHORIZED
                )
                raise TrackerError(
                    f"Login to the tracker failed: {_detail(response)}",
                    status=response.status_code,
                )
            _json_object(response)
            self._logins += 1

    async def _send(
        self,
        method: str,
        url: str,
        *,
        params: Params | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        try:
            return await self._http.request(method, url, params=params, json=json)
        except httpx.HTTPError as error:
            # The message of the error can carry the URL with its query; the type cannot.
            raise TrackerError(
                f"The tracker is unreachable: {type(error).__name__}",
            ) from error


def build_http_client(base_url: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=REQUEST_TIMEOUT_SECONDS,
        follow_redirects=False,
    )
