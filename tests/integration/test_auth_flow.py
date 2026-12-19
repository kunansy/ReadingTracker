"""The login, the session check and the revocation against a real users table."""

import datetime
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
import pytest

from tests.integration import helpers
from tracker.auth import db as auth_db, passwords
from tracker.main import app
from tracker.models import models


LOGIN_URL = "/api/v1/auth/login"
LOGOUT_URL = "/api/v1/auth/logout"
ME_URL = "/api/v1/auth/me"

USERNAME = "reader"
PASSWORD = "correct horse battery staple"
CREATED_AT = datetime.datetime(2026, 1, 2, 3, 4, 5)  # noqa: DTZ001


@pytest.fixture(scope="module")
def password_hash() -> str:
    return passwords.Argon2Hasher().hash(PASSWORD)


@pytest.fixture
async def user(password_hash) -> None:
    await auth_db.add_user(
        username=USERNAME,
        password_hash=password_hash,
        is_read_only=False,
        created_at=CREATED_AT,
    )


def _client(cookies: dict[str, str] | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", cookies=cookies
    )


@asynccontextmanager
async def _logged_in() -> AsyncGenerator[httpx.AsyncClient]:
    async with _client() as http:
        response = await http.post(
            LOGIN_URL, json={"username": USERNAME, "password": PASSWORD}
        )
        assert response.status_code == 200
        yield http


@pytest.fixture
async def device(user) -> AsyncGenerator[httpx.AsyncClient]:
    async with _logged_in() as http:
        yield http


@pytest.fixture
async def other_device(user) -> AsyncGenerator[httpx.AsyncClient]:
    async with _logged_in() as http:
        yield http


async def test_login_opens_a_session_that_the_database_confirms(device):
    response = await device.get(ME_URL)

    assert response.status_code == 200
    assert response.json() == {"username": USERNAME}


async def test_logout_closes_the_session_on_every_device(device, other_device):
    stolen = dict(device.cookies)

    assert (await device.post(LOGOUT_URL)).status_code == 204

    async with _client(stolen) as thief:
        assert (await thief.get(ME_URL)).status_code == 401
    assert (await other_device.get(ME_URL)).status_code == 401


async def test_replayed_logout_does_not_close_a_later_session(device, user):
    stolen = dict(device.cookies)
    await device.post(LOGOUT_URL)

    async with _logged_in() as fresh:
        async with _client(stolen) as thief:
            assert (await thief.post(LOGOUT_URL)).status_code == 204

        assert (await fresh.get(ME_URL)).status_code == 200


async def test_password_change_closes_the_open_sessions(device):
    await auth_db.set_password(username=USERNAME, password_hash="another-hash")

    assert (await device.get(ME_URL)).status_code == 401


async def test_session_of_a_removed_user_is_refused(device):
    await helpers.execute(models.Users.delete())

    assert (await device.get(ME_URL)).status_code == 401
