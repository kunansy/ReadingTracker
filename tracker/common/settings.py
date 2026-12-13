import datetime as dt
import logging
import os
from pathlib import Path

from environs import Env
from marshmallow.validate import OneOf

from tracker import secret_store


env = Env()
env.read_env()

DATE_FORMAT = "%Y-%m-%d"
DATETIME_FORMAT = f"{DATE_FORMAT} %H:%M:%S"

DSN_TEMPLATE = "postgresql+asyncpg://{username}:{password}@{host}:{port}/{db_name}"

AUTH_SECRET_KEY_MIN_LENGTH = 32

API_VERSION = "0.1.0"
if (version_file := Path("VERSION")).exists():
    API_VERSION = version_file.read_text().strip()

DATA_DIR = Path("data/")
DATA_DIR.mkdir(parents=True, exist_ok=True)


_secrets = secret_store.open_source(env).read()

with env.prefixed("API_"):
    API_DEBUG = env.bool("DEBUG", False)

with env.prefixed("AUTH_"):
    AUTH_SECRET_KEY = secret_store.require(
        _secrets,
        "AUTH_SECRET_KEY",
        min_length=AUTH_SECRET_KEY_MIN_LENGTH,
    )
    AUTH_SESSION_TTL = env.timedelta("SESSION_TTL", dt.timedelta(days=30))
    AUTH_COOKIE_SECURE = env.bool("COOKIE_SECURE", True)

with env.prefixed("DB_"):
    DB_HOST = env("HOST")
    DB_PORT = env.int("PORT")
    DB_NAME = env("NAME")
    DB_USERNAME = env("USERNAME")
    DB_PASSWORD = secret_store.require(_secrets, "DB_PASSWORD")

    DB_TIMEOUT = env.int("TIMEOUT", 5)
    DB_ISOLATION_LEVEL = env(
        "ISOLATION_LEVEL",
        "REPEATABLE READ",
        validate=OneOf(
            ["READ UNCOMMITTED", "READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE"],
            error="invalid isolation level",
        ),
    )

DB_URI = DSN_TEMPLATE.format(
    username=DB_USERNAME,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=DB_PORT,
    db_name=DB_NAME,
)

with env.prefixed("LOGGER_"):
    LOGGER_NAME = env("NAME", "ReadingTracker")
    LOGGER_LEVEL = env.log_level("LEVEL", logging.DEBUG)

with env.prefixed("MANTICORE_MYSQL_"):
    MANTICORE_MYSQL_HOST = env("HOST")
    MANTICORE_MYSQL_PORT = env.int("PORT", 9306)
    MANTICORE_MYSQL_DB_NAME = env("DB_NAME", "Manticore")

with env.prefixed("BACKUP_"):
    BACKUP_HOST = env("HOST")
    BACKUP_PORT = env.int("PORT")
    BACKUP_TARGET = f"{BACKUP_HOST}:{BACKUP_PORT}"
    BACKUP_TIMEOUT = env.float("TIMEOUT", 600)
    BACKUP_RESTORE_TIMEOUT = env.float("RESTORE_TIMEOUT", 1800)


with env.prefixed("YOUTUBE_API_"):
    YOUTUBE_API_URL = env("URL", "https://youtube.googleapis.com/youtube/v3/videos")
    YOUTUBE_API_KEY = secret_store.require(_secrets, "YOUTUBE_API_KEY")

del _secrets

path = os.environ.get("PATH")

os.environ.clear()

if path:
    os.environ["PATH"] = path
