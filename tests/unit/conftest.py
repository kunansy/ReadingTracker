import datetime
import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Any, NamedTuple

import httpx
import pytest

from tests.unit.helpers import NOW, SESSION, FakeSession, patch_spec, session_cookies
from tracker.auth import db as auth_db
from tracker.common import database, settings
from tracker.main import app


class RealDatabaseApi(NamedTuple):
    session: Callable[..., Any]
    transaction: Callable[..., Any]
    connection: Callable[..., Any]
    autocommit_connection: Callable[..., Any]


_REAL_DATABASE_API = RealDatabaseApi(
    session=database.session,
    transaction=database.transaction,
    connection=database.connection,
    autocommit_connection=database.autocommit_connection,
)


@asynccontextmanager
async def _forbidden_session(**_kwargs) -> AsyncGenerator[None]:
    raise AssertionError(
        "A unit test opened a database session. Mock the db function, "
        "or move the test to tests/integration.",
    )
    yield


@pytest.fixture(autouse=True)
def forbid_database(monkeypatch):
    monkeypatch.setattr(database, "session", _forbidden_session)
    monkeypatch.setattr(database, "transaction", _forbidden_session)
    monkeypatch.setattr(database, "connection", _forbidden_session)
    monkeypatch.setattr(database, "autocommit_connection", _forbidden_session)


@pytest.fixture(autouse=True)
def stored_session_state(mocker):
    """What the database holds for the user of the test session."""
    return patch_spec(
        mocker,
        auth_db,
        "get_session_state",
        return_value=auth_db.SessionState(
            session_version=SESSION.session_version,
            is_read_only=False,
        ),
    )


@pytest.fixture
def fake_session(monkeypatch) -> Callable[..., FakeSession]:
    """Make `database.session` yield a fake that answers with the given rows."""

    def install(rows: list[Any], *, total: int | None = None) -> FakeSession:
        ses = FakeSession(rows, total=total)

        @asynccontextmanager
        async def open_session(**_kwargs) -> AsyncGenerator[FakeSession]:
            yield ses

        monkeypatch.setattr(database, "session", open_session)
        return ses

    return install


@pytest.fixture
def real_database_api() -> RealDatabaseApi:
    """The unpatched database openers, for tests of those functions."""
    return _REAL_DATABASE_API


@pytest.fixture
async def client() -> AsyncGenerator[httpx.AsyncClient]:
    """A client that carries a valid session cookie."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", cookies=session_cookies()
    ) as http:
        yield http


@pytest.fixture
async def anonymous_client() -> AsyncGenerator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
def dependency_overrides():
    yield app.dependency_overrides
    app.dependency_overrides.clear()


@pytest.fixture
def frozen_now(mocker) -> datetime.datetime:
    patch_spec(mocker, database, "utcnow", return_value=NOW)
    return NOW


@pytest.fixture
def tracker_log(caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    def records(min_level: int = logging.DEBUG) -> list[logging.LogRecord]:
        return [
            record
            for record in caplog.records
            if record.name == settings.LOGGER_NAME and record.levelno >= min_level
        ]

    return records
