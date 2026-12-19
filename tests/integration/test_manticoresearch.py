import datetime
import uuid
from typing import Any

import pytest

from tests.integration import factories
from tracker.common import manticoresearch, settings, sort_keys
from tracker.common.manticoresearch import NotesFilter
from tracker.models import models
from tracker.notes import db as notes_db


ADDED_AT = datetime.datetime(2024, 1, 1, 10, 20, 30)  # noqa: DTZ001
RUSSIAN = "Собаки бегают по лесу."
ENGLISH = "Dogs are running in the forest."
READY_UPTIME_SECONDS = 5
MATERIAL_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_MATERIAL_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
EVERYTHING = NotesFilter()


def _note(content: str = ENGLISH, **fields: Any) -> manticoresearch.Note:
    values: dict[str, Any] = {
        "note_id": uuid.uuid4(),
        "material_id": MATERIAL_ID,
        "content": content,
        "added_at": ADDED_AT,
        "chapter": "1",
        "page": 1,
        "tags": [],
        "is_deleted": False,
        "note_number": 1,
        **fields,
    }
    values.setdefault(
        "sort_key",
        sort_keys.note_sort_key(
            material_id=values["material_id"],
            chapter=values["chapter"],
            page=values["page"],
            note_id=values["note_id"],
        ),
    )
    return manticoresearch.Note(**values)


async def _insert(content: str = ENGLISH, **fields: Any) -> uuid.UUID:
    note = _note(content, **fields)
    await manticoresearch.upsert(note)
    return note.note_id


async def _stored() -> dict[uuid.UUID, str]:
    async with manticoresearch._cursor() as cur:
        await cur.execute("SELECT note_id, content FROM notes LIMIT 1000")
        return {uuid.UUID(note_id): content for note_id, content in await cur.fetchall()}


async def _search(
    filters: NotesFilter = EVERYTHING,
    *,
    cursor: str | None = None,
    is_desc: bool = False,
    limit: int = 100,
) -> list[manticoresearch.Note]:
    return await manticoresearch.search_page(
        filters,
        cursor=cursor,
        is_desc=is_desc,
        limit=limit,
    )


async def _found(query: str) -> set[uuid.UUID]:
    return {note.note_id for note in await _search(NotesFilter(query=query))}


async def _database_note(note_id: uuid.UUID) -> manticoresearch.Note:
    note = await manticoresearch._get_note(note_id=note_id)
    assert note is not None
    return note


def _at_seconds(note: manticoresearch.Note) -> manticoresearch.Note:
    return note.model_copy(update={"added_at": note.added_at.replace(microsecond=0)})


async def test_table_starts_empty(manticore):
    assert await _stored() == {}


async def test_upsert_stores_every_column(manticore):
    note = _note(
        RUSSIAN,
        link_id=uuid.uuid4(),
        title="Заголовок",
        chapter="Глава 3",
        page=42,
        tags=["it's", "с пробелом", 'q"uote'],
        note_number=7,
    )

    await manticoresearch.upsert(note)

    assert await _search() == [note]


async def test_upsert_stores_a_note_without_optional_values(manticore):
    note = _note(link_id=None, title=None, tags=[])

    await manticoresearch.upsert(note)

    assert await _search() == [note]


async def test_upsert_replaces_the_document_of_the_note(manticore):
    note = _note(ENGLISH)
    other = await _insert("Dogs sleep.")
    await manticoresearch.upsert(note)

    await manticoresearch.upsert(note.model_copy(update={"content": "Cats sleep."}))

    assert await _stored() == {note.note_id: "Cats sleep.", other: "Dogs sleep."}
    assert await _found("dog") == {other}
    assert await _found("cat") == {note.note_id}


async def test_upsert_without_notes_does_not_reach_manticore():
    # no `manticore` fixture: the configured port is unreachable
    await manticoresearch.upsert()


