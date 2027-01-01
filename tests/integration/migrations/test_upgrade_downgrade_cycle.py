"""The real alembic commands, run over the whole revision chain."""

import asyncio
import datetime
import uuid

import pytest
import sqlalchemy.sql as sa
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.core.container import DockerContainer

from tests.integration import factories, helpers
from tests.integration.migrations import helpers as migration_helpers
from tracker.common import database, sort_keys
from tracker.models import models


QUEUED = uuid.UUID("10000000-0000-4000-8000-000000000001")
READING = uuid.UUID("10000000-0000-4000-8000-000000000002")
COMPLETED = uuid.UUID("10000000-0000-4000-8000-000000000003")
ADDED_AT_0002 = uuid.UUID("10000000-0000-4000-8000-000000000004")
ADDED_AT_0005 = uuid.UUID("10000000-0000-4000-8000-000000000005")
NOTE = uuid.UUID("20000000-0000-4000-8000-000000000001")
NOTE_WITHOUT_TAGS = uuid.UUID("20000000-0000-4000-8000-000000000002")
NOTE_AT_0003 = uuid.UUID("20000000-0000-4000-8000-000000000003")
LOG = uuid.UUID("30000000-0000-4000-8000-000000000001")
CARD = uuid.UUID("40000000-0000-4000-8000-000000000001")
REPEAT = uuid.UUID("50000000-0000-4000-8000-000000000001")
NOTE_REPEAT = uuid.UUID("60000000-0000-4000-8000-000000000001")

ADDED_AT = datetime.datetime(2024, 1, 1, 10, 20, 30, 123456, datetime.UTC)
STARTED_AT = datetime.datetime(2024, 1, 4, tzinfo=datetime.UTC)
COMPLETED_AT = datetime.datetime(2024, 2, 5, tzinfo=datetime.UTC)
LOG_DATE = datetime.date(2024, 1, 6)

TABLES_AT_HEAD = [
    "achievements",
    "alembic_version",
    "cards",
    "materials",
    "note_repeats_history",
    "notes",
    "reading_log",
    "repeats",
    "rereads",
    "users",
]


DUMP_PATH = "/tmp/serial.pgdump"
DUMP_COMMAND = (
    'exec pg_dump --format=custom --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" '
    f"--file {DUMP_PATH}"
)
# The flags of FastBackup.
RESTORE_COMMAND = (
    "exec pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction "
    f'--exit-on-error --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" {DUMP_PATH}'
)


async def _exec(container: DockerContainer, command: str) -> tuple[int, str]:
    result = await asyncio.to_thread(container.exec, ["sh", "-c", command])
    return result.exit_code, result.output.decode()


async def _run(query: str, **params) -> None:
    """Run a statement on a schema older than 0024, whose columns take naive moments."""
    for name, value in params.items():
        if isinstance(value, datetime.datetime):
            params[name] = migration_helpers.naive_utc(value)
    await helpers.execute(sa.text(query), params)


def _aware(moment: datetime.datetime | None) -> datetime.datetime | None:
    """The moment of a column of any revision."""
    if moment is None:
        return None
    return moment.replace(tzinfo=datetime.UTC)


async def _tables() -> list[str]:
    return sorted(await migration_helpers.schema_snapshot())


async def _material_at_0001(material_id: uuid.UUID, days: int) -> None:
    await _run(
        "INSERT INTO materials (material_id, title, authors, pages, material_type, added_at, "
        "is_outlined) VALUES (:id, :title, 'Автор', 100, 'book', :added_at, false)",
        id=material_id,
        title=f"Материал {material_id}",
        added_at=ADDED_AT + datetime.timedelta(days=days),
    )


async def _status(material_id: uuid.UUID, completed_at: datetime.datetime | None) -> None:
    await _run(
        "INSERT INTO statuses (status_id, material_id, started_at, completed_at) "
        "VALUES (gen_random_uuid(), :id, :started_at, :completed_at)",
        id=material_id,
        started_at=STARTED_AT,
        completed_at=completed_at,
    )


