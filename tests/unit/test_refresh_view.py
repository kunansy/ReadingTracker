import inspect
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from tracker import refresh_view
from tracker.common import database


@pytest.fixture
def session(mocker):
    events: list[str] = []
    executed: list = []

    async def _execute(stmt):
        executed.append(stmt)
        events.append("execute")

    @asynccontextmanager
    async def _session(**_kwargs):
        events.append("open")
        yield SimpleNamespace(execute=_execute)
        events.append("commit")

    mocker.patch.object(database, "session", _session)
    return SimpleNamespace(events=events, executed=executed)


def test_refresh_view_is_a_coroutine_function():
    assert inspect.iscoroutinefunction(refresh_view.refresh_view)


def test_refresh_statement():
    assert refresh_view.REFRESH_REPEAT_NOTES_STMT.text == (
        "REFRESH MATERIALIZED VIEW mvw_repeat_notes;"
    )


async def test_refresh_view_executes_refresh_in_a_session(session):
    await refresh_view.refresh_view()

    assert session.events == ["open", "execute", "commit"]
    assert session.executed == [refresh_view.REFRESH_REPEAT_NOTES_STMT]


async def test_refresh_view_propagates_database_error(mocker):
    @asynccontextmanager
    async def _session(**_kwargs):
        raise database.DatabaseException("view is not populated")
        yield

    mocker.patch.object(database, "session", _session)

    with pytest.raises(database.DatabaseException, match="view is not populated"):
        await refresh_view.refresh_view()
