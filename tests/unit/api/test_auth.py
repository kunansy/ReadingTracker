import dataclasses
import datetime
import logging
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI, Request

from tests.unit.helpers import (
    NOW,
    SESSION,
    SESSION_COOKIE_NAME,
    USERNAME,
    session_cookies,
)
from tracker.api.v1.auth import router as auth_router
from tracker.auth import db as auth_db, dependencies, passwords, sessions, tokens
from tracker.auth.config import get_auth_config
from tracker.auth.middleware import AuthMiddleware
from tracker.common import database, settings


LOGIN_URL = "/api/v1/auth/login"
LOGOUT_URL = "/api/v1/auth/logout"
ME_URL = "/api/v1/auth/me"

PASSWORD = "  correct horse battery staple  "
USER = auth_db.User(
    user_id=UUID("018e9dbe-1d3d-7a5a-b437-9bfa65171b42"),
    username=USERNAME,
    password_hash="stored-hash",
    session_version=3,
)
INVALID_CREDENTIALS = {"detail": "Invalid username or password"}


class _FakeHasher:
    def __init__(self) -> None:
        self.verified: list[tuple[str, str]] = []

    def hash(self, password: str) -> str:
        return f"hash:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        self.verified.append((password_hash, password))
        return password_hash == USER.password_hash and password == PASSWORD


@pytest.fixture
def hasher(dependency_overrides) -> _FakeHasher:
    fake = _FakeHasher()
    dependency_overrides[dependencies.get_hasher] = lambda: fake
    return fake


@pytest.fixture
def frozen_login_clock(dependency_overrides) -> None:
    dependency_overrides[database.utcnow] = lambda: NOW


@pytest.fixture
def find_user(mocker):
    return mocker.patch.object(auth_db, "find_user", mocker.AsyncMock(return_value=USER))


def _credentials(**overrides: object) -> dict[str, object]:
    return {"username": USERNAME, "password": PASSWORD, **overrides}


async def test_login_opens_a_session(anonymous_client, find_user, hasher):
    response = await anonymous_client.post(LOGIN_URL, json=_credentials())

    assert response.status_code == 200
    assert response.json() == {"username": USERNAME}
    assert response.headers["cache-control"] == "no-store"
    find_user.assert_awaited_once_with(username=USERNAME)
    assert hasher.verified == [("stored-hash", PASSWORD)]


async def test_login_cookie_holds_a_session_for_the_configured_ttl(
    anonymous_client, find_user, hasher, frozen_login_clock
):
    response = await anonymous_client.post(LOGIN_URL, json=_credentials())

    header = response.headers["set-cookie"]
    name, _, rest = header.partition("=")
    token, _, attributes = rest.partition("; ")
    assert name == "tracker_session"
    assert attributes == "HttpOnly; Max-Age=2592000; Path=/; SameSite=strict"
    assert tokens.verify(
        token, secret=settings.AUTH_SECRET_KEY.get_secret_value().encode(), now=NOW
    ) == tokens.Session(
        user_id=USER.user_id,
        username=USERNAME,
        session_version=3,
        issued_at=NOW,
        expires_at=NOW + datetime.timedelta(days=30),
    )


async def test_cookie_from_login_authenticates_the_next_request(
    anonymous_client, find_user, hasher
):
    await anonymous_client.post(LOGIN_URL, json=_credentials())

    response = await anonymous_client.get(ME_URL)

    assert response.status_code == 200
    assert response.json() == {"username": USERNAME}


async def test_secure_cookie_from_login_authenticates_the_next_request(
    find_user, stored_session_state
):
    config = dataclasses.replace(get_auth_config(), is_cookie_secure=True)
    secure_app = FastAPI()
    secure_app.add_middleware(
        AuthMiddleware,
        config=config,
        clock=database.utcnow,
        find_access=sessions.find_access,
    )
    secure_app.include_router(auth_router, prefix="/api/v1")
    secure_app.dependency_overrides[get_auth_config] = lambda: config
    secure_app.dependency_overrides[dependencies.get_hasher] = _FakeHasher

    transport = httpx.ASGITransport(app=secure_app)
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
        login = await http.post(LOGIN_URL, json=_credentials())
        me = await http.get(ME_URL)

    assert login.headers["set-cookie"].startswith("__Host-tracker_session=")
    assert "Secure" in login.headers["set-cookie"]
    assert me.status_code == 200
    assert me.json() == {"username": USERNAME}


