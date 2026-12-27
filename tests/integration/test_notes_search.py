"""The copy of the notes in a real Manticore, kept by the service from a real PostgreSQL."""

import asyncio
import uuid

import pytest

from tests.integration import factories, helpers
from tracker.common import manticoresearch
from tracker.common.manticoresearch import NotesFilter
from tracker.common.pagination import PageParams
from tracker.models import models
from tracker.notes import db as notes_db, listing, search
from tracker.notes.schemas import AddNoteRequest
from tracker.notes.search import ReconcileReport


pytestmark = pytest.mark.usefixtures("manticore")

EVERYTHING = NotesFilter()


@pytest.fixture
async def material_id() -> uuid.UUID:
    return await factories.insert_material()


async def _documents() -> dict[uuid.UUID, manticoresearch.Note]:
    async with manticoresearch._cursor() as cur:
        await cur.execute(
            f"SELECT {manticoresearch._COLUMNS_SQL} FROM notes LIMIT 1000",
        )
        notes = [manticoresearch._from_row(row) for row in await cur.fetchall()]

    assert len({note.note_id for note in notes}) == len(notes)
    return {note.note_id: note for note in notes}


async def _records() -> dict[uuid.UUID, manticoresearch.Note]:
    """The notes of the database as the index holds them."""
    documents = [search._to_document(note) for note in await notes_db.get_notes()]
    return {note.note_id: note for note in documents}


async def _found() -> list[manticoresearch.Note]:
    page = await listing.search_notes_page(
        filters=EVERYTHING,
        params=PageParams(page_size=100),
    )
    return [hit.note for hit in page.items]


async def test_sync_notes_copies_every_column_of_the_row(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        content="Собаки бегают по лесу.",
        title="Заголовок",
        link_id=target,
        chapter="Глава 3",
        page=42,
        tags=["a", "b"],
    )

    await search.sync_notes(note_id, target)

    assert await _documents() == await _records()
    assert {note.note_id: note.links_count for note in await _found()} == {
        target: 1,
        note_id: 0,
    }


