import os
import uuid
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import pytest_asyncio
import sqlalchemy.sql as sa
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import (
    CompositeWaitStrategy,
    ExecWaitStrategy,
    PortWaitStrategy,
)

from tests.integration import factories, helpers, helpers_materials
from tracker.auth import passwords
from tracker.common import database, manticoresearch, settings
from tracker.models import models


REPO_ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_DIR = Path(__file__).resolve().parent

POSTGRES_IMAGE = f"postgres:{helpers.pinned_versions()['POSTGRES_VERSION']}-alpine"
POSTGRES_PORT = 5432
POSTGRES_USER = "tracker"
POSTGRES_PASSWORD = "tracker"
POSTGRES_DB = "tracker_test"
# The data of a test run is thrown away: a crash may lose it.
POSTGRES_COMMAND = (
    "postgres -c fsync=off -c synchronous_commit=off -c full_page_writes=off"
)
# The volume of the image, which holds PGDATA.
POSTGRES_VOLUME = "/var/lib/postgresql"
POSTGRES_TMPFS_OPTIONS = "size=512m"

MANTICORE_IMAGE = (
    f"manticoresearch/manticore:{helpers.pinned_versions()['SEARCH_VERSION']}"
)
MANTICORE_MYSQL_PORT = 9306
# A small English model: the tests of the search by meaning are written in English.
MANTICORE_EMBEDDING_MODEL = "Xenova/all-MiniLM-L6-v2"
# Where Manticore keeps a downloaded model inside the container.
MANTICORE_MODELS_DIR = "/var/lib/manticore/.cache"
# Kept on the host: the model is downloaded once, not on every run.
MANTICORE_MODELS_CACHE = Path(
    os.environ.get(
        "MANTICORE_MODELS_CACHE",
        Path.home() / ".cache" / "tracker-tests" / "manticore-models",
    ),
)

STARTUP_TIMEOUT_SECONDS = 60
STARTUP_POLL_SECONDS = 0.3


# first: xdist reads the groups in the same hook
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    for item in items:
        if INTEGRATION_DIR in Path(item.path).parents:
            item.add_marker(pytest.mark.integration)
        # the Manticore table name is fixed: keep its tests on one xdist worker and one container
        if {"manticore", "semantic_manticore"} & set(item.fixturenames):
            item.add_marker(pytest.mark.xdist_group("manticore"))


def _wait_for(query: list[str], *, port: int) -> CompositeWaitStrategy:
    """Wait for a query to pass inside the container, then for the port on the host."""
    strategy = CompositeWaitStrategy(ExecWaitStrategy(query), PortWaitStrategy(port))
    return strategy.with_startup_timeout(STARTUP_TIMEOUT_SECONDS).with_poll_interval(
        STARTUP_POLL_SECONDS,
    )


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[DockerContainer]:
    # Over TCP: the server that initializes an empty database listens on its socket alone.
    address = ["-h", "127.0.0.1", "-U", POSTGRES_USER, "-d", POSTGRES_DB]
    query = ["psql", *address, "-c", "SELECT 1"]
    container = (
        DockerContainer(POSTGRES_IMAGE)
        .with_env("POSTGRES_USER", POSTGRES_USER)
        .with_env("POSTGRES_PASSWORD", POSTGRES_PASSWORD)
        .with_env("POSTGRES_DB", POSTGRES_DB)
        .with_command(POSTGRES_COMMAND)
        .with_tmpfs_mount(POSTGRES_VOLUME, POSTGRES_TMPFS_OPTIONS)
        .with_exposed_ports(POSTGRES_PORT)
        .waiting_for(_wait_for(query, port=POSTGRES_PORT))
    )
    try:
        container.start()
        yield container
    finally:
        container.stop()


@pytest.fixture(scope="session")
def postgres_uri(postgres_container: DockerContainer) -> str:
    return URL.create(
        "postgresql+asyncpg",
        username=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        host=postgres_container.get_container_host_ip(),
        port=int(postgres_container.get_exposed_port(POSTGRES_PORT)),
        database=POSTGRES_DB,
    ).render_as_string(hide_password=False)


