import datetime
import logging

import httpx
import pytest
from fastapi.routing import APIRoute
from starlette.responses import JSONResponse
from starlette.routing import Route

from tests.unit.helpers import NOW, SESSION, SESSION_COOKIE_NAME, session_cookies
from tracker.auth import middleware, tokens
from tracker.common import settings
from tracker.main import app


PUBLIC_PATHS = {
    "/liveness",
    "/readiness",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
}
UNAUTHORIZED = {"detail": "Not authenticated"}
FORBIDDEN = {"detail": "Cross-origin request"}


def _routes() -> list[tuple[str, str]]:
    cases = []
    for route in app.routes:
        assert isinstance(route, Route), route
        path = route.path.replace("{", "").replace("}", "")
        cases.extend((method, path) for method in sorted(route.methods or ()))
    return cases


PRIVATE_ROUTES = [
    (method, path) for method, path in _routes() if path not in PUBLIC_PATHS
]


def test_public_paths_are_pinned():
    assert middleware.PUBLIC_PATHS == PUBLIC_PATHS


def test_every_public_path_is_a_real_route():
    assert {path for _, path in _routes()} >= PUBLIC_PATHS


def test_the_route_walk_covers_the_api_and_the_docs():
    paths = {path for _, path in PRIVATE_ROUTES}

    assert {"/docs", "/redoc", "/openapi.json", "/api/v1/auth/me"} <= paths
    assert sum(isinstance(route, APIRoute) for route in app.routes) > 40


@pytest.mark.parametrize(("method", "path"), PRIVATE_ROUTES)
async def test_route_refuses_an_anonymous_request(anonymous_client, method, path):
    response = await anonymous_client.request(method, path)

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    if method != "HEAD":
        assert response.json() == UNAUTHORIZED


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/nope"),
        ("GET", "/"),
        ("GET", "/liveness/"),
        ("GET", "/api/v1/auth/login/extra"),
        ("DELETE", "/api/v1/cards/"),
        ("GET", "/docs/oauth2-redirect"),
    ],
    ids=["unknown", "root", "trailing-slash", "below-public", "wrong-method", "oauth"],
)
async def test_unrouted_request_is_refused_before_routing(anonymous_client, method, path):
    response = await anonymous_client.request(method, path)

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED


