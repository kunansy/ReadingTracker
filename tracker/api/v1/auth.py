import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from tracker.auth import cookies, db, passwords, schemas, tokens
from tracker.auth.dependencies import current_session, get_hasher
from tracker.common import database, settings
from tracker.common.logger import logger


router = APIRouter(prefix="/auth", tags=["auth-api"])

_NO_STORE = "no-store"


@router.post("/login", response_model=schemas.SessionResponse)
async def login(
    credentials: schemas.LoginRequest,
    response: Response,
    hasher: Annotated[passwords.Hasher, Depends(get_hasher)],
    now: Annotated[datetime.datetime, Depends(database.utcnow)],
):
    user = await db.find_user(username=credentials.username)
    is_password_valid = await passwords.verify(
        hasher,
        password_hash=user.password_hash if user else passwords.DUMMY_HASH,
        password=credentials.password,
    )
    if user is None or not is_password_valid:
        # The typed username stays out of the log: people paste passwords into that field.
        logger.info("Login refused")
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = tokens.sign(
        tokens.Session(
            user_id=user.user_id,
            username=user.username,
            issued_at=now,
            expires_at=now + settings.AUTH_SESSION_TTL,
        ),
        secret=settings.AUTH_SECRET_KEY.encode(),
    )
    cookies.set_session_cookie(
        response,
        token=token,
        ttl=settings.AUTH_SESSION_TTL,
        is_secure=settings.AUTH_COOKIE_SECURE,
    )
    response.headers["Cache-Control"] = _NO_STORE

    logger.info("User %r logged in", user.username)
    return {"username": user.username}


@router.post("/logout", status_code=204)
async def logout(response: Response):
    cookies.clear_session_cookie(response, is_secure=settings.AUTH_COOKIE_SECURE)
    response.headers["Cache-Control"] = _NO_STORE


@router.get("/me", response_model=schemas.SessionResponse)
async def get_session(
    session: Annotated[tokens.Session, Depends(current_session)],
    response: Response,
):
    response.headers["Cache-Control"] = _NO_STORE
    return {"username": session.username}
