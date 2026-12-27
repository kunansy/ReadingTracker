"""A duplicate material or note is refused with the id of the stored one."""

import asyncio
import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.integration import factories, helpers
from tracker.common import database
from tracker.models import models
from tracker.notes import db as notes_db


LINK = "https://example.com/book"
TITLE = "Same title"
AUTHORS = "Same author"
WAIT_ATTEMPTS = 200
WAIT_STEP_SECONDS = 0.02

type Insert = Callable[[], Coroutine[Any, Any, uuid.UUID]]


async def _insert_material_with_link() -> uuid.UUID:
    return await factories.insert_material(link=LINK)


async def _insert_material_without_link() -> uuid.UUID:
    return await factories.insert_material(title=TITLE, authors=AUTHORS)


async def _insert_note() -> uuid.UUID:
    return await factories.insert_note(material_id=uuid.uuid4(), title=TITLE)


INSERTS = pytest.mark.parametrize(
    ("insert", "table", "entity"),
    [
        (_insert_material_with_link, models.Materials, "Material"),
        (_insert_material_without_link, models.Materials, "Material"),
        (_insert_note, models.Notes, "Note"),
    ],
    ids=["material-by-link", "material-by-type-authors-title", "note-by-title"],
)


async def _wait_for_blocked(count: int, tasks: list[asyncio.Task]) -> None:
    """Wait until `count` sessions of the test database wait for a lock."""
    query = (
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    for _ in range(WAIT_ATTEMPTS):
        if await helpers.scalar(query) == count:
            return
        for task in tasks:
            if task.done():
                await task
        await asyncio.sleep(WAIT_STEP_SECONDS)
    pytest.fail(f"{count} sessions did not wait for a lock")


@asynccontextmanager
async def _blocked(
    *calls: Coroutine[Any, Any, Any],
    total: int,
) -> AsyncGenerator[list[asyncio.Task]]:
    """Run the calls until `total` sessions wait for a lock; none outlives the block."""
    tasks = [asyncio.create_task(call) for call in calls]
    try:
        await _wait_for_blocked(total, tasks)
        yield tasks
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@asynccontextmanager
async def _uncommitted_copy(
    table: Any,
    source_id: uuid.UUID,
) -> AsyncGenerator[tuple[AsyncConnection, uuid.UUID]]:
    """Move the stored row to a new id in a transaction that is left open."""
    [key] = table.primary_key.columns
    row = await factories.fetch_row(table, source_id)
    assert row is not None
    await helpers.execute(table.delete().where(key == source_id))
    copy_id = uuid.uuid4()
    values = {**row, key.name: copy_id}

    async with database.connection() as conn:
        await conn.execute(table.insert().values(values))
        yield conn, copy_id


@INSERTS
async def test_duplicate_is_refused_with_the_id_of_the_stored_row(insert, table, entity):
    stored_id = await insert()

    with pytest.raises(database.AlreadyExistsException) as exc_info:
        await insert()

    assert exc_info.value.existing_id == stored_id
    assert str(exc_info.value) == f"{entity} already exists, id={stored_id}"
    assert await factories.count_rows(table) == 1


@INSERTS
async def test_duplicate_of_a_row_committed_meanwhile_gets_its_id(insert, table, entity):
    async with (
        _uncommitted_copy(table, await insert()) as (conn, stored_id),
        _blocked(insert(), total=1) as [task],
    ):
        await conn.commit()
        with pytest.raises(database.AlreadyExistsException) as exc_info:
            await task

    assert exc_info.value.existing_id == stored_id
    assert await factories.count_rows(table) == 1


@INSERTS
async def test_row_is_inserted_when_its_rival_is_rolled_back(insert, table, entity):
    async with (
        _uncommitted_copy(table, await insert()) as (conn, rival_id),
        _blocked(insert(), total=1) as [task],
    ):
        await conn.rollback()
        inserted_id = await task

    assert inserted_id != rival_id
    assert await factories.fetch_row(table, inserted_id) is not None
    assert await factories.count_rows(table) == 1


@INSERTS
async def test_parallel_duplicates_store_one_row_and_agree_on_its_id(insert, table, entity):
    results = await asyncio.gather(*(insert() for _ in range(8)), return_exceptions=True)

    [stored_id] = [result for result in results if isinstance(result, uuid.UUID)]
    refused = [result for result in results if not isinstance(result, uuid.UUID)]
    assert {type(error) for error in refused} == {database.AlreadyExistsException}
    assert {error.existing_id for error in refused} == {stored_id}
    assert await factories.count_rows(table) == 1


async def test_title_of_a_deleted_note_is_still_taken():
    deleted_id = await _insert_note()
    await notes_db.delete_note(note_id=deleted_id)

    with pytest.raises(database.AlreadyExistsException) as exc_info:
        await _insert_note()

    assert exc_info.value.existing_id == deleted_id


async def test_duplicate_note_does_not_count_its_link():
    target_id = await factories.insert_note(material_id=uuid.uuid4())
    await _insert_note()

    with pytest.raises(database.AlreadyExistsException):
        await factories.insert_note(
            material_id=uuid.uuid4(),
            title=TITLE,
            link_id=target_id,
        )

    target = await notes_db.get_note(note_id=target_id)
    assert target.links_count == 0


async def test_note_and_its_link_target_taking_one_title_do_not_deadlock():
    """The target is locked before the title is taken, in an insert and in an update."""
    material_id = uuid.uuid4()
    target_id = await factories.insert_note(material_id=material_id)
    lock = models.Notes.select().where(models.Notes.c.note_id == target_id)

    update = notes_db.update_note(
        note_id=target_id,
        material_id=material_id,
        link_id=None,
        title=TITLE,
        content="Content.",
        page=1,
        chapter="1",
        tags=[],
    )
    insert = factories.insert_note(
        material_id=material_id,
        title=TITLE,
        link_id=target_id,
    )

    async with database.connection() as conn:
        await conn.execute(lock.with_for_update())
        async with (
            _blocked(update, total=1) as updates,
            _blocked(insert, total=2) as inserts,
        ):
            await conn.rollback()
            updated, inserted = await asyncio.gather(
                *updates,
                *inserts,
                return_exceptions=True,
            )

    assert updated is None
    assert isinstance(inserted, database.AlreadyExistsException)
    assert inserted.existing_id == target_id


async def test_parallel_deletes_of_a_note_uncount_its_link_once():
    material_id = uuid.uuid4()
    target_id = await factories.insert_note(material_id=material_id)
    kept_id = await factories.insert_note(material_id=material_id, link_id=target_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=target_id)
    lock = models.Notes.select().where(models.Notes.c.note_id == note_id)

    async with database.connection() as conn:
        await conn.execute(lock.with_for_update())
        deletes = [notes_db.delete_note(note_id=note_id) for _ in range(3)]
        async with _blocked(*deletes, total=3) as tasks:
            await conn.rollback()
            await asyncio.gather(*tasks)

    target = await notes_db.get_note(note_id=target_id)
    assert target.links_count == 1
    assert (await notes_db.get_note(note_id=kept_id)).is_deleted is False