# package scope: the application is pointed back at the pinned settings before unit tests run
@pytest_asyncio.fixture(scope="package", loop_scope="session", autouse=True)
async def db_engine(postgres_uri: str) -> AsyncGenerator[AsyncEngine]:
    """Point the application at the throwaway database and migrate it to head."""
    engine = database.create_engine(postgres_uri)

    patcher = pytest.MonkeyPatch()
    patcher.chdir(REPO_ROOT)
    patcher.setattr(settings, "DB_URI", postgres_uri)
    patcher.setattr(database, "engine", engine)
    try:
        await database.create_db()
        yield engine
    finally:
        await engine.dispose()
        patcher.undo()


TABLES = ", ".join(table.name for table in models.metadata.sorted_tables)


async def truncate_all(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(sa.text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
async def clean_database(db_engine: AsyncEngine) -> AsyncGenerator[None]:
    """Every test starts on empty tables and reads back only what it wrote."""
    yield
    await truncate_all(db_engine)


@pytest.fixture
def frozen_clock(mocker) -> None:
    mocker.patch.object(database, "utcnow", return_value=helpers.NOW)


@pytest.fixture
def session_time_zone(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Run every database session of the code under test in the given time zone."""
    original = database.session

    def install(time_zone: str) -> None:
        @asynccontextmanager
        async def session(**kwargs):
            async with original(**kwargs) as ses:
                # LOCAL: the setting ends with the transaction, the pooled
                # connection goes back in UTC
                await ses.execute(sa.text(f"SET LOCAL TIME ZONE '{time_zone}'"))
                yield ses

        monkeypatch.setattr(database, "session", session)

    return install


# not autouse: a module opts in with `usefixtures("clock")`
@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> helpers_materials.Clock:
    return helpers_materials.freeze_clock(monkeypatch)


@pytest.fixture
async def material_id() -> uuid.UUID:
    return await factories.insert_material()


@pytest.fixture(scope="session")
def password_hash() -> str:
    return passwords.Argon2Hasher().hash(helpers.PASSWORD)


@pytest.fixture(scope="session")
def manticore_address() -> Iterator[tuple[str, int]]:
    MANTICORE_MODELS_CACHE.mkdir(parents=True, exist_ok=True)
    query = ["mysql", "-h127.0.0.1", f"-P{MANTICORE_MYSQL_PORT}", "-e", "SHOW STATUS"]
    container = (
        DockerContainer(MANTICORE_IMAGE)
        .with_env("TELEMETRY", "0")
        .with_volume_mapping(str(MANTICORE_MODELS_CACHE), MANTICORE_MODELS_DIR, "rw")
        .with_exposed_ports(MANTICORE_MYSQL_PORT)
        .waiting_for(_wait_for(query, port=MANTICORE_MYSQL_PORT))
    )
    try:
        container.start()
        host = container.get_container_host_ip()
        yield host, int(container.get_exposed_port(MANTICORE_MYSQL_PORT))
    finally:
        container.stop()


@pytest.fixture
async def manticore(manticore_address: tuple[str, int], monkeypatch) -> AsyncGenerator[None]:
    """A real Manticore with an empty `notes` table."""
    host, port = manticore_address
    monkeypatch.setattr(settings, "MANTICORE_MYSQL_HOST", host)
    monkeypatch.setattr(settings, "MANTICORE_MYSQL_PORT", port)

    async with manticoresearch.connection_pool():
        await manticoresearch._drop_table()
        await manticoresearch._create_table()
        yield
        await manticoresearch._drop_table()


async def _truncate_notes_index() -> None:
    async with manticoresearch._cursor() as cur:
        await cur.execute("TRUNCATE TABLE notes")


@pytest.fixture
async def semantic_manticore(
    manticore_address: tuple[str, int],
    monkeypatch,
) -> AsyncGenerator[None]:
    """A real Manticore with an empty `notes` table that embeds its notes.

    The table is kept between the tests and emptied: creating it loads the model.
    """
    host, port = manticore_address
    monkeypatch.setattr(settings, "MANTICORE_MYSQL_HOST", host)
    monkeypatch.setattr(settings, "MANTICORE_MYSQL_PORT", port)
    monkeypatch.setattr(settings, "MANTICORE_EMBEDDING_MODEL", MANTICORE_EMBEDDING_MODEL)

    async with manticoresearch.connection_pool():
        await manticoresearch._create_table()
        if await manticoresearch._schema_difference():
            await manticoresearch._drop_table()
            await manticoresearch._create_table()
        await _truncate_notes_index()
        yield
        await _truncate_notes_index()
