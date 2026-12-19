import datetime
import logging
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import pytest

from tracker.common import database, manticoresearch
from tracker.notes import db, search


NOTE_ID = UUID(int=1)
LINK_ID = UUID(int=2)
MISSING_ID = UUID(int=3)
MATERIAL_ID = UUID(int=1000)


def _record(**fields: Any) -> db.Note:
    values: dict[str, Any] = {
        "note_id": NOTE_ID,
        "link_id": LINK_ID,
        "material_id": MATERIAL_ID,
        "title": "Title",
        "content": "content",
        "added_at": datetime.datetime(2026, 1, 2, 3, 4, 5),
        "chapter": "3",
        "page": 10,
        "tags": ["tag"],
        "is_deleted": False,
        "note_number": 7,
        "sort_key": "key",
        "links_count": 4,
    }
    return db.Note(**{**values, **fields})


@pytest.fixture
def stores(mocker):
    calls = mocker.Mock()
    for module, name, value in [
        (db, "get_notes", []),
        (db, "get_notes_by_ids", []),
        (manticoresearch, "upsert", None),
        (manticoresearch, "delete", None),
    ]:
        calls.attach_mock(
            mocker.patch.object(module, name, mocker.AsyncMock(return_value=value)),
            name,
        )

    @asynccontextmanager
    async def _sync_lock(note_ids):
        calls.locked(set(note_ids))
        yield
        calls.released()

    mocker.patch.object(db, "notes_sync_lock", _sync_lock)
    return calls


@pytest.fixture
def reconcile_lock(mocker):
    state = {"is_locked": True, "events": []}

    @asynccontextmanager
    async def _lock():
        state["events"].append("locked")
        yield state["is_locked"]
        state["events"].append("released")

    mocker.patch.object(db, "search_reconcile_lock", _lock)
    return state


def test_to_document_copies_every_field_of_the_note():
    note = _record()

    document = search._to_document(note)

    assert type(document) is manticoresearch.Note
    assert document.model_dump() == note.model_dump(exclude={"is_deleted"})


async def test_sync_notes_copies_the_rows_and_deletes_the_missing_ones(stores):
    record = _record()
    linked = _record(note_id=LINK_ID, note_number=8, link_id=None)
    stores.get_notes_by_ids.return_value = [record, linked]

    await search.sync_notes(NOTE_ID, LINK_ID, None, MISSING_ID, LINK_ID)

    stores.get_notes_by_ids.assert_awaited_once_with({NOTE_ID, LINK_ID, MISSING_ID})
    stores.upsert.assert_awaited_once_with(
        search._to_document(record), search._to_document(linked)
    )
    stores.delete.assert_awaited_once_with(MISSING_ID)


async def test_sync_notes_reads_and_writes_under_the_lock_of_the_notes(stores):
    await search.sync_notes(NOTE_ID, None, LINK_ID)

    assert [call[0] for call in stores.mock_calls] == [
        "locked",
        "get_notes_by_ids",
        "upsert",
        "delete",
        "released",
    ]
    stores.locked.assert_called_once_with({NOTE_ID, LINK_ID})


async def test_sync_notes_deletes_the_document_of_a_note_that_is_not_read(stores):
    # the database returns no deleted note
    stores.get_notes_by_ids.return_value = []

    await search.sync_notes(NOTE_ID)

    stores.upsert.assert_awaited_once_with()
    stores.delete.assert_awaited_once_with(NOTE_ID)


@pytest.mark.parametrize(
    ("failing", "error"),
    [
        ("get_notes_by_ids", database.DatabaseException("down")),
        ("upsert", manticoresearch.ManticoreException("down")),
        ("delete", manticoresearch.ManticoreException("down")),
    ],
    ids=["database", "upsert", "delete"],
)
async def test_sync_notes_logs_a_failure_and_does_not_raise(
    stores, tracker_log, failing, error
):
    getattr(stores, failing).side_effect = error

    await search.sync_notes(LINK_ID, NOTE_ID)

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == (
        f"Notes=['{NOTE_ID}', '{LINK_ID}'] are not synced to the search"
    )


async def test_sync_notes_does_not_hide_an_unexpected_error(stores):
    stores.upsert.side_effect = RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        await search.sync_notes(NOTE_ID)


async def test_reconcile_gives_the_index_the_notes_of_the_database(mocker, stores):
    report = manticoresearch.ReconcileReport(upserted=1, deleted=0)
    stores.get_notes.return_value = [_record()]
    reconcile = mocker.patch.object(
        manticoresearch, "reconcile", mocker.AsyncMock(return_value=report)
    )

    assert await search.reconcile() is report
    reconcile.assert_awaited_once_with([search._to_document(_record())])
    stores.get_notes.assert_awaited_once_with()


async def test_reconcile_on_start_runs_under_the_lock(mocker, reconcile_lock):
    async def _reconcile():
        reconcile_lock["events"].append("reconciled")

    mocker.patch.object(search, "reconcile", _reconcile)

    await search.reconcile_on_start()

    assert reconcile_lock["events"] == ["locked", "reconciled", "released"]


async def test_reconcile_on_start_is_left_to_the_worker_that_holds_the_lock(
    mocker, reconcile_lock, tracker_log
):
    reconcile_lock["is_locked"] = False
    reconcile = mocker.patch.object(search, "reconcile", mocker.AsyncMock())

    await search.reconcile_on_start()

    reconcile.assert_not_awaited()
    assert tracker_log(logging.ERROR) == []


@pytest.mark.parametrize(
    "error",
    [manticoresearch.ManticoreException("down"), database.DatabaseException("down")],
    ids=["search", "database"],
)
async def test_reconcile_on_start_logs_a_failure_and_does_not_stop_the_start(
    mocker, reconcile_lock, tracker_log, error
):
    mocker.patch.object(search, "reconcile", mocker.AsyncMock(side_effect=error))

    await search.reconcile_on_start()

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == "The search is not reconciled"
