import asyncio
import datetime
import itertools
import uuid
from typing import Any

import aiomysql
import pytest
from aiomysql import pool as pool_module

from tracker.common import manticoresearch, settings, sort_keys
from tracker.common.manticoresearch import NotesFilter


ADDED_AT = datetime.datetime(2024, 1, 1, 10, 20, 30, tzinfo=datetime.UTC)
RUSSIAN = "Собаки бегают по лесу."
ENGLISH = "Dogs are running in the forest."
READY_UPTIME_SECONDS = 5
MATERIAL_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_MATERIAL_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
EVERYTHING = NotesFilter()
# The database numbers its notes: every note gets its own.
_NOTE_NUMBERS = itertools.count(1)


def _note(content: str = ENGLISH, **fields: Any) -> manticoresearch.Note:
    values: dict[str, Any] = {
        "note_id": uuid.uuid4(),
        "material_id": MATERIAL_ID,
        "content": content,
        "added_at": ADDED_AT,
        "chapter": "1",
        "page": 1,
        "tags": [],
        "links_count": 0,
        **fields,
    }
    values.setdefault("note_number", next(_NOTE_NUMBERS))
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
        await cur.execute("SELECT id, content FROM notes LIMIT 1000")
        return {uuid.UUID(note_id): content for note_id, content in await cur.fetchall()}


async def _hits(
    filters: NotesFilter = EVERYTHING,
    *,
    cursor: str | None = None,
    is_desc: bool = False,
    limit: int = 100,
) -> list[manticoresearch.NoteHit]:
    found = await manticoresearch.search_page(
        filters,
        cursor=cursor,
        is_desc=is_desc,
        limit=limit,
    )
    return found.hits


async def _search(
    filters: NotesFilter = EVERYTHING, **kwargs: Any
) -> list[manticoresearch.Note]:
    return [hit.note for hit in await _hits(filters, **kwargs)]


async def _found(query: str) -> set[uuid.UUID]:
    return {note.note_id for note in await _search(NotesFilter(query=query))}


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
        links_count=3,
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


async def test_upsert_replaces_a_document_whose_note_number_changed(manticore):
    note = _note(ENGLISH, note_number=5)
    await manticoresearch.upsert(note)
    renumbered = note.model_copy(update={"note_number": 6})

    await manticoresearch.upsert(renumbered)

    assert await _search() == [renumbered]


async def test_upsert_keeps_the_notes_sharing_a_note_number(manticore):
    first = await _insert(ENGLISH, note_number=5)
    second = await _insert("Cats sleep.", note_number=5)

    assert await _stored() == {first: ENGLISH, second: "Cats sleep."}


async def test_concurrent_upserts_of_a_note_leave_one_document(manticore):
    note = _note(ENGLISH)
    versions = [
        note.model_copy(update={"content": f"Dogs sleep {index}."}) for index in range(5)
    ]

    await asyncio.gather(*(manticoresearch.upsert(version) for version in versions))

    [found] = await _search()
    assert found.note_id == note.note_id
    assert found.content in {version.content for version in versions}
    assert await manticoresearch.count(EVERYTHING) == 1


async def test_upsert_without_notes_does_not_reach_manticore():
    # no `manticore` fixture: the configured port is unreachable
    await manticoresearch.upsert()


