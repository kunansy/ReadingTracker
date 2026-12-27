"""Pin the whole configuration before `tracker` is imported.

`tracker.common.settings` reads the environment at import time and then clears it, and
`environs.read_env` never overrides a variable that is already set. Setting every variable
here keeps the developer's `.env` (and the database it points to) out of the test run.
The secrets come from OpenBao at the same moment, so the source is replaced here too.
"""

import os
from collections.abc import Mapping

from environs import Env
from hypothesis import settings as hypothesis_settings

from tracker import secret_store


TEST_ENVIRONMENT = {
    "API_DEBUG": "false",
    "AUTH_SESSION_TTL": "2592000",
    # httpx does not send a Secure cookie back over the http:// test transport
    "AUTH_COOKIE_SECURE": "false",
    "DB_HOST": "127.0.0.1",
    # nothing listens here: a test that reaches for the database fails instead of reading real data
    "DB_PORT": "1",
    "DB_NAME": "tracker_unit",
    "DB_USERNAME": "tracker",
    "DB_TIMEOUT": "5",
    "DB_POOL_SIZE": "12",
    "DB_STATEMENT_TIMEOUT": "20",
    "DB_IDLE_IN_TRANSACTION_TIMEOUT": "120",
    "DB_ISOLATION_LEVEL": "REPEATABLE READ",
    "LOGGER_NAME": "ReadingTrackerTests",
    "LOGGER_LEVEL": "DEBUG",
    "MANTICORE_MYSQL_HOST": "127.0.0.1",
    "MANTICORE_MYSQL_PORT": "1",
    "MANTICORE_MYSQL_DB_NAME": "Manticore",
    # no embedding model: the index of the tests keeps no vectors unless a test sets one
    "MANTICORE_EMBEDDING_MODEL": "",
    "BACKUP_HOST": "127.0.0.1",
    "BACKUP_PORT": "1",
    "YOUTUBE_API_URL": "https://youtube.test/v3/videos",
}

TEST_SECRETS = {
    "AUTH_SECRET_KEY": "test-secret-key-of-at-least-32-characters",
    "DB_PASSWORD": "tracker",
    "YOUTUBE_API_KEY": "test-youtube-key",
}

REAL_OPEN_SOURCE = secret_store.open_source


class FakeSecretSource:
    def __init__(self, values: Mapping[str, object]) -> None:
        self._values = dict(values)

    def read(self) -> Mapping[str, object]:
        return dict(self._values)


def _fake_open_source(_env: Env) -> secret_store.SecretSource:
    return FakeSecretSource(TEST_SECRETS)


# CI draws the same examples on every run, so a pull request never fails on a chance find.
hypothesis_settings.register_profile("ci", derandomize=True, deadline=None)
# no deadline: the time of one example depends on what else the machine does
hypothesis_settings.register_profile("dev", deadline=None)


def _hypothesis_profile() -> str:
    if "CI" in os.environ:
        return "ci"
    return "dev"


hypothesis_settings.load_profile(_hypothesis_profile())

os.environ.update(TEST_ENVIRONMENT)
secret_store.open_source = _fake_open_source