async def _seed_at_0001() -> None:
    for days, material_id in enumerate([QUEUED, READING, COMPLETED]):
        await _material_at_0001(material_id, days)
    await _status(READING, None)
    await _status(COMPLETED, COMPLETED_AT)
    await _run(
        "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, tags, "
        "is_deleted) VALUES (:id, :material_id, 'Заметка', :added_at, 'Глава 07', 3, "
        "CAST(:tags AS jsonb), false)",
        tags='["тег"]',
        id=NOTE,
        material_id=READING,
        added_at=ADDED_AT,
    )
    await _run(
        "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, tags, "
        "is_deleted) VALUES (:id, :material_id, 'No tags', :added_at, '', 0, NULL, true)",
        id=NOTE_WITHOUT_TAGS,
        material_id=COMPLETED,
        added_at=ADDED_AT,
    )
    await _run(
        "INSERT INTO reading_log (log_id, material_id, count, date) "
        "VALUES (:id, :material_id, 25, :date)",
        id=LOG,
        material_id=READING,
        date=LOG_DATE,
    )
    await _run(
        "INSERT INTO cards (card_id, material_id, note_id, question, answer, added_at) "
        "VALUES (:id, :material_id, :note_id, 'Q?', NULL, :added_at)",
        id=CARD,
        material_id=READING,
        note_id=NOTE,
        added_at=ADDED_AT,
    )
    await _run(
        "INSERT INTO repeats (repeat_id, material_id, repeated_at) "
        "VALUES (:id, :material_id, :repeated_at)",
        id=REPEAT,
        material_id=COMPLETED,
        repeated_at=COMPLETED_AT,
    )
    await _run(
        "INSERT INTO note_repeats_history (repeat_id, note_id, user_id, repeated_at) "
        "VALUES (:id, :note_id, 1, :repeated_at)",
        id=NOTE_REPEAT,
        note_id=NOTE,
        repeated_at=COMPLETED_AT,
    )


async def _sort_keys(table: str, id_column: str) -> dict[uuid.UUID, str]:
    rows = await helpers.fetch_all(f"SELECT {id_column}, sort_key FROM {table}")
    return {row[0]: row[1] for row in rows}


async def _statuses() -> dict[uuid.UUID, tuple]:
    rows = await helpers.fetch_all(
        "SELECT material_id, started_at, completed_at FROM statuses",
    )
    return {row[0]: (_aware(row[1]), _aware(row[2])) for row in rows}


async def _material_dates() -> dict[uuid.UUID, tuple]:
    rows = await helpers.fetch_all(
        "SELECT material_id, started_at, completed_at FROM materials",
    )
    return {row[0]: (_aware(row[1]), _aware(row[2])) for row in rows}


async def _matview_statuses() -> dict[uuid.UUID, str]:
    await factories.refresh_repeat_notes_matview()
    rows = await helpers.fetch_all(
        "SELECT note_id, material_status FROM mvw_repeat_notes",
    )
    return {row[0]: row[1] for row in rows}


async def test_upgrade_downgrade_cycle_on_an_empty_database():
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await migration_helpers.alembic_downgrade("base")
        tables_at_base = await _tables()
        revision_at_base = await helpers.scalar("SELECT count(*) FROM alembic_version")

        await migration_helpers.alembic_upgrade("head")

        assert tables_at_base == ["alembic_version"]
        assert revision_at_base == 0
        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
        assert await migration_helpers.schema_snapshot() == schema_at_head
        assert await _tables() == TABLES_AT_HEAD
        for table in models.metadata.sorted_tables:
            assert await factories.count_rows(table) == 0, table.name
    finally:
        await migration_helpers.reset_schema_to_head()


