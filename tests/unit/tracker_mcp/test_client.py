import asyncio

import httpx
import orjson
import pytest

from tests.unit.tracker_mcp.conftest import (
    BASE_URL,
    PASSWORD,
    SESSION_COOKIE,
    USERNAME,
    FakeTracker,
)
from tracker_mcp.client import (
    LOGIN_PATH,
    REQUEST_TIMEOUT_SECONDS,
    TrackerClient,
    TrackerError,
    build_http_client,
)


async def test_logs_in_once_before_the_first_call(tracker, api):
    await api.get("/cards/")
    await api.get("/cards/")

    assert [r.url.path for r in tracker.requests] == [
        "/api/v1/auth/login",
        "/api/v1/cards/",
        "/api/v1/cards/",
    ]
    assert orjson.loads(tracker.logins[0].content) == {
        "username": USERNAME,
        "password": PASSWORD,
    }


async def test_sends_the_session_cookie_and_no_browser_origin_headers(tracker, api):
    await api.post("/cards/", json={})

    request = tracker.calls[0]
    assert request.headers["cookie"] == f"{SESSION_COOKIE}=token"
    assert "origin" not in request.headers
    assert "sec-fetch-site" not in request.headers


async def test_concurrent_first_calls_share_one_login(tracker, api):
    await asyncio.gather(*(api.get("/cards/") for _ in range(5)))

    assert len(tracker.logins) == 1
    assert len(tracker.calls) == 5


async def test_get_drops_the_absent_params_and_keeps_the_falsy_ones(tracker, api):
    await api.get("/cards/", params={"a": None, "b": 0, "c": False, "d": ""})

    assert dict(tracker.calls[0].url.params) == {"b": "0", "c": "false", "d": ""}


async def test_returns_the_json_body(tracker, api):
    tracker.respond("GET", "/api/v1/cards/", json={"items": [1]})

    assert await api.get("/cards/") == {"items": [1]}


def _replying(reply: httpx.Response, *, login: httpx.Response) -> TrackerClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return login if request.url.path == LOGIN_PATH else reply

    return TrackerClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        username=USERNAME,
        password=PASSWORD,
    )


NOT_AN_OBJECT = [
    httpx.Response(200, html="<html>Welcome</html>"),
    httpx.Response(200, json=[1, 2]),
    httpx.Response(200, json="text"),
    httpx.Response(200, content=b""),
]
NOT_AN_OBJECT_IDS = ["html", "list", "string", "empty"]


@pytest.mark.parametrize("reply", NOT_AN_OBJECT, ids=NOT_AN_OBJECT_IDS)
async def test_a_success_that_is_not_a_json_object_is_reported(reply):
    client = _replying(reply, login=httpx.Response(200, json={"username": USERNAME}))

    with pytest.raises(TrackerError) as error:
        await client.get("/cards/")

    assert str(error.value) == (
        "HTTP 200: The reply is not a JSON object; check that TRACKER_URL is the tracker"
    )


@pytest.mark.parametrize("reply", NOT_AN_OBJECT, ids=NOT_AN_OBJECT_IDS)
async def test_a_login_that_is_not_a_json_object_is_not_a_login(reply):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return reply

    client = TrackerClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        username=USERNAME,
        password=PASSWORD,
    )

    for _ in range(2):
        with pytest.raises(TrackerError, match="The reply is not a JSON object"):
            await client.get("/cards/")

    assert requests == [LOGIN_PATH, LOGIN_PATH]


@pytest.mark.parametrize("method", ["post", "delete"])
async def test_no_content_is_an_empty_object(tracker, api, method):
    tracker.respond(method.upper(), "/api/v1/notes/1", status=204)

    assert await getattr(api, method)("/notes/1") == {}


async def test_patch_sends_the_json_body(tracker, api):
    await api.patch("/notes/1", json={"content": "text"})

    request = tracker.calls[0]
    assert request.method == "PATCH"
    assert orjson.loads(request.content) == {"content": "text"}


async def test_logs_in_again_and_repeats_the_call_after_401(tracker, api):
    tracker.respond("GET", "/api/v1/cards/", status=401, json={"detail": "expired"})
    tracker.respond("GET", "/api/v1/cards/", json={"items": []})

    assert await api.get("/cards/") == {"items": []}
    assert len(tracker.logins) == 2
    assert len(tracker.calls) == 2


async def test_repeats_the_call_only_once_after_401(tracker, api):
    tracker.respond("GET", "/api/v1/cards/", status=401, json={"detail": "nope"})

    with pytest.raises(TrackerError, match="refused the session it has just issued") as error:
        await api.get("/cards/")

    assert error.value.status == 401
    assert len(tracker.logins) == 2
    assert len(tracker.calls) == 2


