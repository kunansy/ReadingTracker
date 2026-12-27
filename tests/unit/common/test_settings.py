import datetime
import importlib
import logging
import os
from pathlib import Path

import environs
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import TEST_ENVIRONMENT, TEST_SECRETS, FakeSecretSource
from tracker import secret_store
from tracker.common import settings


@pytest.fixture
def load_settings(monkeypatch, tmp_path):
    """Re-execute the settings module in a controlled environment and cwd.

    The module state and `os.environ` are put back afterwards, so objects that other
    modules hold (`settings.env`, `settings.DATA_DIR`, ...) stay the very same ones.
    """
    saved_module = dict(vars(settings))
    saved_environ = dict(os.environ)
    monkeypatch.chdir(tmp_path)
    # the developer's .env must never fill the gaps a test leaves on purpose
    monkeypatch.setattr(environs.Env, "read_env", lambda *_args, **_kwargs: False)

    opened_with: list[environs.Env] = []

    def _load(
        *,
        without: tuple[str, ...] = (),
        stray_environment: dict[str, str] | None = None,
        **overrides: str,
    ):
        """Names of `TEST_SECRETS` go to the secret source, the rest to the environment."""
        values = {**TEST_ENVIRONMENT, **TEST_SECRETS, **overrides}
        for name in without:
            del values[name]
        secrets = {k: v for k, v in values.items() if k in TEST_SECRETS}
        environment = {k: v for k, v in values.items() if k not in TEST_SECRETS}
        environment.update(stray_environment or {})

        def open_source(env: environs.Env) -> FakeSecretSource:
            opened_with.append(env)
            return FakeSecretSource(secrets)

        monkeypatch.setattr(secret_store, "open_source", open_source)

        os.environ.clear()
        os.environ.update(environment)
        return importlib.reload(settings)

    _load.opened_with = opened_with

    yield _load

    vars(settings).clear()
    vars(settings).update(saved_module)
    os.environ.clear()
    os.environ.update(saved_environ)


def test_reload_with_test_environment_gives_pinned_values(load_settings):
    loaded = load_settings()

    assert loaded.API_DEBUG is False
    assert (
        loaded.AUTH_SECRET_KEY.get_secret_value()
        == "test-secret-key-of-at-least-32-characters"
    )
    assert loaded.AUTH_SESSION_TTL == datetime.timedelta(days=30)
    assert loaded.AUTH_COOKIE_SECURE is False
    assert loaded.DB_HOST == "127.0.0.1"
    assert loaded.DB_PORT == 1
    assert loaded.DB_NAME == "tracker_unit"
    assert loaded.DB_USERNAME == "tracker"
    assert loaded.DB_TIMEOUT == 5
    assert loaded.DB_POOL_SIZE == 12
    assert loaded.DB_STATEMENT_TIMEOUT == 20
    assert loaded.DB_IDLE_IN_TRANSACTION_TIMEOUT == 120
    assert loaded.DB_ISOLATION_LEVEL == "REPEATABLE READ"
    assert loaded.DB_URI.render_as_string(hide_password=False) == (
        "postgresql+asyncpg://tracker:tracker@127.0.0.1:1/tracker_unit"
    )
    assert loaded.LOGGER_NAME == "ReadingTrackerTests"
    assert loaded.LOGGER_LEVEL == logging.DEBUG
    assert loaded.MANTICORE_MYSQL_HOST == "127.0.0.1"
    assert loaded.MANTICORE_MYSQL_PORT == 1
    assert loaded.MANTICORE_MYSQL_DB_NAME == "Manticore"
    assert loaded.MANTICORE_EMBEDDING_MODEL == ""
    assert loaded.BACKUP_TARGET == "127.0.0.1:1"
    assert loaded.YOUTUBE_API_URL == "https://youtube.test/v3/videos"
    assert loaded.YOUTUBE_API_KEY.get_secret_value() == "test-youtube-key"


def test_secrets_are_opened_with_the_environment_of_the_settings(load_settings):
    loaded = load_settings()

    assert len(load_settings.opened_with) == 1
    assert load_settings.opened_with[0] is loaded.env


