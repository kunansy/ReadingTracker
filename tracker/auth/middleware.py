import datetime
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Final
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from tracker.auth import tokens
from tracker.common.logger import logger


PUBLIC_PATHS: Final[frozenset[str]] = frozenset(
    {
        "/liveness",
        "/readiness",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
    },
)
SESSION_STATE_KEY: Final[str] = "session"

_SAFE_METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"})
_SAME_ORIGIN_FETCH_SITES: Final[frozenset[str]] = frozenset({"same-origin", "none"})
_WEBSOCKET_POLICY_VIOLATION: Final[int] = 1008


def _is_same_origin(request: Request) -> bool:
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None:
        return fetch_site in _SAME_ORIGIN_FETCH_SITES

    origin = request.headers.get("origin")
    if origin is None:
        return True
    return urlsplit(origin).netloc == request.headers.get("host")


class AuthMiddleware:
    """Refuse every request without a valid session cookie, except the public paths.

    It runs before routing, so an unknown path, a wrong method and an unparsable body
    are refused too, and a route added later is private until it is listed here.

    A session must also pass `is_session_current`, which is how a logout, a password
    change and a removed user close the sessions that were signed before them.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        secret: bytes,
        cookie_name: str,
        clock: Callable[[], datetime.datetime],
        is_session_current: Callable[[tokens.Session], Awaitable[bool]],
    ) -> None:
        self._app = app
        self._secret = secret
        self._cookie_name = cookie_name
        self._clock = clock
        self._is_session_current = is_session_current

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": _WEBSOCKET_POLICY_VIOLATION})
            return

        request = Request(scope)
        if request.method not in _SAFE_METHODS and not _is_same_origin(request):
            logger.info("Cross-origin request refused, (%s)", request.url)
            await self._refuse(HTTPStatus.FORBIDDEN, "Cross-origin request")(
                scope,
                receive,
                send,
            )
            return

        if request.url.path in PUBLIC_PATHS:
            await self._app(self._with_session(scope, None), receive, send)
            return

        session = tokens.verify(
            request.cookies.get(self._cookie_name, ""),
            secret=self._secret,
            now=self._clock(),
        )
        try:
            is_authenticated = session is not None and await self._is_session_current(
                session,
            )
        except Exception:
            logger.exception("Session check failed, (%s)", request.url)
            await self._refuse(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "Authentication is unavailable",
            )(scope, receive, send)
            return

        if not is_authenticated:
            logger.info("Unauthorized request refused, (%s)", request.url)
            await self._refuse(HTTPStatus.UNAUTHORIZED, "Not authenticated")(
                scope,
                receive,
                send,
            )
            return

        await self._app(self._with_session(scope, session), receive, send)

    @staticmethod
    def _with_session(scope: Scope, session: tokens.Session | None) -> Scope:
        # The state dict may be one object shared by every request of the worker:
        # writing the session into it would show it to the requests that follow.
        state = {**scope.get("state", {}), SESSION_STATE_KEY: session}
        return {**scope, "state": state}

    @staticmethod
    def _refuse(status: HTTPStatus, detail: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={"detail": detail},
            headers={"Cache-Control": "no-store"},
        )
