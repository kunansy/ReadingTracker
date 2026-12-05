from tracker.auth import db, tokens


async def is_current(session: tokens.Session) -> bool:
    """Whether the user exists and has not closed the sessions of that version."""
    current = await db.get_session_version(user_id=session.user_id)
    return current == session.session_version
