from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final
from urllib.parse import urlsplit


URL_VARIABLE: Final[str] = "TRACKER_URL"
USERNAME_VARIABLE: Final[str] = "TRACKER_USERNAME"
PASSWORD_VARIABLE: Final[str] = "TRACKER_PASSWORD"  # noqa: S105
READ_ONLY_VARIABLE: Final[str] = "TRACKER_READ_ONLY"

_LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})


class ConfigError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Config:
    base_url: str
    username: str
    password: str = field(repr=False)
    is_read_only: bool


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


def _is_read_only(environ: Mapping[str, str]) -> bool:
    # A mistyped value must not turn the writes on.
    match environ.get(READ_ONLY_VARIABLE, ""):
        case "" | "true":
            return True
        case "false":
            return False
        case _:
            raise ConfigError(f"{READ_ONLY_VARIABLE} must be true or false")


def from_env(environ: Mapping[str, str]) -> Config:
    """Raise ConfigError when a variable is missing or its value is not acceptable."""
    return Config(
        base_url=_base_url(_required(environ, URL_VARIABLE)),
        username=_required(environ, USERNAME_VARIABLE),
        password=_required(environ, PASSWORD_VARIABLE),
        is_read_only=_is_read_only(environ),
    )
