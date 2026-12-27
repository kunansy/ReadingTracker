import datetime
from uuid import UUID

import pytest

from tests.integration import helpers
from tests.integration.migrations import helpers as migration_helpers
from tracker.auth import db as auth_db
from tracker.common import database
from tracker.models import models


CREATED_AT = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)


async def _add(
    username: str = "reader",
    password_hash: str = "hash",
    *,
    is_read_only: bool = False,
) -> UUID:
    return await auth_db.add_user(
        username=username,
        password_hash=password_hash,
        is_read_only=is_read_only,
        created_at=CREATED_AT,
    )


async def test_added_user_is_stored_with_the_given_fields():
    user_id = await _add()

    assert await helpers.fetch_table(models.Users) == [
        {
            "user_id": user_id,
            "username": "reader",
            "password_hash": "hash",
            "session_version": 0,
            "is_read_only": False,
            "created_at": CREATED_AT,
        },
    ]


async def test_added_user_gets_a_uuid7_id():
    user_id = await _add()

    assert user_id.version == 7


async def test_find_user_returns_the_stored_user():
    user_id = await _add()
    await _add(username="other", password_hash="other-hash")

    assert await auth_db.find_user(username="reader") == auth_db.User(
        user_id=user_id, username="reader", password_hash="hash", session_version=0
    )


@pytest.mark.parametrize("username", ["missing", "Reader", "reade", "reader "])
async def test_find_user_matches_the_whole_username_exactly(username):
    await _add()

    assert await auth_db.find_user(username=username) is None


async def test_find_user_on_an_empty_table_is_none():
    assert await auth_db.find_user(username="reader") is None


async def test_duplicate_username_is_rejected_and_keeps_the_first_user():
    await _add()

    with pytest.raises(database.AlreadyExistsException):
        await _add(password_hash="second")

    [user] = await helpers.fetch_table(models.Users)
    assert user["password_hash"] == "hash"


async def test_set_password_changes_only_that_user():
    await _add()
    await _add(username="other", password_hash="other-hash")

    await auth_db.set_password(username="reader", password_hash="new-hash")

    users = await helpers.fetch_table(models.Users, models.Users.c.username)
    assert [
        (user["username"], user["password_hash"], user["session_version"])
        for user in users
    ] == [
        ("other", "other-hash", 0),
        ("reader", "new-hash", 1),
    ]


async def test_set_password_of_a_missing_user_is_not_found():
    await _add()

    with pytest.raises(database.NotFoundException, match="User id='missing' not found"):
        await auth_db.set_password(username="missing", password_hash="new-hash")

    [user] = await helpers.fetch_table(models.Users)
    assert user["password_hash"] == "hash"


async def _versions() -> list[tuple[str, int]]:
    users = await helpers.fetch_table(models.Users, models.Users.c.username)
    return [(user["username"], user["session_version"]) for user in users]


async def test_get_session_state_returns_the_state_of_that_user():
    user_id = await _add()
    other_id = await _add(username="other", is_read_only=True)
    await auth_db.revoke_sessions(user_id=other_id, session_version=0)

    assert await auth_db.get_session_state(user_id=user_id) == auth_db.SessionState(
        session_version=0, is_read_only=False
    )
    assert await auth_db.get_session_state(user_id=other_id) == auth_db.SessionState(
        session_version=1, is_read_only=True
    )


async def test_get_session_state_of_a_missing_user_is_none():
    await _add()

    assert await auth_db.get_session_state(user_id=UUID(int=1)) is None


async def _read_only_flags() -> list[tuple[str, bool, int]]:
    users = await helpers.fetch_table(models.Users, models.Users.c.username)
    return [
        (user["username"], user["is_read_only"], user["session_version"])
        for user in users
    ]


async def test_set_read_only_changes_only_that_user_and_keeps_its_sessions():
    await _add()
    await _add(username="other")

    await auth_db.set_read_only(username="reader", is_read_only=True)

    assert await _read_only_flags() == [("other", False, 0), ("reader", True, 0)]


async def test_set_read_only_lets_the_user_write_again():
    await _add(is_read_only=True)

    await auth_db.set_read_only(username="reader", is_read_only=False)

    assert await _read_only_flags() == [("reader", False, 0)]


async def test_set_read_only_to_the_stored_value_succeeds():
    await _add(is_read_only=True)

    await auth_db.set_read_only(username="reader", is_read_only=True)

    assert await _read_only_flags() == [("reader", True, 0)]


async def test_set_read_only_of_a_missing_user_is_not_found():
    await _add()

    with pytest.raises(database.NotFoundException, match="User id='missing' not found"):
        await auth_db.set_read_only(username="missing", is_read_only=True)

    assert await _read_only_flags() == [("reader", False, 0)]


async def test_revoke_sessions_raises_the_version_of_only_that_user():
    user_id = await _add()
    await _add(username="other")

    await auth_db.revoke_sessions(user_id=user_id, session_version=0)

    assert await _versions() == [("other", 0), ("reader", 1)]


async def test_revoke_sessions_at_a_stale_version_changes_nothing():
    user_id = await _add()
    await auth_db.revoke_sessions(user_id=user_id, session_version=0)

    await auth_db.revoke_sessions(user_id=user_id, session_version=0)

    assert await _versions() == [("reader", 1)]


async def test_revoke_sessions_of_a_missing_user_changes_nothing():
    await _add()

    await auth_db.revoke_sessions(user_id=UUID(int=1), session_version=0)

    assert await _versions() == [("reader", 0)]


async def test_migrating_again_after_a_restore_of_an_older_backup_keeps_the_users():
    """A backup taken at 0009 restores alembic_version but leaves the users table."""
    await _add()
    try:
        await helpers.execute(
            models.sqlalchemy.text("UPDATE alembic_version SET version_num = '0009'")
        )

        await database.create_db()

        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
        assert await auth_db.find_user(username="reader") is not None
    finally:
        await migration_helpers.reset_schema_to_head()
