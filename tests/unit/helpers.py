"""Clock, id, SQL and model helpers shared by the unit suites."""

import datetime
from typing import Any
from unittest.mock import Mock
from uuid import UUID

import sqlalchemy.sql as sa
from pytest_mock import MockerFixture
from sqlalchemy.dialects import postgresql

from tracker.auth import cookies, tokens
from tracker.common import settings
from tracker.materials import db as materials_db
from tracker.models import enums
from tracker.notes import db as notes_db


NOW = datetime.datetime(2024, 3, 10, 12, 30, 45, tzinfo=datetime.UTC)
TODAY = NOW.date()


USERNAME = "reader"
SESSION = tokens.Session(
    user_id=UUID(int=0xA11CE),
    username=USERNAME,
    session_version=3,
    issued_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC),
    # valid both under the real clock and under the frozen NOW
    expires_at=datetime.datetime(2999, 1, 1, tzinfo=datetime.UTC),
)
SESSION_COOKIE_NAME = cookies.session_cookie_name(is_secure=settings.AUTH_COOKIE_SECURE)


def session_cookies(session: tokens.Session = SESSION) -> dict[str, str]:
    token = tokens.sign(session, secret=settings.AUTH_SECRET_KEY.get_secret_value().encode())
    return {SESSION_COOKIE_NAME: token}


def uid(number: int) -> UUID:
    return UUID(int=number)


def day(offset: int) -> datetime.date:
    """The date `offset` days away from the frozen today."""
    return TODAY + datetime.timedelta(days=offset)


def midnight(offset: int) -> datetime.datetime:
    return datetime.datetime.combine(day(offset), datetime.time(), datetime.UTC)


def compile_sql(stmt: sa.ClauseElement) -> str:
    compiled = stmt.compile(
        dialect=postgresql.dialect(),
        compile_kwargs={"literal_binds": True},
    )
    return " ".join(str(compiled).split())


def patch_spec(mocker: MockerFixture, target: object, name: str, **kwargs: Any) -> Mock:
    """Replace a function with a mock that refuses the arguments the function refuses."""
    patched = mocker.patch.object(target, name, autospec=True, **kwargs)
    # The function around the mock keeps `await_count` and `await_args` of its creation.
    return patched.mock


class FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return self._rows


class FakeSession:
    """Records the statements instead of sending them to a database."""

    def __init__(self, rows: list[Any], *, total: int | None = None) -> None:
        self._rows = rows
        self._total = total
        self.executed: list[Any] = []
        self.scalars: list[Any] = []

    async def execute(self, stmt: Any) -> FakeResult:
        self.executed.append(stmt)
        return FakeResult(self._rows)

    async def scalar(self, stmt: Any) -> int | None:
        self.scalars.append(stmt)
        return self._total


def make_material(**overrides: Any) -> materials_db.Material:
    fields: dict[str, Any] = {
        "material_id": uid(1),
        "title": "Преступление и наказание",
        "authors": "Достоевский",
        "pages": 100,
        "material_type": enums.MaterialTypesEnum.book,
        "tags": [],
        "link": None,
        "added_at": datetime.datetime(2024, 1, 1, 8, 0, tzinfo=datetime.UTC),
        "is_outlined": False,
        "started_at": None,
        "completed_at": None,
        "sort_key": "material-sort-key",
    }
    return materials_db.Material(**(fields | overrides))


def make_note(**overrides: Any) -> notes_db.Note:
    fields: dict[str, Any] = {
        "note_id": uid(1),
        "link_id": None,
        "material_id": uid(1000),
        "content": "note 1",
        "added_at": datetime.datetime(2024, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
        "chapter": "1",
        "page": 1,
        "tags": [],
        "is_deleted": False,
        "note_number": 1,
        "sort_key": "sort-key",
        "links_count": 0,
    }
    return notes_db.Note(**(fields | overrides))
