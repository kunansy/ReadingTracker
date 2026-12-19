import logging

import pytest

from tests.unit.helpers import NOW
from tracker.auth import cli, db as auth_db
from tracker.common import database, settings


PASSWORD = "correct horse battery staple"


class _FakeHasher:
    def hash(self, password: str) -> str:
        return f"hash:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        raise AssertionError("the CLI never verifies a password")


def _prompt(*answers: str):
    remaining = list(answers)
    asked: list[str] = []

    def prompt(text: str) -> str:
        asked.append(text)
        return remaining.pop(0)

    prompt.asked = asked
    return prompt


async def _run(*argv: str, prompt) -> int:
    return await cli.run(argv, prompt=prompt, hasher=_FakeHasher(), clock=lambda: NOW)


@pytest.fixture
def add_user(mocker):
    return mocker.patch.object(auth_db, "add_user", mocker.AsyncMock())


@pytest.fixture
def set_password(mocker):
    return mocker.patch.object(auth_db, "set_password", mocker.AsyncMock())


@pytest.fixture
def set_read_only(mocker):
    return mocker.patch.object(auth_db, "set_read_only", mocker.AsyncMock())


@pytest.fixture
def find_user(mocker):
    return mocker.patch.object(auth_db, "find_user", mocker.AsyncMock(return_value=None))


