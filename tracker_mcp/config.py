from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final
from urllib.parse import urlsplit


URL_VARIABLE: Final[str] = "TRACKER_URL"
USERNAME_VARIABLE: Final[str] = "TRACKER_USERNAME"
PASSWORD_VARIABLE: Final[str] = "TRACKER_PASSWORD"  # noqa: S105

_LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})


class ConfigError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Config:
    base_url: str
    username: str
    password: str = field(repr=False)


def _required(environ: Mapping[str, str], name: str) -> str:
    if not (value := environ.get(name, "")):
        raise ConfigError(f"{name} is not set")
    return value


def _base_url(raw: str) -> str:
    try:
        url = urlsplit(raw)
        # Reading the port is what validates it.
        _ = url.port
    except ValueError:
        raise ConfigError(f"{URL_VARIABLE} must be an http(s) URL") from None
    if not url.hostname or url.scheme not in {"http", "https"}:
        raise ConfigError(f"{URL_VARIABLE} must be an http(s) URL")
    # The password and the session cookie would cross the network in the clear.
    if url.scheme == "http" and url.hostname not in _LOOPBACK_HOSTS:
        raise ConfigError(f"{URL_VARIABLE} must use https unless the host is loopback")
    if url.username or url.password or url.query or url.fragment:
        raise ConfigError(f"{URL_VARIABLE} must hold only a scheme, a host and a path")
    return raw.rstrip("/")


def from_env(environ: Mapping[str, str]) -> Config:
    """Raise ConfigError when a variable is missing or the URL is not acceptable."""
    return Config(
        base_url=_base_url(_required(environ, URL_VARIABLE)),
        username=_required(environ, USERNAME_VARIABLE),
        password=_required(environ, PASSWORD_VARIABLE),
    )