@pytest.mark.parametrize(
    ("content", "query", "highlighted"),
    [
        (RUSSIAN, "собаки", "**Собаки** бегают по лесу."),
        (RUSSIAN, "собака", "**Собаки** бегают по лесу."),
        (RUSSIAN, "бегать лес", "Собаки **бегают** по **лесу**."),
        (ENGLISH, "dogs", "**Dogs** are running in the forest."),
        (ENGLISH, "dog", "**Dogs** are running in the forest."),
        (ENGLISH, "run forests", "Dogs are **running** in the **forest**."),
        (ENGLISH, "DOG", "**Dogs** are running in the forest."),
    ],
    ids=[
        "russian-exact",
        "russian-other-form",
        "russian-two-lemmas",
        "english-exact",
        "english-singular",
        "english-two-lemmas",
        "case-insensitive",
    ],
)
async def test_search_matches_other_word_forms_and_highlights_them(
    manticore,
    content,
    query,
    highlighted,
):
    note = _note(content)
    await manticoresearch.upsert(note)
    await _insert("Совсем другой текст. Unrelated text.")

    found = await _search(NotesFilter(query=query))

    assert found == [note.model_copy(update={"content": highlighted})]


async def test_search_highlights_the_whole_content_of_a_long_note(manticore):
    paragraph = "Unrelated words fill the paragraph. " * 40
    content = (
        f"{paragraph}\n\nA dog barks.\n\n{paragraph}<br/>The dogs sleep. "
        f"x<sup>2</sup> a &lt; b {paragraph}end"
    )
    await _insert(content)

    [found] = await _search(NotesFilter(query="dog"))

    expected = content.replace("dogs", "**dogs**").replace("A dog", "A **dog**")
    assert found.content == expected


async def test_search_without_a_query_returns_the_content_as_stored(manticore):
    await _insert("Dogs **already bold**.")

    [found] = await _search()

    assert found.content == "Dogs **already bold**."


async def test_search_does_not_match_the_title(manticore):
    await _insert("Cats sleep.", title="Dogs")

    assert await _found("dog") == set()


async def test_search_requires_every_word_of_the_query(manticore):
    both = await _insert("Dogs chase cats.")
    await _insert("Dogs sleep.")

    assert await _found("dog cat") == {both}


async def test_search_without_matches_is_empty(manticore):
    await _insert(RUSSIAN)

    assert await _found("кошка") == set()


async def test_search_on_an_empty_table_is_empty(manticore):
    assert await _search() == []
    assert await _found("dog") == set()


async def test_search_escapes_an_apostrophe(manticore):
    note_id = await _insert("The dog's bone.")

    assert await _found("dog's") == {note_id}


@pytest.mark.parametrize(
    "query",
    ['"', "(dog", "dog ("],
    ids=["quote", "open-paren", "dangling-paren"],
)
async def test_search_fails_on_unbalanced_query_operators_current_behaviour(
    manticore,
    query,
):
    await _insert(ENGLISH)

    with pytest.raises(manticoresearch.ManticoreException, match="syntax error"):
        await _found(query)


async def test_search_understands_the_manticore_or_operator(manticore):
    dog = await _insert("Dogs sleep.")
    cat = await _insert("Cats sleep.")
    await _insert("Birds sleep.")

    assert await _found("dog | cat") == {dog, cat}


async def test_search_skips_deleted_notes(manticore):
    live = await _insert("Dogs sleep.")
    await _insert("Dogs run.", is_deleted=True, page=2)

    assert [note.note_id for note in await _search()] == [live]
    assert await _found("dog") == {live}
    assert await manticoresearch.count(EVERYTHING) == 1


async def test_search_filters_by_material(manticore):
    own = await _insert()
    await _insert(material_id=OTHER_MATERIAL_ID)
    filters = NotesFilter(material_id=MATERIAL_ID)

    assert [note.note_id for note in await _search(filters)] == [own]
    assert await manticoresearch.count(filters) == 1


async def test_search_matches_the_material_id_exactly(manticore):
    material_id = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    await _insert(material_id=material_id)

    assert await _search(NotesFilter(material_id=str(material_id).upper())) == []
    assert len(await _search(NotesFilter(material_id=material_id))) == 1


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"a"}, {"ab", "ac"}),
        ({"a", "b"}, {"ab"}),
        ({"A"}, set()),
        ({"it's"}, {"quoted"}),
        ({'q"uote', "с пробелом"}, {"quoted"}),
        ({"absent"}, set()),
    ],
    ids=[
        "one",
        "all-of-two",
        "case-sensitive",
        "apostrophe",
        "quote-and-space",
        "absent",
    ],
)
async def test_search_requires_every_tag(manticore, tags, expected):
    ids = {
        "ab": await _insert(tags=["a", "b"], page=1),
        "ac": await _insert(tags=["a", "c"], page=2),
        "quoted": await _insert(tags=["it's", "с пробелом", 'q"uote'], page=3),
        "none": await _insert(tags=[], page=4),
    }
    filters = NotesFilter(tags=frozenset(tags))

    found = {note.note_id for note in await _search(filters)}

    assert found == {ids[name] for name in expected}
    assert await manticoresearch.count(filters) == len(expected)


