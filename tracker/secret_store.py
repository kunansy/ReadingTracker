from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import hvac
import hvac.exceptions
import requests
from environs import Env, EnvError


DEFAULT_MOUNT = "secret"
DEFAULT_PATH = "tracker"
DEFAULT_TIMEOUT_SECONDS = 5.0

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
    secret_id: str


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
            return response["data"]["data"]
        except (hvac.exceptions.VaultError, requests.RequestException) as e:
            raise SecretsUnavailableError(
                f"cannot read {self._mount}/{self._path} from OpenBao: {e!r}",
            ) from e
        except (KeyError, TypeError) as e:
            raise SecretsUnavailableError(
                f"OpenBao answered for {self._mount}/{self._path} with no secret data",
            ) from e


def open_source(env: Env) -> SecretSource:
    try:
        with env.prefixed("SECRETS_"):
            address = env("ADDR")
            credentials_dir = env.path("CREDENTIALS_DIR")
            mount = env("MOUNT", DEFAULT_MOUNT)
            path = env("PATH", DEFAULT_PATH)
            timeout = env.float("TIMEOUT", DEFAULT_TIMEOUT_SECONDS)
    except EnvError as e:
        raise SecretsUnavailableError(f"OpenBao is not configured: {e}") from e

    return OpenBaoSecretSource(
        hvac.Client(url=address, timeout=timeout),
        read_credentials(credentials_dir),
        mount=mount,
        path=path,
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
        raise SecretsUnavailableError(f"the secret {name} is not stored in OpenBao")
    if not isinstance(value, str):
        raise InvalidSecretError(f"the secret {name} must be a string")
    if len(value) < min_length:
        raise InvalidSecretError(
            f"the secret {name} must be at least {min_length} characters",
        )
    return value
