import functools

from fastapi import HTTPException, Request

from tracker.auth import passwords, tokens
from tracker.auth.middleware import SESSION_STATE_KEY


def current_session(request: Request) -> tokens.Session:
    session = getattr(request.state, SESSION_STATE_KEY, None)
    if not isinstance(session, tokens.Session):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return session


@functools.cache
def get_hasher() -> passwords.Hasher:
    return passwords.Argon2Hasher()
