import argparse
import asyncio
import datetime
import getpass
import sys
from collections.abc import Callable, Sequence
from typing import Final

from pydantic import TypeAdapter, ValidationError

from tracker.auth import db, passwords, schemas
from tracker.common import database
from tracker.common.logger import logger


EXIT_OK: Final[int] = 0
EXIT_FAILED: Final[int] = 1
EXIT_INVALID_INPUT: Final[int] = 2

_CREATE: Final[str] = "create"
_SET_PASSWORD: Final[str] = "set-password"  # noqa: S105
_USERNAME_ADAPTER: Final[TypeAdapter[str]] = TypeAdapter(schemas.Username)


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manage the users of the tracker")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        (_CREATE, "Create a user"),
        (_SET_PASSWORD, "Change the password of a user"),
    ):
        command = commands.add_parser(name, help=description)
        command.add_argument("username")
    return parser.parse_args(argv)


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


async def run(
    argv: Sequence[str],
    *,
    prompt: Callable[[str], str],
    hasher: passwords.Hasher,
    clock: Callable[[], datetime.datetime],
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

    password = _read_password(prompt)
    if password is None:
        return EXIT_INVALID_INPUT
    password_hash = hasher.hash(password)

    try:
        if args.command == _CREATE:
            await db.add_user(
                username=username,
                password_hash=password_hash,
                created_at=clock(),
            )
        else:
            await db.set_password(username=username, password_hash=password_hash)
            logger.warning(
                "Sessions opened with the old password stay valid until they expire; "
                "rotate AUTH_SECRET_KEY to close them",
            )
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
