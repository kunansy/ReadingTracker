import datetime
import uuid

import pytest
import sqlalchemy.sql as sa
from sqlalchemy import URL
from alembic import command
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.sql.ddl import DropTable

from tests.integration import factories, helpers
from tests.integration.migrations import helpers as migration_helpers
from tracker.common import database
from tracker.models import models


MATERIAL_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
ADDED_AT = datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)


def _material_insert(material_id: uuid.UUID = MATERIAL_ID, **columns) -> sa.Insert:
    values = {
        "material_id": material_id,
        "title": f"Material {material_id}",
        "authors": "Author",
        "pages": 10,
        "material_type": "book",
        "added_at": ADDED_AT,
        "is_outlined": False,
        "sort_key": f"key-{material_id}",
        **columns,
    }
    return models.Materials.insert().values(values)


async def test_session_commits_so_another_session_sees_the_row():
    async with database.session() as ses:
        await ses.execute(_material_insert())

    async with database.session() as other:
        title = await other.scalar(
            sa.select(models.Materials.c.title).where(
                models.Materials.c.material_id == MATERIAL_ID,
            ),
        )

    assert title == f"Material {MATERIAL_ID}"


async def test_session_does_not_expose_uncommitted_rows():
    async with database.session() as ses:
        await ses.execute(_material_insert())

        async with database.session() as other:
            visible = await other.scalar(
                sa.select(sa.func.count()).select_from(models.Materials),
            )

    assert visible == 0
    assert await factories.count_rows(models.Materials) == 1


async def test_session_rolls_back_when_the_block_raises():
    async def fail_after_a_write():
        async with database.session() as ses:
            await ses.execute(_material_insert())
            raise RuntimeError("boom")

    with pytest.raises(database.DatabaseException):
        await fail_after_a_write()

    assert await factories.count_rows(models.Materials) == 0


async def test_session_wraps_a_foreign_exception_current_behaviour():
    error = ValueError("not a database error")

    with pytest.raises(database.DatabaseException) as exc_info:
        async with database.session():
            raise error

    assert type(exc_info.value) is database.DatabaseException
    assert exc_info.value.args == (error,)
    assert exc_info.value.__cause__ is error


async def test_session_keeps_a_not_found_raised_inside_it_and_rolls_back():
    async def fail_after_a_write():
        async with database.session() as ses:
            await ses.execute(_material_insert(title="Rolled back", material_type="book"))
            raise database.NotFoundException("missing")

    with pytest.raises(database.NotFoundException, match=r"^missing$"):
        await fail_after_a_write()

    assert await factories.count_rows(models.Materials) == 0


async def test_session_turns_a_unique_violation_into_already_exists():
    await helpers.execute(_material_insert(title="Same", material_type="book"))

    with pytest.raises(database.AlreadyExistsException) as exc_info:
        async with database.session() as ses:
            await ses.execute(
                _material_insert(uuid.uuid4(), title="Same", material_type="book"),
            )

    assert str(exc_info.value) == "The record already exists"
    assert exc_info.value.__cause__ is None
    assert await factories.count_rows(models.Materials) == 1


async def test_session_turns_another_integrity_error_into_a_database_exception():
    with pytest.raises(database.DatabaseException) as exc_info:
        async with database.session() as ses:
            await ses.execute(_material_insert(title=None))

    assert type(exc_info.value) is database.DatabaseException
    assert isinstance(exc_info.value.__cause__, IntegrityError)
    assert "NotNullViolationError" in str(exc_info.value)
    assert await factories.count_rows(models.Materials) == 0


async def test_session_turns_an_sql_error_into_a_database_exception():
    with pytest.raises(database.DatabaseException) as exc_info:
        async with database.session() as ses:
            await ses.execute(sa.text("SELECT * FROM no_such_table"))

    assert type(exc_info.value) is database.DatabaseException
    assert isinstance(exc_info.value.__cause__, DBAPIError)
    assert "no_such_table" in str(exc_info.value)


async def test_session_is_usable_again_after_an_error():
    with pytest.raises(database.DatabaseException):
        async with database.session() as ses:
            await ses.execute(sa.text("SELECT 1 / 0"))

    async with database.session() as ses:
        assert await ses.scalar(sa.text("SELECT 40 + 2")) == 42


async def test_transaction_commits_all_statements_together():
    async with database.transaction() as ses:
        await ses.execute(_material_insert())
        await ses.execute(_material_insert(uuid.uuid4()))

    assert await factories.count_rows(models.Materials) == 2


async def test_transaction_rolls_back_every_statement_on_an_error():
    async def insert_a_duplicate():
        async with database.transaction() as ses:
            await ses.execute(_material_insert(uuid.uuid4()))
            await ses.execute(_material_insert())
            await ses.execute(_material_insert())

    with pytest.raises(database.AlreadyExistsException):
        await insert_a_duplicate()

    assert await factories.count_rows(models.Materials) == 0