async def test_login_normalizes_the_username_but_not_the_password(
    anonymous_client, find_user, hasher
):
    response = await anonymous_client.post(
        LOGIN_URL, json=_credentials(username="  Reader ")
    )

    assert response.status_code == 200
    find_user.assert_awaited_once_with(username=USERNAME)
    assert hasher.verified == [("stored-hash", PASSWORD)]


async def test_wrong_password_is_refused(anonymous_client, find_user, hasher):
    response = await anonymous_client.post(
        LOGIN_URL, json=_credentials(password=PASSWORD.strip())
    )

    assert response.status_code == 401
    assert response.json() == INVALID_CREDENTIALS
    assert "set-cookie" not in response.headers


async def test_unknown_user_is_refused_like_a_wrong_password(
    anonymous_client, find_user, hasher
):
    find_user.return_value = None

    response = await anonymous_client.post(LOGIN_URL, json=_credentials())

    assert response.status_code == 401
    assert response.json() == INVALID_CREDENTIALS
    assert "set-cookie" not in response.headers


async def test_unknown_user_still_costs_a_password_verification(
    anonymous_client, find_user, hasher
):
    find_user.return_value = None

    await anonymous_client.post(LOGIN_URL, json=_credentials())

    assert hasher.verified == [(passwords.DUMMY_HASH, PASSWORD)]


async def test_unknown_user_is_refused_even_if_the_dummy_hash_verifies(
    anonymous_client, find_user, dependency_overrides
):
    class _AcceptEverything(_FakeHasher):
        def verify(self, password_hash: str, password: str) -> bool:
            return True

    dependency_overrides[dependencies.get_hasher] = _AcceptEverything
    find_user.return_value = None

    response = await anonymous_client.post(LOGIN_URL, json=_credentials())

    assert response.status_code == 401


async def test_refused_login_is_logged_without_the_typed_credentials(
    anonymous_client, find_user, hasher, tracker_log
):
    await anonymous_client.post(
        LOGIN_URL, json=_credentials(username="pasted.secret", password="wrong-secret")
    )

    messages = [record.getMessage() for record in tracker_log()]
    assert "Login refused" in messages
    assert all(record.levelno == logging.INFO for record in tracker_log())
    assert not any("secret" in message for message in messages)


@pytest.mark.parametrize(
    "body",
    [
        {"username": USERNAME},
        {"username": USERNAME, "password": "leaked-secret", "extra": 1},
        {"username": "bad name", "password": "leaked-secret"},
        {"username": USERNAME, "password": "leaked-secret" * 100},
    ],
    ids=["no-password", "extra-field", "bad-username", "long-password"],
)
async def test_invalid_login_body_is_422_and_does_not_log_the_password(
    anonymous_client, find_user, hasher, tracker_log, body
):
    response = await anonymous_client.post(LOGIN_URL, json=body)

    assert response.status_code == 422
    assert "leaked-secret" not in response.text
    assert not any("leaked-secret" in record.getMessage() for record in tracker_log())
    find_user.assert_not_awaited()


async def test_login_body_must_be_json(anonymous_client, find_user, hasher):
    response = await anonymous_client.post(
        LOGIN_URL,
        content=f'{{"username": "{USERNAME}", "password": "{PASSWORD}"}}',
        headers={"content-type": "text/plain"},
    )

    assert response.status_code == 422
    find_user.assert_not_awaited()


@pytest.fixture
def revoke_sessions(mocker):
    return mocker.patch.object(auth_db, "revoke_sessions", mocker.AsyncMock())


async def test_login_is_refused_when_too_many_are_in_progress(
    anonymous_client, find_user, hasher, mocker, tracker_log
):
    mocker.patch.object(
        passwords,
        "verify",
        mocker.AsyncMock(side_effect=passwords.TooManyVerificationsError),
    )

    response = await anonymous_client.post(LOGIN_URL, json=_credentials())

    assert response.status_code == 429
    assert response.json() == {"detail": "Too many login attempts"}
    assert "set-cookie" not in response.headers
    assert [(record.levelno, record.getMessage()) for record in tracker_log()] == [
        (logging.INFO, "Login refused: too many logins are in progress"),
        (
            logging.INFO,
            "HTTP exception occurred, (http://test/api/v1/auth/login), "
            "429: Too many login attempts",
        ),
    ]


