import datetime as dt
import logging
import os
from pathlib import Path

from environs import Env, validate
from sqlalchemy import URL

from tracker import secret_store


env = Env()
env.read_env()

DATE_FORMAT = "%Y-%m-%d"
DATETIME_FORMAT = f"{DATE_FORMAT} %H:%M:%S"

API_VERSION = "0.1.0"
if (version_file := Path("VERSION")).exists():
    API_VERSION = version_file.read_text().strip()

DATA_DIR = Path("data/")
DATA_DIR.mkdir(parents=True, exist_ok=True)


_secrets = secret_store.Secrets.parse(secret_store.open_source(env).read())

with env.prefixed("API_"):
    API_DEBUG = env.bool("DEBUG", False)

with env.prefixed("AUTH_"):
    AUTH_SECRET_KEY = _secrets.auth_secret_key
    AUTH_SESSION_TTL = env.timedelta("SESSION_TTL", dt.timedelta(days=30))
    AUTH_COOKIE_SECURE = env.bool("COOKIE_SECURE", True)

with env.prefixed("DB_"):
    DB_HOST = env("HOST")
    DB_PORT = env.int("PORT")
    DB_NAME = env("NAME")
    DB_USERNAME = env("USERNAME")

    DB_TIMEOUT = env.int("TIMEOUT", 5)
    # connections a worker keeps open; concurrent reads above it reconnect every time
    DB_POOL_SIZE = env.int("POOL_SIZE", 10)
    # seconds a statement may run, and a transaction may wait for its next statement
    DB_STATEMENT_TIMEOUT = env.int("STATEMENT_TIMEOUT", 30)
    DB_IDLE_IN_TRANSACTION_TIMEOUT = env.int("IDLE_IN_TRANSACTION_TIMEOUT", 300)
    DB_ISOLATION_LEVEL = env(
        "ISOLATION_LEVEL",
        "REPEATABLE READ",
        validate=validate.OneOf(
            ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"],
            error="invalid isolation level",
        ),
    )

DB_URI = URL.create(
    "postgresql+asyncpg",
    username=DB_USERNAME,
    password=_secrets.db_password.get_secret_value(),
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME,
)

with env.prefixed("LOGGER_"):
    LOGGER_NAME = env("NAME", "ReadingTracker")
    LOGGER_LEVEL = env.log_level("LEVEL", logging.DEBUG)

# The models Manticore may embed the notes with. Empty: no vectors, no search by meaning.
MANTICORE_EMBEDDING_MODELS = (
    "",
    "BAAI/bge-m3",
    "Xenova/paraphrase-multilingual-MiniLM-L12-v2",
    "Xenova/all-MiniLM-L6-v2",
)

with env.prefixed("MANTICORE_"):
    with env.prefixed("MYSQL_"):
        MANTICORE_MYSQL_HOST = env("HOST")
        MANTICORE_MYSQL_PORT = env.int("PORT", 9306)
        MANTICORE_MYSQL_DB_NAME = env("DB_NAME", "Manticore")

    MANTICORE_EMBEDDING_MODEL = env(
        "EMBEDDING_MODEL",
        "BAAI/bge-m3",
        validate=validate.OneOf(
            MANTICORE_EMBEDDING_MODELS,
            error="invalid embedding model: expected one of {choices}",
        ),
    )

with env.prefixed("BACKUP_"):
    BACKUP_HOST = env("HOST")
    BACKUP_PORT = env.int("PORT")
    BACKUP_TARGET = f"{BACKUP_HOST}:{BACKUP_PORT}"
    BACKUP_TIMEOUT = env.float("TIMEOUT", 600)
    BACKUP_RESTORE_TIMEOUT = env.float("RESTORE_TIMEOUT", 1800)


with env.prefixed("YOUTUBE_API_"):
    YOUTUBE_API_URL = env("URL", "https://youtube.googleapis.com/youtube/v3/videos")
    YOUTUBE_API_KEY = _secrets.youtube_api_key

del _secrets

path = os.environ.get("PATH")

os.environ.clear()

if path:
    os.environ["PATH"] = path
