"""The notes search over the index of a real Manticore, filled from the database."""

import uuid
from typing import Any

import pytest

from tests.integration import factories
from tracker.common import manticoresearch
from tracker.common.pagination import PageParams
from tracker.models import models
from tracker.notes import db as notes_db, listing, schemas, search as notes_search


pytestmark = pytest.mark.usefixtures("manticore")

MISSING_ID = uuid.UUID("00000000-0000-4000-8000-000000000000")


@pytest.fixture
async def material_id() -> uuid.UUID:
    return await factories.insert_material()


async def _search(**kwargs: Any) -> list[uuid.UUID]:
    await notes_search.reconcile()
    page = await listing.search_notes_page(
        filters=manticoresearch.NotesFilter(**kwargs),
        params=PageParams(page_size=100),
    )

    assert page.next_token is None
    assert page.total_count == len(page.items)
    return [hit.note.note_id for hit in page.items]


async def _chapters(**kwargs: Any) -> dict[uuid.UUID, list[str]]:
    await notes_search.reconcile()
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
    materials = {"mine": material_id, "missing": MISSING_ID}
    kwargs: dict = {}
    if "material" in filters:
        kwargs["material_id"] = materials[filters["material"]]
    if "tags" in filters:
        kwargs["tags"] = frozenset(filters["tags"])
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


@pytest.mark.parametrize("chapter", ["1", "", "Chapter 1", "chapter 1", "Глава 2"])
async def test_search_notes_page_of_a_chapter_matches_it_exactly(material_id, chapter):
    created = {}
    for name in ("1", "", "Chapter 1", "chapter 1", "Глава 2", "глава 2"):
        created[name] = await factories.insert_note(material_id=material_id, chapter=name)
    other_material_id = await factories.insert_material()
    await factories.insert_note(material_id=other_material_id, chapter=chapter)

    found = await _search(material_id=material_id, chapter=chapter)

    assert found == [created[chapter]]


@pytest.mark.parametrize("notes_count", [2, 3], ids=["page-size", "one-more"])
async def test_search_result_walks_the_pages_of_one_chapter(material_id, notes_count):
    created = [
        await factories.insert_note(material_id=material_id, chapter="2", page=page)
        for page in range(1, notes_count + 1)
    ]
    for chapter in ("1", "3"):
        await factories.insert_note(material_id=material_id, chapter=chapter)
    await notes_search.reconcile()
    search = schemas.SearchParams(material_id=material_id, chapter="2")

    found = []
    next_token = None
    for _ in range((notes_count + 1) // 2):
        result = await listing.build_notes_search_result(
            search=search,
            params=PageParams(page_size=2, next_token=next_token),
        )
        next_token = result["next_token"]
        found.extend(hit.note.note_id for hit in result["notes"])
        assert result["total_count"] == notes_count
        assert result["chapters"] == {material_id: ["1", "2", "3"]}

    assert found == created
    assert next_token is None


async def test_distinct_chapters_on_an_empty_database_are_empty():
    assert await _chapters() == {}


async def test_build_notes_search_result_reads_everything_from_the_index(notes):
    await notes_search.reconcile()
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

    assert [hit.note.note_id for hit in result["notes"]] == [first["note_id"]]
    [found] = result["notes"]
    assert {word.lower() for word in found.matched_words} <= {"dog", "dogs"}
    assert found.matched_words
    assert [hit.note.content for hit in result["notes"]] == [first["content"]]
    assert result["total_count"] == 2
    assert result["chapters"] == {}
    assert [hit.note.note_id for hit in rest["notes"]] == [second["note_id"]]
    assert rest["next_token"] is None


async def _result(query: str, **search: Any) -> dict[str, Any]:
    await notes_search.reconcile()
    return await listing.build_notes_search_result(
        search=schemas.SearchParams(query=query, **search),
        params=PageParams(page_size=100),
    )


@pytest.mark.parametrize(
    ("query", "corrected", "found"),
    [
        ("dog", None, ["ab", "other_ab"]),
        ("dgs", "dogs", ["ab", "other_ab"]),
        ("slep", "sleep", ["ab", "a"]),
        ("вщпы", None, []),
        ("dgs | cats", None, ["a"]),
        ("zebra", None, []),
    ],
    ids=[
        "found-as-asked",
        "typo",
        "another-typo",
        "another-layout-is-not-corrected",
        "a-part-of-the-query-finds-notes",
        "no-correction",
    ],
)
async def test_search_result_corrects_a_query_that_finds_nothing(
    notes, query, corrected, found
):
    result = await _result(query)

    assert result["corrected_query"] == corrected
    assert {hit.note.note_id for hit in result["notes"]} == {notes[name] for name in found}
    assert result["total_count"] == len(found)


async def test_search_result_corrects_within_the_other_filters(notes, material_id):
    result = await _result("dgs", material_id=material_id, tags_query="b")

    assert result["corrected_query"] == "dogs"
    assert [hit.note.note_id for hit in result["notes"]] == [notes["ab"]]
    assert result["chapters"] == await _chapters(
        query="dogs", material_id=material_id, tags=frozenset({"b"})
    )


async def test_search_result_does_not_correct_to_a_query_the_filters_exclude(
    notes, material_id
):
    result = await _result("cts", material_id=material_id, tags_query="b")

    assert (result["corrected_query"], result["notes"]) == (None, [])


async def test_corrected_search_is_walked_with_the_asked_query(notes):
    await notes_search.reconcile()
    search = schemas.SearchParams(query="dgs")

    first = await listing.build_notes_search_result(
        search=search, params=PageParams(page_size=1)
    )
    second = await listing.build_notes_search_result(
        search=search, params=PageParams(page_size=1, next_token=first["next_token"])
    )

    walked = [hit.note.note_id for page in (first, second) for hit in page["notes"]]
    assert set(walked) == {notes["ab"], notes["other_ab"]}
    assert len(walked) == 2
    assert (first["total_count"], second["total_count"]) == (2, 2)
    assert (first["corrected_query"], second["corrected_query"]) == ("dogs", "dogs")
    assert second["next_token"] is None
