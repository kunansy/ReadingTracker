"""`tracker.secret_store` against a real OpenBao configured by `deploy/openbao`."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

import hvac
import hvac.exceptions
import pytest
import requests
from environs import Env
from testcontainers.core.container import DockerContainer

from tests.conftest import REAL_OPEN_SOURCE
from tracker import secret_store


REPO_ROOT = Path(__file__).resolve().parents[2]
OPENBAO_VERSION = dict(
    line.split("=", 1)
    for line in (REPO_ROOT / "deploy" / "versions.env").read_text().splitlines()
)["OPENBAO_VERSION"]
OPENBAO_IMAGE = f"openbao/openbao:{OPENBAO_VERSION}"
OPENBAO_PORT = 8200
ROOT_TOKEN = "root-token-of-the-test"
ROLE = "tracker"

STARTUP_TIMEOUT_SECONDS = 60
STARTUP_POLL_SECONDS = 0.3

STORED = {
    "DB_PASSWORD": "p@ss:word/1",
    "AUTH_SECRET_KEY": "k" * 32,
    "YOUTUBE_API_KEY": "youtube",
}


class OpenBao(NamedTuple):
    address: str
    admin: hvac.Client
    role_id: str


def _wait_until_unsealed(client: hvac.Client) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            if not client.sys.is_sealed():
                return
        except requests.RequestException as e:
            last_error = e
        time.sleep(STARTUP_POLL_SECONDS)
    raise RuntimeError(f"OpenBao container did not become ready: {last_error!r}")


@contextmanager
def _running_openbao() -> Iterator[OpenBao]:
    container = (
        DockerContainer(OPENBAO_IMAGE)
        .with_command("server -dev")
        .with_env("BAO_DEV_ROOT_TOKEN_ID", ROOT_TOKEN)
        .with_env("BAO_ADDR", f"http://127.0.0.1:{OPENBAO_PORT}")
        .with_env("BAO_TOKEN", ROOT_TOKEN)
        .with_volume_mapping(
            str(REPO_ROOT / "deploy" / "openbao"), "/openbao/setup", "ro"
        )
        .with_exposed_ports(OPENBAO_PORT)
    )
    container.start()
    try:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(OPENBAO_PORT)
        address = f"http://{host}:{port}"
        admin = hvac.Client(url=address, token=ROOT_TOKEN)
        _wait_until_unsealed(admin)

        # The test logs in through a published port, from an address docker picks.
        exit_code, output = container.exec(
            ["env", "SERVICE_CIDR=0.0.0.0/0", "sh", "/openbao/setup/configure.sh"]
        )
        assert exit_code == 0, output.decode()

        admin.secrets.kv.v2.create_or_update_secret(path=ROLE, secret=STORED)
        admin.secrets.kv.v2.create_or_update_secret(
            path="other-service", secret={"DB_PASSWORD": "of-the-other-service"}
        )
        role_id = admin.auth.approle.read_role_id(ROLE)["data"]["role_id"]
        yield OpenBao(address=address, admin=admin, role_id=role_id)
    finally:
        container.stop()


@pytest.fixture(scope="module")
def openbao() -> Iterator[OpenBao]:
    with _running_openbao() as running:
        yield running


def _issue_secret_id(openbao: OpenBao) -> str:
    return openbao.admin.auth.approle.generate_secret_id(ROLE)["data"]["secret_id"]


def _open_source(
    monkeypatch, tmp_path: Path, openbao: OpenBao, secret_id: str, **variables: str
) -> secret_store.SecretSource:
    (tmp_path / "role_id").write_text(f"{openbao.role_id}\n")
    (tmp_path / "secret_id").write_text(f"{secret_id}\n")
    monkeypatch.setenv("SECRETS_ADDR", openbao.address)
    monkeypatch.setenv("SECRETS_CREDENTIALS_DIR", str(tmp_path))
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    return REAL_OPEN_SOURCE(Env())


def test_service_reads_its_secrets_with_its_approle(monkeypatch, tmp_path, openbao):
    source = _open_source(monkeypatch, tmp_path, openbao, _issue_secret_id(openbao))

    assert source.read() == STORED


def test_service_cannot_read_the_secrets_of_another_service(
    monkeypatch, tmp_path, openbao
):
    source = _open_source(
        monkeypatch,
        tmp_path,
        openbao,
        _issue_secret_id(openbao),
        SECRETS_PATH="other-service",
    )

    with pytest.raises(secret_store.SecretsUnavailableError, match="Forbidden"):
        source.read()


def test_every_read_logs_in_again_so_a_destroyed_secret_id_stops_reading(
    monkeypatch, tmp_path, openbao
):
    secret_id = _issue_secret_id(openbao)
    source = _open_source(monkeypatch, tmp_path, openbao, secret_id)
    read_before = source.read()

    openbao.admin.auth.approle.destroy_secret_id(ROLE, secret_id)

    assert read_before == STORED
    with pytest.raises(
        secret_store.SecretsUnavailableError, match="invalid role or secret ID"
    ) as raised:
        source.read()
    assert isinstance(raised.value.__cause__, hvac.exceptions.InvalidRequest)


def test_source_reads_again_after_a_read(monkeypatch, tmp_path, openbao):
    source = _open_source(monkeypatch, tmp_path, openbao, _issue_secret_id(openbao))

    assert source.read() == STORED
    assert source.read() == STORED


def test_soft_deleted_secret_is_reported(monkeypatch, tmp_path):
    with _running_openbao() as openbao:
        source = _open_source(monkeypatch, tmp_path, openbao, _issue_secret_id(openbao))
        openbao.admin.secrets.kv.v2.delete_latest_version_of_secret(path=ROLE)

        with pytest.raises(
            secret_store.SecretsUnavailableError, match="cannot read secret/tracker"
        ) as raised:
            source.read()
        assert isinstance(raised.value.__cause__, hvac.exceptions.InvalidPath)


def test_path_without_a_secret_is_reported(monkeypatch, tmp_path):
    with _running_openbao() as openbao:
        source = _open_source(monkeypatch, tmp_path, openbao, _issue_secret_id(openbao))
        openbao.admin.secrets.kv.v2.delete_metadata_and_all_versions(path=ROLE)

        with pytest.raises(
            secret_store.SecretsUnavailableError, match="cannot read secret/tracker"
        ) as raised:
            source.read()
        assert isinstance(raised.value.__cause__, hvac.exceptions.InvalidPath)


def test_sealed_openbao_is_reported(monkeypatch, tmp_path):
    with _running_openbao() as openbao:
        source = _open_source(monkeypatch, tmp_path, openbao, _issue_secret_id(openbao))
        openbao.admin.sys.seal()

        with pytest.raises(secret_store.SecretsUnavailableError, match="sealed"):
            source.read()


def test_unreachable_openbao_is_reported(monkeypatch, tmp_path, openbao):
    unreachable = openbao._replace(address="http://127.0.0.1:1")
    source = _open_source(monkeypatch, tmp_path, unreachable, "any", SECRETS_TIMEOUT="1")

    with pytest.raises(secret_store.SecretsUnavailableError, match="ConnectionError"):
        source.read()
