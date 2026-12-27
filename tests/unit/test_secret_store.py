import math
from pathlib import Path

import hvac.exceptions
import pytest
import requests
from environs import Env
from pydantic import SecretStr

from tests.conftest import REAL_OPEN_SOURCE
from tracker import secret_store


ROLE_ID = "role-id-of-the-tracker"
SECRET_ID = "secret-id-of-the-tracker"
CREDENTIALS = secret_store.AppRoleCredentials(
    role_id=ROLE_ID, secret_id=SecretStr(SECRET_ID)
)
STORED = {"DB_PASSWORD": "p@ss", "AUTH_SECRET_KEY": "k" * 32}


@pytest.fixture
def client(mocker):
    client = mocker.Mock()
    client.secrets.kv.v2.read_secret_version.return_value = {
        "data": {"data": dict(STORED), "metadata": {"version": 3}},
    }
    return client


@pytest.fixture
def source(client):
    return secret_store.OpenBaoSecretSource(
        client, CREDENTIALS, mount="secret", path="tracker"
    )


@pytest.fixture
def credentials_dir(tmp_path):
    (tmp_path / "role_id").write_text(f"{ROLE_ID}\n")
    (tmp_path / "secret_id").write_text(f"{SECRET_ID}\n")
    return tmp_path


def test_read_logs_in_with_the_approle_and_returns_the_stored_values(source, client):
    values = source.read()

    assert values == STORED
    client.auth.approle.login.assert_called_once_with(
        role_id=ROLE_ID, secret_id=SECRET_ID
    )
    client.secrets.kv.v2.read_secret_version.assert_called_once_with(
        path="tracker", mount_point="secret", raise_on_deleted_version=True
    )


def test_read_logs_in_before_it_reads(source, client):
    client.secrets.kv.v2.read_secret_version.side_effect = lambda **_kwargs: (
        {"data": {"data": {"logged_in": str(client.auth.approle.login.called)}}}
    )

    assert source.read() == {"logged_in": "True"}


@pytest.mark.parametrize(
    "error",
    [
        hvac.exceptions.VaultDown("Vault is sealed"),
        hvac.exceptions.InvalidRequest("invalid role or secret ID"),
        requests.ConnectionError("connection refused"),
        requests.Timeout("timed out"),
    ],
    ids=["sealed", "revoked-secret-id", "unreachable", "timeout"],
)
def test_failed_login_is_reported_as_unavailable_secrets(source, client, error):
    client.auth.approle.login.side_effect = error

    with pytest.raises(
        secret_store.SecretsUnavailableError, match="secret/tracker"
    ) as raised:
        source.read()

    assert raised.value.__cause__ is error
    client.secrets.kv.v2.read_secret_version.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        hvac.exceptions.Forbidden("permission denied"),
        hvac.exceptions.InvalidPath("no secret at the path"),
        requests.ConnectionError("connection reset"),
    ],
    ids=["forbidden", "no-such-secret", "unreachable"],
)
def test_failed_read_is_reported_as_unavailable_secrets(source, client, error):
    client.secrets.kv.v2.read_secret_version.side_effect = error

    with pytest.raises(
        secret_store.SecretsUnavailableError, match="secret/tracker"
    ) as raised:
        source.read()

    assert raised.value.__cause__ is error


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"data": None},
        {"data": {"metadata": {}}},
        None,
        {"data": {"data": None}},
        {"data": {"data": "p@ss"}},
        {"data": {"data": ["p@ss"]}},
    ],
    ids=[
        "empty",
        "null-data",
        "no-inner-data",
        "null",
        "null-inner-data",
        "string-inner-data",
        "list-inner-data",
    ],
)
def test_answer_without_secret_data_is_reported_as_unavailable_secrets(
    source, client, response
):
    client.secrets.kv.v2.read_secret_version.return_value = response

    with pytest.raises(secret_store.SecretsUnavailableError, match="no secret data"):
        source.read()


def test_answer_without_secret_data_does_not_reveal_what_it_holds(source, client):
    client.secrets.kv.v2.read_secret_version.return_value = {"data": {"data": "p@ss"}}

    with pytest.raises(secret_store.SecretsUnavailableError) as raised:
        source.read()

    assert "p@ss" not in str(raised.value)