async def test_search_combines_the_query_with_the_filters(manticore):
    wanted = await _insert("Dogs sleep.", tags=["a"])
    await _insert("Dogs run.", tags=["b"], page=2)
    await _insert("Cats sleep.", tags=["a"], page=3)
    await _insert("Dogs eat.", tags=["a"], material_id=OTHER_MATERIAL_ID)
    filters = NotesFilter(query="dog", material_id=MATERIAL_ID, tags=frozenset({"a"}))

    assert [note.note_id for note in await _search(filters)] == [wanted]
    assert await manticoresearch.count(filters) == 1


@pytest.mark.parametrize("is_desc", [False, True], ids=["asc", "desc"])
async def test_search_orders_by_the_sort_key_as_the_c_collation_does(manticore, is_desc):
    # "C" order: `$` < digits < upper case < lower case
    keys = ["z$", "z0", "zB", "za"]
    for index, key in enumerate(["za", "zB", "z0", "z$"]):
        await _insert(sort_key=key, note_number=index)

    found = await _search(is_desc=is_desc)

    assert [note.sort_key for note in found] == (keys[::-1] if is_desc else keys)


@pytest.mark.parametrize(
    ("is_desc", "expected"),
    [(False, ["zB", "za"]), (True, ["zB", "z0", "z$"])],
    ids=["asc", "desc"],
)
async def test_search_starts_from_the_cursor_inclusive(manticore, is_desc, expected):
    for index, key in enumerate(["za", "zB", "z0", "z$"]):
        await _insert(sort_key=key, note_number=index)

    found = await _search(cursor="zB", is_desc=is_desc)

    assert [note.sort_key for note in found] == expected


async def test_search_returns_at_most_the_limit(manticore):
    for page in range(5):
        await _insert(page=page)

    assert [note.page for note in await _search(limit=3)] == [0, 1, 2]


async def test_search_returns_more_matches_than_the_manticore_default_limit(manticore):
    matching = 25
    for index in range(matching):
        await _insert(f"dog number {index}", page=index)

    assert len(await _search(NotesFilter(query="dog"))) == matching
    assert await manticoresearch.count(NotesFilter(query="dog")) == matching


async def test_count_ignores_the_manticore_default_limit(manticore):
    await manticoresearch.upsert(*(_note(page=page) for page in range(30)))

    assert await manticoresearch.count(EVERYTHING) == 30


async def test_count_of_an_empty_table_is_zero(manticore):
    assert await manticoresearch.count(EVERYTHING) == 0


async def test_distinct_chapters_follow_the_listing_order(manticore):
    await _insert(chapter="10", page=1)
    await _insert(chapter="2", page=7)
    await _insert(chapter="2", page=3)
    await _insert(chapter="1", page=1, material_id=OTHER_MATERIAL_ID)
    await _insert(chapter="3", page=1, is_deleted=True)

    chapters = await manticoresearch.distinct_chapters(EVERYTHING)

    assert chapters == {MATERIAL_ID: ["2", "10"], OTHER_MATERIAL_ID: ["1"]}
    assert list(chapters) == [MATERIAL_ID, OTHER_MATERIAL_ID]


async def test_distinct_chapters_apply_the_filters(manticore):
    await _insert("Dogs sleep.", chapter="1", tags=["a"])
    await _insert("Cats sleep.", chapter="2", tags=["a"])
    await _insert("Dogs run.", chapter="3", tags=["b"])
    await _insert("Dogs eat.", chapter="4", tags=["a"], material_id=OTHER_MATERIAL_ID)
    filters = NotesFilter(query="dog", material_id=MATERIAL_ID, tags=frozenset({"a"}))

    assert await manticoresearch.distinct_chapters(filters) == {MATERIAL_ID: ["1"]}


async def test_distinct_chapters_exceed_the_manticore_default_limit(manticore):
    await manticoresearch.upsert(
        *(_note(chapter=str(chapter)) for chapter in range(1, 31)),
    )

    chapters = await manticoresearch.distinct_chapters(EVERYTHING)

    assert chapters == {MATERIAL_ID: [str(chapter) for chapter in range(1, 31)]}


