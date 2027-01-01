import asyncio
import datetime
import uuid

import pytest
import sqlalchemy.sql as sa

from tests.integration import factories, helpers
from tracker.common import database, sort_keys
from tracker.models import enums, models
from tracker.notes import db as notes_db


MISSING_ID = uuid.UUID("00000000-0000-4000-8000-000000000000")


async def _note_row(note_id: uuid.UUID) -> dict:
    row = await factories.fetch_row(models.Notes, note_id)
    assert row is not None
    return row


async def test_insert_note_stores_every_column(material_id):
    link_id = await factories.insert_note(material_id=material_id)

    note_id = await notes_db.insert_note(
        material_id=material_id,
        link_id=link_id,
        title="Title",
        content="Content of the note.",
        chapter="Chapter 3",
        page=42,
        tags=["first", "second"],
    )

    row = await _note_row(note_id)
    assert row.pop("links_count") == 0
    added_at = row.pop("added_at")
    assert isinstance(added_at, datetime.datetime)
    assert added_at.tzinfo is datetime.UTC
    assert row == {
        "note_id": note_id,
        "note_number": 2,
        "material_id": material_id,
        "link_id": link_id,
        "title": "Title",
        "content": "Content of the note.",
        "chapter": "Chapter 3",
        "page": 42,
        "tags": ["first", "second"],
        "is_deleted": False,
        "sort_key": f"{material_id}$$0000000003$$0000000042$${note_id}",
    }


async def test_insert_note_returns_the_generated_id(material_id, mocker):
    generated = uuid.UUID("018f0000-0000-7000-8000-000000000001")
    mocker.patch("tracker.models.models.generate_id", return_value=generated)

    note_id = await factories.insert_note(material_id=material_id)

    assert note_id == generated
    assert await factories.count_rows(models.Notes) == 1
    assert (await _note_row(note_id))["note_id"] == generated


@pytest.mark.parametrize(
    ("chapter", "page"),
    [
        ("", 0),
        ("7", 1),
        ("007", 12),
        ("Глава 12", 2_147_483_647),
        ("no digits", 5),
        ("1.2", 3),
        ("1234567890", 9),
    ],
    ids=[
        "empty",
        "plain",
        "leading-zeros",
        "cyrillic-max-page",
        "no-digits",
        "dotted",
        "exactly-width",
    ],
)
async def test_insert_note_sort_key_matches_the_generator(material_id, chapter, page):
    note_id = await factories.insert_note(
        material_id=material_id,
        chapter=chapter,
        page=page,
    )

    row = await _note_row(note_id)

    assert row["sort_key"] == sort_keys.note_sort_key(
        material_id=material_id,
        chapter=chapter,
        page=page,
        note_id=note_id,
    )


async def test_insert_note_refuses_a_chapter_wider_than_the_key(material_id):
    with pytest.raises(ValueError, match="chapter"):
        await notes_db.insert_note(
            material_id=material_id,
            link_id=None,
            title=None,
            content="Content of the note.",
            chapter="12345678901",
            page=1,
            tags=[],
        )

    assert await factories.count_rows(models.Notes) == 0


async def _numbers() -> list[int]:
    rows = await helpers.fetch_all("SELECT note_number FROM notes ORDER BY note_number")
    return [row[0] for row in rows]


async def test_insert_note_numbers_the_notes_of_all_materials_in_a_row(material_id):
    other_material_id = await factories.insert_material()

    ids = [
        await factories.insert_note(material_id=material_id),
        await factories.insert_note(material_id=other_material_id),
        await factories.insert_note(material_id=material_id),
    ]

    numbers = [(await _note_row(note_id))["note_number"] for note_id in ids]
    assert numbers == [1, 2, 3]


async def test_insert_note_a_refused_note_takes_no_number(material_id):
    await factories.insert_note(material_id=material_id, title="Same")
    with pytest.raises(database.AlreadyExistsException):
        await factories.insert_note(material_id=material_id, title="Same")
    with pytest.raises(database.NotFoundException):
        await factories.insert_note(material_id=material_id, link_id=MISSING_ID)

    note_id = await factories.insert_note(material_id=material_id)

    assert (await _note_row(note_id))["note_number"] == 2


async def test_a_deleted_note_keeps_its_number(material_id):
    await factories.insert_note(material_id=material_id)
    deleted = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=deleted)

    added = await factories.insert_note(material_id=material_id)
    await notes_db.restore_note(note_id=deleted)

    assert (await _note_row(deleted))["note_number"] == 2
    assert (await _note_row(added))["note_number"] == 3


async def test_concurrent_notes_are_numbered_without_gaps_and_repeats(material_id):
    target = await factories.insert_note(material_id=material_id, title="Taken")

    results = await asyncio.gather(
        *(factories.insert_note(material_id=material_id) for _ in range(10)),
        *(factories.insert_note(material_id=material_id, link_id=target) for _ in range(10)),
        *(factories.insert_note(material_id=material_id, title="Taken") for _ in range(5)),
        *(_update(target, material_id, title="Taken") for _ in range(5)),
        return_exceptions=True,
    )

    errors = [result for result in results if isinstance(result, BaseException)]
    assert [type(error) for error in errors] == [database.AlreadyExistsException] * 5
    assert await _numbers() == list(range(1, 22))


async def test_the_database_refuses_a_repeated_note_number(material_id):
    await factories.insert_raw_note(material_id=material_id, note_number=1)

    with pytest.raises(database.AlreadyExistsException):
        await factories.insert_raw_note(material_id=material_id, note_number=1)


@pytest.mark.parametrize(
    "tags",
    [
        [],
        ["one"],
        ["b", "a", "b"],
        ["тег", "日本語", "with space", "quote'\"", "emoji-🙂"],
    ],
    ids=["empty", "single", "duplicates-keep-order", "unicode"],
)
async def test_insert_note_tags_round_trip_through_jsonb(material_id, tags):
    note_id = await factories.insert_note(material_id=material_id, tags=tags)

    assert (await _note_row(note_id))["tags"] == tags
    assert (await notes_db.get_note(note_id=note_id)).tags == tags


