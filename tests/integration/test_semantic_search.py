"""The search by meaning in a real Manticore that embeds the notes of a real PostgreSQL."""

import uuid

import pytest

from tests.integration import factories
from tracker.common import database, manticoresearch
from tracker.common.manticoresearch import NotesFilter
from tracker.common.pagination import PageParams
from tracker.models import models
from tracker.notes import db as notes_db, listing, schemas, search


pytestmark = pytest.mark.usefixtures("semantic_manticore")

REPETITION = "Spaced repetition: reviewing a fact at growing intervals keeps it in memory."
GOROUTINE = "A goroutine is cheaper than an operating system thread: its stack starts small."
INFLATION = "Inflation lowers the purchasing power of money, so cash loses its value."
SLEEP = "During deep sleep the brain moves memories from the hippocampus to the cortex."

FORGETTING = "how to stop forgetting what I have learned"
PRICES = "everything gets more expensive every year"


@pytest.fixture
async def material_id() -> uuid.UUID:
    return await factories.insert_material()


async def _insert(material_id: uuid.UUID, content: str, **fields) -> uuid.UUID:
    note_id = await factories.insert_note(
        material_id=material_id,
        content=content,
        **fields,
    )
    await search.sync_notes(note_id)
    return note_id


@pytest.fixture
async def notes(material_id) -> dict[str, uuid.UUID]:
    return {
        "repetition": await _insert(material_id, REPETITION, page=1, tags=["memory"]),
        "goroutine": await _insert(material_id, GOROUTINE, page=2, tags=["go"]),
        "inflation": await _insert(material_id, INFLATION, page=3, tags=["money"]),
        "sleep": await _insert(material_id, SLEEP, page=4, tags=["memory"]),
    }


async def _search(mode: schemas.SearchMode, query: str, **params) -> dict:
    page_size = params.pop("page_size", 10)
    return await listing.build_notes_search_result(
        search=schemas.SearchParams(query=query, mode=mode, **params),
        params=PageParams(page_size=page_size),
    )


def _ids(result: dict) -> list[uuid.UUID]:
    return [hit.note.note_id for hit in result["notes"]]


async def test_the_table_keeps_the_vectors_of_the_model():
    assert await manticoresearch._schema_difference() is None

    async with manticoresearch._cursor() as cur:
        await cur.execute("DESC notes")
        schema = {field: type_ for field, type_, *_ in await cur.fetchall()}

    assert schema["embedding"] == "float_vector"


async def test_a_query_with_no_word_of_the_note_finds_it_by_meaning(notes):
    by_words = await _search(schemas.SearchMode.FULLTEXT, FORGETTING)
    by_meaning = await _search(schemas.SearchMode.SEMANTIC, FORGETTING)

    assert by_words["notes"] == []
    assert _ids(by_meaning)[0] == notes["repetition"]


async def test_a_search_by_meaning_returns_the_closest_notes_of_one_page(notes):
    result = await _search(schemas.SearchMode.SEMANTIC, PRICES, page_size=2)

    assert _ids(result)[0] == notes["inflation"]
    assert len(result["notes"]) == 2
    assert result["total_count"] == 2
    assert result["next_token"] is None
    assert result["chapters"] == {}
    assert result["corrected_query"] is None
    # nothing is highlighted: no word of the query is in the note
    assert result["notes"][0].content == INFLATION


async def test_a_search_by_meaning_applies_the_material(material_id, notes):
    other_material = await factories.insert_material()
    elsewhere = await _insert(other_material, "Prices rise when money loses its value.")

    result = await _search(
        schemas.SearchMode.SEMANTIC,
        PRICES,
        material_id=other_material,
    )

    assert _ids(result) == [elsewhere]


async def test_a_search_by_meaning_finds_the_notes_of_a_material_among_closer_ones(
    notes,
):
    other_material = await factories.insert_material()
    elsewhere = {
        await _insert(other_material, "A channel passes values between goroutines."),
        await _insert(other_material, "Dreams happen in the phase of rapid eye movement."),
    }

    # the notes about money of the first material are closer than the whole page
    result = await _search(
        schemas.SearchMode.SEMANTIC,
        PRICES,
        material_id=other_material,
        page_size=2,
    )

    assert set(_ids(result)) == elsewhere