async def test_unparsable_body_is_refused_before_validation(anonymous_client):
    response = await anonymous_client.post(
        "/api/v1/cards/",
        content=b"{",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 401


async def test_liveness_is_public(anonymous_client):
    response = await anonymous_client.get("/liveness")

    assert response.status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_docs_are_served_to_a_session(client, path):
    response = await client.get(path)

    assert response.status_code == 200


async def test_refusal_is_logged_at_info_without_the_cookie(anonymous_client, caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    await anonymous_client.get("/api/v1/cards/", cookies={SESSION_COOKIE_NAME: "forged"})

    [record] = [r for r in caplog.records if r.name == settings.LOGGER_NAME]
    assert record.levelno == logging.INFO
    assert record.getMessage() == (
        "Unauthorized request refused, (http://test/api/v1/cards/)"
    )


@pytest.mark.parametrize(
    "cookies",
    [
        {SESSION_COOKIE_NAME: ""},
        {SESSION_COOKIE_NAME: "garbage"},
        {"__Host-tracker_session": session_cookies()[SESSION_COOKIE_NAME]},
        {
            SESSION_COOKIE_NAME: tokens.sign(
                SESSION, secret=b"another-secret-of-at-least-32-chars"
            )
        },
    ],
    ids=["empty", "garbage", "other-cookie-name", "other-secret"],
)
async def test_invalid_cookie_is_refused(anonymous_client, cookies):
    response = await anonymous_client.get("/api/v1/auth/me", cookies=cookies)

    assert response.status_code == 401


def _expiring(expires_at: datetime.datetime) -> dict[str, str]:
    session = tokens.Session(
        user_id=SESSION.user_id,
        username=SESSION.username,
        issued_at=SESSION.issued_at,
        expires_at=expires_at,
    )
    return session_cookies(session)


async def test_session_is_accepted_until_it_expires():
    cookies = _expiring(NOW + datetime.timedelta(seconds=1))

    response = await _get_at(NOW, cookies)

    assert response.status_code == 200
    assert response.json() == {"username": SESSION.username}


async def test_session_is_refused_from_the_moment_it_expires():
    response = await _get_at(NOW, _expiring(NOW))

    assert response.status_code == 401


async def _echo_session(scope, receive, send):
    session = scope["state"]["session"]
    await JSONResponse({"username": session.username})(scope, receive, send)


async def _get_at(now: datetime.datetime, cookies: dict[str, str]) -> httpx.Response:
    guarded = middleware.AuthMiddleware(
        _echo_session,
        secret=settings.AUTH_SECRET_KEY.encode(),
        cookie_name=SESSION_COOKIE_NAME,
        clock=lambda: now,
    )
    transport = httpx.ASGITransport(app=guarded)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", cookies=cookies
    ) as http:
        return await http.get("/anything")


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("fetch_site", ["cross-site", "same-site", "unknown"])
async def test_cross_origin_write_is_refused_even_with_a_session(
    client, method, fetch_site
):
    response = await client.request(
        method, "/api/v1/system/backup", headers={"sec-fetch-site": fetch_site}
    )

    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/api/v1/auth/login", "/api/v1/auth/logout"])
async def test_cross_origin_write_to_a_public_path_is_refused(anonymous_client, path):
    response = await anonymous_client.post(path, headers={"sec-fetch-site": "cross-site"})

    assert response.status_code == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"sec-fetch-site": "same-origin"},
        {"sec-fetch-site": "none"},
        {"sec-fetch-site": "same-origin", "origin": "https://evil.test"},
        {"origin": "http://test"},
        {},
    ],
    ids=["same-origin", "user-initiated", "fetch-site-wins", "origin-is-host", "no-hint"],
)
async def test_same_origin_write_passes_the_origin_check(anonymous_client, headers):
    response = await anonymous_client.post("/api/v1/auth/logout", headers=headers)

    assert response.status_code == 204


@pytest.mark.parametrize(
    "origin",
    ["https://evil.test", "http://test.evil.test", "http://test:8080", "null"],
    ids=["other-host", "suffix", "other-port", "opaque"],
)
async def test_foreign_origin_without_fetch_metadata_is_refused(anonymous_client, origin):
    response = await anonymous_client.post(
        "/api/v1/auth/logout", headers={"origin": origin}
    )

    assert response.status_code == 403


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
async def test_cross_origin_read_is_not_an_origin_violation(client, method):
    response = await client.request(
        method, "/api/v1/auth/me", headers={"sec-fetch-site": "cross-site"}
    )

    assert response.status_code != 403


async def test_cross_origin_refusal_is_logged_at_info(client, caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    await client.post("/api/v1/system/backup", headers={"sec-fetch-site": "cross-site"})

    [record] = [r for r in caplog.records if r.name == settings.LOGGER_NAME]
    assert record.levelno == logging.INFO
    assert record.getMessage() == (
        "Cross-origin request refused, (http://test/api/v1/system/backup)"
    )


async def _never_called(_scope, _receive, _send):
    raise AssertionError("the wrapped application must not be reached")


def _middleware(inner) -> middleware.AuthMiddleware:
    return middleware.AuthMiddleware(
        inner, secret=b"s" * 32, cookie_name="tracker_session", clock=lambda: NOW
    )


async def test_websocket_is_closed_as_a_policy_violation():
    sent = []

    async def send(message):
        sent.append(message)

    await _middleware(_never_called)({"type": "websocket"}, None, send)

    assert sent == [{"type": "websocket.close", "code": 1008}]


async def test_lifespan_reaches_the_application():
    seen = []

    async def inner(scope, _receive, _send):
        seen.append(scope["type"])

    await _middleware(inner)({"type": "lifespan"}, None, None)

    assert seen == ["lifespan"]