async def test_a_secure_cookie_over_plain_http_is_explained():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == LOGIN_PATH:
            cookie = f"{SESSION_COOKIE}=token; Path=/; Secure"
            return httpx.Response(200, json={}, headers={"set-cookie": cookie})
        if "cookie" not in request.headers:
            return httpx.Response(401, json={"detail": "Not authenticated"})
        return httpx.Response(200, json={})

    client = TrackerClient(
        httpx.AsyncClient(
            base_url="http://localhost:8000",
            transport=httpx.MockTransport(handler),
        ),
        username=USERNAME,
        password=PASSWORD,
    )

    with pytest.raises(TrackerError, match="AUTH_COOKIE_SECURE=false"):
        await client.get("/cards/")


async def test_concurrent_401_replies_share_one_new_login():
    logins = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal logins
        if request.url.path == LOGIN_PATH:
            logins += 1
            cookie = f"{SESSION_COOKIE}=token-{logins}; Path=/; Secure"
            return httpx.Response(200, json={}, headers={"set-cookie": cookie})

        # Let the other calls send the revoked cookie before any of them logs in again.
        await asyncio.sleep(0)
        if request.headers["cookie"] == f"{SESSION_COOKIE}=token-1":
            return httpx.Response(401, json={"detail": "revoked"})
        return httpx.Response(200, json={})

    client = TrackerClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        username=USERNAME,
        password=PASSWORD,
    )

    await asyncio.gather(*(client.get("/cards/") for _ in range(3)))

    assert logins == 2


async def test_refused_credentials_are_not_sent_again(tracker, api):
    tracker.respond(
        "POST",
        LOGIN_PATH,
        status=401,
        json={"detail": "Invalid username or password"},
    )

    with pytest.raises(TrackerError, match="Invalid username or password") as first:
        await api.get("/cards/")
    with pytest.raises(TrackerError, match="refused the credentials") as second:
        await api.get("/cards/")

    assert first.value.status == second.value.status == 401
    assert len(tracker.logins) == 1
    assert tracker.calls == []


async def test_a_busy_login_is_tried_again_by_the_next_call(tracker, api):
    tracker.respond("POST", LOGIN_PATH, status=429, json={"detail": "Too many"})
    tracker.respond(
        "POST",
        LOGIN_PATH,
        json={"username": USERNAME},
        headers={"set-cookie": f"{SESSION_COOKIE}=token; Path=/; Secure"},
    )

    with pytest.raises(TrackerError, match="HTTP 429: Login to the tracker failed"):
        await api.get("/cards/")
    await api.get("/cards/")

    assert len(tracker.logins) == 2
    assert len(tracker.calls) == 1


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (404, {"detail": "NotFoundError: no note"}, "HTTP 404: NotFoundError: no note"),
        (409, {"detail": "Note is linked from 2 notes"}, "HTTP 409: Note is linked"),
        (422, {"detail": "body.pages: too small"}, "HTTP 422: body.pages: too small"),
        (500, {"error": "boom"}, 'HTTP 500: {"error":"boom"}'),
        (502, ["bad gateway"], r'HTTP 502: \["bad gateway"\]'),
    ],
)
async def test_a_refusal_carries_the_status_and_the_detail(
    tracker,
    api,
    status,
    body,
    message,
):
    tracker.respond("GET", "/api/v1/notes/1", status=status, json=body)

    with pytest.raises(TrackerError, match=message) as error:
        await api.get("/notes/1")

    assert error.value.status == status


async def test_a_refusal_that_is_not_json_carries_its_text_cut_short(api):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == LOGIN_PATH:
            return httpx.Response(200, json={})
        return httpx.Response(503, text="x" * 2000)

    client = TrackerClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        username=USERNAME,
        password=PASSWORD,
    )

    with pytest.raises(TrackerError) as error:
        await client.get("/cards/")

    assert error.value.detail == "x" * 500


async def test_a_redirect_is_refused_and_not_followed(tracker, api):
    tracker.respond(
        "GET",
        "/api/v1/cards/",
        status=302,
        headers={"location": "https://elsewhere.test/"},
    )

    with pytest.raises(TrackerError) as error:
        await api.get("/cards/")

    assert error.value.status == 302
    assert all(r.url.host == "tracker.test" for r in tracker.requests)


async def test_a_network_failure_names_its_type_and_not_the_url():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "cannot reach https://tracker.test/secret", request=request
        )

    client = TrackerClient(
        httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        username=USERNAME,
        password=PASSWORD,
    )

    with pytest.raises(TrackerError) as error:
        await client.get("/cards/")

    assert str(error.value) == "The tracker is unreachable: ConnectError"
    assert error.value.status is None


async def test_built_http_client_does_not_follow_redirects_and_has_a_timeout():
    async with build_http_client(BASE_URL) as http:
        assert http.base_url == httpx.URL(BASE_URL)
        assert http.follow_redirects is False
        assert http.timeout == httpx.Timeout(REQUEST_TIMEOUT_SECONDS)
        assert REQUEST_TIMEOUT_SECONDS == 30.0


def test_fake_tracker_is_importable():
    assert FakeTracker().requests == []
