"""The notes search over the index of a real Manticore, filled from the database."""

import uuid
from typing import Any

import pytest
import sqlalchemy.sql as sa

from tests.integration import factories
from tracker import main
from tracker.common import database, manticoresearch
from tracker.common.pagination import PageParams
from tracker.models import models
from tracker.notes import db as notes_db, listing, schemas


pytestmark = pytest.mark.usefixtures("manticore")

MISSING_ID = uuid.UUID("00000000-0000-4000-8000-000000000000")


@pytest.fixture
async def material_id() -> uuid.UUID:
    return await factories.insert_material()


async def _search(**kwargs: Any) -> list[uuid.UUID]:
    filters = {"material_id": None, "query": None, "tags": set(), **kwargs}
    await manticoresearch.reconcile()
    page = await listing.search_notes_page(**filters, params=PageParams(page_size=100))

    assert page.next_token is None
    assert page.total_count == len(page.items)
    return [note.note_id for note in page.items]


async def _chapters(**kwargs: Any) -> dict[uuid.UUID, list[str]]:
    await manticoresearch.reconcile()
    return await manticoresearch.distinct_chapters(
        manticoresearch.NotesFilter(**kwargs),
    )


@pytest.fixture
async def notes(material_id) -> dict[str, uuid.UUID]:
    """Five live notes over two materials plus a deleted one, keyed by a short name."""
    other_material_id = await factories.insert_material()
    created = {
        "ab": await factories.insert_note(
            material_id=material_id,
            content="Dogs sleep.",
            page=1,
            tags=["a", "b"],
        ),
        "a": await factories.insert_note(
            material_id=material_id,
            content="Cats sleep.",
            page=2,
            tags=["a"],
        ),
        "none": await factories.insert_note(material_id=material_id, page=3, tags=[]),
        "other_ab": await factories.insert_note(
            material_id=other_material_id,
            content="A dog runs.",
            page=1,
            tags=["b", "a", "c"],
        ),
        "other_c": await factories.insert_note(
            material_id=other_material_id,
            page=2,
            tags=["c"],
        ),
        "deleted": await factories.insert_note(
            material_id=material_id,
            content="Deleted dogs.",
            page=4,
            tags=["a", "b"],
        ),
    }
    await notes_db.delete_note(note_id=created["deleted"])
    return created


SEARCH_CASES = {
    "no-filters": ({}, {"ab", "a", "none", "other_ab", "other_c"}),
    "material": ({"material": "mine"}, {"ab", "a", "none"}),
    "material-as-str": ({"material": "mine-str"}, {"ab", "a", "none"}),
    "empty-material-string": (
        {"material": ""},
        {"ab", "a", "none", "other_ab", "other_c"},
    ),
    "unknown-material": ({"material": "missing"}, set()),
    "one-tag": ({"tags": {"a"}}, {"ab", "a", "other_ab"}),
    "all-tags-required": ({"tags": {"a", "b"}}, {"ab", "other_ab"}),
    "unknown-tag": ({"tags": {"zzz"}}, set()),
    "material-and-tags": ({"material": "mine", "tags": {"b"}}, {"ab"}),
    "query": ({"query": "dog"}, {"ab", "other_ab"}),
    "empty-query": ({"query": ""}, {"ab", "a", "none", "other_ab", "other_c"}),
    "query-without-matches": ({"query": "bird"}, set()),
    "query-and-material": ({"query": "dog", "material": "mine"}, {"ab"}),
    "query-and-tags": ({"query": "sleep", "tags": {"b"}}, {"ab"}),
    "query-material-tags": (
        {"query": "dog", "material": "mine", "tags": {"c"}},
        set(),
    ),
}


@pytest.mark.parametrize("case", SEARCH_CASES, ids=list(SEARCH_CASES))
async def test_search_notes_page_filters(material_id, notes, case):
    filters, expected = SEARCH_CASES[case]
    materials = {
        "mine": material_id,
        "mine-str": str(material_id),
        "missing": MISSING_ID,
        "": "",
    }
    kwargs: dict = {}
    if "material" in filters:
        kwargs["material_id"] = materials[filters["material"]]
    if "tags" in filters:
        kwargs["tags"] = filters["tags"]
    if "query" in filters:
        kwargs["query"] = filters["query"]

    found = await _search(**kwargs)

    assert set(found) == {notes[name] for name in expected}
    assert len(found) == len(expected)