@pytest.mark.parametrize(
    "revision",
    ["0001", "0002", "0003", "0004", "0005", "0006", "0007", "0020", "0021", "0022", "0023", "0024"],
)
async def test_every_revision_can_be_reached_and_left_on_an_empty_database(revision):
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await migration_helpers.alembic_downgrade(revision)
        reached = await migration_helpers.current_revision()
        await migration_helpers.alembic_upgrade("head")

        assert reached == revision
        assert await migration_helpers.schema_snapshot() == schema_at_head
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_upgrade_downgrade_cycle_with_rows_seeded_at_every_revision():
    try:
        await migration_helpers.alembic_downgrade("base")

        await migration_helpers.alembic_upgrade("0001")
        await _seed_at_0001()

        await migration_helpers.alembic_upgrade("0002")
        assert await _sort_keys("materials", "material_id") == {
            material_id: sort_keys.material_sort_key(
                added_at=ADDED_AT + datetime.timedelta(days=days),
                material_id=material_id,
            )
            for days, material_id in enumerate([QUEUED, READING, COMPLETED])
        }
        assert await _sort_keys("notes", "note_id") == {
            NOTE: f"{READING}$$0000000007$$0000000003$${NOTE}",
            NOTE_WITHOUT_TAGS: f"{COMPLETED}$$0000000000$$0000000000$${NOTE_WITHOUT_TAGS}",
        }
        assert await _sort_keys("reading_log", "log_id") == {
            LOG: sort_keys.reading_log_sort_key(
                material_id=READING,
                date=LOG_DATE,
                log_id=LOG,
            ),
        }
        assert await _sort_keys("cards", "card_id") == {
            CARD: sort_keys.card_sort_key(added_at=ADDED_AT, card_id=CARD),
        }
        await _run(
            "INSERT INTO materials (material_id, title, authors, pages, material_type, "
            "added_at, is_outlined, sort_key) VALUES (:id, 'Added at 0002', 'A', 5, 'article', "
            ":added_at, true, :sort_key)",
            id=ADDED_AT_0002,
            added_at=ADDED_AT + datetime.timedelta(days=3),
            sort_key=sort_keys.material_sort_key(
                added_at=ADDED_AT + datetime.timedelta(days=3),
                material_id=ADDED_AT_0002,
            ),
        )
        await _status(ADDED_AT_0002, COMPLETED_AT)

        await migration_helpers.alembic_upgrade("0003")
        await _run(
            "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, tags, "
            "is_deleted, sort_key) VALUES (:id, :material_id, 'At 0003', :added_at, :chapter, 1, "
            "'[]', false, 'note-at-0003')",
            id=NOTE_AT_0003,
            material_id=QUEUED,
            added_at=ADDED_AT,
            chapter="9" * 256,
        )
        assert await _matview_statuses() == {NOTE_AT_0003: "queue"}

        await migration_helpers.alembic_upgrade("0004")
        expected_dates = {
            QUEUED: (None, None),
            READING: (STARTED_AT, None),
            COMPLETED: (STARTED_AT, COMPLETED_AT),
            ADDED_AT_0002: (STARTED_AT, COMPLETED_AT),
        }
        assert await _material_dates() == expected_dates
        assert await _matview_statuses() == {NOTE_AT_0003: "queue"}

        await migration_helpers.alembic_upgrade("0005")
        assert "statuses" not in await _tables()
        await _run(
            "INSERT INTO materials (material_id, title, authors, pages, material_type, "
            "added_at, is_outlined, started_at, sort_key) VALUES (:id, 'Added at 0005', 'A', 5, "
            "'book', :added_at, false, :started_at, :sort_key)",
            id=ADDED_AT_0005,
            added_at=ADDED_AT - datetime.timedelta(days=1),
            started_at=STARTED_AT,
            sort_key=sort_keys.material_sort_key(
                added_at=ADDED_AT - datetime.timedelta(days=1),
                material_id=ADDED_AT_0005,
            ),
        )
        expected_dates[ADDED_AT_0005] = (STARTED_AT, None)

        await migration_helpers.alembic_upgrade("head")
        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
        assert await _material_dates() == expected_dates
        assert await factories.count_rows(models.Notes) == 3
        assert await factories.count_rows(models.ReadingLog) == 1
        assert await factories.count_rows(models.Cards) == 1
        assert await factories.count_rows(models.Repeats) == 1
        assert await factories.count_rows(models.NoteRepeatsHistory) == 1
        note = await factories.fetch_row(models.Notes, NOTE)
        assert (note["chapter"], note["tags"], note["note_number"]) == (
            "Глава 07",
            ["тег"],
            1,
        )
        assert (await factories.fetch_row(models.Notes, NOTE_WITHOUT_TAGS))["tags"] == []

        await migration_helpers.alembic_downgrade("0006")
        indexes = await helpers.fetch_all('SELECT material_id, "index" FROM materials')
        assert {row[0]: row[1] for row in indexes} == {
            ADDED_AT_0005: 1,
            QUEUED: 2,
            READING: 3,
            COMPLETED: 4,
            ADDED_AT_0002: 5,
        }

        await migration_helpers.alembic_downgrade("0004")
        expected_statuses = {
            material_id: dates
            for material_id, dates in expected_dates.items()
            if dates[0] is not None
        }
        assert await _statuses() == expected_statuses
        assert await _material_dates() == expected_dates

        await migration_helpers.alembic_downgrade("0003")
        assert await _statuses() == expected_statuses
        assert await _matview_statuses() == {NOTE_AT_0003: "queue"}

        await migration_helpers.alembic_downgrade("0002")
        # plain SQL: the model has columns the table of 0002 lacks
        assert (
            await helpers.scalar(
                "SELECT chapter FROM notes WHERE note_id = :note_id",
                note_id=NOTE_AT_0003,
            )
            == "9" * 256
        )

        await migration_helpers.alembic_downgrade("0001")
        assert await helpers.scalar("SELECT count(*) FROM materials") == 5
        assert await helpers.scalar("SELECT count(*) FROM notes") == 3
        assert await helpers.scalar("SELECT count(*) FROM statuses") == 4

        await migration_helpers.alembic_upgrade("head")
        assert await _material_dates() == expected_dates
        assert (await _sort_keys("notes", "note_id"))[NOTE_AT_0003] == (
            f"{QUEUED}$${'9' * 256}$$0000000001$${NOTE_AT_0003}"
        )

        await migration_helpers.alembic_downgrade("base")
        assert await _tables() == ["alembic_version"]
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_new_notes_are_numbered_on_across_a_downgrade_and_an_upgrade():
    async def numbers() -> list[int]:
        rows = await helpers.fetch_all("SELECT note_number FROM notes ORDER BY note_number")
        return [row[0] for row in rows]

    material_id = await factories.insert_material()
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await factories.insert_note(material_id=material_id)
        [first] = await numbers()

        await migration_helpers.alembic_downgrade("0020")
        # the sequence of 0020 gives the number
        await factories.insert_raw_note(
            material_id=material_id, note_number=sa.text("DEFAULT")
        )
        await migration_helpers.alembic_upgrade("head")
        await factories.insert_note(material_id=material_id)

        assert await numbers() == [first, first + 1, first + 2]
        assert await migration_helpers.schema_snapshot() == schema_at_head
    finally:
        await migration_helpers.reset_schema_to_head()