async def test_cookie_from_login_is_refused_once_the_version_moves_on(
    anonymous_client, find_user, hasher, stored_session_state
):
    await anonymous_client.post(LOGIN_URL, json=_credentials())
    stored_session_state.return_value = auth_db.SessionState(
        session_version=USER.session_version + 1, is_read_only=False
    )

    response = await anonymous_client.get(ME_URL)

    assert response.status_code == 401


async def test_logout_revokes_the_sessions_of_the_cookie(client, revoke_sessions):
    response = await client.post(LOGOUT_URL)

    assert response.status_code == 204
    revoke_sessions.assert_awaited_once_with(
        user_id=SESSION.user_id, session_version=SESSION.session_version
    )


@pytest.mark.parametrize(
    "cookies",
    [
        {},
        {SESSION_COOKIE_NAME: "forged"},
        session_cookies(
            dataclasses.replace(SESSION, expires_at=datetime.datetime(2001, 1, 1))
        ),
    ],
    ids=["none", "forged", "expired"],
)
async def test_logout_without_a_valid_cookie_revokes_nothing(
    anonymous_client, revoke_sessions, cookies
):
    anonymous_client.cookies.update(cookies)

    response = await anonymous_client.post(LOGOUT_URL)

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    revoke_sessions.assert_not_awaited()


async def test_logout_that_cannot_revoke_keeps_the_cookie(
    lenient_client, revoke_sessions, tracker_log
):
    revoke_sessions.side_effect = database.DatabaseException("down")

    response = await lenient_client.post(LOGOUT_URL)

    assert response.status_code == 503
    assert response.json() == {"detail": "Logout is unavailable"}
    assert "set-cookie" not in response.headers
    failure, _ = tracker_log(logging.ERROR)
    assert failure.getMessage() == (
        f"Sessions of user id={SESSION.user_id} were not revoked"
    )
    assert failure.exc_info is None


async def test_logout_from_a_read_only_database_keeps_the_cookie(
    client, revoke_sessions, tracker_log
):
    revoke_sessions.side_effect = database.ReadOnlyException(database.READ_ONLY_MSG)

    response = await client.post(LOGOUT_URL)

    assert response.status_code == 503
    assert response.json() == {"detail": database.READ_ONLY_MSG}
    assert response.headers["retry-after"] == "60"
    assert "set-cookie" not in response.headers
    assert tracker_log(logging.WARNING) == []


async def test_logout_clears_the_cookie(client, revoke_sessions):
    response = await client.post(LOGOUT_URL)

    assert response.status_code == 204
    assert response.headers["set-cookie"] == (
        'tracker_session=""; HttpOnly; Max-Age=0; Path=/; SameSite=strict'
    )
    assert response.headers["cache-control"] == "no-store"


async def test_logout_without_a_session_succeeds(anonymous_client):
    response = await anonymous_client.post(LOGOUT_URL)

    assert response.status_code == 204


async def test_me_returns_the_session_user(client):
    response = await client.get(ME_URL)

    assert response.status_code == 200
    assert response.json() == {"username": SESSION.username}
    assert response.headers["cache-control"] == "no-store"


def test_cookie_name_of_the_helpers_matches_the_test_settings():
    assert SESSION_COOKIE_NAME == "tracker_session"


def _request(state: dict[str, object]) -> Request:
    return Request({"type": "http", "app": FastAPI(), "state": state})


def test_current_session_reads_the_session_set_by_the_middleware():
    assert dependencies.current_session(_request({"session": SESSION})) == SESSION


@pytest.mark.parametrize("state", [{}, {"session": "reader"}], ids=["missing", "foreign"])
def test_current_session_without_the_middleware_is_401(state):
    with pytest.raises(Exception, match="Not authenticated") as error:
        dependencies.current_session(_request(state))

    assert error.value.status_code == 401


def test_default_hasher_is_argon2():
    assert isinstance(dependencies.get_hasher(), passwords.Argon2Hasher)