@pytest.mark.parametrize(
    ("content", "query", "words"),
    [
        (RUSSIAN, "собаки", ("Собаки",)),
        (RUSSIAN, "собака", ("Собаки",)),
        (RUSSIAN, "бегать лес", ("бегают", "лесу")),
        (ENGLISH, "dogs", ("Dogs",)),
        (ENGLISH, "dog", ("Dogs",)),
        (ENGLISH, "run forests", ("running", "forest")),
        (ENGLISH, "DOG", ("Dogs",)),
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
async def test_search_matches_other_word_forms_and_returns_them(
    manticore,
    content,
    query,
    words,
):
    note = _note(content)
    await manticoresearch.upsert(note)
    await _insert("Совсем другой текст. Unrelated text.")

    found = await _hits(NotesFilter(query=query))

    assert found == [manticoresearch.NoteHit(note=note, matched_words=words)]


@pytest.mark.parametrize(
    ("content", "query"),
    [
        ("Он шёл по дороге.", "идти"),
        ("Она шла домой.", "идти"),
        ("Люди читают книги.", "человек"),
        ("Дети играют во дворе.", "ребёнок"),
        ("Это решение лучше.", "хороший"),
        ("Он ждал три дня.", "день"),
        ("Она не видела сна.", "сон"),
        ("Я бегу по парку.", "бежать"),
        ("Я пишу письмо.", "писать"),
        ("Ребёнок спит.", "ребенок"),
        ("Они стали друзьями.", "стать"),
        ("Они стали друзьями.", "сталь"),
        ("He went home.", "go"),
        ("Mice eat cheese.", "mouse"),
        ("Children play outside.", "child"),
    ],
    ids=[
        "suppletive-past-masculine",
        "suppletive-past-feminine",
        "suppletive-plural-people",
        "suppletive-plural-children",
        "suppletive-comparative",
        "fleeting-vowel-day",
        "fleeting-vowel-dream",
        "consonant-alternation-run",
        "consonant-alternation-write",
        "yo-as-ye",
        "homonym-verb-lemma",
        "homonym-noun-lemma",
        "english-irregular-past",
        "english-irregular-plural-mice",
        "english-irregular-plural-children",
    ],
)
async def test_search_matches_forms_a_stemmer_does_not_reduce(manticore, content, query):
    note_id = await _insert(content)
    await _insert("Совсем другой текст. Unrelated text.")

    assert await _found(query) == {note_id}


async def test_search_does_not_match_another_lemma_of_the_same_stem(manticore):
    note_id = await _insert("Они мирят соседей.")

    assert await _found("мир") == set()
    assert await _found("мирить") == {note_id}


async def test_search_looks_for_the_matches_in_the_whole_of_a_long_note(manticore):
    paragraph = "Unrelated words fill the paragraph. " * 40
    content = f"{paragraph}\n\nA dog barks.\n\n{paragraph}The dogs sleep. {paragraph}end"
    await _insert(content)

    [found] = await _hits(NotesFilter(query="dog"))

    assert found.note.content == content
    assert found.matched_words == ("dog", "dogs")


@pytest.mark.parametrize(
    ("content", "query", "words"),
    [
        ("Use `vector<int>` here.", "vector", ("vector",)),
        ("```python\nimport os\n```", "python", ("python",)),
        ("About $10^{25}$ dogs.", "25", ("25",)),
        ("[Docs](https://example.com/replication/intro).", "replication", ("replication",)),
        ("Dogs **run** and *dogs run*.", "dog run", ("Dogs", "run", "dogs")),
        ("The dog's bone.", "dog", ("dog",)),
        ("The snake_case name.", "snake_case", ("snake", "case")),
        ("The snake_case name.", "snake", ("snake",)),
        ("An area of 5 m².", "m", ("m",)),
        ("Take x² y here.", "x y", ("x", "y")),
    ],
    ids=[
        "code",
        "fence",
        "formula",
        "link",
        "emphasis",
        "apostrophe",
        "underscore",
        "part-of-an-identifier",
        "superscript",
        "superscript-between-matches",
    ],
)
async def test_search_leaves_the_markdown_of_a_match_as_stored(
    manticore, content, query, words
):
    await _insert(content)

    [found] = await _hits(NotesFilter(query=query))

    assert found.note.content == content
    assert found.matched_words == words


async def test_search_without_a_query_matches_no_words(manticore):
    await _insert("Dogs **already bold**.")

    [found] = await _hits()

    assert found.note.content == "Dogs **already bold**."
    assert found.matched_words == ()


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
async def test_search_tells_unbalanced_query_operators_from_a_failure(manticore, query):
    await _insert(ENGLISH)
    filters = NotesFilter(query=query)

    for search in (
        manticoresearch.search_page(filters, cursor=None, is_desc=False, limit=10),
        manticoresearch.count(filters),
        manticoresearch.distinct_chapters(filters),
    ):
        with pytest.raises(manticoresearch.InvalidQueryException, match="syntax error"):
            await search


async def test_search_understands_the_manticore_or_operator(manticore):
    dog = await _insert("Dogs sleep.")
    cat = await _insert("Cats sleep.")
    await _insert("Birds sleep.")

    assert await _found("dog | cat") == {dog, cat}


async def test_search_filters_by_material(manticore):
    own = await _insert()
    await _insert(material_id=OTHER_MATERIAL_ID)
    filters = NotesFilter(material_id=MATERIAL_ID)

    assert [note.note_id for note in await _search(filters)] == [own]
    assert await manticoresearch.count(filters) == 1


async def test_search_matches_the_material_id_exactly(manticore):
    material_id = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    await _insert(material_id=material_id)

    await _insert(material_id=uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab"))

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


async def _first_page(
    filters: NotesFilter, *, limit: int = 2
) -> manticoresearch.SearchPage:
    return await manticoresearch.search_page(
        filters,
        cursor=None,
        is_desc=False,
        limit=limit,
    )


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (EVERYTHING, 30),
        (NotesFilter(query="dog"), 25),
        (NotesFilter(query="cat"), 5),
        (NotesFilter(query="dog", tags=frozenset({"odd"})), 12),
        (NotesFilter(material_id=OTHER_MATERIAL_ID), 5),
        (NotesFilter(query="bird"), 0),
    ],
    ids=["no-query", "query", "other-query", "query-and-tag", "material", "no-match"],
)
async def test_first_page_counts_every_match_beyond_its_limit(
    manticore, filters, expected
):
    await manticoresearch.upsert(
        *(
            _note(f"dog number {index}", page=index, tags=["odd"] * (index % 2))
            for index in range(25)
        ),
        *(
            _note(f"cat number {index}", page=index, material_id=OTHER_MATERIAL_ID)
            for index in range(5)
        ),
    )

    found = await _first_page(filters)

    assert found.total_found == expected
    assert found.total_found == await manticoresearch.count(filters)
    assert len(found.hits) == min(expected, 2)


async def test_first_page_counts_more_matches_than_max_matches(manticore):
    matching = 1100
    await manticoresearch.upsert(
        *(_note(f"dog number {index}", page=index) for index in range(matching)),
    )

    found = await _first_page(NotesFilter(query="dog"))

    assert found.total_found == matching


async def test_page_from_a_cursor_does_not_count_the_matches(manticore):
    for key in ("zA", "zB", "zC"):
        await _insert(sort_key=key)

    found = await manticoresearch.search_page(
        EVERYTHING,
        cursor="zB",
        is_desc=False,
        limit=10,
    )

    assert [hit.note.sort_key for hit in found.hits] == ["zB", "zC"]
    assert found.total_found is None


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


async def test_delete_removes_only_the_given_notes(manticore):
    first = await _insert(ENGLISH)
    second = await _insert("Cats sleep.")
    other = await _insert("Dogs sleep.")

    await manticoresearch.delete(first, second)

    assert await _stored() == {other: "Dogs sleep."}
    assert await _found("dog") == {other}


async def test_delete_of_a_missing_note_changes_nothing(manticore):
    note_id = await _insert(ENGLISH)

    await manticoresearch.delete(uuid.uuid4())

    assert await _stored() == {note_id: ENGLISH}


async def test_delete_without_notes_does_not_reach_manticore():
    # no `manticore` fixture: the configured port is unreachable
    await manticoresearch.delete()


async def _stored_notes() -> list[manticoresearch.Note]:
    async with manticoresearch._cursor() as cur:
        await cur.execute(
            f"SELECT {manticoresearch._COLUMNS_SQL} FROM notes "
            "ORDER BY id ASC LIMIT 1000",
        )
        return [manticoresearch._from_row(row) for row in await cur.fetchall()]


async def test_find_differing_of_an_empty_index_is_every_note(manticore):
    notes = [_note(RUSSIAN, tags=["a"], links_count=2), _note(ENGLISH)]

    differing = await manticoresearch.find_differing(notes)

    assert differing == {note.note_id for note in notes}
    assert await _stored() == {}


async def test_find_differing_creates_a_missing_table(manticore):
    await manticoresearch._drop_table()

    await manticoresearch.find_differing([_note()])

    assert await _stored() == {}


async def test_find_differing_finds_only_what_differs(manticore):
    same = _note("Same.")
    stale = _note(ENGLISH)
    recounted = _note("Linked.")
    missing = _note("Missing.")
    await manticoresearch.upsert(same, stale, recounted)
    extra = await _insert("Extra dogs of a previous index.")
    fresh = stale.model_copy(update={"content": "Cats sleep.", "tags": ["a"]})
    linked = recounted.model_copy(update={"links_count": 1})

    differing = await manticoresearch.find_differing([same, fresh, linked, missing])

    assert differing == {stale.note_id, recounted.note_id, missing.note_id, extra}
    # the documents are left as they were
    assert await _stored() == {
        same.note_id: "Same.",
        stale.note_id: ENGLISH,
        recounted.note_id: "Linked.",
        extra: "Extra dogs of a previous index.",
    }


async def test_find_differing_of_the_stored_notes_is_empty(manticore):
    notes = [
        _note(RUSSIAN, title="Заголовок", tags=["it's", "с пробелом", 'q"uote']),
        _note(ENGLISH, link_id=uuid.uuid4()),
        _note("No title.", title=""),
    ]
    await manticoresearch.upsert(*notes)

    assert await manticoresearch.find_differing(notes) == frozenset()


@pytest.mark.parametrize(
    ("create", "insert", "values"),
    [
        (
            "CREATE TABLE notes (note_id string, content text, added_at timestamp)",
            "INSERT INTO notes (note_id, content, added_at) VALUES (%s,%s,%s)",
            (str(uuid.uuid4()), "Old dogs.", 1),
        ),
        (
            # the table of the first copy of the notes: its ids are generated
            "CREATE TABLE notes (note_id string, link_id string, material_id string, "
            "title string, content text, added_at timestamp, chapter string, page int, "
            "tags json, is_deleted bool, note_number int, sort_key string)",
            "INSERT INTO notes (note_id, content, note_number) VALUES (%s,%s,%s)",
            (str(uuid.uuid4()), "Old dogs.", 1),
        ),
        (
            "CREATE TABLE notes (note_id string, link_id string, material_id string, "
            "title string, content text, added_at timestamp, chapter string, page int, "
            "tags json, is_deleted bool, sort_key string, links_count int)",
            "INSERT INTO notes (id, note_id, content, is_deleted) VALUES (%s,%s,%s,%s)",
            (1, str(uuid.uuid4()), "Deleted dogs.", 1),
        ),
        (
            # the table of Manticore 6.3.2: the id of a document is its note_number
            "CREATE TABLE notes (note_id string, link_id string, material_id string, "
            "title string, content text, added_at timestamp, chapter string, page int, "
            "tags json, sort_key string, links_count int) "
            "morphology='lemmatize_ru_all, lemmatize_en_all'",
            "INSERT INTO notes (id, note_id, content) VALUES (%s,%s,%s)",
            (1, str(uuid.uuid4()), "Numbered dogs."),
        ),
    ],
    ids=["first-schema", "generated-ids", "deleted-notes", "numbered-ids"],
)
async def test_find_differing_recreates_a_table_of_another_schema(
    manticore, create, insert, values
):
    await manticoresearch._drop_table()
    async with manticoresearch._cursor() as cur:
        await cur.execute(create)
        await cur.execute(insert, values)
    note = _note()

    differing = await manticoresearch.find_differing([note])

    assert differing == {note.note_id}
    assert await _stored() == {}
    assert await manticoresearch._schema_difference() is None


async def test_find_differing_reads_the_index_in_batches(manticore, mocker):
    mocker.patch.object(manticoresearch, "_SCAN_BATCH_SIZE", 2)
    notes = [_note(page=page) for page in range(5)]
    await manticoresearch.upsert(*notes)

    differing = await manticoresearch.find_differing(notes[:2])

    assert differing == {note.note_id for note in notes[2:]}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("dogs", ["Dogs are running in the forest."]),
        ("dog", ["Dogs are running in the forest."]),
        ("forest run", ["Dogs are running in the forest."]),
        ("cat", []),
    ],
    ids=["exact", "other-form", "two-words", "no-match"],
)
async def test_autocompletion_returns_the_text_of_the_notes(manticore, query, expected):
    await _insert(ENGLISH)
    await _insert(RUSSIAN)

    assert await manticoresearch.autocompletion(query=query) == expected


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("do", ["Dogs are running in the forest."]),
        ("соба", ["Собаки бегают по лесу."]),
        ("runn", ["Dogs are running in the forest."]),
        ("шё", ["Он шёл по дороге."]),
        ("ид", []),
        ("собаки бег", ["Собаки бегают по лесу."]),
        ("d", ["Dogs are running in the forest."]),
        ("ко", []),
    ],
    ids=[
        "english",
        "russian",
        "word-form",
        "suppletive-word-form",
        "lemma-of-a-form-that-does-not-start-so",
        "last-word-of-two",
        "one-letter",
        "no-match",
    ],
)
async def test_autocompletion_completes_a_word_prefix(manticore, query, expected):
    await _insert(ENGLISH)
    await _insert(RUSSIAN)
    await _insert("Он шёл по дороге.")

    assert await manticoresearch.autocompletion(query=query) == expected


