from typing import Annotated, Final

from pydantic import BeforeValidator, StringConstraints

from tracker.common.schemas import CustomBaseModel


MAX_USERNAME_LENGTH: Final[int] = 64
USERNAME_PATTERN: Final[str] = r"^[a-z0-9_.-]+$"
MIN_PASSWORD_LENGTH: Final[int] = 12
MAX_PASSWORD_LENGTH: Final[int] = 1024


def _canonical_username(value: object) -> object:
    if not isinstance(value, str):
        return value
    return value.strip().lower()


type Username = Annotated[
    Annotated[
        str,
        StringConstraints(
            min_length=1,
            max_length=MAX_USERNAME_LENGTH,
            pattern=USERNAME_PATTERN,
        ),
    ],
    BeforeValidator(_canonical_username),
]
# A password is compared as typed: the model-wide whitespace stripping must not reach it.
type Password = Annotated[
    str,
    StringConstraints(
        strip_whitespace=False,
        min_length=1,
        max_length=MAX_PASSWORD_LENGTH,
    ),
]


class LoginRequest(CustomBaseModel):
    username: Username
    password: Password


class SessionResponse(CustomBaseModel):
    username: str
