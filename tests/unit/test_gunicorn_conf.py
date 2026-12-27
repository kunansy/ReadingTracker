import logging
import runpy
from pathlib import Path

import pytest
from gunicorn.config import Config

from tests.unit.helpers import patch_spec
from tracker.common import database, settings


GUNICORN_CONF = Path(__file__).resolve().parents[2] / "gunicorn.conf.py"
HOOKS = {"on_starting", "post_fork"}
SERVER_SETTINGS = {
    "bind": ["0.0.0.0:8000"],
    "worker_class_str": "asgi",
    "asgi_loop": "uvloop",
    "asgi_lifespan": "on",
    "http_parser": "fast",
    "accesslog": "-",
    "errorlog": "-",
    "forwarded_allow_ips": ["*"],
    "control_socket_disable": True,
}
SETTINGS = {
    "accesslog",
    "asgi_lifespan",
    "asgi_loop",
    "bind",
    "control_socket_disable",
    "errorlog",
    "forwarded_allow_ips",
    "http_parser",
    "limit_request_line",
    "loglevel",
    "worker_class",
}


@pytest.fixture
def config() -> dict:
    return runpy.run_path(str(GUNICORN_CONF))


def test_gunicorn_conf_names_do_not_override_settings(config):
    clashes = (config.keys() & Config().settings.keys()) - HOOKS - SETTINGS

    assert clashes == set()


@pytest.fixture
def server_config(config) -> Config:
    """Make gunicorn validate the settings of the file, as it does on its start."""
    server_config = Config()
    for name in SETTINGS:
        server_config.set(name, config[name])
    return server_config


@pytest.mark.parametrize(("name", "expected"), SERVER_SETTINGS.items())
def test_server_settings(server_config, name, expected):
    assert getattr(server_config, name) == expected


@pytest.mark.parametrize(
    ("level", "expected"),
    [(logging.DEBUG, "debug"), (logging.INFO, "info"), (logging.WARNING, "warning")],
)
def test_the_log_level_is_the_one_of_the_tracker(monkeypatch, level, expected):
    monkeypatch.setattr(settings, "LOGGER_LEVEL", level)

    assert runpy.run_path(str(GUNICORN_CONF))["loglevel"] == expected


def test_the_number_of_workers_is_left_to_gunicorn(config):
    """The file is read again on SIGHUP, when the environment is already cleared."""
    assert "workers" not in config


def test_request_line_limit_is_raised_to_the_gunicorn_maximum(config):
    assert config["limit_request_line"] == 8190


def test_on_starting_migrates_the_database_once(config, mocker):
    migrate = patch_spec(mocker, database, "migrate_db")
    server = mocker.Mock()

    result = config["on_starting"](server)

    assert result is None
    migrate.assert_called_once_with()
    assert server.mock_calls == []


def test_on_starting_propagates_migration_failure(config, mocker):
    patch_spec(mocker, database, "migrate_db", side_effect=RuntimeError("no database"))

    with pytest.raises(RuntimeError, match="no database"):
        config["on_starting"](mocker.Mock())


def test_config_defines_only_the_server_hook(config):
    hooks = sorted(
        name
        for name, value in config.items()
        if callable(value) and name.startswith("on_")
    )

    assert hooks == ["on_starting"]