@pytest.mark.parametrize("revision", ["0020", "0025"], ids=["serial", "identity"])
async def test_a_backup_with_a_sequence_is_restored_over_the_schema_without_it(
    postgres_container, revision
):
    async def numbers() -> list[int]:
        rows = await helpers.fetch_all("SELECT note_number FROM notes ORDER BY note_number")
        return [row[0] for row in rows]

    material_id = await factories.insert_material()
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await migration_helpers.alembic_downgrade(revision)
        await factories.insert_raw_note(material_id=material_id, note_number=5)
        await factories.insert_raw_note(material_id=material_id, note_number=9)
        assert await _exec(postgres_container, DUMP_COMMAND) == (0, "")
        await migration_helpers.alembic_upgrade("head")
        await factories.insert_note(material_id=material_id)
        assert await numbers() == [1, 2, 3]

        assert await _exec(postgres_container, RESTORE_COMMAND) == (0, "")
        await database.engine.dispose()
        assert await migration_helpers.current_revision() == revision
        assert await numbers() == [5, 9]
        await migration_helpers.alembic_upgrade("head")
        await factories.insert_note(material_id=material_id)

        assert await numbers() == [1, 2, 3]
        assert await migration_helpers.schema_snapshot() == schema_at_head
    finally:
        await migration_helpers.reset_schema_to_head()


async def _moments() -> dict[str, list[tuple]]:
    """Every moment, as text in UTC whatever the type of the column, with the sort keys."""
    moments = {}
    for table, columns in migration_helpers.moment_columns().items():
        rows = await helpers.fetch_all(
            f"SELECT to_jsonb(t) ->> 'sort_key', {', '.join(columns)} FROM {table} AS t"
        )
        moments[table] = sorted(
            (row[0], *(str(migration_helpers.naive_utc(value)) for value in row[1:]))
            for row in rows
        )
    return moments


