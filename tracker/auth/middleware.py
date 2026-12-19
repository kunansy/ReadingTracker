import datetime as dt
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Final
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from tracker.auth import sessions, tokens
from tracker.auth.config import AuthConfig
from tracker.common import database
from tracker.common.logger import logger


PUBLIC_PATHS: Final[frozenset[str]] = frozenset(
    {
        "/liveness",
        "/readiness",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
    },
)
# They fetch a third-party page and save nothing, so a read-only user may call them.
READ_ONLY_POST_PATHS: Final[frozenset[str]] = frozenset(
    {
        "/api/v1/materials/parse/habr",
        "/api/v1/materials/parse/youtube",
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


def _is_read(request: Request) -> bool:
    if request.method in _SAFE_METHODS:
        return True
    return request.method == "POST" and request.url.path in READ_ONLY_POST_PATHS


class AuthMiddleware:
    """Refuse every request without a valid session cookie, except the public paths.

    It runs before routing, so a route added later is private until it is listed here.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        config: AuthConfig,
        clock: Callable[[], dt.datetime],
        find_access: Callable[[tokens.Session], Awaitable[sessions.Access | None]],
    ) -> None:
        self._app = app
        self._config = config
        self._clock = clock
        self._find_access = find_access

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

        session = sessions.read_session(
            request.cookies,
            config=self._config,
            now=self._clock(),
        )
        try:
            access = await self._find_access(session) if session is not None else None
        except Exception as error:
            # database.session() has already logged the traceback of its own errors.
            logger.error(
                "Session check failed, (%s)",
                request.url,
                exc_info=not isinstance(error, database.DatabaseException),
            )
            await self._refuse(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "Authentication is unavailable",
            )(scope, receive, send)
            return

        refusal = self._refusal(request, access)
        if refusal is not None:
            await refusal(scope, receive, send)
            return

        await self._app(self._with_session(scope, session), receive, send)

    def _refusal(
        self,
        request: Request,
        access: sessions.Access | None,
    ) -> JSONResponse | None:
        if access is None:
            logger.info("Unauthorized request refused, (%s)", request.url)
            return self._refuse(HTTPStatus.UNAUTHORIZED, "Not authenticated")
        if access is sessions.Access.READ_ONLY and not _is_read(request):
            logger.info("Write of a read-only user refused, (%s)", request.url)
            return self._refuse(HTTPStatus.FORBIDDEN, "Read-only user")
        return None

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
