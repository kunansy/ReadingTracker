import datetime
from collections.abc import Mapping

from tracker.auth import db, tokens
from tracker.auth.config import AuthConfig


def read_session(
    request_cookies: Mapping[str, str],
    *,
    config: AuthConfig,
    now: datetime.datetime,
) -> tokens.Session | None:
    return tokens.verify(
        request_cookies.get(config.cookie_name, ""),
        secret=config.secret,
        now=now,
    )


async def is_current(session: tokens.Session) -> bool:
    """Whether the user exists and has not closed the sessions of that version."""
    current = await db.get_session_version(user_id=session.user_id)
    return current == session.session_version
