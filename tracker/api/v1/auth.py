import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from tracker.auth import cookies, db, passwords, schemas, sessions, tokens
from tracker.auth.config import AuthConfig, get_auth_config
from tracker.auth.dependencies import current_session, get_hasher
from tracker.common import database
from tracker.common.logger import logger


router = APIRouter(prefix="/auth", tags=["auth-api"])

_NO_STORE = "no-store"


@router.post("/login", response_model=schemas.SessionResponse)
async def login(
    credentials: schemas.LoginRequest,
    response: Response,
    hasher: Annotated[passwords.Hasher, Depends(get_hasher)],
    config: Annotated[AuthConfig, Depends(get_auth_config)],
    now: Annotated[dt.datetime, Depends(database.utcnow)],
):
    user = await db.find_user(username=credentials.username)
    try:
        is_password_valid = await passwords.verify(
            hasher,
            password_hash=user.password_hash if user else passwords.DUMMY_HASH,
            password=credentials.password,
        )
    except passwords.TooManyVerificationsError:
        logger.info("Login refused: too many logins are in progress")
        raise HTTPException(status_code=429, detail="Too many login attempts") from None
    if user is None or not is_password_valid:
        # The typed username stays out of the log: people paste passwords into that field.
        logger.info("Login refused")
        raise HTTPException(status_code=401, detail="Invalid username or password")

    token = tokens.sign(
        tokens.Session(
            user_id=user.user_id,
            username=user.username,
            session_version=user.session_version,
            issued_at=now,
            expires_at=now + config.session_ttl,
        ),
        secret=config.secret,
    )
    cookies.set_session_cookie(
        response,
        token=token,
        ttl=config.session_ttl,
        is_secure=config.is_cookie_secure,
    )
    response.headers["Cache-Control"] = _NO_STORE

    logger.info("User %r logged in", user.username)
    return {"username": user.username}


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    config: Annotated[AuthConfig, Depends(get_auth_config)],
    now: Annotated[dt.datetime, Depends(database.utcnow)],
):
    # The path is public, so the middleware has not read the cookie.
    session = sessions.read_session(request.cookies, config=config, now=now)
    if session is not None:
        try:
            await db.revoke_sessions(
                user_id=session.user_id,
                session_version=session.session_version,
            )
        except database.ReadOnlyException:
            raise
        except database.DatabaseException:
            # The cookie stays: dropping it would look like a logout that did not happen.
            # database.session() has already logged the traceback.
            logger.error("Sessions of user id=%s were not revoked", session.user_id)
            raise HTTPException(status_code=503, detail="Logout is unavailable") from None

    cookies.clear_session_cookie(response, is_secure=config.is_cookie_secure)
    response.headers["Cache-Control"] = _NO_STORE


@router.get("/me", response_model=schemas.SessionResponse)
async def get_session(
    session: Annotated[tokens.Session, Depends(current_session)],
    response: Response,
):
    response.headers["Cache-Control"] = _NO_STORE
    return {"username": session.username}