async def test_search_notes_page_on_an_empty_database_is_empty():
    assert await _search() == []


async def test_distinct_chapters_follow_the_listing_order(material_id):
    other_material_id = await factories.insert_material()
    for chapter, page in [
        ("10", 1),
        ("2", 5),
        ("2", 1),
        ("Глава 1", 9),
        ("no digits", 3),
    ]:
        await factories.insert_note(material_id=material_id, chapter=chapter, page=page)
    await factories.insert_note(material_id=other_material_id, chapter="3")
    deleted = await factories.insert_note(material_id=other_material_id, chapter="1")
    await notes_db.delete_note(note_id=deleted)

    chapters = await _chapters()

    assert chapters == {
        material_id: ["no digits", "Глава 1", "2", "10"],
        other_material_id: ["3"],
    }


async def test_distinct_chapters_keep_chapters_with_equal_numbers_apart(material_id):
    await factories.insert_note(material_id=material_id, chapter="1", page=1)
    await factories.insert_note(material_id=material_id, chapter="Chapter 1", page=2)

    assert await _chapters() == {material_id: ["1", "Chapter 1"]}


async def test_distinct_chapters_apply_the_search_filters(material_id, notes):
    row = await factories.fetch_row(models.Notes, notes["other_c"])
    other_material_id = row["material_id"]
    await factories.insert_note(material_id=material_id, chapter="7", tags=["a"])

    assert await _chapters(material_id=material_id) == {material_id: ["1", "7"]}
    assert await _chapters(tags=frozenset({"c"})) == {other_material_id: ["1"]}
    assert await _chapters(query="dog") == {
        material_id: ["1"],
        other_material_id: ["1"],
    }
    assert await _chapters(query="bird") == {}


async def test_distinct_chapters_on_an_empty_database_are_empty():
    assert await _chapters() == {}


async def test_build_notes_search_result_reads_everything_from_the_index(notes):
    await manticoresearch.reconcile()
    rows = [
        await factories.fetch_row(models.Notes, notes[name])
        for name in ("ab", "other_ab")
    ]
    first, second = sorted(rows, key=lambda row: row["sort_key"])
    search = schemas.SearchParams(query="dog", tags_query="a")

    result = await listing.build_notes_search_result(
        search=search,
        params=PageParams(page_size=1),
    )
    rest = await listing.build_notes_search_result(
        search=search,
        params=PageParams(page_size=1, next_token=result["next_token"]),
    )

    assert [note.note_id for note in result["notes"]] == [first["note_id"]]
    assert [note.content for note in result["notes"]] == [
        first["content"].replace("dog", "**dog**").replace("Dogs", "**Dogs**"),
    ]
    assert result["total_count"] == 2
    assert result["chapters"] == {
        first["material_id"]: ["1"],
        second["material_id"]: ["1"],
    }
    assert [note.note_id for note in rest["notes"]] == [second["note_id"]]
    assert rest["next_token"] is None


async def test_reconcile_search_fills_the_index_on_start(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await main.reconcile_search()

    assert await manticoresearch.count(manticoresearch.NotesFilter()) == 1
    assert [note.note_id for note in await _page()] == [note_id]


async def test_reconcile_search_is_skipped_while_another_worker_holds_the_lock(
    material_id,
):
    await factories.insert_note(material_id=material_id)
    lock = sa.select(sa.func.pg_advisory_xact_lock(main._SEARCH_RECONCILE_LOCK_ID))

    async with database.session() as ses:
        await ses.execute(lock)
        await main.reconcile_search()

    assert await manticoresearch.count(manticoresearch.NotesFilter()) == 0


async def _page() -> list[notes_db.Note]:
    page = await listing.search_notes_page(
        material_id=None,
        query=None,
        tags=set(),
        params=PageParams(),
    )
    return page.items
