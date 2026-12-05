import datetime
import functools
from dataclasses import dataclass

from tracker.auth import cookies
from tracker.common import settings


@dataclass(frozen=True, slots=True)
class AuthConfig:
    secret: bytes
    session_ttl: datetime.timedelta
    is_cookie_secure: bool

    @property
    def cookie_name(self) -> str:
        return cookies.session_cookie_name(is_secure=self.is_cookie_secure)


@functools.cache
def get_auth_config() -> AuthConfig:
    return AuthConfig(
        secret=settings.AUTH_SECRET_KEY.encode(),
        session_ttl=settings.AUTH_SESSION_TTL,
        is_cookie_secure=settings.AUTH_COOKIE_SECURE,
    )