async def test_links_count_counts_the_live_links_of_every_note(manticore):
    target, other, lonely = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    await _insert(link_id=target, page=1)
    await _insert(link_id=target, page=2)
    await _insert(link_id=target, page=3, is_deleted=True)
    await _insert(link_id=other, page=4)
    await _insert(link_id=uuid.uuid4(), page=5)

    counts = await manticoresearch.links_count([target, other, lonely])

    assert counts == {target: 2, other: 1}


async def test_links_count_exceeds_the_manticore_default_limit(manticore):
    targets = [uuid.uuid4() for _ in range(30)]
    await manticoresearch.upsert(
        *(_note(link_id=target, page=page) for page, target in enumerate(targets)),
    )

    assert await manticoresearch.links_count(targets) == dict.fromkeys(targets, 1)


async def test_links_count_without_notes_does_not_reach_manticore():
    assert await manticoresearch.links_count([]) == {}


@pytest.mark.parametrize("as_type", [uuid.UUID, str], ids=["uuid", "str"])
async def test_delete_removes_only_the_given_note(manticore, as_type):
    note_id = await _insert(ENGLISH)
    other = await _insert("Dogs sleep.")

    await manticoresearch.delete(as_type(str(note_id)))

    assert await _stored() == {other: "Dogs sleep."}
    assert await _found("dog") == {other}


async def test_delete_of_a_missing_note_changes_nothing(manticore):
    note_id = await _insert(ENGLISH)

    await manticoresearch.delete(uuid.uuid4())

    assert await _stored() == {note_id: ENGLISH}


async def test_sync_note_copies_the_row_of_the_database(manticore):
    material_id = await factories.insert_material()
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        content=RUSSIAN,
        title="Заголовок",
        link_id=target,
        chapter="Глава 3",
        page=42,
        tags=["a", "b"],
    )

    await manticoresearch.sync_note(note_id=note_id)

    assert await _search() == [_at_seconds(await _database_note(note_id))]


async def test_sync_note_replaces_a_stale_document(manticore):
    material_id = await factories.insert_material()
    note_id = await factories.insert_note(material_id=material_id, content=ENGLISH)
    await manticoresearch.sync_note(note_id=note_id)
    await factories.set_columns(models.Notes, note_id, content="Cats sleep.")

    await manticoresearch.sync_note(note_id=note_id)

    assert await _stored() == {note_id: "Cats sleep."}


async def test_sync_note_keeps_a_deleted_note_out_of_the_search(manticore):
    material_id = await factories.insert_material()
    note_id = await factories.insert_note(material_id=material_id)
    await manticoresearch.sync_note(note_id=note_id)
    await notes_db.delete_note(note_id=note_id)

    await manticoresearch.sync_note(note_id=note_id)

    assert await _stored() == {note_id: "Note content."}
    assert await _search() == []

    await notes_db.restore_note(note_id=note_id)
    await manticoresearch.sync_note(note_id=note_id)

    assert [note.note_id for note in await _search()] == [note_id]


async def test_sync_note_removes_the_document_of_a_missing_note(manticore):
    note_id = await _insert(ENGLISH)

    await manticoresearch.sync_note(note_id=note_id)

    assert await _stored() == {}


async def _stored_notes() -> list[manticoresearch.Note]:
    async with manticoresearch._cursor() as cur:
        await cur.execute(
            f"SELECT {manticoresearch._COLUMNS_SQL} FROM notes "  # noqa: S608
            "ORDER BY sort_key ASC LIMIT 1000",
        )
        return [manticoresearch._from_row(row) for row in await cur.fetchall()]


async def _database_notes() -> list[manticoresearch.Note]:
    notes = [_at_seconds(note) for note in await manticoresearch._get_notes()]
    return sorted(notes, key=lambda note: note.sort_key)


async def test_reconcile_fills_an_empty_index_with_every_note(manticore):
    material_id = await factories.insert_material()
    await factories.insert_note(material_id=material_id, content=RUSSIAN, tags=["a"])
    second = await factories.insert_note(material_id=material_id, content=ENGLISH)
    deleted = await factories.insert_note(
        material_id=material_id,
        content="Deleted dogs.",
    )
    await notes_db.delete_note(note_id=deleted)

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=3, deleted=0)
    assert await _stored_notes() == await _database_notes()
    assert await _found("dog") == {second}


async def test_reconcile_creates_a_missing_table(manticore):
    await manticoresearch._drop_table()
    note_id = await factories.insert_note(
        material_id=await factories.insert_material(),
    )

    await manticoresearch.reconcile()

    assert await _stored() == {note_id: "Note content."}


