from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Self
from urllib.parse import urlsplit

import hvac
import hvac.exceptions
import requests
from environs import Env, EnvError
from pydantic import SecretStr


DEFAULT_MOUNT = "secret"
DEFAULT_PATH = "tracker"
DEFAULT_TIMEOUT_SECONDS = 5.0
ADDRESS_SCHEMES = ("http", "https")

AUTH_SECRET_KEY_MIN_LENGTH = 32

ROLE_ID_FILE = "role_id"
SECRET_ID_FILE = "secret_id"  # noqa: S105 -- a file name


class SecretsError(Exception):
    pass


class SecretsUnavailableError(SecretsError):
    pass


class InvalidSecretError(SecretsError):
    pass


class SecretSource(Protocol):
    def read(self) -> Mapping[str, object]: ...


@dataclass(frozen=True)
class AppRoleCredentials:
    role_id: str
    secret_id: str = field(repr=False)


def _read_credential(directory: Path, name: str) -> str:
    file = directory / name
    try:
        value = file.read_text().strip()
    except OSError as e:
        raise SecretsUnavailableError(
            f"cannot read the OpenBao credential {file}: {e.strerror}",
        ) from e
    if not value:
        raise SecretsUnavailableError(f"the OpenBao credential {file} is empty")
    return value


def read_credentials(directory: Path) -> AppRoleCredentials:
    return AppRoleCredentials(
        role_id=_read_credential(directory, ROLE_ID_FILE),
        secret_id=_read_credential(directory, SECRET_ID_FILE),
    )


class OpenBaoSecretSource:
    def __init__(
        self,
        client: hvac.Client,
        credentials: AppRoleCredentials,
        *,
        mount: str,
        path: str,
    ) -> None:
        self._client = client
        self._credentials = credentials
        self._mount = mount
        self._path = path

    def read(self) -> Mapping[str, object]:
        try:
            with closing(self._client.adapter):
                self._client.auth.approle.login(
                    role_id=self._credentials.role_id,
                    secret_id=self._credentials.secret_id,
                )
                response = self._client.secrets.kv.v2.read_secret_version(
                    path=self._path,
                    mount_point=self._mount,
                    raise_on_deleted_version=True,
                )
            data = response["data"]["data"]
        except (hvac.exceptions.VaultError, requests.RequestException) as e:
            raise SecretsUnavailableError(
                f"cannot read {self._mount}/{self._path} from OpenBao: {e!r}",
            ) from e
        except (KeyError, TypeError) as e:
            raise self._no_secret_data() from e
        if not isinstance(data, Mapping):
            raise self._no_secret_data()
        return data

    def _no_secret_data(self) -> SecretsUnavailableError:
        return SecretsUnavailableError(
            f"OpenBao answered for {self._mount}/{self._path} with no secret data",
        )


def _is_http_url(value: str) -> bool:
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    return url.scheme in ADDRESS_SCHEMES and bool(url.hostname)


@dataclass(frozen=True)
class OpenBaoConfig:
    address: str
    credentials_dir: Path
    mount: str
    path: str
    timeout: float

    @classmethod
    def from_env(cls, env: Env) -> Self:
        try:
            with env.prefixed("SECRETS_"):
                config = cls(
                    address=env("ADDR"),
                    credentials_dir=env.path("CREDENTIALS_DIR"),
                    mount=env("MOUNT", DEFAULT_MOUNT),
                    path=env("PATH", DEFAULT_PATH),
                    timeout=env.float("TIMEOUT", DEFAULT_TIMEOUT_SECONDS),
                )
        except EnvError as e:
            raise SecretsUnavailableError(f"OpenBao is not configured: {e}") from e

        if problem := config._problem():
            raise SecretsUnavailableError(f"OpenBao is not configured: {problem}")
        return config

    def _problem(self) -> str | None:
        # hvac falls back to VAULT_ADDR or to localhost when it gets no address.
        if not _is_http_url(self.address):
            return "SECRETS_ADDR must be an http or https URL"
        if not self.timeout > 0:
            return "SECRETS_TIMEOUT must be positive"
        if not self.mount:
            return "SECRETS_MOUNT must not be empty"
        if not self.path:
            return "SECRETS_PATH must not be empty"
        return None


def open_source(env: Env) -> SecretSource:
    config = OpenBaoConfig.from_env(env)

    return OpenBaoSecretSource(
        hvac.Client(url=config.address, timeout=config.timeout),
        read_credentials(config.credentials_dir),
        mount=config.mount,
        path=config.path,
    )


def require(
    secrets: Mapping[str, object],
    name: str,
    *,
    min_length: int = 1,
) -> str:
    """Return the secret `name`; the errors never carry a value."""
    value = secrets.get(name)
    if value is None or value == "":
        raise InvalidSecretError(f"the secret {name} is not stored in OpenBao")
    if not isinstance(value, str):
        raise InvalidSecretError(f"the secret {name} must be a string")
    if len(value) < min_length:
        raise InvalidSecretError(
            f"the secret {name} must be at least {min_length} characters",
        )
    return value


@dataclass(frozen=True)
class Secrets:
    db_password: SecretStr
    auth_secret_key: SecretStr
    youtube_api_key: SecretStr

    @classmethod
    def parse(cls, stored: Mapping[str, object]) -> Self:
        return cls(
            db_password=SecretStr(require(stored, "DB_PASSWORD")),
            auth_secret_key=SecretStr(
                require(
                    stored,
                    "AUTH_SECRET_KEY",
                    min_length=AUTH_SECRET_KEY_MIN_LENGTH,
                ),
            ),
            youtube_api_key=SecretStr(require(stored, "YOUTUBE_API_KEY")),
        )
