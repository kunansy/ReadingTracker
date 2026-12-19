import argparse
import asyncio
import datetime as dt
import getpass
import sys
from collections.abc import Awaitable, Callable, Sequence
from typing import Final

from pydantic import TypeAdapter, ValidationError

from tracker.auth import db, passwords, schemas
from tracker.auth.sessions import Access
from tracker.common import database
from tracker.common.logger import logger


EXIT_OK: Final[int] = 0
EXIT_FAILED: Final[int] = 1
EXIT_INVALID_INPUT: Final[int] = 2

_CREATE: Final[str] = "create"
_SET_PASSWORD: Final[str] = "set-password"  # noqa: S105
_SET_ACCESS: Final[str] = "set-access"
_USERNAME_ADAPTER: Final[TypeAdapter[str]] = TypeAdapter(schemas.Username)


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manage the users of the tracker")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        (_CREATE, "Create a user"),
        (_SET_PASSWORD, "Change the password of a user"),
        (_SET_ACCESS, "Let a user write, or only read"),
    ):
        command = commands.add_parser(name, help=description)
        command.add_argument("username")
        if name == _CREATE:
            command.add_argument(
                "--if-missing",
                action="store_true",
                help="Succeed without changes when the user already exists",
            )
            command.add_argument(
                "--read-only",
                action="store_true",
                help="The user can read the tracker and change nothing",
            )
        if name == _SET_ACCESS:
            command.add_argument("access", type=Access, choices=list(Access))
    return parser.parse_args(argv)


async def _user_exists(username: str) -> bool | None:
    try:
        return await db.find_user(username=username) is not None
    except database.DatabaseException:
        logger.exception("Could not look up user %r", username)
        return None


def _read_password(prompt: Callable[[str], str]) -> str | None:
    password = prompt("Password: ")
    if not (schemas.MIN_PASSWORD_LENGTH <= len(password) <= schemas.MAX_PASSWORD_LENGTH):
        logger.error(
            "The password must be %s to %s characters long",
            schemas.MIN_PASSWORD_LENGTH,
            schemas.MAX_PASSWORD_LENGTH,
        )
        return None
    if prompt("Repeat the password: ") != password:
        logger.error("The passwords do not match")
        return None
    return password


async def _save(username: str, change: Awaitable[object]) -> int:
    try:
        await change
    except database.AlreadyExistsException:
        logger.error("User %r already exists", username)
        return EXIT_FAILED
    except database.NotFoundException:
        logger.error("User %r not found", username)
        return EXIT_FAILED
    except database.DatabaseException:
        logger.exception("Could not save user %r", username)
        return EXIT_FAILED

    return EXIT_OK


async def run(
    argv: Sequence[str],
    *,
    prompt: Callable[[str], str],
    hasher: passwords.Hasher,
    clock: Callable[[], dt.datetime],
) -> int:
    args = _parse_args(argv)

    try:
        username = _USERNAME_ADAPTER.validate_python(args.username)
    except ValidationError:
        logger.error(
            "Invalid username: at most %s characters matching %s",
            schemas.MAX_USERNAME_LENGTH,
            schemas.USERNAME_PATTERN,
        )
        return EXIT_INVALID_INPUT

    if args.command == _CREATE and args.if_missing:
        exists = await _user_exists(username)
        if exists is None:
            return EXIT_FAILED
        if exists:
            logger.info("User %r already exists, left as is", username)
            return EXIT_OK

    if args.command == _SET_ACCESS:
        return await _save(
            username,
            db.set_read_only(
                username=username,
                is_read_only=args.access is Access.READ_ONLY,
            ),
        )

    password = _read_password(prompt)
    if password is None:
        return EXIT_INVALID_INPUT
    password_hash = hasher.hash(password)

    change: Awaitable[object]
    if args.command == _CREATE:
        change = db.add_user(
            username=username,
            password_hash=password_hash,
            is_read_only=args.read_only,
            created_at=clock(),
        )
    else:
        change = db.set_password(username=username, password_hash=password_hash)
    return await _save(username, change)


if __name__ == "__main__":
    sys.exit(
        asyncio.run(
            run(
                sys.argv[1:],
                prompt=getpass.getpass,
                hasher=passwords.Argon2Hasher(),
                clock=database.utcnow,
            ),
        ),
    )