async def test_insert_note_allows_several_notes_without_a_title(material_id):
    first = await factories.insert_note(material_id=material_id, title=None)
    second = await factories.insert_note(material_id=material_id, title=None)

    assert (await _note_row(first))["title"] is None
    assert (await _note_row(second))["title"] is None
    assert await factories.count_rows(models.Notes) == 2


async def test_insert_note_treats_titles_as_case_sensitive(material_id):
    await factories.insert_note(material_id=material_id, title="Title")
    await factories.insert_note(material_id=material_id, title="title")

    assert await factories.count_rows(models.Notes) == 2


@pytest.mark.parametrize(
    "content",
    [
        "Съешь ещё этих мягких французских булок, да выпей чаю.",
        "я" * 65_536,
        "line one\nline two\ttabbed",
        "",
    ],
    ids=["cyrillic", "max-length", "control-characters", "empty"],
)
async def test_insert_note_keeps_content_verbatim(material_id, content):
    note_id = await factories.insert_note(material_id=material_id, content=content)

    assert (await _note_row(note_id))["content"] == content


async def test_insert_note_rejects_content_over_the_column_limit(material_id):
    with pytest.raises(database.DatabaseException) as exc_info:
        await factories.insert_note(material_id=material_id, content="x" * 65_537)

    assert not isinstance(exc_info.value, database.AlreadyExistsException)
    assert await factories.count_rows(models.Notes) == 0


@pytest.mark.parametrize(
    ("length", "is_accepted"),
    [(256, True), (257, False)],
    ids=["at-the-limit", "one-over"],
)
async def test_insert_note_chapter_length_limit(material_id, length, is_accepted):
    chapter = "c" * length

    if is_accepted:
        note_id = await factories.insert_note(material_id=material_id, chapter=chapter)
        assert (await _note_row(note_id))["chapter"] == chapter
    else:
        with pytest.raises(database.DatabaseException):
            await factories.insert_note(material_id=material_id, chapter=chapter)
        assert await factories.count_rows(models.Notes) == 0


async def test_insert_note_accepts_an_unknown_material_current_behaviour():
    note_id = await factories.insert_note(material_id=MISSING_ID)

    assert (await _note_row(note_id))["material_id"] == MISSING_ID


async def test_update_note_changes_every_editable_column(material_id):
    other_material_id = await factories.insert_material()
    link_id = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        title="Before",
        content="Before.",
        chapter="1",
        page=1,
        tags=["old"],
    )
    before = await _note_row(note_id)

    await notes_db.update_note(
        note_id=note_id,
        material_id=other_material_id,
        link_id=link_id,
        title="After",
        content="После.",
        page=77,
        chapter="12",
        tags=["new", "тег"],
    )

    assert await _note_row(note_id) == {
        "note_id": note_id,
        "note_number": before["note_number"],
        "material_id": other_material_id,
        "link_id": link_id,
        "title": "After",
        "content": "После.",
        "added_at": before["added_at"],
        "chapter": "12",
        "page": 77,
        "tags": ["new", "тег"],
        "is_deleted": False,
        "links_count": 0,
        "sort_key": f"{other_material_id}$$0000000012$$0000000077$${note_id}",
    }


@pytest.mark.parametrize(
    ("chapter", "page"),
    [("2", 1), ("1", 2), ("10", 10)],
    ids=["chapter-changed", "page-changed", "both-changed"],
)
async def test_update_note_recomputes_the_sort_key(material_id, chapter, page):
    note_id = await factories.insert_note(material_id=material_id, chapter="1", page=1)
    old_sort_key = (await _note_row(note_id))["sort_key"]

    await notes_db.update_note(
        note_id=note_id,
        material_id=material_id,
        link_id=None,
        title=None,
        content="Note content.",
        page=page,
        chapter=chapter,
        tags=[],
    )

    new_sort_key = (await _note_row(note_id))["sort_key"]
    assert new_sort_key != old_sort_key
    assert new_sort_key == sort_keys.note_sort_key(
        material_id=material_id,
        chapter=chapter,
        page=page,
        note_id=note_id,
    )


async def test_update_note_clears_optional_columns(material_id):
    link_id = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        title="Title",
        link_id=link_id,
        tags=["tag"],
    )

    await notes_db.update_note(
        note_id=note_id,
        material_id=material_id,
        link_id=None,
        title=None,
        content="Note content.",
        page=1,
        chapter="1",
        tags=[],
    )

    row = await _note_row(note_id)
    assert (row["title"], row["link_id"], row["tags"]) == (None, None, [])


async def test_update_note_raises_not_found_for_a_missing_id(material_id):
    untouched = await factories.insert_note(material_id=material_id)
    before = await _note_row(untouched)

    with pytest.raises(database.NotFoundException, match=str(MISSING_ID)):
        await notes_db.update_note(
            note_id=MISSING_ID,
            material_id=material_id,
            link_id=None,
            title=None,
            content="Changed.",
            page=5,
            chapter="5",
            tags=[],
        )

    assert await _note_row(untouched) == before


async def test_update_note_rejects_the_title_of_another_note(material_id):
    await factories.insert_note(material_id=material_id, title="Taken")
    note_id = await factories.insert_note(material_id=material_id, title="Mine")

    with pytest.raises(database.AlreadyExistsException):
        await notes_db.update_note(
            note_id=note_id,
            material_id=material_id,
            link_id=None,
            title="Taken",
            content="Note content.",
            page=1,
            chapter="1",
            tags=[],
        )

    assert (await _note_row(note_id))["title"] == "Mine"


async def test_update_note_keeps_a_deleted_note_deleted(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=note_id)

    await notes_db.update_note(
        note_id=note_id,
        material_id=material_id,
        link_id=None,
        title=None,
        content="Edited while deleted.",
        page=1,
        chapter="1",
        tags=[],
    )

    row = await _note_row(note_id)
    assert row["is_deleted"] is True
    assert row["content"] == "Edited while deleted."


