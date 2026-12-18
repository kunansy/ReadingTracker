import math
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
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
    secret_id: SecretStr


def _read_credential(directory: Path, name: str) -> str:
    file = directory / name
    try:
        value = file.read_text(encoding="utf-8").strip()
    except OSError as e:
        raise SecretsUnavailableError(
            f"cannot read the OpenBao credential {file}: {e.strerror}",
        ) from e
    except UnicodeDecodeError as e:
        raise SecretsUnavailableError(
            f"the OpenBao credential {file} is not UTF-8 text",
        ) from e
    if not value:
        raise SecretsUnavailableError(f"the OpenBao credential {file} is empty")
    return value


def read_credentials(directory: Path) -> AppRoleCredentials:
    return AppRoleCredentials(
        role_id=_read_credential(directory, ROLE_ID_FILE),
        secret_id=SecretStr(_read_credential(directory, SECRET_ID_FILE)),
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
                    secret_id=self._credentials.secret_id.get_secret_value(),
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

    def __post_init__(self) -> None:
        if problem := self._problem():
            raise SecretsUnavailableError(f"OpenBao is not configured: {problem}")

    @classmethod
    def from_env(cls, env: Env) -> Self:
        try:
            with env.prefixed("SECRETS_"):
                return cls(
                    address=env("ADDR"),
                    credentials_dir=env.path("CREDENTIALS_DIR"),
                    mount=env("MOUNT", DEFAULT_MOUNT),
                    path=env("PATH", DEFAULT_PATH),
                    timeout=env.float("TIMEOUT", DEFAULT_TIMEOUT_SECONDS),
                )
        except EnvError as e:
            raise SecretsUnavailableError(f"OpenBao is not configured: {e}") from e

    def _problem(self) -> str | None:
        # hvac falls back to VAULT_ADDR or to localhost when it gets no address.
        if not _is_http_url(self.address):
            return "SECRETS_ADDR must be an http or https URL"
        if not (math.isfinite(self.timeout) and self.timeout > 0):
            return "SECRETS_TIMEOUT must be positive and finite"
        if not self.mount:
            return "SECRETS_MOUNT must not be empty"
        if not self.path:
            return "SECRETS_PATH must not be empty"
        return None


def _open_client(config: OpenBaoConfig) -> hvac.Client:
    session = requests.Session()
    # Without it requests takes proxies and a CA bundle from the environment.
    session.trust_env = False
    # Both explicit: hvac reads VAULT_TOKEN and VAULT_CACERT for the ones left out.
    return hvac.Client(
        url=config.address,
        token="",
        verify=True,
        timeout=config.timeout,
        session=session,
    )


def open_source(env: Env) -> SecretSource:
    config = OpenBaoConfig.from_env(env)

    return OpenBaoSecretSource(
        _open_client(config),
        read_credentials(config.credentials_dir),
        mount=config.mount,
        path=config.path,
    )


def require(secrets: Mapping[str, object], name: str) -> SecretStr:
    """Return the secret `name`; the errors never carry a value."""
    value = secrets.get(name)
    if value is None or value == "":
        raise InvalidSecretError(f"the secret {name} is not stored in OpenBao")
    if not isinstance(value, str):
        raise InvalidSecretError(f"the secret {name} must be a string")
    return SecretStr(value)


@dataclass(frozen=True)
class Secrets:
    db_password: SecretStr
    auth_secret_key: SecretStr
    youtube_api_key: SecretStr

    def __post_init__(self) -> None:
        stored = {
            "DB_PASSWORD": self.db_password,
            "AUTH_SECRET_KEY": self.auth_secret_key,
            "YOUTUBE_API_KEY": self.youtube_api_key,
        }
        for name, value in stored.items():
            if not value.get_secret_value():
                raise InvalidSecretError(f"the secret {name} is not stored in OpenBao")
        if len(self.auth_secret_key.get_secret_value()) < AUTH_SECRET_KEY_MIN_LENGTH:
            raise InvalidSecretError(
                "the secret AUTH_SECRET_KEY must be at least "
                f"{AUTH_SECRET_KEY_MIN_LENGTH} characters",
            )

    @classmethod
    def parse(cls, stored: Mapping[str, object]) -> Self:
        return cls(
            db_password=require(stored, "DB_PASSWORD"),
            auth_secret_key=require(stored, "AUTH_SECRET_KEY"),
            youtube_api_key=require(stored, "YOUTUBE_API_KEY"),
        )