@pytest.mark.parametrize(("limit", "expected"), [(0, 0), (1, 1), (2, 2), (5, 3)])
async def test_autocompletion_respects_the_limit(manticore, limit, expected):
    for index in range(3):
        await _insert(f"Dogs number {index}.")

    found = await manticoresearch.autocompletion(query="dog", limit=limit)

    assert len(found) == expected
    assert all(snippet.startswith("Dogs number") for snippet in found)


async def test_autocompletion_defaults_to_five_results(manticore):
    for index in range(6):
        await _insert(f"Dogs number {index}.")

    assert len(await manticoresearch.autocompletion(query="dog")) == 5


async def test_autocompletion_accepts_an_apostrophe(manticore):
    await _insert("The dog's bone.")

    assert await manticoresearch.autocompletion(query="dog's") == ["The dog's bone."]


async def test_autocompletion_cannot_be_used_to_change_the_statement(manticore):
    for index in range(3):
        await _insert(f"Dogs number {index}.")

    # with a bound parameter this is a query that matches nothing, never a second LIMIT clause
    found = await manticoresearch.autocompletion(
        query="dog') LIMIT 3 OPTION ranker=none /*",
        limit=1,
    )

    assert found == []


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("сабака", "собака"),
        ("сабаки бигают", "собаки бегают"),
        ("forst", "forest"),
        ("runing forst", "running forest"),
        ('сабака | "forst" -спит', 'собака | "forest" -спит'),
        ("Сабака", "собака"),
        ("собаками", None),
        ("шёл", None),
        ("жираф", None),
        ("лис", None),
        ("dgo", None),
        ("42", None),
        ("cj,frb", None),
        ("ащкуые", None),
    ],
    ids=[
        "russian-typo",
        "two-russian-typos",
        "english-typo",
        "two-english-typos",
        "operators-are-kept",
        "capital",
        "another-form-of-a-known-word",
        "known-word",
        "nothing-is-close",
        "short-word-two-edits-away",
        "swapped-letters-of-a-short-word",
        "number",
        "cyrillic-in-the-latin-layout",
        "latin-in-the-cyrillic-layout",
    ],
)
async def test_respelled_replaces_the_misspelled_words(manticore, query, expected):
    await _insert(RUSSIAN)
    await _insert(ENGLISH)
    await _insert("Привет, мир! Собака спит.")
    await _insert("Он шёл по лесу.")

    respelled = await manticoresearch.respelled(query)

    if expected is None:
        assert respelled is None or not await _found(respelled)
        return

    assert respelled == expected
    assert await _found(respelled)