async def test_delete_note_hides_it_from_every_read(material_id):
    kept = await factories.insert_note(material_id=material_id)
    deleted = await factories.insert_note(material_id=material_id)

    await notes_db.delete_note(note_id=deleted)

    assert (await _note_row(deleted))["is_deleted"] is True
    with pytest.raises(database.NotFoundException):
        await notes_db.get_note(note_id=deleted)
    assert [note.note_id for note in await notes_db.get_notes()] == [kept]
    assert await notes_db.get_all_notes_count() == {material_id: 1}


async def test_delete_note_of_the_only_note_empties_the_material_reads(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await notes_db.delete_note(note_id=note_id)

    assert await notes_db.get_notes(material_id=material_id) == []
    assert await notes_db.get_all_notes_count() == {}


async def test_restore_note_makes_it_visible_again(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=note_id)

    await notes_db.restore_note(note_id=note_id)

    assert (await _note_row(note_id))["is_deleted"] is False
    assert (await notes_db.get_note(note_id=note_id)).note_id == note_id
    assert await notes_db.get_all_notes_count() == {material_id: 1}


async def test_delete_note_twice_is_idempotent(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await notes_db.delete_note(note_id=note_id)
    await notes_db.delete_note(note_id=note_id)

    assert (await _note_row(note_id))["is_deleted"] is True


async def test_restore_note_that_is_not_deleted_is_idempotent(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    await notes_db.restore_note(note_id=note_id)
    await notes_db.restore_note(note_id=note_id)

    assert (await _note_row(note_id))["is_deleted"] is False


@pytest.mark.parametrize(
    "change",
    [notes_db.delete_note, notes_db.restore_note],
    ids=["delete", "restore"],
)
async def test_delete_and_restore_raise_not_found_for_a_missing_id(material_id, change):
    note_id = await factories.insert_note(material_id=material_id)

    with pytest.raises(database.NotFoundException, match=str(MISSING_ID)):
        await change(note_id=MISSING_ID)

    assert (await _note_row(note_id))["is_deleted"] is False


async def test_get_note_returns_the_stored_note(material_id):
    link_id = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        link_id=link_id,
        title="Title",
        content="Content.",
        chapter="Глава 4",
        page=8,
        tags=["a", "b"],
    )
    row = await _note_row(note_id)

    note = await notes_db.get_note(note_id=note_id)

    assert note == notes_db.Note(
        note_id=note_id,
        link_id=link_id,
        material_id=material_id,
        title="Title",
        content="Content.",
        added_at=row["added_at"],
        chapter="Глава 4",
        page=8,
        tags=["a", "b"],
        is_deleted=False,
        note_number=2,
        sort_key=row["sort_key"],
        links_count=0,
    )


async def test_get_note_counts_only_live_notes_linking_to_it(material_id):
    target = await factories.insert_note(material_id=material_id)
    await factories.insert_note(material_id=material_id, link_id=target)
    await factories.insert_note(
        material_id=await factories.insert_material(),
        link_id=target,
    )
    deleted_link = await factories.insert_note(material_id=material_id, link_id=target)
    await notes_db.delete_note(note_id=deleted_link)

    note = await notes_db.get_note(note_id=target)

    assert note.links_count == 2


async def test_get_note_raises_not_found_for_a_missing_id(material_id):
    await factories.insert_note(material_id=material_id)

    with pytest.raises(database.NotFoundException, match=str(MISSING_ID)):
        await notes_db.get_note(note_id=MISSING_ID)


async def test_get_note_raises_not_found_for_a_deleted_note(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=note_id)

    with pytest.raises(database.NotFoundException):
        await notes_db.get_note(note_id=note_id)


async def test_get_note_or_deleted_returns_the_note_whatever_its_state(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    live = await notes_db.get_note_or_deleted(note_id=note_id)
    assert live == await notes_db.get_note(note_id=note_id)

    await notes_db.delete_note(note_id=note_id)

    deleted = await notes_db.get_note_or_deleted(note_id=note_id)
    assert deleted == live.model_copy(update={"is_deleted": True})


async def test_get_note_or_deleted_raises_not_found_for_a_missing_id(material_id):
    await factories.insert_note(material_id=material_id)

    with pytest.raises(database.NotFoundException, match=str(MISSING_ID)):
        await notes_db.get_note_or_deleted(note_id=MISSING_ID)


async def test_note_tags_default_to_an_empty_list(material_id):
    note_id = uuid.uuid4()
    await helpers.execute(
        models.Notes.insert().values(
            note_id=note_id,
            note_number=1,
            material_id=material_id,
            content="No tags.",
            chapter="1",
            page=1,
            sort_key=f"default-tags-{note_id}",
        ),
    )

    assert (await notes_db.get_note(note_id=note_id)).tags == []


async def test_note_tags_reject_sql_null(material_id):
    with pytest.raises(database.DatabaseException, match="not-null constraint"):
        await factories.insert_raw_note(material_id=material_id, tags=sa.null())


async def test_get_notes_returns_live_notes_in_note_number_order(material_id):
    other_material_id = await factories.insert_material()
    first = await factories.insert_note(material_id=material_id, chapter="9", page=9)
    second = await factories.insert_note(material_id=other_material_id)
    deleted = await factories.insert_note(material_id=material_id)
    third = await factories.insert_note(material_id=material_id, chapter="1", page=1)
    await notes_db.delete_note(note_id=deleted)

    notes = await notes_db.get_notes()

    assert [note.note_id for note in notes] == [first, second, third]
    assert [note.note_number for note in notes] == [1, 2, 4]


@pytest.mark.parametrize("as_type", [uuid.UUID, str], ids=["uuid", "str"])
async def test_get_notes_filters_by_material(material_id, as_type):
    other_material_id = await factories.insert_material()
    mine = await factories.insert_note(material_id=material_id)
    await factories.insert_note(material_id=other_material_id)

    notes = await notes_db.get_notes(material_id=as_type(str(material_id)))

    assert [note.note_id for note in notes] == [mine]
    assert notes[0].links_count == 0


async def test_get_notes_of_a_material_without_notes_is_empty(material_id):
    await factories.insert_note(material_id=material_id)

    assert await notes_db.get_notes(material_id=MISSING_ID) == []


async def test_get_notes_on_an_empty_database_is_empty():
    assert await notes_db.get_notes() == []


async def test_get_all_notes_count_groups_live_notes_by_material(material_id):
    other_material_id = await factories.insert_material()
    empty_material_id = await factories.insert_material()
    for _ in range(3):
        await factories.insert_note(material_id=material_id)
    deleted = await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=deleted)
    await factories.insert_note(material_id=other_material_id)

    counts = await notes_db.get_all_notes_count()

    assert counts == {material_id: 3, other_material_id: 1}
    assert empty_material_id not in counts


async def test_notes_count_of_a_material_counts_its_live_notes_only(material_id):
    other_id = await factories.insert_material()
    empty_id = await factories.insert_material()
    await factories.insert_note(material_id=material_id)
    await factories.insert_note(material_id=material_id, page=2)
    deleted_id = await factories.insert_note(material_id=material_id, page=3)
    await factories.set_columns(models.Notes, deleted_id, is_deleted=True)
    await factories.insert_note(material_id=other_id)

    assert await notes_db.get_notes_count(material_id=material_id) == 2
    assert await notes_db.get_notes_count(material_id=other_id) == 1
    assert await notes_db.get_notes_count(material_id=empty_id) == 0


async def test_get_all_notes_count_on_an_empty_database_is_empty():
    assert await notes_db.get_all_notes_count() == {}


async def test_get_material_types_maps_every_material():
    ids = {
        material_type: await factories.insert_material(material_type=material_type)
        for material_type in enums.MaterialTypesEnum
    }

    types = await notes_db.get_material_types()

    assert types == {
        material_id: material_type for material_type, material_id in ids.items()
    }


async def test_get_material_types_on_an_empty_database_is_empty():
    assert await notes_db.get_material_types() == {}


async def test_get_material_titles_maps_every_material():
    first = await factories.insert_material(title="Война и мир")
    second = await factories.insert_material(title="B" * 256)

    assert await notes_db.get_material_titles() == {
        first: "Война и мир",
        second: "B" * 256,
    }


async def test_get_material_titles_on_an_empty_database_is_empty():
    assert await notes_db.get_material_titles() == {}






async def test_get_tags_returns_the_union_of_all_note_tags(material_id):
    await factories.insert_note(material_id=material_id, tags=["a", "b"])
    await factories.insert_note(
        material_id=await factories.insert_material(),
        tags=["b", "тег"],
    )
    await factories.insert_note(material_id=material_id, tags=[])

    assert await notes_db._get_tags() == ["a", "b", "тег"]


CODE_POINT_TAGS = ["ab", "a_b", "a1", "ё", "я"]
CODE_POINT_ORDER = ["a1", "a_b", "ab", "я", "ё"]


async def test_get_tags_sorts_by_code_point(material_id):
    await factories.insert_note(material_id=material_id, tags=CODE_POINT_TAGS)

    assert await notes_db._get_tags() == CODE_POINT_ORDER


async def test_get_tags_on_an_empty_database_is_empty():
    assert await notes_db._get_tags() == []


async def test_get_tags_includes_tags_of_deleted_notes_current_behaviour(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["gone"])
    await notes_db.delete_note(note_id=note_id)

    assert await notes_db._get_tags() == ["gone"]


@pytest.mark.parametrize("as_type", [uuid.UUID, str], ids=["uuid", "str"])
async def test_get_material_tags_orders_by_frequency(material_id, as_type):
    await factories.insert_note(material_id=material_id, tags=["rare", "common", "usual"])
    await factories.insert_note(material_id=material_id, tags=["common", "usual"])
    await factories.insert_note(material_id=material_id, tags=["common"])
    await factories.insert_note(material_id=material_id, tags=[])
    await factories.insert_note(
        material_id=await factories.insert_material(),
        tags=["foreign"],
    )

    tags = await notes_db._get_material_tags(as_type(str(material_id)))

    assert tags == ["common", "usual", "rare"]


async def test_get_material_tags_breaks_frequency_ties_alphabetically(material_id):
    await factories.insert_note(material_id=material_id, tags=["zeta", "alpha", "mid"])
    await factories.insert_note(material_id=material_id, tags=["mid"])

    assert await notes_db._get_material_tags(material_id) == ["mid", "alpha", "zeta"]


async def test_get_material_tags_breaks_frequency_ties_by_code_point(material_id):
    await factories.insert_note(material_id=material_id, tags=CODE_POINT_TAGS)

    assert await notes_db._get_material_tags(material_id) == CODE_POINT_ORDER


async def test_get_material_tags_of_a_material_without_notes_is_empty(material_id):
    await factories.insert_note(material_id=material_id, tags=["tag"])

    assert await notes_db._get_material_tags(MISSING_ID) == []


@pytest.mark.parametrize("no_material", [None, ""], ids=["none", "empty-string"])
async def test_get_sorted_tags_without_a_material_sorts_all_tags(
    material_id,
    no_material,
):
    await factories.insert_note(material_id=material_id, tags=["b", "c"])
    await factories.insert_note(
        material_id=await factories.insert_material(),
        tags=["a", "c"],
    )

    assert await notes_db.get_sorted_tags(material_id=no_material) == ["a", "b", "c"]


async def test_get_sorted_tags_puts_the_material_tags_first(material_id):
    await factories.insert_note(material_id=material_id, tags=["zeta", "mid"])
    await factories.insert_note(material_id=material_id, tags=["zeta"])
    other_material_id = await factories.insert_material()
    await factories.insert_note(
        material_id=other_material_id,
        tags=["alpha", "zeta", "beta"],
    )

    tags = await notes_db.get_sorted_tags(material_id=material_id)

    assert tags == ["zeta", "mid", "alpha", "beta"]


async def test_get_sorted_tags_of_an_unknown_material_sorts_all_tags(material_id):
    await factories.insert_note(material_id=material_id, tags=["b", "a"])

    assert await notes_db.get_sorted_tags(material_id=MISSING_ID) == ["a", "b"]


async def test_get_sorted_tags_on_an_empty_database_is_empty(material_id):
    assert await notes_db.get_sorted_tags(material_id=None) == []
    assert await notes_db.get_sorted_tags(material_id=material_id) == []


async def test_get_possible_links_orders_by_shared_tags(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a", "b", "c"])
    one_shared = await factories.insert_note(material_id=material_id, tags=["a", "x"])
    three_shared = await factories.insert_note(
        material_id=await factories.insert_material(),
        tags=["a", "b", "c", "y"],
    )
    two_shared = await factories.insert_note(material_id=material_id, tags=["c", "b"])
    await factories.insert_note(material_id=material_id, tags=["x", "y"])
    await factories.insert_note(material_id=material_id, tags=[])
    deleted = await factories.insert_note(material_id=material_id, tags=["a", "b", "c"])
    await notes_db.delete_note(note_id=deleted)

    links = await notes_db.get_possible_links({"a", "b", "c"}, exclude_ids=[note_id], limit=20)

    assert [link.note_id for link in links] == [three_shared, two_shared, one_shared]
    assert [link.links_count for link in links] == [0, 0, 0]


async def test_get_possible_links_matches_the_passed_tags(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["stored"])
    await factories.insert_note(material_id=material_id, tags=["stored"])
    match = await factories.insert_note(material_id=material_id, tags=["passed"])

    links = await notes_db.get_possible_links({"passed"}, exclude_ids=[note_id], limit=20)

    assert [link.note_id for link in links] == [match]


async def test_get_possible_links_without_tags_is_empty(material_id):
    note_id = await factories.insert_raw_note(material_id=material_id, tags=[])
    await factories.insert_note(material_id=material_id, tags=["a"])

    assert await notes_db.get_possible_links(set(), exclude_ids=[note_id], limit=20) == []


async def test_get_possible_links_excludes_the_note_itself(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a"])
    other = await factories.insert_note(material_id=material_id, tags=["a"])

    links = await notes_db.get_possible_links({"a"}, exclude_ids=[note_id], limit=20)

    assert [link.note_id for link in links] == [other]


async def test_get_possible_links_keeps_the_most_shared_up_to_the_limit(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a", "b", "c"])
    await factories.insert_note(material_id=material_id, tags=["a"])
    three_shared = await factories.insert_note(material_id=material_id, tags=["a", "b", "c"])
    two_shared = await factories.insert_note(material_id=material_id, tags=["b", "c"])

    links = await notes_db.get_possible_links({"a", "b", "c"}, exclude_ids=[note_id], limit=2)

    assert [link.note_id for link in links] == [three_shared, two_shared]


async def test_get_possible_links_breaks_ties_by_the_note_number(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a"])
    first = await factories.insert_note(material_id=material_id, tags=["a"])
    second = await factories.insert_note(material_id=material_id, tags=["a"])
    third = await factories.insert_note(material_id=material_id, tags=["a"])

    links = await notes_db.get_possible_links({"a"}, exclude_ids=[note_id], limit=20)

    assert [link.note_id for link in links] == [first, second, third]


async def test_get_possible_links_lists_a_note_once(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a", "b"])
    other = await factories.insert_note(material_id=material_id, tags=["a", "b"])

    links = await notes_db.get_possible_links({"a", "b"}, exclude_ids=[note_id], limit=20)

    assert [link.note_id for link in links] == [other]


async def test_get_possible_links_leave_out_every_excluded_note(material_id):
    note_id = await factories.insert_note(material_id=material_id, tags=["a"])
    linked = await factories.insert_note(material_id=material_id, tags=["a"])
    other = await factories.insert_note(material_id=material_id, tags=["a"])

    links = await notes_db.get_possible_links({"a"}, exclude_ids=[note_id, linked], limit=20)

    assert [link.note_id for link in links] == [other]


async def test_get_possible_links_cannot_be_injected_through_the_note_id(material_id):
    await factories.insert_note(material_id=material_id, tags=["a"])
    await factories.insert_note(material_id=material_id, tags=["b"])

    with pytest.raises(database.DatabaseException, match="invalid UUID"):
        await notes_db.get_possible_links({"a"}, exclude_ids=["x' OR '1'='1"], limit=20)  # type: ignore[arg-type]


@pytest.fixture
async def linked_notes(material_id) -> dict[str, uuid.UUID]:
    """root <- child <- grandchild inside one material, foreign -> root from another one."""
    other_material_id = await factories.insert_material()
    root = await factories.insert_note(
        material_id=material_id,
        content="Root &lt;note&gt;.",
    )
    child = await factories.insert_note(material_id=material_id, link_id=root)
    grandchild = await factories.insert_note(material_id=material_id, link_id=child)
    foreign = await factories.insert_note(material_id=other_material_id, link_id=root)
    lonely = await factories.insert_note(material_id=material_id)
    return {
        "root": root,
        "child": child,
        "grandchild": grandchild,
        "foreign": foreign,
        "lonely": lonely,
    }


async def _notes_by_id() -> dict[uuid.UUID, notes_db.Note]:
    return {note.note_id: note for note in await notes_db.get_notes()}


def _edges(graph, names: dict[str, uuid.UUID]) -> set[tuple[str, str]]:
    by_id = {note_id: name for name, note_id in names.items()}
    return {(by_id[source], by_id[target]) for source, target in graph.edges}


@pytest.mark.parametrize("start", ["root", "child", "grandchild", "foreign"])
async def test_link_notes_collects_the_whole_linked_group_from_any_note(
    linked_notes,
    start,
):
    notes = await _notes_by_id()

    graph = notes_db.link_notes(
        note_id=linked_notes[start],
        notes=notes,
    )

    assert set(graph.nodes) == {
        linked_notes[name] for name in ("root", "child", "grandchild", "foreign")
    }
    assert _edges(graph, linked_notes) == {
        ("child", "root"),
        ("grandchild", "child"),
        ("foreign", "root"),
    }
    focus = [note_id for note_id, attrs in graph.nodes.items() if attrs["is_focus"]]
    assert focus == [linked_notes[start]]


async def test_link_notes_of_a_note_without_links_is_a_single_node(
    linked_notes,
    material_id,
):
    notes = await _notes_by_id()

    graph = notes_db.link_notes(
        note_id=linked_notes["lonely"],
        notes=notes,
    )

    assert dict(graph.nodes) == {
        linked_notes["lonely"]: {
            "material_id": material_id,
            "label": "Note content....",
            "content": "Note content.",
            "note_number": 5,
            "links_count": 0,
            "is_focus": True,
            "is_other_material": False,
        },
    }
    assert list(graph.edges) == []


async def test_link_all_notes_links_every_note_read_from_the_database(linked_notes):
    notes = await notes_db.get_notes()

    graph = notes_db.link_all_notes(notes)

    assert set(graph.nodes) == set(linked_notes.values())
    assert _edges(graph, linked_notes) == {
        ("child", "root"),
        ("grandchild", "child"),
        ("foreign", "root"),
    }
    assert graph.nodes[linked_notes["root"]]["label"] == "Root <note>...."


async def test_link_all_notes_of_an_empty_database_is_an_empty_graph():
    graph = notes_db.link_all_notes(await notes_db.get_notes())

    assert (len(graph.nodes), len(graph.edges)) == (0, 0)


async def test_create_material_graph_marks_notes_of_other_materials(
    linked_notes,
    material_id,
):
    notes = await _notes_by_id()
    material_notes = {
        note.note_id for note in notes.values() if note.material_id == material_id
    }

    graph = notes_db.create_material_graph(
        material_id=material_id,
        material_notes=material_notes,
        notes=notes,
    )

    assert set(graph.nodes) == set(linked_notes.values())
    marks = {
        name: graph.nodes[note_id]["is_other_material"]
        for name, note_id in linked_notes.items()
    }
    assert marks == {
        "root": False,
        "child": False,
        "grandchild": False,
        "foreign": True,
        "lonely": False,
    }


async def test_create_material_graph_of_a_material_without_notes_is_empty(
    linked_notes, material_id
):
    graph = notes_db.create_material_graph(
        material_id=material_id,
        material_notes=set(),
        notes=await _notes_by_id(),
    )

    assert (len(graph.nodes), len(graph.edges)) == (0, 0)


async def test_notes_graph_holds_every_stored_note(linked_notes, material_id):
    titles = await notes_db.get_material_titles()
    links_graph = notes_db.link_all_notes(await notes_db.get_notes())

    graph = notes_db.to_notes_graph(links_graph, titles=titles)

    assert {node.note_id for node in graph.nodes} == set(linked_notes.values())
    assert {node.material_title for node in graph.nodes} == set(titles.values())
    root = next(node for node in graph.nodes if node.note_id == linked_notes["root"])
    assert (root.content, root.label) == ("Root &lt;note&gt;.", "Root <note>....")


async def test_stored_note_renders_its_derived_fields(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        link_id=target,
        content="**a** &lt; b",
        chapter="Глава 12",
        tags=["longer_tag", "tag"],
    )

    note = await notes_db.get_note(note_id=note_id)

    assert note.info == (
        f"ID: {note_id}\nNumber: 2\nMaterial ID: {material_id}\n\n**a** &lt; b"
    )
    assert note.chapter_int == 12
    assert (note.tags, note.link_id) == (["longer_tag", "tag"], target)


# is_link_cyclic, count_links_to


async def _set_link(note_id: uuid.UUID, link_id: uuid.UUID | None) -> None:
    stmt = (
        models.Notes.update()
        .values(link_id=link_id)
        .where(models.Notes.c.note_id == note_id)
    )
    async with database.session() as ses:
        await ses.execute(stmt)


async def _chain(material_id: uuid.UUID, length: int) -> list[uuid.UUID]:
    """Notes n0 <- n1 <- ... <- n(length-1): every note links to the previous one."""
    note_ids = [await factories.insert_note(material_id=material_id)]
    for _ in range(length - 1):
        note_ids.append(
            await factories.insert_note(material_id=material_id, link_id=note_ids[-1])
        )
    return note_ids


async def test_is_link_cyclic_for_a_self_link(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    assert await notes_db.is_link_cyclic(note_id=note_id, link_id=note_id) is True


@pytest.mark.parametrize(
    "length", [2, 3, 4], ids=["cycle-of-2", "cycle-of-3", "cycle-of-4"]
)
async def test_is_link_cyclic_when_the_target_leads_back(material_id, length):
    note_ids = await _chain(material_id, length)

    # the first note of the chain would link to the last one, which leads back to it
    assert (
        await notes_db.is_link_cyclic(note_id=note_ids[0], link_id=note_ids[-1]) is True
    )


async def test_is_link_cyclic_is_false_for_a_chain_without_the_note(material_id):
    note_ids = await _chain(material_id, 3)
    other = await factories.insert_note(material_id=material_id)

    assert await notes_db.is_link_cyclic(note_id=other, link_id=note_ids[-1]) is False


async def test_is_link_cyclic_is_false_for_a_target_without_a_link(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    target = await factories.insert_note(material_id=material_id)

    assert await notes_db.is_link_cyclic(note_id=note_id, link_id=target) is False


async def test_is_link_cyclic_is_false_for_an_unknown_target(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    assert await notes_db.is_link_cyclic(note_id=note_id, link_id=uuid.uuid4()) is False


async def test_is_link_cyclic_terminates_on_a_cycle_already_in_the_data(material_id):
    first, second = await _chain(material_id, 2)
    await _set_link(first, second)
    other = await factories.insert_note(material_id=material_id)

    assert await notes_db.is_link_cyclic(note_id=other, link_id=first) is False


async def test_is_link_cyclic_follows_deleted_notes(material_id):
    first, second, third = await _chain(material_id, 3)
    await notes_db.delete_note(note_id=second)

    assert await notes_db.is_link_cyclic(note_id=first, link_id=third) is True


async def test_count_links_to_counts_only_live_linking_notes(material_id):
    target = await factories.insert_note(material_id=material_id)
    await factories.insert_note(material_id=material_id, link_id=target)
    deleted = await factories.insert_note(material_id=material_id, link_id=target)
    await factories.insert_note(material_id=material_id, link_id=target)
    await factories.insert_note(material_id=material_id)
    await notes_db.delete_note(note_id=deleted)

    assert await notes_db.count_links_to(note_id=target) == 2


async def test_count_links_to_a_note_without_links_is_zero(material_id):
    target = await factories.insert_note(material_id=material_id)

    assert await notes_db.count_links_to(note_id=target) == 0


async def _links_count(*note_ids: uuid.UUID) -> list[int]:
    return [(await _note_row(note_id))["links_count"] for note_id in note_ids]


async def _update(note_id: uuid.UUID, material_id: uuid.UUID, **fields) -> None:
    values = {
        "link_id": None,
        "title": None,
        "content": "Content.",
        "page": 1,
        "chapter": "1",
        "tags": [],
        **fields,
    }
    await notes_db.update_note(note_id=note_id, material_id=material_id, **values)


async def test_links_count_of_a_new_note_is_zero(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    assert await _links_count(note_id) == [0]


async def test_insert_note_with_a_link_counts_it_in_the_target(material_id):
    target = await factories.insert_note(material_id=material_id)
    other = await factories.insert_note(material_id=material_id)

    linker = await factories.insert_note(material_id=material_id, link_id=target)
    await factories.insert_note(material_id=material_id, link_id=target)

    assert await _links_count(target, other, linker) == [2, 0, 0]


async def test_insert_note_linked_to_a_missing_note_is_not_stored(material_id):
    with pytest.raises(database.NotFoundException):
        await factories.insert_note(material_id=material_id, link_id=uuid.uuid4())

    assert await factories.count_rows(models.Notes) == 0


async def test_update_note_linked_to_a_missing_note_changes_nothing(material_id):
    old = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=old)
    before = await _note_row(note_id)

    with pytest.raises(database.NotFoundException):
        await _update(note_id, material_id, link_id=uuid.uuid4(), content="New.")

    assert await _note_row(note_id) == before
    assert await _links_count(old) == [1]


async def test_update_of_a_missing_note_moves_no_count(material_id):
    target = await factories.insert_note(material_id=material_id)

    with pytest.raises(database.NotFoundException):
        await _update(uuid.uuid4(), material_id, link_id=target)

    assert await _links_count(target) == [0]


async def test_crossed_relinks_do_not_deadlock(material_id):
    first, second = [
        await factories.insert_note(material_id=material_id) for _ in range(2)
    ]
    to_first = await factories.insert_note(material_id=material_id, link_id=first)
    to_second = await factories.insert_note(material_id=material_id, link_id=second)

    for _ in range(10):
        await asyncio.gather(
            _update(to_first, material_id, link_id=second),
            _update(to_second, material_id, link_id=first),
        )
        to_first, to_second = to_second, to_first

    assert await _links_count(first, second) == [1, 1]


async def test_update_note_moves_the_link_from_one_target_to_another(material_id):
    old, new = [await factories.insert_note(material_id=material_id) for _ in range(2)]
    note_id = await factories.insert_note(material_id=material_id, link_id=old)

    await _update(note_id, material_id, link_id=new)

    assert await _links_count(old, new) == [0, 1]


async def test_update_note_that_sets_a_link_counts_it(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id)

    await _update(note_id, material_id, link_id=target)

    assert await _links_count(target) == [1]


async def test_update_note_that_drops_the_link_uncounts_it(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=target)

    await _update(note_id, material_id, link_id=None)

    assert await _links_count(target) == [0]


async def test_update_note_that_keeps_the_link_keeps_the_count(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=target)

    await _update(note_id, material_id, link_id=target, content="New.")

    assert await _links_count(target) == [1]


async def test_update_note_from_a_missing_target_to_a_real_one(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_raw_note(material_id=material_id, link_id=uuid.uuid4())

    await _update(note_id, material_id, link_id=target)

    assert await _links_count(target) == [1]


async def test_update_note_of_a_deleted_note_does_not_move_the_counts(material_id):
    old, new = [await factories.insert_note(material_id=material_id) for _ in range(2)]
    note_id = await factories.insert_note(material_id=material_id, link_id=old)
    await notes_db.delete_note(note_id=note_id)

    await _update(note_id, material_id, link_id=new)

    assert await _links_count(old, new) == [0, 0]

    await notes_db.restore_note(note_id=note_id)

    assert await _links_count(old, new) == [0, 1]


async def test_update_note_does_not_overwrite_the_links_count_of_the_note(material_id):
    note_id = await factories.insert_note(material_id=material_id)
    await factories.insert_note(material_id=material_id, link_id=note_id)

    await _update(note_id, material_id, content="New.")

    assert await _links_count(note_id) == [1]


async def test_update_note_returns_nothing(material_id):
    note_id = await factories.insert_note(material_id=material_id)

    assert await notes_db.update_note(
        note_id=note_id,
        material_id=material_id,
        link_id=None,
        title=None,
        content="Content.",
        page=1,
        chapter="1",
        tags=[],
    ) is None


@pytest.mark.parametrize(
    ("change", "is_deleted"),
    [(notes_db.delete_note, True), (notes_db.restore_note, False)],
    ids=["delete", "restore"],
)
async def test_delete_and_restore_return_the_changed_note(material_id, change, is_deleted):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(
        material_id=material_id,
        link_id=target,
        title="Title",
        tags=["a"],
    )
    await factories.insert_note(material_id=material_id, link_id=note_id)
    await factories.set_columns(models.Notes, note_id, is_deleted=not is_deleted)

    note = await change(note_id=note_id)

    row = await _note_row(note_id)
    assert type(note) is notes_db.Note
    assert note.model_dump() == {key: row[key] for key in notes_db.Note.model_fields}
    assert (note.is_deleted, note.link_id, note.links_count) == (is_deleted, target, 1)


async def test_delete_and_restore_move_the_count_of_the_target_once(material_id):
    target = await factories.insert_note(material_id=material_id)
    note_id = await factories.insert_note(material_id=material_id, link_id=target)

    await notes_db.delete_note(note_id=note_id)
    await notes_db.delete_note(note_id=note_id)
    assert await _links_count(target) == [0]

    await notes_db.restore_note(note_id=note_id)
    await notes_db.restore_note(note_id=note_id)
    assert await _links_count(target) == [1]


async def test_delete_note_whose_target_is_gone_still_deletes_it(material_id):
    note_id = await factories.insert_raw_note(material_id=material_id, link_id=uuid.uuid4())

    note = await notes_db.delete_note(note_id=note_id)

    assert note.is_deleted is True
    assert (await _note_row(note_id))["is_deleted"] is True


async def test_concurrent_links_to_a_note_are_all_counted(material_id):
    target = await factories.insert_note(material_id=material_id)

    await asyncio.gather(
        *(
            factories.insert_note(material_id=material_id, link_id=target, page=page)
            for page in range(10)
        ),
    )

    assert await _links_count(target) == [10]


async def test_links_count_equals_the_count_of_live_links(material_id):
    target = await factories.insert_note(material_id=material_id)
    kept = await factories.insert_note(material_id=material_id, link_id=target)
    deleted = await factories.insert_note(material_id=material_id, link_id=target)
    moved = await factories.insert_note(material_id=material_id, link_id=target)
    await notes_db.delete_note(note_id=deleted)
    await _update(moved, material_id, link_id=kept)

    assert await _links_count(target, kept) == [
        await notes_db.count_links_to(note_id=target),
        await notes_db.count_links_to(note_id=kept),
    ]
    assert await _links_count(target, kept) == [1, 1]


async def test_locked_notes_are_the_found_not_deleted_ones(material_id):
    target = await factories.insert_note(material_id=material_id, tags=["a"])
    deleted = await factories.insert_note(material_id=material_id, link_id=target)
    await factories.insert_note(material_id=material_id, link_id=target)
    await notes_db.delete_note(note_id=deleted)

    async with notes_db.locked_notes({target, deleted, uuid.uuid4()}) as notes:
        pass

    row = await _note_row(target)
    assert [note.model_dump() for note in notes] == [
        {key: row[key] for key in notes_db.Note.model_fields},
    ]
    assert notes[0].links_count == 1


async def test_locked_notes_without_ids_are_empty(material_id):
    await factories.insert_note(material_id=material_id)

    async with notes_db.locked_notes(set()) as notes:
        assert notes == []


async def test_locked_notes_are_read_on_the_connection_of_the_lock(material_id, mocker):
    note_id = await factories.insert_note(material_id=material_id)
    connection = mocker.spy(database, "connection")
    mocker.patch.object(database, "session", side_effect=AssertionError("a session"))

    async with notes_db.locked_notes({note_id}) as notes:
        assert [note.note_id for note in notes] == [note_id]

    assert connection.call_count == 1


async def test_locked_notes_wait_for_the_holder_and_read_what_it_left(material_id):
    note_id = await factories.insert_note(material_id=material_id, content="Old.")
    is_held = asyncio.Event()

    async def _hold_and_change() -> None:
        async with notes_db.locked_notes({note_id}):
            is_held.set()
            await asyncio.sleep(0.2)
            await factories.set_columns(models.Notes, note_id, content="New.")

    holder = asyncio.create_task(_hold_and_change())
    await is_held.wait()

    # a snapshot taken before the wait would still hold the old content
    async with notes_db.locked_notes({note_id}) as notes:
        assert [note.content for note in notes] == ["New."]
    await holder


async def test_locked_notes_wait_for_the_holder_over_the_statement_timeout(
    material_id,
    monkeypatch,
):
    note_id = await factories.insert_note(material_id=material_id)
    monkeypatch.setattr(database.settings, "DB_STATEMENT_TIMEOUT", 1)
    engine = database.create_engine(database.settings.DB_URI)
    monkeypatch.setattr(database, "engine", engine)
    is_held = asyncio.Event()

    async def _hold() -> None:
        async with notes_db.locked_notes({note_id}):
            is_held.set()
            await asyncio.sleep(1.3)

    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(_hold())
            await is_held.wait()
            async with notes_db.locked_notes({note_id}) as notes:
                assert [note.note_id for note in notes] == [note_id]
        # the setting ends with the transaction
        assert await helpers.scalar("SHOW statement_timeout") == "1s"
    finally:
        await engine.dispose()


async def test_search_reconcile_lock_is_taken_by_one_holder_at_a_time():
    async with notes_db.search_reconcile_lock() as is_locked:
        async with notes_db.search_reconcile_lock() as is_locked_again:
            assert (is_locked, is_locked_again) == (True, False)

    async with notes_db.search_reconcile_lock() as is_released:
        assert is_released is True


async def test_counter_transactions_do_not_change_the_level_of_later_sessions(
    material_id,
):
    await factories.insert_note(material_id=material_id)
    async with notes_db.search_reconcile_lock():
        pass

    async with database.session() as ses:
        level = await ses.scalar(sa.text("SHOW transaction_isolation"))

    assert level == "repeatable read"


async def test_session_at_an_isolation_level_runs_at_it():
    async with database.session(
        isolation_level=database.IsolationLevel.READ_COMMITTED,
    ) as ses:
        level = await ses.scalar(sa.text("SHOW transaction_isolation"))

    assert level == "read committed"