async def test_reconcile_repairs_only_what_differs(manticore):
    material_id = await factories.insert_material()
    same = await factories.insert_note(material_id=material_id, content="Same.")
    stale = await factories.insert_note(material_id=material_id, content=ENGLISH)
    missing = await factories.insert_note(material_id=material_id, content="Missing.")
    await manticoresearch.sync_note(note_id=same)
    await manticoresearch.sync_note(note_id=stale)
    await factories.set_columns(models.Notes, stale, content="Cats sleep.", tags=["a"])
    extra = await _insert("Extra dogs of a previous index.")

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=2, deleted=1)
    assert await _stored() == {
        same: "Same.",
        stale: "Cats sleep.",
        missing: "Missing.",
    }
    assert extra not in await _stored()
    assert await _stored_notes() == await _database_notes()


async def test_reconcile_picks_up_a_deleted_note(manticore):
    note_id = await factories.insert_note(
        material_id=await factories.insert_material(),
    )
    await manticoresearch.sync_note(note_id=note_id)
    await notes_db.delete_note(note_id=note_id)

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=1, deleted=0)
    assert await _search() == []


async def test_reconcile_removes_duplicated_documents(manticore):
    note_id = await factories.insert_note(
        material_id=await factories.insert_material(),
    )
    note = _at_seconds(await _database_note(note_id))
    async with manticoresearch._cursor() as cur:
        for _ in range(2):
            await cur.execute(
                manticoresearch.INSERT_QUERY,
                manticoresearch._to_row(note),
            )

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=1, deleted=0)
    assert await _stored_notes() == [note]


async def test_reconcile_twice_changes_nothing(manticore):
    material_id = await factories.insert_material()
    await factories.insert_note(
        material_id=material_id,
        content=RUSSIAN,
        title="Заголовок",
        tags=["it's", "с пробелом", 'q"uote'],
    )
    await factories.insert_note(material_id=material_id, content=ENGLISH)
    await manticoresearch.reconcile()

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=0, deleted=0)
    assert await _stored_notes() == await _database_notes()


async def test_reconcile_on_an_empty_database_empties_the_index(manticore):
    await _insert(ENGLISH)

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=0, deleted=1)
    assert await _stored() == {}


async def test_reconcile_recreates_a_table_of_another_schema(manticore):
    await manticoresearch._drop_table()
    async with manticoresearch._cursor() as cur:
        await cur.execute(
            "CREATE TABLE notes (note_id string, content text, added_at timestamp)",
        )
        await cur.execute(
            "INSERT INTO notes (note_id, content, added_at) VALUES (%s,%s,%s)",
            (str(uuid.uuid4()), "Old dogs.", 1),
        )
    note_id = await factories.insert_note(
        material_id=await factories.insert_material(),
    )

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=1, deleted=0)
    assert await _stored() == {note_id: "Note content."}


async def test_reconcile_reads_the_index_in_batches(manticore, mocker):
    mocker.patch.object(manticoresearch, "_SCAN_BATCH_SIZE", 2)
    await manticoresearch.upsert(*(_note(page=page) for page in range(5)))

    report = await manticoresearch.reconcile()

    assert report == manticoresearch.ReconcileReport(upserted=0, deleted=5)
    assert await _stored() == {}


async def test_get_notes_returns_every_note_with_the_deleted_ones():
    material_id = await factories.insert_material()
    note_id = await factories.insert_note(material_id=material_id, content=RUSSIAN)
    deleted = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=deleted)

    notes = await manticoresearch._get_notes()

    assert {note.note_id: note.is_deleted for note in notes} == {
        note_id: False,
        deleted: True,
    }


async def test_get_notes_on_an_empty_database_is_empty():
    assert await manticoresearch._get_notes() == []


async def test_get_note_returns_the_row_of_the_note():
    material_id = await factories.insert_material()
    await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        content=ENGLISH,
        chapter="2",
        page=5,
        tags=["a"],
    )
    row = await factories.fetch_row(models.Notes, note_id)

    note = await manticoresearch._get_note(note_id=note_id)

    assert note == manticoresearch.Note(
        note_id=note_id,
        link_id=None,
        material_id=material_id,
        title=None,
        content=ENGLISH,
        added_at=row["added_at"],
        chapter="2",
        page=5,
        tags=["a"],
        is_deleted=False,
        note_number=row["note_number"],
        sort_key=row["sort_key"],
    )