async def _seed_moments() -> None:
    """Rows with microseconds, NULLs and the times a clock of New York skips or repeats."""
    skipped = datetime.datetime(2024, 3, 10, 2, 30, 0, 1, datetime.UTC)
    repeated = datetime.datetime(2024, 11, 3, 1, 30, 59, 999_999, datetime.UTC)
    # both are 01:30 in New York
    first, second = (
        datetime.datetime(2024, 11, 3, hour, 30, tzinfo=datetime.UTC) for hour in (5, 6)
    )
    for moment in (ADDED_AT, skipped, repeated, first, second):
        material_id = await factories.start_material(started=LOG_DATE)
        note_id = await factories.insert_note(material_id=material_id)
        card_id = await factories.insert_card(material_id=material_id, note_id=note_id)
        await factories.set_columns(
            models.Materials,
            material_id,
            added_at=moment,
            started_at=moment,
            sort_key=sort_keys.material_sort_key(added_at=moment, material_id=material_id),
        )
        await factories.set_columns(models.Notes, note_id, added_at=moment)
        await factories.set_columns(
            models.Cards,
            card_id,
            added_at=moment,
            sort_key=sort_keys.card_sort_key(added_at=moment, card_id=card_id),
        )
        await factories.insert_repeat(material_id=material_id, repeated_at=moment)
        await factories.insert_note_repeat(note_id=note_id, repeated_at=moment)
    for number, seen_at in enumerate([None, skipped]):
        await helpers.execute(
            models.Achievements.insert().values(
                kind="total_pages", threshold=number, earned_at=LOG_DATE, seen_at=seen_at
            )
        )
    await helpers.execute(
        models.Users.insert().values(
            username="reader", password_hash="hash", created_at=skipped
        )
    )


@pytest.fixture
async def new_york_server():
    """The migrations run in the time zone of the server, the application names its own."""
    name = database.engine.url.database
    await helpers.execute(sa.text(f"ALTER DATABASE {name} SET timezone = 'America/New_York'"))
    yield
    await helpers.execute(sa.text(f"ALTER DATABASE {name} RESET timezone"))


async def test_0024_keeps_every_moment_on_a_server_in_another_time_zone(new_york_server):
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await _seed_moments()
        moments = await _moments()

        await migration_helpers.alembic_downgrade("0023")
        at_0023 = await _moments()
        naive = await helpers.scalar("SELECT max(added_at) FROM materials")
        await migration_helpers.alembic_upgrade("head")

        assert all(moments.values())
        assert at_0023 == moments
        assert naive.tzinfo is None
        assert await _moments() == moments
        assert await migration_helpers.schema_snapshot() == schema_at_head
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_a_backup_older_than_0024_is_restored_over_the_newer_schema(
    postgres_container, new_york_server
):
    schema_at_head = await migration_helpers.schema_snapshot()

    try:
        await _seed_moments()
        moments = await _moments()
        await migration_helpers.alembic_downgrade("0023")
        assert await _exec(postgres_container, DUMP_COMMAND) == (0, "")
        await migration_helpers.alembic_upgrade("head")

        assert await _exec(postgres_container, RESTORE_COMMAND) == (0, "")
        await database.engine.dispose()
        assert await migration_helpers.current_revision() == "0023"
        await migration_helpers.alembic_upgrade("head")

        assert await _moments() == moments
        assert await migration_helpers.schema_snapshot() == schema_at_head
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_a_migration_does_not_wait_for_a_table_forever(mocker):
    timeouts = []

    def create_impatient_engine(uri, *, connect_args, **kwargs):
        timeouts.append(connect_args["server_settings"]["lock_timeout"])
        return create_async_engine(
            uri,
            connect_args={"server_settings": {"lock_timeout": "100ms"}},
            **kwargs,
        )

    await migration_helpers.alembic_downgrade("0022")
    try:
        async with database.session() as ses:
            await ses.execute(sa.text("LOCK TABLE cards IN ACCESS SHARE MODE"))
            mocker.patch("sqlalchemy.ext.asyncio.create_async_engine", create_impatient_engine)

            with pytest.raises(DBAPIError, match="lock timeout"):
                await migration_helpers.alembic_upgrade("head")
            mocker.stopall()

        assert timeouts == ["10s"]
        assert await migration_helpers.current_revision() == "0022"
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_upgrade_to_0003_stops_on_a_long_chapter_and_keeps_the_revision():
    try:
        await migration_helpers.alembic_downgrade("0002")
        await _run(
            "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, "
            "is_deleted, sort_key) VALUES (:id, :material_id, 'Long', :added_at, :chapter, 1, "
            "false, 'long')",
            id=NOTE,
            material_id=QUEUED,
            added_at=ADDED_AT,
            chapter="1" * 257,
        )

        with pytest.raises(
            RuntimeError,
            match="1 notes have a chapter over 256 characters",
        ):
            await migration_helpers.alembic_upgrade("head")

        assert await migration_helpers.current_revision() == "0002"
        assert await helpers.scalar("SELECT char_length(chapter) FROM notes") == 257

        await _run("UPDATE notes SET chapter = '1'")
        await migration_helpers.alembic_upgrade("head")
        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
    finally:
        await migration_helpers.reset_schema_to_head()