def test_optional_variables_fall_back_to_defaults(load_settings):
    loaded = load_settings(
        without=(
            "API_DEBUG",
            "AUTH_SESSION_TTL",
            "AUTH_COOKIE_SECURE",
            "DB_TIMEOUT",
            "DB_POOL_SIZE",
            "DB_STATEMENT_TIMEOUT",
            "DB_IDLE_IN_TRANSACTION_TIMEOUT",
            "DB_ISOLATION_LEVEL",
            "LOGGER_NAME",
            "LOGGER_LEVEL",
            "MANTICORE_MYSQL_PORT",
            "MANTICORE_MYSQL_DB_NAME",
            "MANTICORE_EMBEDDING_MODEL",
            "YOUTUBE_API_URL",
        ),
    )

    assert loaded.API_DEBUG is False
    assert loaded.AUTH_SESSION_TTL == datetime.timedelta(days=30)
    assert loaded.AUTH_COOKIE_SECURE is True
    assert loaded.DB_TIMEOUT == 5
    assert loaded.DB_POOL_SIZE == 10
    assert loaded.DB_STATEMENT_TIMEOUT == 30
    assert loaded.DB_IDLE_IN_TRANSACTION_TIMEOUT == 300
    assert loaded.DB_ISOLATION_LEVEL == "REPEATABLE READ"
    assert loaded.LOGGER_NAME == "ReadingTracker"
    assert loaded.LOGGER_LEVEL == logging.DEBUG
    assert loaded.MANTICORE_MYSQL_PORT == 9306
    assert loaded.MANTICORE_MYSQL_DB_NAME == "Manticore"
    assert loaded.MANTICORE_EMBEDDING_MODEL == "BAAI/bge-m3"
    assert loaded.YOUTUBE_API_URL == "https://youtube.googleapis.com/youtube/v3/videos"


def test_values_are_parsed_from_environment(load_settings):
    loaded = load_settings(
        API_DEBUG="true",
        DB_PORT="5432",
        DB_ISOLATION_LEVEL="SERIALIZABLE",
        LOGGER_LEVEL="WARNING",
    )

    assert loaded.API_DEBUG is True
    assert loaded.DB_PORT == 5432
    assert loaded.DB_ISOLATION_LEVEL == "SERIALIZABLE"
    assert loaded.LOGGER_LEVEL == logging.WARNING


def test_db_uri_keeps_a_password_with_url_characters(load_settings):
    loaded = load_settings(DB_PASSWORD="p@ss:word/1")

    assert loaded.DB_URI.password == "p@ss:word/1"
    assert loaded.DB_URI.host == "127.0.0.1"
    assert loaded.DB_URI.port == 1
    assert loaded.DB_URI.database == "tracker_unit"
    assert create_async_engine(loaded.DB_URI).url.password == "p@ss:word/1"


def test_secrets_are_not_shown(load_settings):
    loaded = load_settings(
        DB_PASSWORD="db-password-value",
        AUTH_SECRET_KEY="auth-secret-key-value-of-32-chars",
        YOUTUBE_API_KEY="youtube-key-value",
    )

    shown = f"{loaded.DB_URI!r} {loaded.DB_URI} {loaded.AUTH_SECRET_KEY!r} "
    shown += f"{loaded.AUTH_SECRET_KEY} {loaded.YOUTUBE_API_KEY!r} {loaded.YOUTUBE_API_KEY}"

    assert "db-password-value" not in shown
    assert "auth-secret-key-value-of-32-chars" not in shown
    assert "youtube-key-value" not in shown
    assert not hasattr(loaded, "DB_PASSWORD")


def test_secrets_are_not_kept_in_the_module(load_settings):
    assert not hasattr(load_settings(), "_secrets")


def test_failing_secret_source_stops_the_import(load_settings, monkeypatch):
    def unavailable(_env):
        raise secret_store.SecretsUnavailableError("OpenBao is sealed")

    load_settings()
    monkeypatch.setattr(secret_store, "open_source", unavailable)

    with pytest.raises(secret_store.SecretsUnavailableError, match="OpenBao is sealed"):
        importlib.reload(settings)


@pytest.mark.parametrize(
    "level",
    ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"],
)
def test_supported_isolation_levels_are_accepted(load_settings, level):
    assert load_settings(DB_ISOLATION_LEVEL=level).DB_ISOLATION_LEVEL == level


@pytest.mark.parametrize(
    "level",
    ["AUTOCOMMIT", "serializable", "", "REPEATABLE  READ"],
    ids=["autocommit", "lower-case", "empty", "double-space"],
)
def test_unsupported_isolation_level_is_rejected(load_settings, level):
    with pytest.raises(environs.EnvValidationError, match="invalid isolation level"):
        load_settings(DB_ISOLATION_LEVEL=level)


@pytest.mark.parametrize(
    "model",
    [
        "",
        "BAAI/bge-m3",
        "Xenova/paraphrase-multilingual-MiniLM-L12-v2",
        "Xenova/all-MiniLM-L6-v2",
    ],
    ids=["off", "bge-m3", "multilingual-minilm", "minilm"],
)
def test_embedding_model_is_an_allowed_one_or_nothing(load_settings, model):
    loaded = load_settings(MANTICORE_EMBEDDING_MODEL=model)

    assert loaded.MANTICORE_EMBEDDING_MODEL == model


