import datetime
import logging
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.unit.helpers import patch_spec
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
        "added_at": datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC),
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
        (manticoresearch, "find_differing", frozenset()),
        (manticoresearch, "upsert", None),
        (manticoresearch, "delete", None),
    ]:
        calls.attach_mock(
            patch_spec(mocker, module, name, return_value=value),
            name,
        )
    calls.notes = []

    @asynccontextmanager
    async def _locked_notes(note_ids):
        calls.locked(set(note_ids))
        if calls.read_error:
            raise calls.read_error
        yield [note for note in calls.notes if note.note_id in note_ids]
        calls.released()

    calls.read_error = None
    mocker.patch.object(db, "locked_notes", _locked_notes)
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
    stores.notes = [record, linked]

    await search.sync_notes(NOTE_ID, LINK_ID, None, MISSING_ID, LINK_ID)

    stores.locked.assert_called_once_with({NOTE_ID, LINK_ID, MISSING_ID})
    stores.upsert.assert_awaited_once_with(
        search._to_document(record), search._to_document(linked)
    )
    stores.delete.assert_awaited_once_with(MISSING_ID)


async def test_sync_notes_writes_under_the_lock_of_the_notes(stores):
    await search.sync_notes(NOTE_ID, None, LINK_ID)

    assert [call[0] for call in stores.mock_calls] == [
        "locked",
        "upsert",
        "delete",
        "released",
    ]


async def test_sync_notes_deletes_the_document_of_a_note_that_is_not_read(stores):
    # the database returns no deleted note
    await search.sync_notes(NOTE_ID)

    stores.upsert.assert_awaited_once_with()
    stores.delete.assert_awaited_once_with(NOTE_ID)


@pytest.mark.parametrize(
    ("failing", "error"),
    [
        ("read_error", database.DatabaseException("down")),
        ("upsert", manticoresearch.ManticoreException("down")),
        ("delete", manticoresearch.ManticoreException("down")),
    ],
    ids=["database", "upsert", "delete"],
)
async def test_sync_notes_logs_a_failure_and_does_not_raise(
    stores, tracker_log, failing, error
):
    if failing == "read_error":
        stores.read_error = error
    else:
        getattr(stores, failing).side_effect = error

    await search.sync_notes(LINK_ID, NOTE_ID)

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == (
        f"Notes=['{NOTE_ID}', '{LINK_ID}'] are not synced to the search"
    )


async def test_sync_notes_logs_a_note_the_index_cannot_hold_and_does_not_raise(
    stores, tracker_log
):
    # the write is committed: an error here would make the client repeat it
    stores.notes = [_record().model_copy(update={"page": "not a number"})]

    await search.sync_notes(NOTE_ID)

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == f"Notes=['{NOTE_ID}'] are not synced to the search"
    assert record.exc_info[0] is ValidationError
    stores.upsert.assert_not_awaited()


async def test_sync_notes_does_not_hide_an_unexpected_error(stores):
    stores.upsert.side_effect = RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        await search.sync_notes(NOTE_ID)


async def test_reconcile_compares_the_index_with_the_notes_of_the_database(stores):
    stores.get_notes.return_value = [_record()]

    report = await search.reconcile()

    assert report == search.ReconcileReport(upserted=0, deleted=0)
    stores.find_differing.assert_awaited_once_with([search._to_document(_record())])
    stores.upsert.assert_not_awaited()
    stores.delete.assert_not_awaited()


async def test_reconcile_copies_the_differing_notes_as_they_are_under_the_lock(stores):
    snapshot = _record(content="old")
    current = _record(content="new")
    stores.get_notes.return_value = [snapshot]
    stores.find_differing.return_value = frozenset({NOTE_ID, MISSING_ID})
    # written after the snapshot was read
    stores.notes = [current]

    report = await search.reconcile()

    assert report == search.ReconcileReport(upserted=1, deleted=1)
    stores.locked.assert_called_once_with({NOTE_ID, MISSING_ID})
    stores.upsert.assert_awaited_once_with(search._to_document(current))
    stores.delete.assert_awaited_once_with(MISSING_ID)


async def test_reconcile_copies_the_differing_notes_in_batches(stores, mocker):
    mocker.patch.object(search, "_RECONCILE_BATCH_SIZE", 2)
    stores.find_differing.return_value = frozenset({NOTE_ID, LINK_ID, MISSING_ID})
    stores.notes = [_record(), _record(note_id=LINK_ID, note_number=8)]

    report = await search.reconcile()

    assert report == search.ReconcileReport(upserted=2, deleted=1)
    assert [call.args for call in stores.locked.call_args_list] == [
        ({NOTE_ID, LINK_ID},),
        ({MISSING_ID},),
    ]


async def test_reconcile_logs_its_progress_and_duration(stores, mocker, tracker_log):
    mocker.patch.object(search, "_RECONCILE_BATCH_SIZE", 2)
    stores.find_differing.return_value = frozenset({NOTE_ID, LINK_ID, MISSING_ID})
    stores.notes = [_record(), _record(note_id=LINK_ID, note_number=8)]
    clock = mocker.Mock(side_effect=[100.0, 112.5])

    await search.reconcile(clock=clock)

    assert [record.getMessage() for record in tracker_log(logging.INFO)] == [
        "Reconciling the search",
        "3 notes differ from the database, copying them in 2 batches",
        "Copied batch 1 of 2",
        "Copied batch 2 of 2",
        "The search is reconciled: 2 notes upserted, 1 deleted in 12.5 s",
    ]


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
    reconcile = patch_spec(mocker, search, "reconcile")

    await search.reconcile_on_start()

    reconcile.assert_not_awaited()
    assert tracker_log(logging.ERROR) == []


@pytest.mark.parametrize(
    "error",
    [
        manticoresearch.ManticoreException("down"),
        database.DatabaseException("down"),
        ValidationError.from_exception_data("Note", []),
    ],
    ids=["search", "database", "invalid-note"],
)
async def test_reconcile_on_start_logs_a_failure_and_does_not_stop_the_start(
    mocker, reconcile_lock, tracker_log, error
):
    patch_spec(mocker, search, "reconcile", side_effect=error)

    await search.reconcile_on_start()

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == "The search is not reconciled"