async def test_get_note_returns_a_deleted_note():
    note_id = await factories.insert_note(
        material_id=await factories.insert_material(),
    )
    await notes_db.delete_note(note_id=note_id)

    note = await manticoresearch._get_note(note_id=note_id)

    assert note is not None
    assert note.is_deleted is True


async def test_get_note_of_a_missing_note_is_none():
    assert await manticoresearch._get_note(note_id=uuid.uuid4()) is None


async def test_autocompletion_skips_deleted_notes(manticore):
    await _insert(ENGLISH, is_deleted=True)

    assert await manticoresearch.autocompletion(query="dog") == []


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("dogs", ["**Dogs** are running in the forest."]),
        ("dog", ["**Dogs** are running in the forest."]),
        ("forest run", ["Dogs are **running** in the **forest**."]),
        ("cat", []),
    ],
    ids=["exact", "other-form", "two-words", "no-match"],
)
async def test_autocompletion_returns_highlighted_notes(manticore, query, expected):
    await _insert(ENGLISH)
    await _insert(RUSSIAN)

    assert await manticoresearch.autocompletion(query=query) == expected


async def test_autocompletion_does_not_complete_a_word_prefix_current_behaviour(
    manticore,
):
    await _insert(ENGLISH)

    await _insert(RUSSIAN)

    # the table has no min_prefix_len, so the trailing `*` of the query does not expand
    assert await manticoresearch.autocompletion(query="do") == []
    assert await manticoresearch.autocompletion(query="соба") == []


@pytest.mark.parametrize(("limit", "expected"), [(0, 0), (1, 1), (2, 2), (5, 3)])
async def test_autocompletion_respects_the_limit(manticore, limit, expected):
    for index in range(3):
        await _insert(f"Dogs number {index}.")

    found = await manticoresearch.autocompletion(query="dog", limit=limit)

    assert len(found) == expected
    assert all(snippet.startswith("**Dogs** number") for snippet in found)


async def test_autocompletion_defaults_to_five_results(manticore):
    for index in range(6):
        await _insert(f"Dogs number {index}.")

    assert len(await manticoresearch.autocompletion(query="dog")) == 5


async def test_autocompletion_accepts_an_apostrophe(manticore):
    await _insert("The dog's bone.")

    assert await manticoresearch.autocompletion(query="dog's") == ["The **dog's** bone."]


async def test_autocompletion_cannot_be_used_to_change_the_statement(manticore):
    for index in range(3):
        await _insert(f"Dogs number {index}.")

    # with a bound parameter this is a query that matches nothing, never a second LIMIT clause
    found = await manticoresearch.autocompletion(
        query="dog') LIMIT 3 OPTION ranker=none /*",
        limit=1,
    )

    assert found == []


async def test_cursor_wraps_errors_into_manticore_exception(manticore):
    with pytest.raises(manticoresearch.ManticoreException, match="no_such_table"):
        async with manticoresearch._cursor() as cur:
            await cur.execute("SELECT * FROM no_such_table")


async def test_cursor_wraps_exceptions_raised_inside_the_block(manticore):
    error = RuntimeError("boom")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert exc_info.value.__cause__ is error


async def test_readiness_follows_the_five_seconds_uptime_rule(manticore):
    async def uptime() -> int:
        async with manticoresearch._cursor() as cur:
            await cur.execute("SHOW STATUS LIKE 'uptime'")
            _, value = await cur.fetchone()
        return int(value)

    before = await uptime()
    is_ready = await manticoresearch.readiness()
    after = await uptime()

    # the container may be younger than five seconds, so the expectation follows its real uptime
    if (before >= READY_UPTIME_SECONDS) == (after >= READY_UPTIME_SECONDS):
        assert is_ready is (before >= READY_UPTIME_SECONDS)
    else:
        assert isinstance(is_ready, bool)


async def test_readiness_is_false_when_manticore_is_unreachable(mocker):
    mocker.patch.object(settings, "MANTICORE_MYSQL_PORT", 1)

    assert await manticoresearch.readiness() is False


async def test_create_table_is_idempotent_and_keeps_the_rows(manticore):
    note_id = await _insert(ENGLISH)

    await manticoresearch._create_table()

    assert await _stored() == {note_id: ENGLISH}


async def test_drop_table_is_idempotent(manticore):
    await manticoresearch._drop_table()
    await manticoresearch._drop_table()

    with pytest.raises(manticoresearch.ManticoreException):
        await _stored()
