import datetime as dt
import enum
from collections.abc import Mapping

from tracker.auth import db, tokens
from tracker.auth.config import AuthConfig


class Access(enum.StrEnum):
    READ_WRITE = "read-write"
    READ_ONLY = "read-only"


def read_session(
    request_cookies: Mapping[str, str],
    *,
    config: AuthConfig,
    now: dt.datetime,
) -> tokens.Session | None:
    return tokens.verify(
        request_cookies.get(config.cookie_name, ""),
        secret=config.secret,
        now=now,
    )


async def find_access(session: tokens.Session) -> Access | None:
    """None when the user is gone or has closed the sessions of that version."""
    state = await db.get_session_state(user_id=session.user_id)
    if state is None or state.session_version != session.session_version:
        return None
    return Access.READ_ONLY if state.is_read_only else Access.READ_WRITE