async def test_a_search_by_meaning_applies_every_tag(material_id, notes):
    tagged = await _insert(
        material_id,
        "A habit of saving money early.",
        page=9,
        tags=["memory", "money"],
    )

    result = await _search(
        schemas.SearchMode.SEMANTIC,
        FORGETTING,
        tags_query="memory money",
    )

    assert _ids(result) == [tagged]


async def test_a_hybrid_search_puts_first_the_note_of_the_words_and_the_meaning(notes):
    result = await _search(schemas.SearchMode.HYBRID, "goroutine")

    assert _ids(result)[0] == notes["goroutine"]
    assert result["notes"][0].content.startswith("A **goroutine** is cheaper")
    # the note is found by both searches and is still listed once
    assert len(set(_ids(result))) == len(_ids(result))


async def test_a_hybrid_search_finds_by_meaning_what_the_words_miss(notes):
    result = await _search(schemas.SearchMode.HYBRID, FORGETTING)

    assert _ids(result)[0] == notes["repetition"]


async def test_a_hybrid_search_answers_an_invalid_query_by_its_meaning(notes):
    result = await _search(schemas.SearchMode.HYBRID, f'"{FORGETTING}')

    assert _ids(result)[0] == notes["repetition"]


async def test_a_search_by_meaning_follows_the_rewritten_note(material_id, notes):
    await factories.set_columns(
        models.Notes,
        notes["goroutine"],
        content="Compound interest makes savings grow faster every year.",
    )
    await search.sync_notes(notes["goroutine"])

    result = await _search(schemas.SearchMode.SEMANTIC, "my deposit earns more and more")

    assert _ids(result)[0] == notes["goroutine"]


async def test_similar_notes_are_the_closest_ones_without_the_note_itself(notes):
    similar = await manticoresearch.similar(notes["repetition"], limit=2)

    found = [note.note_id for note in similar]
    # the other note about memory is the closest one
    assert found[0] == notes["sleep"]
    assert notes["repetition"] not in found
    assert len(found) == 2


async def test_the_most_similar_note_is_not_the_note_itself(notes):
    similar = await manticoresearch.similar(notes["repetition"], limit=1)

    assert [note.note_id for note in similar] == [notes["sleep"]]


async def test_similar_notes_leave_out_a_skipped_note_and_keep_the_limit(notes):
    similar = await manticoresearch.similar(
        notes["repetition"], limit=2, skip_ids=[notes["sleep"]]
    )

    found = [note.note_id for note in similar]
    assert notes["sleep"] not in found
    assert notes["repetition"] not in found
    assert len(found) == 2


async def test_similar_notes_leave_out_a_deleted_note(notes):
    await notes_db.delete_note(note_id=notes["sleep"])
    await search.sync_notes(notes["sleep"])

    similar = await manticoresearch.similar(notes["repetition"], limit=10)

    assert {note.note_id for note in similar} == {notes["goroutine"], notes["inflation"]}


async def test_similar_notes_of_a_note_the_index_does_not_hold(notes):
    assert await manticoresearch.similar(uuid.uuid4(), limit=5) == []


async def test_reconcile_embeds_the_notes_of_a_table_that_kept_no_vectors(
    material_id,
    monkeypatch,
):
    note_id = await factories.insert_note(material_id=material_id, content=REPETITION)
    model = manticoresearch.settings.MANTICORE_EMBEDDING_MODEL
    monkeypatch.setattr(manticoresearch.settings, "MANTICORE_EMBEDDING_MODEL", "")
    await manticoresearch._drop_table()
    await search.reconcile()
    assert await manticoresearch.count(NotesFilter()) == 1

    monkeypatch.setattr(manticoresearch.settings, "MANTICORE_EMBEDDING_MODEL", model)
    report = await search.reconcile()

    assert report == search.ReconcileReport(upserted=1, deleted=0)
    result = await _search(schemas.SearchMode.SEMANTIC, FORGETTING)
    assert _ids(result) == [note_id]


async def test_a_search_by_meaning_has_no_next_page(notes):
    with pytest.raises(database.InvalidNextTokenException):
        await listing.build_notes_search_result(
            search=schemas.SearchParams(query=FORGETTING, mode=schemas.SearchMode.SEMANTIC),
            params=PageParams(next_token="token"),
        )