def test_source_reads_again_after_a_read(source, client):
    source.read()

    assert source.read() == STORED
    assert client.auth.approle.login.call_count == 2


def test_credentials_do_not_show_the_secret_id():
    assert SECRET_ID not in repr(CREDENTIALS)
    assert ROLE_ID in repr(CREDENTIALS)


def test_read_closes_the_connection(source, client):
    source.read()

    client.adapter.close.assert_called_once_with()


@pytest.mark.parametrize("failing", ["login", "read"])
def test_failed_read_closes_the_connection(source, client, failing):
    calls = {
        "login": client.auth.approle.login,
        "read": client.secrets.kv.v2.read_secret_version,
    }
    calls[failing].side_effect = requests.ConnectionError("connection refused")

    with pytest.raises(secret_store.SecretsUnavailableError):
        source.read()

    client.adapter.close.assert_called_once_with()


def test_error_does_not_reveal_the_credentials(source, client):
    client.auth.approle.login.side_effect = hvac.exceptions.InvalidRequest("denied")

    with pytest.raises(secret_store.SecretsUnavailableError) as raised:
        source.read()

    assert SECRET_ID not in str(raised.value)
    assert ROLE_ID not in str(raised.value)


def test_credentials_are_read_from_the_directory_without_the_newline(credentials_dir):
    assert secret_store.read_credentials(credentials_dir) == CREDENTIALS


@pytest.mark.parametrize("name", ["role_id", "secret_id"])
def test_missing_credentials_file_is_an_error(credentials_dir, name):
    (credentials_dir / name).unlink()

    with pytest.raises(secret_store.SecretsUnavailableError, match=name):
        secret_store.read_credentials(credentials_dir)


@pytest.mark.parametrize("name", ["role_id", "secret_id"])
def test_empty_credentials_file_is_an_error(credentials_dir, name):
    (credentials_dir / name).write_text("\n")

    with pytest.raises(secret_store.SecretsUnavailableError, match=name):
        secret_store.read_credentials(credentials_dir)


def test_credentials_file_that_is_not_text_is_an_error(credentials_dir):
    (credentials_dir / "secret_id").write_bytes(b"\xff\xfe secret")

    with pytest.raises(secret_store.SecretsUnavailableError, match="secret_id"):
        secret_store.read_credentials(credentials_dir)


def test_missing_credentials_directory_is_an_error(tmp_path):
    with pytest.raises(secret_store.SecretsUnavailableError, match="role_id"):
        secret_store.read_credentials(tmp_path / "absent")


def test_require_returns_the_value():
    assert secret_store.require(STORED, "DB_PASSWORD").get_secret_value() == "p@ss"


@pytest.mark.parametrize(
    "stored",
    [{}, {"DB_PASSWORD": None}, {"DB_PASSWORD": ""}],
    ids=["absent", "null", "empty"],
)
def test_require_rejects_a_missing_value(stored):
    with pytest.raises(
        secret_store.InvalidSecretError, match="DB_PASSWORD is not stored"
    ):
        secret_store.require(stored, "DB_PASSWORD")


@pytest.mark.parametrize("value", [123456, 0, False, ["p@ss"]])
def test_require_rejects_a_value_that_is_not_a_string_without_revealing_it(value):
    with pytest.raises(
        secret_store.InvalidSecretError, match="DB_PASSWORD must be a string"
    ) as raised:
        secret_store.require({"DB_PASSWORD": value}, "DB_PASSWORD")

    assert str(value) not in str(raised.value)


