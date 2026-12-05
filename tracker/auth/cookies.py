import datetime
from typing import Final

from fastapi import Response


_SAME_SITE: Final = "strict"
_PATH: Final[str] = "/"


def session_cookie_name(*, is_secure: bool) -> str:
    # The __Host- prefix makes the browser refuse the cookie from a sibling subdomain,
    # and browsers only accept the prefix on a Secure cookie.
    return "__Host-tracker_session" if is_secure else "tracker_session"


def set_session_cookie(
    response: Response,
    *,
    token: str,
    ttl: datetime.timedelta,
    is_secure: bool,
) -> None:
    _write(response, value=token, max_age=int(ttl.total_seconds()), is_secure=is_secure)


def clear_session_cookie(response: Response, *, is_secure: bool) -> None:
    # delete_cookie would stamp Expires from the ambient clock; Max-Age=0 expires it alone
    _write(response, value="", max_age=0, is_secure=is_secure)


def _write(response: Response, *, value: str, max_age: int, is_secure: bool) -> None:
    response.set_cookie(
        session_cookie_name(is_secure=is_secure),
        value,
        max_age=max_age,
        path=_PATH,
        secure=is_secure,
        httponly=True,
        samesite=_SAME_SITE,
    )
