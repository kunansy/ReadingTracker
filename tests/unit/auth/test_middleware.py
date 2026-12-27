import dataclasses
import datetime
import logging

import httpx
import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.responses import JSONResponse

from tests.unit.helpers import (
    NOW,
    SESSION,
    SESSION_COOKIE_NAME,
    patch_spec,
    session_cookies,
)
from tracker.auth import db as auth_db, middleware, sessions, tokens
from tracker.auth.config import get_auth_config
from tracker.common import database, settings
from tracker.main import app


PUBLIC_PATHS = {
    "/liveness",
    "/readiness",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
}
READ_ONLY_POST_PATHS = {
    "/api/v1/materials/parse/habr",
    "/api/v1/materials/parse/youtube",
}
UNAUTHORIZED = {"detail": "Not authenticated"}
READ_ONLY = {"detail": "Read-only user"}
FORBIDDEN = {"detail": "Cross-origin request"}


def _state(session_version: int, *, is_read_only: bool = False) -> auth_db.SessionState:
    return auth_db.SessionState(
        session_version=session_version,
        is_read_only=is_read_only,
    )


@pytest.fixture
def read_only(stored_session_state):
    stored_session_state.return_value = _state(
        SESSION.session_version,
        is_read_only=True,
    )


def _routes() -> list[tuple[str, str]]:
    cases = []
    for route in iter_route_contexts(app.routes):
        assert route.path, route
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
    api_routes = [
        route
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
    ]
    assert len(api_routes) > 40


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

    anonymous_client.cookies.set(SESSION_COOKIE_NAME, "forged")

    await anonymous_client.get("/api/v1/cards/")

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
    anonymous_client.cookies.update(cookies)

    response = await anonymous_client.get("/api/v1/auth/me")

    assert response.status_code == 401


def _expiring(expires_at: datetime.datetime) -> dict[str, str]:
    return session_cookies(dataclasses.replace(SESSION, expires_at=expires_at))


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


async def _always_read_write(_session: tokens.Session) -> sessions.Access:
    return sessions.Access.READ_WRITE


def _guard(inner, *, now: datetime.datetime = NOW) -> middleware.AuthMiddleware:
    return middleware.AuthMiddleware(
        inner,
        config=get_auth_config(),
        clock=lambda: now,
        find_access=_always_read_write,
    )


async def _get_at(now: datetime.datetime, cookies: dict[str, str]) -> httpx.Response:
    transport = httpx.ASGITransport(app=_guard(_echo_session, now=now))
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


async def test_websocket_is_closed_as_a_policy_violation():
    sent = []

    async def send(message):
        sent.append(message)

    await _guard(_never_called)({"type": "websocket"}, None, send)

    assert sent == [{"type": "websocket.close", "code": 1008}]


async def test_lifespan_reaches_the_application():
    seen = []

    async def inner(scope, _receive, _send):
        seen.append(scope["type"])

    await _guard(inner)({"type": "lifespan"}, None, None)

    assert seen == ["lifespan"]


@pytest.mark.parametrize(
    "stored",
    [SESSION.session_version + 1, SESSION.session_version - 1, None],
    ids=["revoked", "older-than-the-cookie", "user-removed"],
)
async def test_session_of_another_version_is_refused(
    client, stored_session_state, stored
):
    stored_session_state.return_value = None if stored is None else _state(stored)

    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED
    stored_session_state.assert_awaited_once_with(user_id=SESSION.user_id)


async def test_session_state_is_not_read_on_a_public_path(client, stored_session_state):
    await client.get("/liveness")

    stored_session_state.assert_not_awaited()


async def test_session_state_is_not_read_for_an_unsigned_cookie(
    anonymous_client, stored_session_state
):
    anonymous_client.cookies.set(SESSION_COOKIE_NAME, "forged")

    await anonymous_client.get("/api/v1/auth/me")

    stored_session_state.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "has_traceback"),
    [(database.DatabaseException("down"), False), (RuntimeError("unexpected"), True)],
    ids=["database-already-logged", "anything-else"],
)
async def test_failed_session_check_refuses_the_request(
    client, stored_session_state, caplog, error, has_traceback
):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)
    stored_session_state.side_effect = error

    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is unavailable"}
    assert response.headers["cache-control"] == "no-store"
    [record] = [r for r in caplog.records if r.name == settings.LOGGER_NAME]
    assert record.levelno == logging.ERROR
    assert bool(record.exc_info) is has_traceback


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (_state(SESSION.session_version), sessions.Access.READ_WRITE),
        (
            _state(SESSION.session_version, is_read_only=True),
            sessions.Access.READ_ONLY,
        ),
        (_state(SESSION.session_version + 1), None),
        (_state(SESSION.session_version + 1, is_read_only=True), None),
        (None, None),
    ],
    ids=["same", "same-read-only", "raised", "raised-read-only", "no-user"],
)
async def test_find_access_compares_the_cookie_with_the_stored_version(
    stored_session_state, stored, expected
):
    stored_session_state.return_value = stored

    assert await sessions.find_access(SESSION) is expected