def _env(monkeypatch, **variables: str) -> Env:
    for name in ("ADDR", "CREDENTIALS_DIR", "MOUNT", "PATH", "TIMEOUT"):
        monkeypatch.delenv(f"SECRETS_{name}", raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    return Env()


def test_open_source_builds_a_client_from_the_environment(
    monkeypatch, mocker, credentials_dir
):
    client_class = mocker.patch.object(secret_store.hvac, "Client")
    client_class.return_value.secrets.kv.v2.read_secret_version.return_value = {
        "data": {"data": dict(STORED)},
    }
    env = _env(
        monkeypatch,
        SECRETS_ADDR="http://openbao.test:8200",
        SECRETS_CREDENTIALS_DIR=str(credentials_dir),
        SECRETS_MOUNT="kv",
        SECRETS_PATH="services/tracker",
        SECRETS_TIMEOUT="1.5",
    )

    source = REAL_OPEN_SOURCE(env)

    assert source.read() == STORED
    client_class.assert_called_once_with(
        url="http://openbao.test:8200",
        token="",
        verify=True,
        timeout=1.5,
        session=mocker.ANY,
    )
    client = client_class.return_value
    client.auth.approle.login.assert_called_once_with(
        role_id=ROLE_ID, secret_id=SECRET_ID
    )
    client.secrets.kv.v2.read_secret_version.assert_called_once_with(
        path="services/tracker", mount_point="kv", raise_on_deleted_version=True
    )


def test_open_source_defaults(monkeypatch, mocker, credentials_dir):
    client_class = mocker.patch.object(secret_store.hvac, "Client")
    client_class.return_value.secrets.kv.v2.read_secret_version.return_value = {
        "data": {"data": dict(STORED)},
    }
    env = _env(
        monkeypatch,
        SECRETS_ADDR="http://openbao.test:8200",
        SECRETS_CREDENTIALS_DIR=str(credentials_dir),
    )

    REAL_OPEN_SOURCE(env).read()

    assert client_class.call_args.kwargs["timeout"] == 5.0
    client = client_class.return_value
    client.secrets.kv.v2.read_secret_version.assert_called_once_with(
        path="tracker", mount_point="secret", raise_on_deleted_version=True
    )


def test_open_source_rejects_an_unparsable_timeout(monkeypatch, mocker, credentials_dir):
    mocker.patch.object(secret_store.hvac, "Client")
    env = _env(
        monkeypatch,
        SECRETS_ADDR="http://openbao.test:8200",
        SECRETS_CREDENTIALS_DIR=str(credentials_dir),
        SECRETS_TIMEOUT="soon",
    )

    with pytest.raises(secret_store.SecretsUnavailableError, match="SECRETS_TIMEOUT"):
        REAL_OPEN_SOURCE(env)


@pytest.mark.parametrize("name", ["SECRETS_ADDR", "SECRETS_CREDENTIALS_DIR"])
def test_open_source_requires_the_address_and_the_credentials(
    monkeypatch, mocker, credentials_dir, name
):
    mocker.patch.object(secret_store.hvac, "Client")
    variables = {
        "SECRETS_ADDR": "http://openbao.test:8200",
        "SECRETS_CREDENTIALS_DIR": str(credentials_dir),
    }
    del variables[name]

    with pytest.raises(secret_store.SecretsUnavailableError, match=name):
        REAL_OPEN_SOURCE(_env(monkeypatch, **variables))


@pytest.mark.parametrize(
    ("name", "value", "reported"),
    [
        ("SECRETS_ADDR", "", "SECRETS_ADDR"),
        ("SECRETS_ADDR", "ftp://openbao.test:8200", "SECRETS_ADDR"),
        ("SECRETS_ADDR", "openbao.test:8200", "SECRETS_ADDR"),
        ("SECRETS_ADDR", "http://", "SECRETS_ADDR"),
        ("SECRETS_ADDR", "http://[::1", "SECRETS_ADDR"),
        ("SECRETS_TIMEOUT", "0", "SECRETS_TIMEOUT"),
        ("SECRETS_TIMEOUT", "-1", "SECRETS_TIMEOUT"),
        ("SECRETS_TIMEOUT", "nan", "SECRETS_TIMEOUT"),
        ("SECRETS_TIMEOUT", "inf", "SECRETS_TIMEOUT"),
        ("SECRETS_MOUNT", "", "SECRETS_MOUNT"),
        ("SECRETS_PATH", "", "SECRETS_PATH"),
    ],
)
def test_open_source_rejects_an_invalid_setting(
    monkeypatch, mocker, credentials_dir, name, value, reported
):
    client_class = mocker.patch.object(secret_store.hvac, "Client")
    variables = {
        "SECRETS_ADDR": "http://openbao.test:8200",
        "SECRETS_CREDENTIALS_DIR": str(credentials_dir),
        name: value,
    }

    with pytest.raises(secret_store.SecretsUnavailableError, match=reported):
        REAL_OPEN_SOURCE(_env(monkeypatch, **variables))

    client_class.assert_not_called()


def test_open_source_accepts_https(monkeypatch, mocker, credentials_dir):
    client_class = mocker.patch.object(secret_store.hvac, "Client")
    env = _env(
        monkeypatch,
        SECRETS_ADDR="https://openbao.test",
        SECRETS_CREDENTIALS_DIR=str(credentials_dir),
    )

    REAL_OPEN_SOURCE(env)

    assert client_class.call_args.kwargs["url"] == "https://openbao.test"


def test_client_takes_nothing_from_the_environment(monkeypatch, credentials_dir):
    monkeypatch.setenv("VAULT_TOKEN", "token-of-the-environment")
    monkeypatch.setenv("VAULT_ADDR", "http://vault.test:8200")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:3128")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", "/no/such/bundle.pem")
    env = _env(
        monkeypatch,
        SECRETS_ADDR="https://openbao.test",
        SECRETS_CREDENTIALS_DIR=str(credentials_dir),
    )

    client = REAL_OPEN_SOURCE(env)._client

    assert client.url == "https://openbao.test"
    assert not client.token
    assert client.session.trust_env is False
    assert client.session.verify is True