async def test_sync_notes_replaces_a_stale_document(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    await search.sync_notes(note_id)
    await factories.set_columns(models.Notes, note_id, content="Cats sleep.")

    await search.sync_notes(note_id)

    assert [note.content for note in (await _documents()).values()] == ["Cats sleep."]


async def test_sync_notes_removes_a_deleted_note_and_inserts_a_restored_one(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=target)
    await search.sync_notes(note_id, target)
    await notes_db.delete_note(note_id=note_id)

    await search.sync_notes(note_id, target)

    assert await _documents() == await _records()
    assert {note.note_id: note.links_count for note in await _found()} == {target: 0}

    await notes_db.restore_note(note_id=note_id)
    await search.sync_notes(note_id, target)

    assert await _documents() == await _records()
    assert {note.note_id: note.links_count for note in await _found()} == {
        target: 1,
        note_id: 0,
    }


async def test_sync_notes_removes_the_document_of_a_note_the_database_lacks(material_id):
    kept = await factories.insert_note(material_id=material_id)
    await search.sync_notes(kept)
    gone = uuid.uuid4()
    await manticoresearch.upsert(
        (await _documents())[kept].model_copy(
            update={"note_id": gone, "note_number": 10_000},
        ),
    )

    await search.sync_notes(kept, gone)

    assert set(await _documents()) == {kept}


async def test_sync_notes_brings_the_links_count_of_the_targets(material_id):
    old = await factories.insert_note(material_id=material_id, page=1)
    new = await factories.insert_note(material_id=material_id, page=2)
    note_id = await factories.insert_note(material_id=material_id, link_id=old, page=3)
    await search.sync_notes(note_id, old, new)

    await notes_db.update_note(
        note_id=note_id,
        material_id=material_id,
        link_id=new,
        title=None,
        content="Content.",
        page=3,
        chapter="1",
        tags=[],
    )
    await search.sync_notes(note_id, new, old, None)

    assert [(note.note_id, note.links_count) for note in await _found()] == [
        (old, 0),
        (new, 1),
        (note_id, 0),
    ]


async def test_concurrent_syncs_of_a_note_leave_one_document(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await asyncio.gather(*(search.sync_notes(note_id) for _ in range(5)))

    assert await manticoresearch.count(EVERYTHING) == 1
    assert await _documents() == await _records()


async def test_a_sync_after_a_slow_one_leaves_the_latest_version(material_id, mocker):
    note_id = await factories.insert_note(material_id=material_id, content="Old.")
    upsert = manticoresearch.upsert
    first_has_read = asyncio.Event()

    async def _slow_first_upsert(*notes: manticoresearch.Note) -> None:
        if not first_has_read.is_set():
            first_has_read.set()
            # without the lock, the second sync writes the new version meanwhile
            await asyncio.sleep(0.2)
        await upsert(*notes)

    mocker.patch.object(manticoresearch, "upsert", _slow_first_upsert)
    first = asyncio.create_task(search.sync_notes(note_id))
    await first_has_read.wait()
    await factories.set_columns(models.Notes, note_id, content="New.")

    await search.sync_notes(note_id)
    await first

    assert [note.content for note in (await _documents()).values()] == ["New."]


async def test_sync_notes_does_not_hide_an_unexpected_error_under_the_lock(
    material_id, mocker
):
    note_id = await factories.insert_note(material_id=material_id)
    mocker.patch.object(
        manticoresearch, "upsert", mocker.AsyncMock(side_effect=RuntimeError("bug"))
    )

    with pytest.raises(RuntimeError, match=r"^bug$"):
        await search.sync_notes(note_id)


async def test_sync_notes_succeeds_while_manticore_is_down(material_id, mocker, caplog):
    note_id = await factories.insert_note(material_id=material_id)
    mocker.patch.object(manticoresearch.settings, "MANTICORE_MYSQL_PORT", 1)

    async with manticoresearch.connection_pool():
        await search.sync_notes(note_id)

    assert f"Notes=['{note_id}'] are not synced to the search" in caplog.text


async def test_reconcile_fills_an_empty_index_with_the_not_deleted_notes(material_id):
    target = await factories.insert_note(material_id=material_id, tags=["a"])
    await factories.insert_note(material_id=material_id, link_id=target)
    deleted = await factories.insert_note(material_id=material_id, link_id=target)
    await notes_db.delete_note(note_id=deleted)

    report = await search.reconcile()

    assert report == ReconcileReport(upserted=2, deleted=0)
    assert await _documents() == await _records()
    assert deleted not in await _documents()
    assert (await _documents())[target].links_count == 1


CODE_NOTE = """\
Generators: `vector<int>  x`

```python
def lazy(x: "int") -> str:
    # two  spaces -- x^2, <ip> &lt; <br>
    return f"{x}  \\inf"
```"""


@pytest.mark.parametrize("content", [CODE_NOTE, CODE_NOTE.replace("\n", "\r\n")])
async def test_a_code_block_is_the_same_in_every_store(material_id, content):
    body = AddNoteRequest(material_id=material_id, content=content)
    note_id = await factories.insert_note(material_id=material_id, content=body.content)
    old_note_id = await factories.insert_note(
        material_id=material_id, content="«Generators» → старые"
    )
    await search.sync_notes(note_id, old_note_id)

    page = await listing.search_notes_page(
        filters=NotesFilter(query="generators"),
        params=PageParams(page_size=10),
    )

    assert (await notes_db.get_note(note_id=note_id)).content == content
    assert (await _documents())[note_id].content == content
    documents = (await _records()).values()
    assert await manticoresearch.find_differing(documents) == frozenset()
    assert {hit.note.note_id for hit in page.items} == {note_id, old_note_id}
    found = {hit.note.note_id: hit for hit in page.items}[note_id]
    assert found.note.content == content
    assert found.matched_words


async def test_reconcile_removes_the_document_of_a_deleted_note(material_id):
    kept = await factories.insert_note(material_id=material_id)
    deleted = await factories.insert_note(material_id=material_id)
    await search.sync_notes(kept, deleted)
    await notes_db.delete_note(note_id=deleted)

    report = await search.reconcile()

    assert report == ReconcileReport(upserted=0, deleted=1)
    assert list(await _documents()) == [kept]


async def test_reconcile_repairs_what_the_writes_did_not_sync(material_id):
    same = await factories.insert_note(material_id=material_id)
    stale = await factories.insert_note(material_id=material_id)
    await search.sync_notes(same, stale)
    await factories.set_columns(models.Notes, stale, content="Cats sleep.", tags=["a"])
    await factories.insert_note(material_id=material_id, link_id=same)
    gone = uuid.uuid4()
    await manticoresearch.upsert(
        (await _documents())[same].model_copy(
            update={"note_id": gone, "note_number": 10_000},
        ),
    )

    report = await search.reconcile()

    # the stale note, the missing one and the note it links to
    assert report == ReconcileReport(upserted=3, deleted=1)
    assert await _documents() == await _records()


async def test_reconcile_keeps_a_write_made_after_it_read_the_notes(material_id, mocker):
    changed = await factories.insert_note(material_id=material_id, content="Old.")
    await search.sync_notes(changed)
    await factories.set_columns(models.Notes, changed, content="Stale.")
    find_differing = manticoresearch.find_differing

    async def _write_meanwhile(notes):
        differing = await find_differing(notes)
        await factories.set_columns(models.Notes, changed, content="New.")
        added = await factories.insert_note(material_id=material_id, content="Added.")
        await search.sync_notes(changed, added)
        return differing

    mocker.patch.object(manticoresearch, "find_differing", _write_meanwhile)

    await search.reconcile()

    assert sorted(note.content for note in (await _documents()).values()) == [
        "Added.",
        "New.",
    ]
    assert await _documents() == await _records()


async def test_reconcile_keeps_a_note_added_before_the_index_was_read(
    material_id, mocker
):
    get_notes = notes_db.get_notes

    async def _add_meanwhile():
        notes = await get_notes()
        added = await factories.insert_note(material_id=material_id)
        await search.sync_notes(added)
        return notes

    mocker.patch.object(notes_db, "get_notes", _add_meanwhile)

    report = await search.reconcile()

    # the document is extra to the notes read, and its note is alive
    assert report == ReconcileReport(upserted=1, deleted=0)
    mocker.stopall()
    assert len(await _documents()) == 1
    assert await _documents() == await _records()


async def test_reconcile_twice_changes_nothing(material_id):
    await factories.insert_note(material_id=material_id, tags=["it's", 'q"uote'])
    await search.reconcile()

    assert await search.reconcile() == ReconcileReport(upserted=0, deleted=0)


async def test_reconcile_on_start_fills_the_index(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await search.reconcile_on_start()

    assert [note.note_id for note in await _found()] == [note_id]


async def test_reconcile_on_start_is_skipped_while_another_worker_holds_the_lock(
    material_id,
):
    await factories.insert_note(material_id=material_id)

    async with notes_db.search_reconcile_lock() as is_locked:
        assert is_locked is True
        await search.reconcile_on_start()

    assert await manticoresearch.count(EVERYTHING) == 0


async def test_reconcile_lock_holds_no_transaction_and_is_released():
    lock_holders = """
        SELECT activity.state
        FROM pg_locks AS locks JOIN pg_stat_activity AS activity USING (pid)
        WHERE locks.locktype = 'advisory' AND locks.objid = :key AND locks.granted
    """

    async with notes_db.search_reconcile_lock() as is_locked:
        assert is_locked is True
        holders = await helpers.fetch_all(lock_holders, key=notes_db._SEARCH_RECONCILE_LOCK_ID)
        assert [row.state for row in holders] == ["idle"]

    async with notes_db.search_reconcile_lock() as is_locked_again:
        assert is_locked_again is True


async def test_reconcile_on_start_does_not_fail_while_manticore_is_down(
    material_id, mocker, caplog
):
    mocker.patch.object(manticoresearch.settings, "MANTICORE_MYSQL_PORT", 1)

    async with manticoresearch.connection_pool():
        await search.reconcile_on_start()

    assert "The search is not reconciled" in caplog.text