@pytest.mark.parametrize(
    "model",
    ["bge-m3", "BAAI/bge-m3' from='title", "baai/bge-m3", "sentence-transformers/a_b.c"],
    ids=["no-organization", "quote", "lower-case", "another-repository"],
)
def test_embedding_model_that_is_not_allowed_is_rejected(load_settings, model):
    with pytest.raises(environs.EnvValidationError, match="invalid embedding model"):
        load_settings(MANTICORE_EMBEDDING_MODEL=model)


def test_short_auth_secret_key_is_rejected(load_settings):
    with pytest.raises(secret_store.InvalidSecretError, match="at least 32 characters"):
        load_settings(AUTH_SECRET_KEY="x" * 31)


def test_auth_secret_key_of_minimum_length_is_accepted(load_settings):
    loaded = load_settings(AUTH_SECRET_KEY="x" * 32)

    assert loaded.AUTH_SECRET_KEY.get_secret_value() == "x" * 32


@pytest.mark.parametrize(
    "name",
    [
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USERNAME",
        "MANTICORE_MYSQL_HOST",
        "BACKUP_HOST",
        "BACKUP_PORT",
    ],
)
def test_missing_required_variable_is_an_error(load_settings, name):
    with pytest.raises(environs.EnvError, match=f'"{name}" not set'):
        load_settings(without=(name,))


@pytest.mark.parametrize("name", ["AUTH_SECRET_KEY", "DB_PASSWORD", "YOUTUBE_API_KEY"])
def test_missing_secret_is_an_error(load_settings, name):
    with pytest.raises(secret_store.InvalidSecretError, match=name):
        load_settings(without=(name,))


@pytest.mark.parametrize("name", ["AUTH_SECRET_KEY", "DB_PASSWORD", "YOUTUBE_API_KEY"])
def test_secret_in_the_environment_is_ignored(load_settings, name):
    loaded = load_settings(stray_environment={name: "from-the-environment" * 3})

    assert {
        "AUTH_SECRET_KEY": loaded.AUTH_SECRET_KEY.get_secret_value(),
        "DB_PASSWORD": loaded.DB_URI.password,
        "YOUTUBE_API_KEY": loaded.YOUTUBE_API_KEY.get_secret_value(),
    } == TEST_SECRETS


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DB_PORT", "five"),
        ("DB_TIMEOUT", "1.5"),
        ("DB_POOL_SIZE", "many"),
        ("API_DEBUG", "maybe"),
        ("LOGGER_LEVEL", "LOUD"),
        ("MANTICORE_MYSQL_PORT", ""),
    ],
    ids=["port", "timeout", "pool-size", "bool", "log-level", "empty-port"],
)
def test_unparsable_value_is_an_error(load_settings, name, value):
    with pytest.raises(environs.EnvError, match=name):
        load_settings(**{name: value})


def test_api_version_is_read_from_version_file(load_settings, tmp_path):
    (tmp_path / "VERSION").write_text("  286\n")

    assert load_settings().API_VERSION == "286"


def test_api_version_defaults_without_version_file(load_settings):
    assert load_settings().API_VERSION == "0.1.0"


def test_data_dir_is_created_in_working_directory(load_settings, tmp_path):
    loaded = load_settings()

    assert loaded.DATA_DIR == Path("data/")
    assert (tmp_path / "data").is_dir()


def test_existing_data_dir_is_kept(load_settings, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "file.txt").write_text("kept")

    load_settings()

    assert (tmp_path / "data" / "file.txt").read_text() == "kept"


def test_environment_is_cleared_except_path(load_settings):
    load_settings(PATH="/usr/bin:/bin", SOME_SECRET="secret")

    assert dict(os.environ) == {"PATH": "/usr/bin:/bin"}


def test_environment_is_emptied_without_path(load_settings):
    load_settings()

    assert dict(os.environ) == {}


def test_empty_path_is_not_restored(load_settings):
    load_settings(PATH="")

    assert dict(os.environ) == {}


def test_environment_is_not_cleared_when_loading_fails(load_settings):
    with pytest.raises(environs.EnvError):
        load_settings(without=("DB_HOST",), SOME_SECRET="secret")

    assert os.environ["SOME_SECRET"] == "secret"


def test_constants():
    assert settings.DATE_FORMAT == "%Y-%m-%d"
    assert settings.DATETIME_FORMAT == "%Y-%m-%d %H:%M:%S"


def test_settings_are_restored_after_a_reload(load_settings):
    env_before, data_dir_before = settings.env, settings.DATA_DIR

    load_settings(DB_PORT="5432")
    assert settings.DB_PORT == 5432

    # restore by hand what the fixture does on teardown, to assert it in a test
    load_settings()
    assert settings.DB_PORT == 1
    assert settings.env is not env_before
    assert settings.DATA_DIR == data_dir_before