async def test_transaction_rolls_back_when_the_block_raises():
    async def fail_after_a_write():
        async with database.transaction() as ses:
            await ses.execute(_material_insert())
            raise RuntimeError("boom")

    with pytest.raises(database.DatabaseException, match="boom"):
        await fail_after_a_write()

    assert await factories.count_rows(models.Materials) == 0


async def test_json_columns_round_trip_through_the_engine_serializer():
    tags = ["тег", "emoji-🙂", 'quote"']
    note_id = await factories.insert_raw_note(material_id=MATERIAL_ID, tags=tags)

    raw = await helpers.scalar(
        "SELECT tags::text FROM notes WHERE note_id = :id",
        id=note_id,
    )

    assert (await factories.fetch_row(models.Notes, note_id))["tags"] == tags
    assert raw == '["тег", "emoji-🙂", "quote\\""]'


async def test_check_inserted_one_accepts_a_single_row():
    async with database.session() as ses:
        result = await ses.execute(_material_insert())

    database.check_inserted_one(result, entity="Material")
    assert database.affected_rows(result) == 1


@pytest.mark.parametrize("rows", [0, 2], ids=["no-rows", "two-rows"])
async def test_check_inserted_one_rejects_any_other_row_count(rows):
    select = sa.select(
        sa.func.gen_random_uuid(),
        sa.literal(MATERIAL_ID),
        sa.literal(ADDED_AT),
    ).select_from(sa.func.generate_series(1, rows).alias("series"))
    stmt = models.Repeats.insert().from_select(
        ["repeat_id", "material_id", "repeated_at"],
        select,
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    with pytest.raises(
        database.DatabaseException,
        match=f"Repeat insert affected {rows} rows",
    ):
        database.check_inserted_one(result, entity="Repeat")


async def test_check_updated_one_raises_not_found_when_nothing_matched():
    await helpers.execute(_material_insert())
    stmt = (
        models.Materials.update()
        .values(pages=1)
        .where(models.Materials.c.material_id == uuid.uuid4())
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    with pytest.raises(
        database.NotFoundException,
        match="Material id='missing' not found",
    ):
        database.check_updated_one(result, entity="Material", entity_id="missing")


async def test_check_updated_one_accepts_a_single_row_and_rejects_two():
    await helpers.execute(_material_insert())
    await helpers.execute(_material_insert(uuid.uuid4()))
    one = (
        models.Materials.update()
        .values(pages=1)
        .where(
            models.Materials.c.material_id == MATERIAL_ID,
        )
    )
    both = models.Materials.update().values(pages=2)

    async with database.session() as ses:
        one_result = await ses.execute(one)
        both_result = await ses.execute(both)

    database.check_updated_one(one_result, entity="Material", entity_id=MATERIAL_ID)
    with pytest.raises(database.NotFoundException):
        database.check_updated_one(both_result, entity="Material", entity_id=MATERIAL_ID)


async def test_check_state_changed_raises_conflict_when_nothing_matched():
    await helpers.execute(_material_insert(started_at=ADDED_AT))
    stmt = (
        models.Materials.update()
        .values(started_at=ADDED_AT)
        .where(models.Materials.c.material_id == MATERIAL_ID)
        .where(models.MATERIAL_IS_QUEUED)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    with pytest.raises(database.ConflictException, match="already started"):
        database.check_state_changed(result, msg="already started")


async def test_check_state_changed_accepts_a_single_row():
    await helpers.execute(_material_insert())
    stmt = (
        models.Materials.update()
        .values(started_at=ADDED_AT)
        .where(models.Materials.c.material_id == MATERIAL_ID)
        .where(models.MATERIAL_IS_QUEUED)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_state_changed(result, msg="already started")
    assert (await factories.fetch_row(models.Materials, MATERIAL_ID))[
        "started_at"
    ] == ADDED_AT


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("timezone", "UTC"),
        ("application_name", "tracker"),
        ("statement_timeout", "20s"),
        ("idle_in_transaction_session_timeout", "2min"),
    ],
)
async def test_session_has_the_settings_of_the_application(name, value):
    assert await helpers.scalar(f"SHOW {name}") == value


async def test_a_statement_over_the_timeout_is_cancelled():
    async def sleep_too_long() -> None:
        async with database.session() as ses:
            await ses.execute(sa.text("SET LOCAL statement_timeout = '50ms'"))
            await ses.execute(sa.text("SELECT pg_sleep(5)"))

    with pytest.raises(database.DatabaseException, match="statement timeout"):
        await sleep_too_long()


async def test_a_connection_closed_by_the_server_is_replaced():
    await database.engine.dispose()
    async with database.session() as one, database.session() as another:
        await one.execute(sa.text("SELECT 1"))
        await another.execute(sa.text("SELECT 1"))

    terminated = await helpers.fetch_all(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE application_name = 'tracker' AND pid <> pg_backend_pid()",
    )

    assert [tuple(row) for row in terminated] == [(True,)]
    for _ in range(2):
        assert await helpers.scalar("SELECT 1") == 1


async def test_readiness_is_true_on_a_live_database():
    assert await database.readiness() is True


async def test_readiness_is_false_when_the_database_is_unreachable(mocker):
    unreachable = create_async_engine(
        URL.create(
            "postgresql+asyncpg",
            username="tracker",
            password="tracker",
            host="127.0.0.1",
            port=1,
            database="tracker_test",
        ),
        connect_args={"timeout": 2},
    )
    mocker.patch.object(database, "engine", unreachable)

    try:
        assert await database.readiness() is False
    finally:
        await unreachable.dispose()


def test_drop_table_cascades_on_postgresql():
    ddl = str(DropTable(models.Notes).compile(dialect=postgresql.dialect()))

    assert ddl.strip() == "DROP TABLE notes CASCADE"


async def test_reset_schema_to_head_restores_the_migrated_database():
    schema_before = await migration_helpers.schema_snapshot()

    await migration_helpers.reset_schema_to_head()

    assert await migration_helpers.schema_snapshot() == schema_before
    assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION


async def test_is_unversioned_db_is_false_for_a_migrated_database():
    assert await database._is_unversioned_db() is False


async def test_is_unversioned_db_is_true_without_the_alembic_version_table():
    try:
        await helpers.execute(sa.text("DROP TABLE alembic_version"))

        assert await database._is_unversioned_db() is True
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_is_unversioned_db_is_false_for_an_empty_database():
    try:
        await migration_helpers.drop_everything()

        assert await database._is_unversioned_db() is False
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_create_db_on_an_empty_database_migrates_to_head_without_stamping(mocker):
    stamp = mocker.spy(command, "stamp")
    schema_before = await migration_helpers.schema_snapshot()

    try:
        await migration_helpers.drop_everything()

        await database.create_db()

        assert stamp.call_count == 0
        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
        assert await migration_helpers.schema_snapshot() == schema_before
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_create_db_on_a_migrated_database_changes_nothing(mocker):
    stamp = mocker.spy(command, "stamp")
    material_id = await factories.insert_material(title="Survivor")

    await database.create_db()

    assert stamp.call_count == 0
    assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
    assert (await factories.fetch_row(models.Materials, material_id))[
        "title"
    ] == "Survivor"


async def test_create_db_stamps_a_pre_alembic_database_and_upgrades_it(mocker):
    stamp = mocker.spy(command, "stamp")
    note_id = uuid.uuid4()

    try:
        await migration_helpers.alembic_downgrade("0001")
        await helpers.execute(sa.text("DROP TABLE alembic_version"))
        await helpers.execute(
            sa.text(
                "INSERT INTO materials (material_id, title, authors, pages, material_type, "
                "added_at, is_outlined) "
                "VALUES (:id, 'Old', 'Author', 10, 'book', :added_at, false)",
            ),
            {"id": MATERIAL_ID, "added_at": migration_helpers.naive_utc(ADDED_AT)},
        )
        await helpers.execute(
            sa.text(
                "INSERT INTO statuses (status_id, material_id, started_at) "
                "VALUES (gen_random_uuid(), :id, :started_at)",
            ),
            {"id": MATERIAL_ID, "started_at": migration_helpers.naive_utc(ADDED_AT)},
        )
        await helpers.execute(
            sa.text(
                "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, "
                "tags, is_deleted) VALUES (:id, :material_id, 'Old note', :added_at, "
                "'Ch 3', 7, '[]', false)",
            ),
            {
                "id": note_id,
                "material_id": MATERIAL_ID,
                "added_at": migration_helpers.naive_utc(ADDED_AT),
            },
        )
        await database.engine.dispose()

        await database.create_db()
        await database.engine.dispose()

        assert stamp.call_count == 1
        assert stamp.call_args.args[1] == "0001"
        assert await migration_helpers.current_revision() == migration_helpers.HEAD_REVISION
        material = await factories.fetch_row(models.Materials, MATERIAL_ID)
        assert material["started_at"] == ADDED_AT
        assert material["completed_at"] is None
        assert material["sort_key"] == f"2024-01-01T00:00:00.000000$${MATERIAL_ID}"
        note = await factories.fetch_row(models.Notes, note_id)
        assert note["sort_key"] == f"{MATERIAL_ID}$$0000000003$$0000000007$${note_id}"
    finally:
        await migration_helpers.reset_schema_to_head()


async def test_create_db_fails_on_tables_made_by_create_all_current_behaviour():
    try:
        async with database.engine.begin() as conn:
            await conn.run_sync(models.metadata.drop_all)
            await conn.run_sync(models.metadata.create_all)
        await helpers.execute(sa.text("DROP TABLE alembic_version"))
        await database.engine.dispose()

        # stamped as 0001, although metadata.create_all built the head schema
        with pytest.raises(
            DBAPIError,
            match='column "sort_key" of relation "materials" already',
        ):
            await database.create_db()

        assert await migration_helpers.current_revision() == "0001"
    finally:
        await migration_helpers.reset_schema_to_head()


def test_utcnow_is_aware_and_utc_today_is_its_date(mocker):
    now = database.utcnow()
    mocker.patch.object(database, "utcnow", return_value=helpers.NOW)

    assert now.tzinfo is datetime.UTC
    assert database.utc_today() == helpers.TODAY
