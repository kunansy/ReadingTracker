import base64
import binascii
import datetime
import hashlib
import hmac
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import orjson


# Bump on any change to the payload: an old token is then refused, not misread.
TOKEN_VERSION: Final[int] = 2
MAX_TOKEN_LENGTH: Final[int] = 1024
_SEPARATOR: Final[str] = "."


@dataclass(frozen=True, slots=True)
class Session:
    user_id: UUID
    username: str
    session_version: int
    issued_at: datetime.datetime
    expires_at: datetime.datetime


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _signature(payload: str, *, secret: bytes) -> bytes:
    return hmac.new(secret, payload.encode("ascii"), hashlib.sha256).digest()


def _to_timestamp(naive_utc: datetime.datetime) -> int:
    return int(naive_utc.replace(tzinfo=datetime.UTC).timestamp())


def _from_timestamp(timestamp: int) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(timestamp, datetime.UTC).replace(tzinfo=None)


def _strict_int(value: object) -> int:
    if type(value) is not int:
        raise TypeError(value)
    return value


def sign(session: Session, *, secret: bytes) -> str:
    payload = _encode(
        orjson.dumps(
            {
                "v": TOKEN_VERSION,
                "uid": str(session.user_id),
                "sub": session.username,
                "sv": session.session_version,
                "iat": _to_timestamp(session.issued_at),
                "exp": _to_timestamp(session.expires_at),
            },
        ),
    )
    return payload + _SEPARATOR + _encode(_signature(payload, secret=secret))


def _parse(payload: str) -> Session | None:
    try:
        fields = orjson.loads(_decode(payload))
        if fields["v"] != TOKEN_VERSION:
            return None
        return Session(
            user_id=UUID(fields["uid"]),
            username=str(fields["sub"]),
            session_version=_strict_int(fields["sv"]),
            issued_at=_from_timestamp(int(fields["iat"])),
            expires_at=_from_timestamp(int(fields["exp"])),
        )
    except ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError:
        return None


def verify(token: str, *, secret: bytes, now: datetime.datetime) -> Session | None:
    """Return the session of a token signed with `secret` that has not expired at `now`.

    Every failure is None.
    """
    if len(token) > MAX_TOKEN_LENGTH or not token.isascii():
        return None

    payload, separator, signature = token.partition(_SEPARATOR)
    if not separator:
        return None

    try:
        given = _decode(signature)
    except ValueError, binascii.Error:
        return None
    if not hmac.compare_digest(given, _signature(payload, secret=secret)):
        return None

    session = _parse(payload)
    if session is None or session.expires_at <= now:
        return None
    return session