def test_read_only_post_paths_are_pinned():
    assert middleware.READ_ONLY_POST_PATHS == READ_ONLY_POST_PATHS


def test_every_read_only_post_path_is_a_real_post_route():
    assert set(_routes()) >= {("POST", path) for path in READ_ONLY_POST_PATHS}


WRITE_ROUTES = [
    (method, path)
    for method, path in PRIVATE_ROUTES
    if method not in {"GET", "HEAD", "OPTIONS"} and path not in READ_ONLY_POST_PATHS
]


def test_the_write_routes_cover_every_writing_method():
    assert {method for method, _ in WRITE_ROUTES} == {"POST", "PATCH", "DELETE"}
    assert ("POST", "/api/v1/system/restore") in WRITE_ROUTES


@pytest.mark.parametrize(("method", "path"), WRITE_ROUTES)
async def test_write_of_a_read_only_user_is_refused_before_routing(
    client, read_only, method, path
):
    response = await client.request(method, path)

    assert response.status_code == 403
    assert response.json() == READ_ONLY
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
async def test_only_a_post_reaches_a_read_only_post_path(client, read_only, method):
    response = await client.request(method, "/api/v1/materials/parse/habr")

    assert response.status_code == 403
    assert response.json() == READ_ONLY


@pytest.mark.parametrize("path", sorted(READ_ONLY_POST_PATHS))
async def test_read_only_user_reaches_a_read_only_post_path(client, read_only, path):
    response = await client.post(path, json={})

    # The route has answered: the body is what it refuses.
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "status"),
    [("GET", 200), ("HEAD", 405), ("OPTIONS", 405)],
)
async def test_safe_method_of_a_read_only_user_reaches_the_routing(
    client, read_only, method, status
):
    response = await client.request(method, "/api/v1/auth/me")

    assert response.status_code == status


async def test_read_write_user_passes_the_read_only_check(client):
    response = await client.post("/api/v1/materials/parse/habr", json={})

    assert response.status_code == 422


async def test_read_only_user_logs_out(client, read_only, mocker):
    revoke_sessions = patch_spec(mocker, auth_db, "revoke_sessions")

    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    revoke_sessions.assert_awaited_once()


async def test_read_only_refusal_is_logged_at_info(client, read_only, tracker_log):
    await client.delete("/api/v1/notes/018e9dbe-1d3d-7a5a-b437-9bfa65171b42")

    [record] = tracker_log()
    assert record.levelno == logging.INFO
    assert record.getMessage() == (
        "Write of a read-only user refused, "
        "(http://test/api/v1/notes/018e9dbe-1d3d-7a5a-b437-9bfa65171b42)"
    )


async def test_cross_origin_write_of_a_read_only_user_is_a_cross_origin_refusal(
    client, read_only
):
    response = await client.post(
        "/api/v1/notes/add", headers={"sec-fetch-site": "cross-site"}
    )

    assert response.status_code == 403
    assert response.json() == FORBIDDEN


async def test_session_is_not_written_into_the_state_shared_by_the_worker():
    shared_state = {"from_lifespan": 1}
    seen = []

    async def inner(scope, _receive, _send):
        seen.append(scope["state"])

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/anything",
        "query_string": b"",
        "headers": [
            (b"cookie", f"{SESSION_COOKIE_NAME}={_cookie_value()}".encode()),
        ],
        "state": shared_state,
    }

    await _guard(inner)(scope, None, None)

    assert seen == [{"from_lifespan": 1, "session": SESSION}]
    assert shared_state == {"from_lifespan": 1}
    assert scope["state"] is shared_state


async def test_public_path_does_not_see_a_session():
    seen = []

    async def inner(scope, _receive, _send):
        seen.append(scope.get("state"))

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/liveness",
        "query_string": b"",
        "headers": [
            (b"cookie", f"{SESSION_COOKIE_NAME}={_cookie_value()}".encode()),
        ],
        "state": {},
    }

    shared_state = scope["state"]

    await _guard(inner)(scope, None, None)

    assert seen == [{"session": None}]
    assert seen[0] is not shared_state
    assert shared_state == {}


def _cookie_value() -> str:
    return session_cookies()[SESSION_COOKIE_NAME]
