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
    response.set_cookie(
        session_cookie_name(is_secure=is_secure),
        token,
        max_age=int(ttl.total_seconds()),
        path=_PATH,
        secure=is_secure,
        httponly=True,
        samesite=_SAME_SITE,
    )


def clear_session_cookie(response: Response, *, is_secure: bool) -> None:
    # delete_cookie would stamp Expires from the ambient clock; Max-Age=0 expires it alone
    response.set_cookie(
        session_cookie_name(is_secure=is_secure),
        "",
        max_age=0,
        path=_PATH,
        secure=is_secure,
        httponly=True,
        samesite=_SAME_SITE,
    )