@pytest.mark.parametrize(
    ("field", "value", "reported"),
    [
        ("address", "", "SECRETS_ADDR"),
        ("timeout", -1, "SECRETS_TIMEOUT"),
        ("timeout", math.inf, "SECRETS_TIMEOUT"),
        ("timeout", math.nan, "SECRETS_TIMEOUT"),
        ("mount", "", "SECRETS_MOUNT"),
        ("path", "", "SECRETS_PATH"),
    ],
)
def test_config_cannot_be_built_with_an_invalid_value(field, value, reported):
    values = {
        "address": "http://openbao.test:8200",
        "credentials_dir": Path("/run/secrets/openbao"),
        "mount": "secret",
        "path": "tracker",
        "timeout": 5.0,
        field: value,
    }

    with pytest.raises(secret_store.SecretsUnavailableError, match=reported):
        secret_store.OpenBaoConfig(**values)


ALL_STORED = {
    "DB_PASSWORD": "p@ss",
    "AUTH_SECRET_KEY": "k" * 32,
    "YOUTUBE_API_KEY": "yt-value",
}


def test_secrets_are_parsed_from_the_stored_values():
    secrets = secret_store.Secrets.parse(ALL_STORED)

    assert secrets.db_password.get_secret_value() == "p@ss"
    assert secrets.auth_secret_key.get_secret_value() == "k" * 32
    assert secrets.youtube_api_key.get_secret_value() == "yt-value"


def test_secrets_do_not_show_their_values():
    shown = repr(secret_store.Secrets.parse(ALL_STORED))

    for value in ALL_STORED.values():
        assert value not in shown


@pytest.mark.parametrize("name", sorted(ALL_STORED))
def test_secrets_require_every_value(name):
    stored = {k: v for k, v in ALL_STORED.items() if k != name}

    with pytest.raises(secret_store.InvalidSecretError, match=name):
        secret_store.Secrets.parse(stored)


def test_secrets_reject_a_short_auth_secret_key():
    stored = {**ALL_STORED, "AUTH_SECRET_KEY": "k" * 31}

    with pytest.raises(
        secret_store.InvalidSecretError, match=r"AUTH_SECRET_KEY.*at least 32"
    ):
        secret_store.Secrets.parse(stored)


@pytest.mark.parametrize(
    ("field", "value", "reported"),
    [
        ("db_password", "", "DB_PASSWORD is not stored"),
        ("youtube_api_key", "", "YOUTUBE_API_KEY is not stored"),
        ("auth_secret_key", "", "AUTH_SECRET_KEY is not stored"),
        ("auth_secret_key", "k" * 31, "AUTH_SECRET_KEY.*at least 32"),
    ],
)
def test_secrets_cannot_be_built_with_an_invalid_value(field, value, reported):
    values = {
        "db_password": SecretStr("p@ss"),
        "auth_secret_key": SecretStr("k" * 32),
        "youtube_api_key": SecretStr("yt-value"),
        field: SecretStr(value),
    }

    with pytest.raises(secret_store.InvalidSecretError, match=reported) as raised:
        secret_store.Secrets(**values)

    assert "kkk" not in str(raised.value)