async def test_respelled_of_an_empty_table_is_nothing(manticore):
    assert await manticoresearch.respelled("сабака") is None


async def test_respelled_cannot_be_used_to_change_the_statement(manticore):
    await _insert(ENGLISH)

    await manticoresearch.respelled("x', 'notes'); DROP TABLE notes; --")

    assert len(await _stored()) == 1


async def test_cursor_wraps_errors_into_manticore_exception(manticore):
    with pytest.raises(manticoresearch.ManticoreException, match="no_such_table") as exc:
        async with manticoresearch._cursor() as cur:
            await cur.execute("SELECT * FROM no_such_table")

    assert type(exc.value) is manticoresearch.ManticoreException


async def test_cursor_wraps_exceptions_raised_inside_the_block(manticore):
    error = RuntimeError("boom")

    with pytest.raises(manticoresearch.ManticoreException) as exc_info:
        async with manticoresearch._cursor():
            raise error

    assert exc_info.value.__cause__ is error


async def test_calls_in_a_row_share_one_connection(manticore, mocker):
    connect = mocker.spy(pool_module, "connect")

    async with manticoresearch.connection_pool():
        await _insert(ENGLISH)
        for _ in range(3):
            page = await manticoresearch.search_page(
                NotesFilter(query="go"), cursor=None, is_desc=False, limit=5
            )
            assert page.total_found is not None
            assert await manticoresearch.count(NotesFilter()) == 1
            assert await manticoresearch.readiness() in {True, False}

    assert connect.call_count == 1