@pytest.fixture
def errors(caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)
    return lambda: [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


async def test_create_stores_the_hashed_password(add_user, set_password):
    prompt = _prompt(PASSWORD, PASSWORD)

    code = await _run("create", " Reader ", prompt=prompt)

    assert code == 0
    add_user.assert_awaited_once_with(
        username="reader",
        password_hash=f"hash:{PASSWORD}",
        is_read_only=False,
        created_at=NOW,
    )
    set_password.assert_not_awaited()
    assert prompt.asked == ["Password: ", "Repeat the password: "]


async def test_set_password_updates_the_hash(add_user, set_password):
    code = await _run("set-password", "reader", prompt=_prompt(PASSWORD, PASSWORD))

    assert code == 0
    set_password.assert_awaited_once_with(
        username="reader", password_hash=f"hash:{PASSWORD}"
    )
    add_user.assert_not_awaited()


async def test_create_read_only_stores_the_flag(add_user):
    code = await _run(
        "create", "reader", "--read-only", prompt=_prompt(PASSWORD, PASSWORD)
    )

    assert code == 0
    assert add_user.await_args.kwargs["is_read_only"] is True


@pytest.mark.parametrize(
    ("access", "is_read_only"),
    [("read-only", True), ("read-write", False)],
)
async def test_set_access_changes_the_flag_without_asking_for_a_password(
    set_read_only, add_user, set_password, access, is_read_only
):
    prompt = _prompt()

    code = await _run("set-access", " Reader ", access, prompt=prompt)

    assert code == 0
    assert prompt.asked == []
    set_read_only.assert_awaited_once_with(username="reader", is_read_only=is_read_only)
    add_user.assert_not_awaited()
    set_password.assert_not_awaited()


async def test_set_access_of_a_missing_user_is_reported(set_read_only, errors, caplog):
    set_read_only.side_effect = database.NotFoundException("missing")

    code = await _run("set-access", "reader", "read-only", prompt=_prompt())

    assert code == 1
    assert errors() == ["User 'reader' not found"]
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize(
    "argv",
    [
        ("set-access", "reader"),
        ("set-access", "reader", "admin"),
        ("set-access", "reader", "read-only", "--read-only"),
        ("set-password", "reader", "--read-only"),
    ],
)
async def test_set_access_takes_one_of_the_two_levels(set_read_only, argv, capsys):
    with pytest.raises(SystemExit) as error:
        await _run(*argv, prompt=_prompt())

    assert error.value.code == 2
    assert "usage:" in capsys.readouterr().err
    set_read_only.assert_not_awaited()


async def test_password_is_stored_as_typed(add_user):
    password = f"  {PASSWORD}  "

    await _run("create", "reader", prompt=_prompt(password, password))

    assert add_user.await_args.kwargs["password_hash"] == f"hash:{password}"


async def test_invalid_username_stops_before_asking_for_a_password(add_user, errors):
    prompt = _prompt()

    code = await _run("create", "bad name", prompt=prompt)

    assert code == 2
    assert prompt.asked == []
    assert errors() == ["Invalid username: at most 64 characters matching ^[a-z0-9_.-]+$"]
    add_user.assert_not_awaited()


@pytest.mark.parametrize("password", ["x" * 11, "", "x" * 1025], ids=["11", "0", "1025"])
async def test_password_of_a_wrong_length_is_rejected(add_user, errors, password):
    prompt = _prompt(password)

    code = await _run("create", "reader", prompt=prompt)

    assert code == 2
    assert prompt.asked == ["Password: "]
    assert errors() == ["The password must be 12 to 1024 characters long"]
    add_user.assert_not_awaited()


@pytest.mark.parametrize("length", [12, 1024])
async def test_password_of_a_boundary_length_is_accepted(add_user, length):
    password = "x" * length

    assert await _run("create", "reader", prompt=_prompt(password, password)) == 0


async def test_mismatched_passwords_are_rejected(add_user, errors):
    code = await _run("create", "reader", prompt=_prompt(PASSWORD, PASSWORD + "!"))

    assert code == 2
    assert errors() == ["The passwords do not match"]
    add_user.assert_not_awaited()


async def test_create_if_missing_adds_a_missing_user(add_user, find_user):
    code = await _run(
        "create", "reader", "--if-missing", prompt=_prompt(PASSWORD, PASSWORD)
    )

    assert code == 0
    find_user.assert_awaited_once_with(username="reader")
    add_user.assert_awaited_once_with(
        username="reader",
        password_hash=f"hash:{PASSWORD}",
        is_read_only=False,
        created_at=NOW,
    )


async def test_create_if_missing_leaves_an_existing_user_as_is(
    add_user, find_user, mocker, errors
):
    find_user.return_value = mocker.Mock()
    prompt = _prompt()

    code = await _run("create", "reader", "--if-missing", prompt=prompt)

    assert code == 0
    assert prompt.asked == []
    assert errors() == []
    add_user.assert_not_awaited()


async def test_create_if_missing_reports_a_failed_lookup(add_user, find_user, errors):
    find_user.side_effect = database.DatabaseException("connection refused")
    prompt = _prompt()

    code = await _run("create", "reader", "--if-missing", prompt=prompt)

    assert code == 1
    assert prompt.asked == []
    assert errors() == ["Could not look up user 'reader'"]
    add_user.assert_not_awaited()


async def test_create_without_the_flag_does_not_look_the_user_up(add_user, find_user):
    await _run("create", "reader", prompt=_prompt(PASSWORD, PASSWORD))

    find_user.assert_not_awaited()


def test_set_password_takes_no_if_missing_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli._parse_args(["set-password", "reader", "--if-missing"])

    assert exit_info.value.code == 2
    assert "unrecognized arguments: --if-missing" in capsys.readouterr().err


async def test_existing_user_is_reported_without_a_traceback(add_user, errors, caplog):
    add_user.side_effect = database.AlreadyExistsException("duplicate")

    code = await _run("create", "reader", prompt=_prompt(PASSWORD, PASSWORD))

    assert code == 1
    assert errors() == ["User 'reader' already exists"]
    assert all(record.exc_info is None for record in caplog.records)


async def test_missing_user_is_reported_without_a_traceback(set_password, errors, caplog):
    set_password.side_effect = database.NotFoundException("missing")

    code = await _run("set-password", "reader", prompt=_prompt(PASSWORD, PASSWORD))

    assert code == 1
    assert errors() == ["User 'reader' not found"]
    assert all(record.exc_info is None for record in caplog.records)


async def test_database_failure_is_reported_with_its_cause(add_user, errors, caplog):
    add_user.side_effect = database.DatabaseException("connection refused")

    code = await _run("create", "reader", prompt=_prompt(PASSWORD, PASSWORD))

    assert code == 1
    assert errors() == ["Could not save user 'reader'"]
    assert "connection refused" in caplog.text


@pytest.mark.parametrize("argv", [(), ("create",), ("drop", "reader")])
async def test_bad_arguments_exit_with_the_argparse_usage_error(argv, capsys):
    with pytest.raises(SystemExit) as error:
        await _run(*argv, prompt=_prompt())

    assert error.value.code == 2
    assert "usage:" in capsys.readouterr().err