async def test_calls_at_once_get_a_connection_each_and_leave_none_open(manticore, mocker):
    opened: list[aiomysql.Connection] = []

    async def connect(**params) -> aiomysql.Connection:
        conn = await aiomysql.connect(**params)
        opened.append(conn)
        return conn

    mocker.patch.object(pool_module, "connect", connect)

    async with manticoresearch.connection_pool():
        async with manticoresearch._cursor(), manticoresearch._cursor():
            assert [conn.closed for conn in opened] == [False, False]
        assert await manticoresearch.count(NotesFilter()) == 0
        assert len(opened) == 2

    assert [conn.closed for conn in opened] == [True, True]


async def test_a_connection_closed_by_the_server_is_replaced(manticore, mocker):
    connect = mocker.spy(pool_module, "connect")

    async with manticoresearch.connection_pool():
        async with manticoresearch._connection() as conn:
            pass
        conn._reader.feed_eof()

        assert await manticoresearch.count(NotesFilter()) == 0

    assert connect.call_count == 2


@pytest.mark.parametrize("is_pooled", [True, False])
async def test_a_failed_block_leaves_no_documents(manticore, monkeypatch, is_pooled):
    if not is_pooled:
        monkeypatch.setattr(manticoresearch, "_pool", None)
    row = manticoresearch._to_row(_note())

    async def fail_after_a_write() -> None:
        async with manticoresearch._cursor() as cur:
            await cur.execute(manticoresearch.REPLACE_QUERY, row)
            raise RuntimeError("boom")

    with pytest.raises(manticoresearch.ManticoreException):
        await fail_after_a_write()

    assert await manticoresearch.count(NotesFilter()) == 0


@pytest.mark.parametrize("is_pooled", [True, False])
async def test_every_connection_compares_the_sort_key_by_its_bytes(
    manticore,
    monkeypatch,
    is_pooled,
):
    if not is_pooled:
        monkeypatch.setattr(manticoresearch, "_pool", None)

    async with manticoresearch._cursor() as cur:
        await cur.execute("SHOW VARIABLES LIKE 'collation_connection'")
        assert await cur.fetchall() == (("collation_connection", "binary"),)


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
