import datetime
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
import sqlalchemy.sql as sa

from tests.integration import factories, helpers, helpers_materials as h
from tracker.common import database, sort_keys
from tracker.common.pagination import Order, PageParams
from tracker.materials import db
from tracker.models import enums, models
from tracker.reading_log import db as logs_db


BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article
LECTURE = enums.MaterialTypesEnum.lecture
FIXED_ID = "018e4a6c-0000-7000-8000-00000000abcd"
LINK = "https://habr.com/ru/articles/1/"
TRIPLE = {"title": "Same title", "authors": "Same author", "material_type": BOOK}


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> h.Clock:
    return h.freeze_clock(monkeypatch)


@pytest.fixture
def sql_today(clock: h.Clock) -> datetime.date:
    """The date the repeat queue SQL compares with: the frozen UTC date of the app."""
    return clock.utc_today()


def seconds_after_now(seconds: int) -> datetime.datetime:
    return helpers.NOW + datetime.timedelta(seconds=seconds)


def expected_material(material_id: UUID, *, added_at: datetime.datetime, **values: Any):
    return db.Material(
        **{
            "material_id": material_id,
            "title": f"Material at {added_at.isoformat()}",
            "authors": "Author",
            "pages": 100,
            "material_type": BOOK,
            "tags": [],
            "link": None,
            "added_at": added_at,
            "is_outlined": False,
            "started_at": None,
            "completed_at": None,
            "sort_key": sort_keys.material_sort_key(
                added_at=added_at, material_id=material_id
            ),
        }
        | values,
    )


# insert_material


async def test_insert_material_stores_every_column(mocker):
    mocker.patch.object(models, "generate_id", return_value=FIXED_ID)

    material_id = await db.insert_material(
        title="Clean Code",
        authors="Robert Martin",
        pages=464,
        material_type=BOOK,
        tags=["craft", "programming"],
        link="https://example.com/clean-code",
    )

    assert material_id == UUID(FIXED_ID)
    assert await factories.fetch_row(models.Materials, material_id) == {
        "material_id": UUID(FIXED_ID),
        "title": "Clean Code",
        "authors": "Robert Martin",
        "pages": 464,
        "material_type": "book",
        "tags": ["craft", "programming"],
        "link": "https://example.com/clean-code",
        "added_at": helpers.NOW,
        "is_outlined": False,
        "started_at": None,
        "completed_at": None,
        "sort_key": f"2024-03-15T12:30:45.123456$${FIXED_ID}",
    }


async def test_insert_material_sort_key_matches_the_generator(clock):
    material_id = await h.queued(clock)

    row = await factories.fetch_row(models.Materials, material_id)

    assert row["sort_key"] == sort_keys.material_sort_key(
        added_at=row["added_at"],
        material_id=material_id,
    )


async def test_insert_material_stores_empty_tags_and_none_link(clock):
    material_id = await h.queued(clock, tags=[], link=None)

    row = await factories.fetch_row(models.Materials, material_id)

    assert row["tags"] == []
    assert row["link"] is None


@pytest.mark.parametrize("material_type", list(enums.MaterialTypesEnum))
async def test_insert_material_stores_every_material_type(clock, material_type):
    material_id = await h.queued(clock, material_type=material_type)

    material = await db.get_material(material_id=material_id)

    assert material.material_type is material_type


async def test_insert_material_rejects_a_link_another_material_has(clock):
    await h.queued(clock, title="First", link=LINK)

    with pytest.raises(database.AlreadyExistsException):
        await h.queued(clock, title="Second", link=LINK)

    assert await factories.count_rows(models.Materials) == 1


async def test_insert_material_rejects_the_same_type_authors_and_title_without_a_link(clock):
    await h.queued(clock, **TRIPLE)

    with pytest.raises(database.AlreadyExistsException):
        await h.queued(clock, **TRIPLE)

    assert await factories.count_rows(models.Materials) == 1


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({}, {"authors": "Another author"}),
        ({}, {"material_type": ARTICLE}),
        ({"link": LINK}, {"link": f"{LINK}?another"}),
        ({"link": LINK}, {}),
    ],
    ids=["other-authors", "other-type", "other-link", "linked-and-linkless"],
)
async def test_insert_material_allows_the_same_title(clock, first, second):
    first_id = await h.queued(clock, **TRIPLE | first)
    second_id = await h.queued(clock, **TRIPLE | second)

    assert await db.get_titles() == {first_id: "Same title", second_id: "Same title"}


async def test_get_titles_of_the_given_materials(clock):
    first = await h.queued(clock, title="First")
    await h.queued(clock, title="Second")
    third = await h.queued(clock, title="Third")

    titles = await db.get_titles(material_ids=[third, first, h.MISSING_ID])

    assert titles == {first: "First", third: "Third"}


async def test_get_titles_of_no_materials_is_empty(clock):
    await h.queued(clock, title="First")

    assert await db.get_titles(material_ids=[]) == {}


async def test_insert_material_stores_cyrillic_values_at_max_length(clock):
    title = "Ж" * 256
    authors = "Ё" * 256
    tags = ["я" * 256]
    link = "https://пример.рф/" + "ы" * (2048 - 18)

    material_id = await h.queued(
        clock,
        title=title,
        authors=authors,
        tags=tags,
        link=link,
        pages=2**31 - 1,
    )

    row = await factories.fetch_row(models.Materials, material_id)
    assert (row["title"], row["authors"], row["tags"], row["link"], row["pages"]) == (
        title,
        authors,
        tags,
        link,
        2**31 - 1,
    )


@pytest.mark.parametrize(
    "values",
    [
        {"title": "t" * 257},
        {"authors": "a" * 257},
        {"link": "l" * 2049},
        {"pages": 2**31},
    ],
    ids=["title", "authors", "link", "pages"],
)
async def test_insert_material_rejects_a_value_one_past_the_limit(clock, values):
    with pytest.raises(database.DatabaseException):
        await h.queued(clock, **values)

    assert await factories.count_rows(models.Materials) == 0


# get_material, get_material, get_materials


async def test_get_material_returns_the_inserted_material(clock):
    material_id = await h.queued(
        clock,
        title="Чистый код",
        authors="Роберт Мартин",
        pages=464,
        material_type=LECTURE,
        tags=["код", "практика"],
        link="https://example.com",
    )
    expected = expected_material(
        material_id,
        added_at=seconds_after_now(1),
        title="Чистый код",
        authors="Роберт Мартин",
        pages=464,
        material_type=LECTURE,
        tags=["код", "практика"],
        link="https://example.com",
    )

    assert await db.get_material(material_id=material_id) == expected


async def test_get_material_returns_strings_as_stored(clock):
    material_id = await h.queued(clock, title="  Padded  ", authors=" A ")

    material = await db.get_material(material_id=material_id)

    assert (material.title, material.authors) == ("  Padded  ", " A ")


async def test_get_material_raises_not_found_when_missing(clock):
    await h.queued(clock)

    with pytest.raises(database.NotFoundException, match=str(h.MISSING_ID)):
        await db.get_material(material_id=h.MISSING_ID)


async def test_get_materials_returns_materials_in_every_state(clock):
    queued_id = await h.queued(clock)
    reading_id = await h.reading(clock, started=helpers.day(-5))
    completed_id = await h.completed(clock, started=helpers.day(-5), finished=helpers.day(-2))

    materials = await db.get_materials()

    assert sorted(materials, key=lambda m: m.added_at) == [
        expected_material(queued_id, added_at=seconds_after_now(1)),
        expected_material(
            reading_id,
            added_at=seconds_after_now(2),
            started_at=helpers.at(helpers.day(-5)),
        ),
        expected_material(
            completed_id,
            added_at=seconds_after_now(3),
            started_at=helpers.at(helpers.day(-5)),
            completed_at=helpers.at(helpers.day(-2)),
        ),
    ]


async def test_listings_are_empty_on_an_empty_database():
    assert await db.get_materials() == []
    assert await db.get_reading_materials() == []
    assert await db._get_completed_materials() == []
    assert await db.get_last_material_started() is None
    assert await db.get_material_tags() == []
    assert await db.get_authors() == []
    assert await db.get_titles() == {}
    assert await db.get_read_material_titles() == {}
    assert await db.get_reading_material_titles() == {}
    assert await db.list_material_titles_with_cards() == {}


async def test_aggregates_are_empty_on_an_empty_database():
    assert await db.get_means() == {}
    assert await db.get_repeats_analytics() == {}
    assert await db.list_reading_progress() == []
    assert await db._get_materials_statistics([]) == []


# get_queue_page, get_reading_materials, _get_completed_materials


async def test_queue_holds_only_queued_materials_in_insertion_order(clock):
    first = await h.queued(clock)
    await h.reading(clock, started=helpers.day(-5))
    await h.completed(clock, started=helpers.day(-5), finished=helpers.day(-2))
    second = await h.queued(clock)

    page = await db.get_queue_page(
        today=helpers.TODAY, params=PageParams(order=Order.ASC)
    )

    assert [as_material(item) for item in page.items] == [
        expected_material(first, added_at=seconds_after_now(1)),
        expected_material(second, added_at=seconds_after_now(4)),
    ]


async def test_started_material_leaves_the_queue(clock):
    material_id = await h.queued(clock)

    await db.start_material(material_id=material_id)

    page = await db.get_queue_page(today=helpers.TODAY, params=PageParams())
    assert page.items == []


async def test_reading_materials_are_only_started_and_not_completed(clock):
    await h.queued(clock)
    reading_id = await h.reading(clock, started=helpers.day(-5))
    await h.completed(clock, started=helpers.day(-5), finished=helpers.day(-2))

    assert await db.get_reading_materials() == [
        expected_material(
            reading_id,
            added_at=seconds_after_now(2),
            started_at=helpers.at(helpers.day(-5)),
        ),
    ]


async def test_reading_materials_go_from_the_most_recently_read(clock):
    read_long_ago = await h.reading(clock, started=helpers.day(-9))
    read_yesterday = await h.reading(clock, started=helpers.day(-9))
    never_read = await h.reading(clock, started=helpers.day(-9))
    await logs_db.insert_log_record(material_id=read_long_ago, count=1, date=helpers.day(-5))
    await logs_db.insert_log_record(material_id=read_long_ago, count=1, date=helpers.day(-8))
    await logs_db.insert_log_record(material_id=read_yesterday, count=1, date=helpers.day(-1))

    materials = await db.get_reading_materials()

    # DESC puts NULLs first in PostgreSQL: a material without logs leads the list
    assert [m.material_id for m in materials] == [
        never_read,
        read_yesterday,
        read_long_ago,
    ]


async def test_completed_materials_go_from_the_earliest_completion(clock):
    late = await h.completed(clock, started=helpers.day(-9), finished=helpers.day(-1))
    early = await h.completed(clock, started=helpers.day(-9), finished=helpers.day(-7))
    await h.reading(clock, started=helpers.day(-9))
    await h.queued(clock)

    materials = await db._get_completed_materials()

    assert materials == [
        expected_material(
            early,
            added_at=seconds_after_now(2),
            started_at=helpers.at(helpers.day(-9)),
            completed_at=helpers.at(helpers.day(-7)),
        ),
        expected_material(
            late,
            added_at=seconds_after_now(1),
            started_at=helpers.at(helpers.day(-9)),
            completed_at=helpers.at(helpers.day(-1)),
        ),
    ]


@pytest.fixture
async def completed_set(clock: h.Clock) -> dict[str, UUID]:
    """Completed materials differing in type, outline flag and tags; completed in dict order."""
    ids = {
        "book_plain": await h.completed(
            clock,
            started=helpers.day(-20),
            finished=helpers.day(-9),
            tags=["history", "science"],
        ),
        "book_outlined": await h.completed(
            clock,
            started=helpers.day(-20),
            finished=helpers.day(-8),
            tags=["history"],
        ),
        "article_plain": await h.completed(
            clock,
            started=helpers.day(-20),
            finished=helpers.day(-7),
            material_type=ARTICLE,
            tags=["science"],
        ),
        "article_outlined": await h.completed(
            clock,
            started=helpers.day(-20),
            finished=helpers.day(-6),
            material_type=ARTICLE,
            tags=[],
        ),
    }
    await db.outline_material(material_id=ids["book_outlined"])
    await db.outline_material(material_id=ids["article_outlined"])
    await h.reading(clock, started=helpers.day(-20), tags=["history", "science"])
    return ids


COMPLETED_FILTERS = [
    pytest.param(
        {},
        ["book_plain", "book_outlined", "article_plain", "article_outlined"],
        id="no filters",
    ),
    pytest.param(
        {"material_type": BOOK}, ["book_plain", "book_outlined"], id="type book"
    ),
    pytest.param(
        {"material_type": ARTICLE},
        ["article_plain", "article_outlined"],
        id="type article",
    ),
    pytest.param({"material_type": LECTURE}, [], id="type without materials"),
    pytest.param(
        {"is_outlined": True},
        ["book_outlined", "article_outlined"],
        id="outlined",
    ),
    pytest.param(
        {"is_outlined": False}, ["book_plain", "article_plain"], id="not outlined"
    ),
    pytest.param(
        {"is_outlined": None},
        ["book_plain", "book_outlined", "article_plain", "article_outlined"],
        id="outlined not set",
    ),
    pytest.param({"tags": {"history"}}, ["book_plain", "book_outlined"], id="one tag"),
    pytest.param(
        {"tags": {"science"}}, ["book_plain", "article_plain"], id="another tag"
    ),
    pytest.param(
        {"tags": {"science", "history"}}, ["book_plain"], id="all tags required"
    ),
    pytest.param({"tags": {"missing"}}, [], id="unknown tag"),
    pytest.param({"tags": {"hist"}}, [], id="tag prefix does not match"),
    pytest.param(
        {"tags": set()},
        ["book_plain", "book_outlined", "article_plain", "article_outlined"],
        id="empty tags",
    ),
    pytest.param(
        {"material_type": BOOK, "is_outlined": True, "tags": {"history"}},
        ["book_outlined"],
        id="all filters",
    ),
    pytest.param(
        {"material_type": ARTICLE, "is_outlined": True, "tags": {"science"}},
        [],
        id="all filters without a match",
    ),
]


@pytest.mark.parametrize(("filters", "expected"), COMPLETED_FILTERS)
async def test_completed_materials_filters(completed_set, filters, expected):
    materials = await db._get_completed_materials(**filters)

    assert [m.material_id for m in materials] == [
        completed_set[name] for name in expected
    ]


@pytest.mark.parametrize(("filters", "expected"), COMPLETED_FILTERS)
async def test_completed_statistics_page_filters(completed_set, filters, expected):
    page = await db.completed_statistics_page(
        **filters,
        params=PageParams(order=Order.ASC),
    )

    assert [stat.material.material_id for stat in page.items] == [
        completed_set[name] for name in expected
    ]
    assert page.total_count == len(expected)
    assert page.next_token is None


async def test_every_listed_material_tag_finds_its_material(clock):
    material_id = await h.completed(
        clock,
        started=helpers.day(-5),
        finished=helpers.day(-1),
        tags=["history", "science"],
    )

    listed_tags = await db.get_material_tags()
    found = {
        tag: [m.material_id for m in await db._get_completed_materials(tags={tag})]
        for tag in listed_tags
    }

    assert found == {"history": [material_id], "science": [material_id]}


# update_material


async def test_update_material_changes_only_the_given_columns(clock):
    material_id = await h.reading(clock, started=helpers.day(-3), tags=["old"], link="https://old")
    before = await factories.fetch_row(models.Materials, material_id)

    await db.update_material(
        material_id=material_id,
        title="Новое название",
        authors="Новый автор",
        pages=7,
        material_type=ARTICLE,
        tags=[],
        link=None,
    )

    assert await factories.fetch_row(models.Materials, material_id) == before | {
        "title": "Новое название",
        "authors": "Новый автор",
        "pages": 7,
        "material_type": "article",
        "tags": [],
        "link": None,
    }


async def test_update_material_does_not_touch_other_materials(clock):
    material_id = await h.queued(clock, title="Target")
    other_id = await h.queued(clock, title="Other")
    other_before = await factories.fetch_row(models.Materials, other_id)

    await db.update_material(
        material_id=material_id,
        title="Target updated",
        authors="A",
        pages=1,
        material_type=BOOK,
        tags=["t"],
        link="l",
    )

    assert await factories.fetch_row(models.Materials, other_id) == other_before


async def test_update_material_raises_not_found_for_a_missing_id(clock):
    material_id = await h.queued(clock, title="Untouched")

    with pytest.raises(database.NotFoundException, match=str(h.MISSING_ID)):
        await db.update_material(
            material_id=h.MISSING_ID,
            title="New",
            authors="A",
            pages=1,
            material_type=BOOK,
            tags=[],
            link=None,
        )

    assert (await db.get_material(material_id=material_id)).title == "Untouched"


async def _update(material_id: UUID, **values: Any) -> None:
    await db.update_material(
        material_id=material_id,
        **TRIPLE | {"pages": 1, "tags": [], "link": None} | values,
    )


async def test_update_material_rejects_a_triple_taken_by_another_material(clock):
    await h.queued(clock, **TRIPLE)
    material_id = await h.queued(clock, title="Free")

    with pytest.raises(database.AlreadyExistsException):
        await _update(material_id)

    assert (await db.get_material(material_id=material_id)).title == "Free"


async def test_update_material_rejects_a_link_another_material_has(clock):
    await h.queued(clock, link=LINK)
    material_id = await h.queued(clock)

    with pytest.raises(database.AlreadyExistsException):
        await _update(material_id, link=LINK)

    assert (await db.get_material(material_id=material_id)).link is None


async def test_update_material_keeps_its_own_link(clock):
    material_id = await h.queued(clock, link=LINK)

    await _update(material_id, title="Renamed", link=LINK)

    material = await db.get_material(material_id=material_id)
    assert (material.title, material.link) == ("Renamed", LINK)


async def test_update_material_rejects_dropping_the_link_onto_an_existing_triple(clock):
    await h.queued(clock, **TRIPLE)
    material_id = await h.queued(clock, **TRIPLE, link=LINK)

    with pytest.raises(database.AlreadyExistsException):
        await _update(material_id, link=None)

    assert (await db.get_material(material_id=material_id)).link == LINK


# start_material, complete_material, outline_material, repeat_material


async def test_start_material_stores_the_given_date_at_midnight(clock):
    material_id = await h.queued(clock)

    await db.start_material(material_id=material_id, started_at=helpers.day(-3))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["started_at"] == datetime.datetime(2024, 3, 12, 0, 0)
    assert row["completed_at"] is None


async def test_start_material_defaults_to_the_current_date(clock):
    material_id = await h.queued(clock)

    await db.start_material(material_id=material_id)

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["started_at"] == datetime.datetime(2024, 3, 15, 0, 0)


async def test_start_material_twice_raises_conflict_and_keeps_the_first_date(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))

    with pytest.raises(database.ConflictException, match="is not in the queue"):
        await db.start_material(material_id=material_id, started_at=helpers.day(-1))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["started_at"] == helpers.at(helpers.day(-3))


async def test_start_completed_material_raises_conflict(clock):
    material_id = await h.completed(clock, started=helpers.day(-3), finished=helpers.day(-2))

    with pytest.raises(database.ConflictException, match="is not in the queue"):
        await db.start_material(material_id=material_id, started_at=helpers.day(-1))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["started_at"] == helpers.at(helpers.day(-3))


async def test_start_missing_material_raises_conflict(clock):
    await h.queued(clock)

    with pytest.raises(database.ConflictException, match="is not in the queue"):
        await db.start_material(material_id=h.MISSING_ID)


async def test_start_material_starts_only_the_given_material(clock):
    material_id = await h.queued(clock)
    other_id = await h.queued(clock)

    await db.start_material(material_id=material_id)

    assert (await factories.fetch_row(models.Materials, other_id))["started_at"] is None


async def test_complete_material_stores_the_given_date_at_midnight(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))

    await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] == datetime.datetime(2024, 3, 14, 0, 0)
    assert row["started_at"] == helpers.at(helpers.day(-3))


async def test_complete_material_defaults_to_the_current_date(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))

    await db.complete_material(material_id=material_id)

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] == datetime.datetime(2024, 3, 15, 0, 0)


async def test_complete_queued_material_raises_conflict(clock):
    material_id = await h.queued(clock)

    with pytest.raises(database.ConflictException, match="is not being read"):
        await db.complete_material(material_id=material_id)

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] is None


async def test_complete_material_twice_raises_conflict_and_keeps_the_first_date(clock):
    material_id = await h.completed(clock, started=helpers.day(-3), finished=helpers.day(-2))

    with pytest.raises(database.ConflictException, match="is not being read"):
        await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] == helpers.at(helpers.day(-2))


async def test_complete_missing_material_raises_conflict(clock):
    await h.reading(clock, started=helpers.day(-3))

    with pytest.raises(database.ConflictException, match="is not being read"):
        await db.complete_material(material_id=h.MISSING_ID)


async def test_complete_material_accepts_a_date_before_the_start_current_behaviour(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))

    await db.complete_material(material_id=material_id, completed_at=helpers.day(-9))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] == helpers.at(helpers.day(-9))



async def test_complete_material_with_outline_sets_both_fields(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))
    before = await factories.fetch_row(models.Materials, material_id)

    await db.complete_material(
        material_id=material_id, completed_at=helpers.day(-1), is_outlined=True
    )

    assert before["is_outlined"] is False
    assert await factories.fetch_row(models.Materials, material_id) == before | {
        "completed_at": helpers.at(helpers.day(-1)),
        "is_outlined": True,
    }


async def test_complete_material_without_outline_keeps_an_existing_outline(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))
    await db.outline_material(material_id=material_id)

    await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))

    row = await factories.fetch_row(models.Materials, material_id)
    assert row["completed_at"] == helpers.at(helpers.day(-1))
    assert row["is_outlined"] is True


async def test_complete_material_without_outline_leaves_the_flag_unset(clock):
    material_id = await h.reading(clock, started=helpers.day(-3))

    await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))

    assert (await factories.fetch_row(models.Materials, material_id))["is_outlined"] is False


@pytest.mark.parametrize("state", ["queued", "completed"])
async def test_complete_material_with_outline_in_a_wrong_state_changes_nothing(clock, state):
    if state == "queued":
        material_id = await h.queued(clock)
    else:
        material_id = await h.completed(
            clock, started=helpers.day(-3), finished=helpers.day(-2)
        )
    before = await factories.fetch_row(models.Materials, material_id)

    with pytest.raises(database.ConflictException, match="is not being read"):
        await db.complete_material(
            material_id=material_id, completed_at=helpers.day(-1), is_outlined=True
        )

    assert await factories.fetch_row(models.Materials, material_id) == before

@pytest.mark.parametrize("state", ["queued", "reading", "completed"])
async def test_outline_material_sets_the_flag_in_any_state(clock, state):
    material_id = await h.queued(clock)
    if state != "queued":
        await db.start_material(material_id=material_id, started_at=helpers.day(-3))
    if state == "completed":
        await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))
    before = await factories.fetch_row(models.Materials, material_id)

    await db.outline_material(material_id=material_id)

    assert before["is_outlined"] is False
    assert await factories.fetch_row(models.Materials, material_id) == before | {
        "is_outlined": True,
    }


async def test_outline_material_twice_keeps_the_flag(clock):
    material_id = await h.queued(clock)

    await db.outline_material(material_id=material_id)
    await db.outline_material(material_id=material_id)

    assert (await db.get_material(material_id=material_id)).is_outlined is True


async def test_outline_missing_material_raises_not_found(clock):
    material_id = await h.queued(clock)

    with pytest.raises(database.NotFoundException, match=str(h.MISSING_ID)):
        await db.outline_material(material_id=h.MISSING_ID)

    assert (await db.get_material(material_id=material_id)).is_outlined is False


async def test_repeat_material_inserts_a_repeat_at_the_current_time(clock):
    material_id = await h.completed(clock, started=helpers.day(-3), finished=helpers.day(-2))

    await db.repeat_material(material_id=material_id)

    [repeat] = await helpers.fetch_table(models.Repeats)
    assert repeat["material_id"] == material_id
    assert repeat["repeated_at"] == clock.now
    assert isinstance(repeat["repeat_id"], UUID)


async def test_repeat_material_twice_inserts_two_repeats(clock):
    material_id = await h.completed(clock, started=helpers.day(-3), finished=helpers.day(-2))

    await db.repeat_material(material_id=material_id)
    clock.tick(60)
    await db.repeat_material(material_id=material_id)

    repeats = await helpers.fetch_table(models.Repeats, models.Repeats.c.repeated_at)
    assert [(r["material_id"], r["repeated_at"]) for r in repeats] == [
        (material_id, clock.now - datetime.timedelta(seconds=60)),
        (material_id, clock.now),
    ]


async def test_repeat_material_accepts_an_unknown_material_current_behaviour():
    await db.repeat_material(material_id=h.MISSING_ID)

    [repeat] = await helpers.fetch_table(models.Repeats)
    assert repeat["material_id"] == h.MISSING_ID


# get_last_material_started


async def test_last_material_started_ignores_queued_and_completed(clock):
    await h.queued(clock)
    await h.completed(clock, started=helpers.day(-1), finished=helpers.day(0))

    assert await db.get_last_material_started() is None


async def test_last_material_started_is_the_latest_start_among_unread_materials(clock):
    await h.reading(clock, started=helpers.day(-5))
    latest = await h.reading(clock, started=helpers.day(-2))
    await h.reading(clock, started=helpers.day(-8))

    assert await db.get_last_material_started() == latest


async def test_last_material_started_does_not_prefer_a_material_without_logs(clock):
    logged = await h.reading(clock, started=helpers.day(-2))
    await h.reading(clock, started=helpers.day(-8))
    await logs_db.insert_log_record(material_id=logged, count=1, date=helpers.day(-1))

    assert await db.get_last_material_started() == logged


async def test_last_material_started_is_the_latest_start_whatever_the_logs_are(clock):
    started_long_ago = await h.reading(clock, started=helpers.day(-10))
    started_recently = await h.reading(clock, started=helpers.day(-5))
    await logs_db.insert_log_record(material_id=started_long_ago, count=1, date=helpers.day(-1))
    await logs_db.insert_log_record(material_id=started_recently, count=1, date=helpers.day(-3))

    assert await db.get_last_material_started() == started_recently


# tags, authors, titles


async def test_material_tags_are_merged_deduplicated_and_sorted(clock):
    await h.queued(clock, tags=["history", "science"])
    await h.queued(clock, tags=["history", "math", "физика"])
    await h.queued(clock, tags=[])
    await h.reading(clock, started=helpers.day(-1), tags=["single"])

    assert await db.get_material_tags() == ["history", "math", "science", "single", "физика"]


async def test_material_tags_are_sorted_by_code_point(clock):
    await h.queued(clock, tags=["ab", "a_b", "a1"])
    await h.queued(clock, tags=["ё", "я"])

    assert await db.get_material_tags() == ["a1", "a_b", "ab", "я", "ё"]


async def test_authors_are_split_distinct_and_sorted_without_case(clock):
    await h.queued(clock, authors="Knuth")
    await h.queued(clock, authors="Кнут, Грэхем,Knuth")
    await h.queued(clock, authors="bobuk ,  Грэхем")
    await h.queued(clock, authors="Knuth, , ")

    assert await db.get_authors() == ["bobuk", "Knuth", "Грэхем", "Кнут"]


SEARCHED_TITLES = {
    "memory": {"title": "В поисках памяти", "authors": "Эрик Кандель"},
    "brain": {"title": "Пластичность мозга", "authors": "Норман Дойдж, Эрик Кандель"},
    "rust": {"title": "Asynchronous Programming in Rust", "authors": "Carl Fredrik"},
    "percent": {"title": "100% сети_и протоколы", "authors": "Олифер"},
}
MATERIAL_SEARCHES = [
    pytest.param({"title_query": "памяти"}, ["memory"], id="a word"),
    pytest.param({"title_query": "ПАМЯТИ ПОИСК"}, ["memory"], id="parts in any case and order"),
    pytest.param({"title_query": "rust"}, ["rust"], id="a latin word"),
    pytest.param({"title_query": "памать"}, ["memory"], id="a typo"),
    pytest.param({"title_query": "мозг"}, ["brain"], id="another word form"),
    pytest.param({"title_query": "programing asyncronous"}, ["rust"], id="typos in two words"),
    pytest.param({"title_query": "100%"}, ["percent"], id="a percent sign is not a wildcard"),
    pytest.param({"title_query": "сети_и"}, ["percent"], id="an underscore is not a wildcard"),
    pytest.param({"title_query": "сети и"}, ["percent"], id="words apart"),
    pytest.param({"title_query": "%"}, ["percent"], id="only a percent sign"),
    pytest.param({"title_query": "вязание"}, [], id="nothing alike"),
    pytest.param({"author": "кандель"}, ["memory", "brain"], id="one of the authors"),
    pytest.param({"author": "Дойдж, Эрик"}, ["brain"], id="a part of the joined authors"),
    pytest.param({"author": "Толстой"}, [], id="an unknown author"),
    pytest.param(
        {"author": "Кандель", "title_query": "мозга"},
        ["brain"],
        id="an author and a title",
    ),
    pytest.param(
        {"author": "Carl", "title_query": "памяти"},
        [],
        id="the title of another author",
    ),
]


@pytest.mark.parametrize(("search", "expected"), MATERIAL_SEARCHES)
async def test_completed_statistics_page_search(clock, search, expected):
    ids = {
        name: await h.completed(
            clock, started=helpers.day(-20), finished=helpers.day(-9), **material
        )
        for name, material in SEARCHED_TITLES.items()
    }

    page = await db.completed_statistics_page(**search, params=PageParams(order=Order.ASC))

    assert [stat.material.material_id for stat in page.items] == [
        ids[name] for name in expected
    ]
    assert page.total_count == len(expected)


@pytest.mark.parametrize(("search", "expected"), MATERIAL_SEARCHES)
async def test_queue_page_search(clock, search, expected):
    ids = {name: await h.queued(clock, **material) for name, material in SEARCHED_TITLES.items()}

    page = await db.get_queue_page(today=helpers.TODAY, **search, params=PageParams(order=Order.ASC))

    assert [item.material_id for item in page.items] == [ids[name] for name in expected]
    assert page.total_count == len(expected)


async def test_queue_search_ignores_the_words_in_a_title_of_another_author(clock):
    similar = await h.queued(clock, title="Памяти павших", authors="Кандель")
    await h.queued(clock, title="памяьт", authors="Дойдж")

    page = await db.get_queue_page(today=helpers.TODAY, title_query="памяьт", author="Кандель", params=PageParams())

    assert [item.material_id for item in page.items] == [similar]


async def test_completed_search_ignores_the_words_in_a_title_of_another_author(clock):
    period = {"started": helpers.day(-20), "finished": helpers.day(-9)}
    similar = await h.completed(clock, title="Памяти павших", authors="Кандель", **period)
    await h.completed(clock, title="памяьт", authors="Дойдж", **period)

    page = await db.completed_statistics_page(
        title_query="памяьт", author="Кандель", params=PageParams()
    )

    assert [stat.material.material_id for stat in page.items] == [similar]


@pytest.mark.parametrize(
    ("title_query", "expected"),
    [
        (None, None),
        ("памяти", enums.TitleMatch.words),
        ("памяьт", enums.TitleMatch.similar),
    ],
    ids=["no query", "a word", "a typo"],
)
async def test_completed_search_reports_how_the_titles_match(clock, title_query, expected):
    await h.completed(
        clock,
        title="Памяти павших",
        authors="Кандель",
        started=helpers.day(-20),
        finished=helpers.day(-9),
    )

    page = await db.completed_statistics_page(
        title_query=title_query, author="Кандель", params=PageParams()
    )

    assert page.title_match is expected
    assert page.total_count == 1


async def test_title_search_prefers_the_titles_with_the_words_to_the_similar_ones(clock):
    exact = await h.queued(clock, title="Память и мозг")
    await h.queued(clock, title="Памятник")
    similar = await h.queued(clock, title="Памяти павших")

    with_word = await db.get_queue_page(today=helpers.TODAY, title_query="память", params=PageParams(order=Order.ASC))
    with_typo = await db.get_queue_page(today=helpers.TODAY, title_query="памяьт", params=PageParams(order=Order.ASC))

    assert with_word.title_match is enums.TitleMatch.words
    assert with_typo.title_match is enums.TitleMatch.similar
    assert [item.material_id for item in with_word.items] == [exact]
    assert similar in [item.material_id for item in with_typo.items]


async def test_queue_page_searches_only_the_queue_by_type_and_tags(clock):
    await h.completed(
        clock, started=helpers.day(-20), finished=helpers.day(-9), title="SQL done", tags=["sql"]
    )
    await h.reading(clock, started=helpers.day(-3), title="SQL now", tags=["sql"])
    book = await h.queued(clock, title="SQL book", tags=["sql", "db"])
    article = await h.queued(clock, title="SQL article", material_type=ARTICLE, tags=["sql"])
    await h.queued(clock, title="Other", tags=["db"])

    by_tag = await db.get_queue_page(today=helpers.TODAY, tags={"sql"}, params=PageParams())
    by_tags = await db.get_queue_page(today=helpers.TODAY, tags={"sql", "db"}, params=PageParams())
    by_type = await db.get_queue_page(today=helpers.TODAY, material_type=ARTICLE, params=PageParams())
    by_title = await db.get_queue_page(today=helpers.TODAY, title_query="sql", params=PageParams(order=Order.ASC))

    assert [item.material_id for item in by_tag.items] == [article, book]
    assert [item.material_id for item in by_tags.items] == [book]
    assert [item.material_id for item in by_type.items] == [article]
    assert [item.material_id for item in by_title.items] == [book, article]


async def test_completed_search_does_not_see_the_queue(clock):
    await h.queued(clock, title="В поисках памяти")

    page = await db.completed_statistics_page(title_query="памяти", params=PageParams())

    assert page.items == []


async def test_titles_by_material_state(clock):
    queued_id = await h.queued(clock, title="Queued")
    reading_id = await h.reading(clock, started=helpers.day(-3), title="Reading")
    completed_id = await h.completed(
        clock,
        started=helpers.day(-3),
        finished=helpers.day(-1),
        title="Completed",
    )

    assert await db.get_titles() == {
        queued_id: "Queued",
        reading_id: "Reading",
        completed_id: "Completed",
    }
    assert await db.get_read_material_titles() == {
        reading_id: "Reading",
        completed_id: "Completed",
    }
    assert await db.get_reading_material_titles() == {reading_id: "Reading"}


async def test_material_titles_with_cards_lists_each_material_once(clock):
    with_cards = await h.queued(clock, title="With cards")
    await h.queued(clock, title="Without cards")
    note_id = await factories.insert_note(material_id=with_cards)
    await factories.insert_card(material_id=with_cards, note_id=note_id)
    await factories.insert_card(material_id=with_cards, note_id=note_id)
    await factories.insert_card(material_id=h.MISSING_ID, note_id=note_id)

    assert await db.list_material_titles_with_cards() == {with_cards: "With cards"}




# is_completion_request_valid


async def read_material(clock: h.Clock, *, pages: int = 100, read: int = 100) -> UUID:
    material_id = await h.reading(clock, started=helpers.day(-5), pages=pages)
    if read:
        await logs_db.insert_log_record(
            material_id=material_id, count=read, date=helpers.day(-4)
        )
    return material_id


@pytest.mark.parametrize(
    "completed_at",
    [None, helpers.TODAY, helpers.day(-4), helpers.day(-5)],
    ids=["default date", "today", "past", "the start date"],
)
async def test_completion_request_is_valid_for_a_fully_read_material(clock, completed_at):
    material_id = await read_material(clock)

    result = await db.is_completion_request_valid(
        material_id=material_id,
        completed_at=completed_at,
    )

    assert result is None


async def test_completion_request_is_valid_when_pages_are_read_over_several_days(clock):
    material_id = await read_material(clock, pages=100, read=60)
    await logs_db.insert_log_record(material_id=material_id, count=40, date=helpers.day(-3))

    assert await db.is_completion_request_valid(material_id=material_id) is None


async def test_completion_request_for_a_missing_material_raises_not_found(clock):
    await read_material(clock)

    with pytest.raises(database.NotFoundException, match=str(h.MISSING_ID)):
        await db.is_completion_request_valid(material_id=h.MISSING_ID)


async def test_completion_request_rejects_a_queued_material(clock):
    material_id = await h.queued(clock)

    with pytest.raises(ValueError, match=r"^Material is not started$"):
        await db.is_completion_request_valid(material_id=material_id)


async def test_completion_request_rejects_a_completed_material(clock):
    material_id = await read_material(clock)
    await db.complete_material(material_id=material_id, completed_at=helpers.day(-1))

    with pytest.raises(ValueError, match=r"^Material is already completed$"):
        await db.is_completion_request_valid(material_id=material_id)


async def test_completion_request_rejects_a_future_date(clock):
    material_id = await read_material(clock)

    with pytest.raises(ValueError, match=r"^Completion date must not be in the future$"):
        await db.is_completion_request_valid(
            material_id=material_id, completed_at=helpers.day(1)
        )


async def test_completion_request_rejects_a_date_before_the_start(clock):
    material_id = await read_material(clock)

    with pytest.raises(
        ValueError,
        match=r"^Completion date must not be before the start date$",
    ):
        await db.is_completion_request_valid(
            material_id=material_id, completed_at=helpers.day(-6)
        )


async def test_completion_request_rejects_a_material_without_logs(clock):
    material_id = await read_material(clock, read=0)

    with pytest.raises(ValueError, match=r"^Reading logs not found$"):
        await db.is_completion_request_valid(material_id=material_id)


@pytest.mark.parametrize("read", [99, 101], ids=["one page unread", "one page too many"])
async def test_completion_request_rejects_a_wrong_pages_sum(clock, read):
    material_id = await read_material(clock, pages=100, read=read)

    with pytest.raises(ValueError, match=r"^Invalid pages count, something is unread$"):
        await db.is_completion_request_valid(material_id=material_id)


async def test_completion_request_counts_only_logs_of_the_material(clock):
    material_id = await read_material(clock, pages=100, read=60)
    other_id = await h.reading(clock, started=helpers.day(-5))
    await logs_db.insert_log_record(material_id=other_id, count=40, date=helpers.day(-3))

    with pytest.raises(ValueError, match=r"^Invalid pages count, something is unread$"):
        await db.is_completion_request_valid(material_id=material_id)


def book_material(history: h.ReadingHistory) -> db.Material:
    return expected_material(
        history.book,
        added_at=seconds_after_now(1),
        title="Book",
        pages=h.BOOK_PAGES,
        started_at=helpers.at(helpers.day(-10)),
        completed_at=helpers.at(helpers.day(-7)),
    )


def article_material(history: h.ReadingHistory) -> db.Material:
    return expected_material(
        history.article,
        added_at=seconds_after_now(2),
        title="Article",
        pages=h.ARTICLE_PAGES,
        material_type=ARTICLE,
        started_at=helpers.at(helpers.day(-9)),
    )


def book_statistics(history: h.ReadingHistory, *, notes_count: int = 0):
    return db.MaterialStatistics(
        material=book_material(history),
        started_at=helpers.day(-10),
        completed_at=helpers.day(-7),
        total_reading_duration="4 days",
        duration=3,
        lost_time=0,
        total=102,
        min_record=database.MinMax(
            log_id=history.book_last,
            material_id=history.book,
            date=helpers.day(-7),
            count=22,
        ),
        max_record=database.MinMax(
            log_id=history.book_max,
            material_id=history.book,
            date=helpers.day(-9),
            count=50,
        ),
        mean=34,
        notes_count=notes_count,
        remaining_pages=None,
        remaining_days=None,
        would_be_completed=None,
    )


def article_statistics(history: h.ReadingHistory, *, notes_count: int = 0):
    return db.MaterialStatistics(
        material=article_material(history),
        started_at=helpers.day(-9),
        completed_at=None,
        # 9.5 days since the start plus the inclusive day
        total_reading_duration="10 days",
        duration=2,
        # day(8) and the six days after the last log
        lost_time=7,
        total=15,
        min_record=database.MinMax(
            log_id=history.article_min,
            material_id=history.article,
            date=helpers.day(-6),
            count=5,
        ),
        max_record=database.MinMax(
            log_id=history.article_max,
            material_id=history.article,
            date=helpers.day(-9),
            count=10,
        ),
        # round(15 / 2) with banker's rounding
        mean=8,
        notes_count=notes_count,
        remaining_pages=25,
        # 8 + 8 + 8 + 1 pages
        remaining_days=4,
        would_be_completed=helpers.day(3),
    )


async def test_get_means_delegates_to_the_reading_log_statistics(clock):
    await h.reading_history(clock)

    assert await db.get_means() == {BOOK: Decimal("34.00"), ARTICLE: Decimal("7.50")}


async def test_completed_statistics_of_a_material_with_logs(clock):
    history = await h.reading_history(clock)
    note_id = await factories.insert_note(material_id=history.book)
    await factories.insert_note(material_id=history.book, page=2)
    await factories.set_columns(models.Notes, note_id, is_deleted=True)

    statistics = await db.get_completed_statistics(material_id=history.book)

    assert statistics == book_statistics(history, notes_count=1)
    assert statistics.percent_completed == 100.0


async def test_completed_statistics_page_matches_the_single_material_read(clock):
    history = await h.reading_history(clock)

    page = await db.completed_statistics_page(params=PageParams())

    assert page.items == [book_statistics(history)]
    assert page.total_count == 1
    assert page.next_token is None


async def test_completed_statistics_of_a_material_without_logs(clock):
    await h.reading(clock, started=helpers.day(-9))
    material_id = await h.completed(clock, started=helpers.day(-4), finished=helpers.day(-4))

    statistics = await db.get_completed_statistics(material_id=material_id)

    assert statistics == db.MaterialStatistics(
        material=expected_material(
            material_id,
            added_at=seconds_after_now(2),
            started_at=helpers.at(helpers.day(-4)),
            completed_at=helpers.at(helpers.day(-4)),
        ),
        started_at=helpers.day(-4),
        completed_at=helpers.day(-4),
        total_reading_duration="1 days",
        duration=0,
        lost_time=0,
        total=0,
        min_record=None,
        max_record=None,
        # no logs at all: the default mean
        mean=1,
        notes_count=0,
    )
    assert statistics.percent_completed == 0.0


async def test_statistics_of_a_material_without_pages_is_zero_percent_completed(clock):
    material_id = await h.completed(clock, started=helpers.day(0), finished=helpers.day(0), pages=0)

    statistics = await db.get_completed_statistics(material_id=material_id)

    assert (statistics.total, statistics.material.pages) == (0, 0)
    assert statistics.percent_completed == 0.0


@pytest.mark.parametrize("state", ["missing", "queued", "reading"])
async def test_completed_statistics_raises_not_found_unless_completed(clock, state):
    material_id = h.MISSING_ID
    if state != "missing":
        material_id = await h.queued(clock)
    if state == "reading":
        await db.start_material(material_id=material_id)

    with pytest.raises(database.NotFoundException, match="Completed material"):
        await db.get_completed_statistics(material_id=material_id)


async def test_reading_statistics_of_a_material_with_logs(clock):
    history = await h.reading_history(clock)
    await factories.insert_note(material_id=history.article)
    await factories.insert_note(material_id=history.article, page=2)

    statistics = await db.get_material_statistics(material_id=history.article)

    assert statistics == article_statistics(history, notes_count=2)
    assert statistics.percent_completed == 37.5


async def test_statistics_of_a_completed_material_with_logs(clock):
    history = await h.reading_history(clock)

    statistics = await db.get_material_statistics(material_id=history.book)

    assert statistics == book_statistics(history)


async def test_statistics_of_a_material_not_started_are_not_found(clock):
    queued = await h.queued(clock)

    for material_id in (queued, h.MISSING_ID):
        with pytest.raises(database.NotFoundException, match="Started material"):
            await db.get_material_statistics(material_id=material_id)


async def test_reading_page_lists_the_materials_being_read(clock):
    history = await h.reading_history(clock)

    page = await db.get_reading_page(params=PageParams())

    assert page.items == [article_material(history)]
    assert page.total_count == 1
    assert page.next_token is None


async def test_progress_agrees_with_the_statistics_of_every_material(clock):
    history = await h.reading_history(clock)
    unread = await h.reading(clock, started=helpers.day(-2), pages=100)
    lecture = await h.reading(
        clock, started=helpers.day(-1), pages=7, material_type=LECTURE
    )
    slow = await h.reading(clock, started=helpers.day(-1), pages=50)
    await factories.insert_log(material_id=slow, date=helpers.day(-4), count=0)
    over = await h.reading(clock, started=helpers.day(-5), pages=5)
    await factories.insert_log(material_id=over, date=helpers.day(-5), count=8)

    items = await db.list_reading_progress()

    assert {item.material_id for item in items} == {
        history.article, unread, lecture, slow, over,
    }
    for item in items:
        stat = await db.get_material_statistics(material_id=item.material_id)
        assert item == db.ReadingProgress(
            material_id=stat.material.material_id,
            percent_completed=stat.percent_completed,
            remaining_pages=stat.remaining_pages,
            remaining_days=stat.remaining_days,
        )


async def test_reading_page_orders_by_start_while_the_full_listing_orders_by_last_read(
    clock,
):
    started_first = await h.reading(clock, started=helpers.day(-20))
    started_last = await h.reading(clock, started=helpers.day(-10))
    await factories.insert_log(material_id=started_first, date=helpers.day(-1))
    await factories.insert_log(material_id=started_last, date=helpers.day(-5))

    page = await db.get_reading_page(params=PageParams())
    listing = await db.get_reading_materials()

    assert [material.material_id for material in page.items] == [
        started_last,
        started_first,
    ]
    assert [material.material_id for material in listing] == [
        started_first,
        started_last,
    ]


async def test_reading_statistics_of_unread_materials_use_the_mean_of_their_type(clock):
    await h.reading_history(clock)
    book_id = await h.reading(clock, started=helpers.day(-2), title="Unread book", pages=100)
    lecture_id = await h.reading(
        clock,
        started=helpers.day(-1),
        title="Unread lecture",
        pages=7,
        material_type=LECTURE,
    )

    book = await db.get_material_statistics(material_id=book_id)
    # the mean of books is 34.00
    assert (book.mean, book.total, book.duration, book.lost_time) == (34, 0, 0, 0)
    assert (book.min_record, book.max_record) == (None, None)
    assert (book.remaining_pages, book.remaining_days) == (100, 3)
    assert book.would_be_completed == helpers.day(2)
    assert book.total_reading_duration == "3 days"
    lecture = await db.get_material_statistics(material_id=lecture_id)
    # no lecture was ever logged: the default mean of 1
    assert (lecture.mean, lecture.remaining_pages, lecture.remaining_days) == (1, 7, 7)
    assert lecture.would_be_completed == helpers.day(6)


async def test_materials_statistics_keep_the_order_of_the_given_materials(clock):
    history = await h.reading_history(clock)
    materials = [article_material(history), book_material(history)]

    statistics = await db._get_materials_statistics(materials)

    assert statistics == [article_statistics(history), book_statistics(history)]


async def test_reading_statistics_have_no_forecast_when_the_mean_is_zero(clock):
    material_id = await h.reading(clock, started=helpers.day(0))
    await logs_db.insert_log_record(material_id=material_id, count=0, date=helpers.day(0))

    stat = await db.get_material_statistics(material_id=material_id)

    assert (stat.mean, stat.remaining_days, stat.would_be_completed) == (0, None, None)


async def test_queue_expects_nothing_when_the_mean_is_zero(clock):
    material_id = await h.reading(clock, started=helpers.day(0))
    await logs_db.insert_log_record(material_id=material_id, count=0, date=helpers.day(0))
    await h.queued(clock)

    page = await db.get_queue_page(today=helpers.TODAY, params=PageParams())

    [item] = page.items
    assert (item.expected_mean, item.expected_duration) == (None, None)
    assert item.expected_completion_date is None


async def test_completed_statistics_survive_days_after_the_last_completion(clock):
    material_id = await h.completed(clock, started=helpers.day(-3), finished=helpers.day(-2))
    await logs_db.insert_log_record(material_id=material_id, count=100, date=helpers.day(-2))

    statistics = await db.get_completed_statistics(material_id=material_id)

    assert (statistics.total, statistics.duration, statistics.lost_time) == (100, 1, 0)


# get_queue_page


def as_material(item: db.QueueItem) -> db.Material:
    return db.Material(**item.model_dump(include=set(db.Material.model_fields)))


def expectations(page: db.MaterialsPage[db.QueueItem]) -> list[tuple]:
    return [
        (
            item.material_id,
            item.expected_mean,
            item.expected_duration,
            item.expected_completion_date,
        )
        for item in page.items
    ]


async def test_queue_page_expects_every_material_from_today(clock):
    await h.reading_history(clock)
    book_id = await h.queued(clock, title="Queued book", pages=100)
    article_id = await h.queued(
        clock, title="Queued article", pages=30, material_type=ARTICLE
    )
    lecture_id = await h.queued(
        clock, title="Queued lecture", pages=7, material_type=LECTURE
    )
    today = datetime.date(2024, 4, 1)

    page = await db.get_queue_page(today=today, params=PageParams(order=Order.ASC))
    searched = await db.get_queue_page(today=today, material_type=ARTICLE, params=PageParams())

    article = (article_id, Decimal("7.50"), 4, datetime.date(2024, 4, 4))
    assert expectations(page) == [
        # 34 + 34 + 32 pages
        (book_id, Decimal("34.00"), 3, datetime.date(2024, 4, 3)),
        # 30 / 7.50 = 4 days, the start day is the first one
        article,
        # lectures have never been read
        (lecture_id, None, None, None),
    ]
    assert expectations(searched) == [article]
    assert as_material(page.items[0]) == expected_material(
        book_id,
        added_at=seconds_after_now(3),
        title="Queued book",
    )
    assert page.total_count == 3
    assert page.next_token is None


async def test_queue_page_goes_from_the_newest_material_by_default(clock):
    oldest = await h.queued(clock)
    newest = await h.queued(clock)

    page = await db.get_queue_page(today=helpers.TODAY, params=PageParams())

    assert [item.material_id for item in page.items] == [newest, oldest]


async def test_queue_page_is_empty_without_queued_materials(clock):
    await h.reading(clock, started=helpers.day(-1))

    page = await db.get_queue_page(today=helpers.TODAY, params=PageParams())

    assert (page.items, page.total_count, page.next_token) == ([], 0, None)


# get_repeats_analytics, get_repeating_queue_page


def days_before(today: datetime.date, days: int) -> datetime.date:
    return today - datetime.timedelta(days=days)


async def test_repeats_analytics_skip_queued_materials(clock, sql_today):
    await h.queued(clock)

    assert await db.get_repeats_analytics() == {}


async def test_repeats_analytics_of_a_reading_material_without_repeats(clock, sql_today):
    material_id = await h.reading(clock, started=days_before(sql_today, 5))

    analytics = await db.get_repeats_analytics()

    assert analytics == {
        material_id: db.RepeatAnalytics(
            repeats_count=0,
            last_repeated_at=None,
            priority_days=0,
        ),
    }
    assert analytics[material_id].priority_months == 0


async def test_repeats_analytics_of_a_completed_material_without_repeats(
    clock, sql_today
):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 50),
        finished=days_before(sql_today, 40),
    )

    analytics = await db.get_repeats_analytics()

    assert analytics == {
        material_id: db.RepeatAnalytics(
            repeats_count=0,
            last_repeated_at=None,
            priority_days=40,
        ),
    }
    assert analytics[material_id].priority_months == pytest.approx(40 / 30)


async def test_repeats_analytics_of_a_material_repeated_once(clock, sql_today):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 90),
        finished=days_before(sql_today, 80),
    )
    repeated_at = datetime.datetime.combine(
        days_before(sql_today, 35), datetime.time(23, 59)
    )
    await h.repeat(clock, material_id, at=repeated_at)

    analytics = await db.get_repeats_analytics()

    assert analytics == {
        material_id: db.RepeatAnalytics(
            repeats_count=1,
            last_repeated_at=repeated_at,
            priority_days=35,
        ),
    }
    # one repeat postpones the next one by 30 days
    assert analytics[material_id].priority_months == pytest.approx(5 / 30)


async def test_repeats_analytics_of_a_material_repeated_several_times(clock, sql_today):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 200),
    )
    other_id = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 10),
    )
    last_repeated_at = datetime.datetime.combine(
        days_before(sql_today, 20), datetime.time(1)
    )
    for days in (150, 20, 100):
        at = datetime.datetime.combine(days_before(sql_today, days), datetime.time(1))
        await h.repeat(clock, material_id, at=at)

    analytics = await db.get_repeats_analytics()

    assert analytics == {
        material_id: db.RepeatAnalytics(
            repeats_count=3,
            last_repeated_at=last_repeated_at,
            priority_days=20,
        ),
        other_id: db.RepeatAnalytics(
            repeats_count=0,
            last_repeated_at=None,
            priority_days=10,
        ),
    }
    # 20 days is less than three repeat periods
    assert analytics[material_id].priority_months == 0
    assert analytics[other_id].priority_months == pytest.approx(10 / 30)


async def repeating_queue(*, is_outlined: bool = False) -> list[db.RepeatingQueue]:
    page = await db.get_repeating_queue_page(is_outlined=is_outlined, params=PageParams())
    assert page.next_token is None
    assert page.total_count == len(page.items)
    return page.items


@pytest.fixture
def session_time_zone(monkeypatch: pytest.MonkeyPatch):
    """Run every database session of the code under test in the given time zone."""
    original = database.session

    def install(time_zone: str) -> None:
        @asynccontextmanager
        async def session(**kwargs):
            async with original(**kwargs) as ses:
                # LOCAL: the setting ends with the transaction, the pooled
                # connection goes back in UTC
                await ses.execute(sa.text(f"SET LOCAL TIME ZONE '{time_zone}'"))
                yield ses

        monkeypatch.setattr(database, "session", session)

    return install


TIME_ZONES = pytest.mark.parametrize(
    "time_zone",
    ["Pacific/Kiritimati", "Etc/GMT+12"],
    ids=["utc+14", "utc-12"],
)


@TIME_ZONES
async def test_repeats_analytics_do_not_depend_on_the_session_time_zone(
    clock, sql_today, session_time_zone, time_zone
):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 50),
        finished=days_before(sql_today, 40),
    )
    session_time_zone(time_zone)

    analytics = await db.get_repeats_analytics()

    assert analytics[material_id].priority_days == 40


@TIME_ZONES
async def test_repeating_queue_does_not_depend_on_the_session_time_zone(
    clock, sql_today, session_time_zone, time_zone
):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 60),
        finished=days_before(sql_today, 45),
    )
    session_time_zone(time_zone)

    [item] = await repeating_queue()

    assert (item.material_id, item.priority_days) == (material_id, 45)


async def test_repeating_queue_is_empty_on_an_empty_database():
    assert await repeating_queue() == []


async def test_repeating_queue_item_of_a_never_repeated_material(clock, sql_today):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 60),
        finished=days_before(sql_today, 45),
        title="To repeat",
        pages=321,
        material_type=ARTICLE,
    )
    note_id = await factories.insert_note(material_id=material_id)
    deleted_note_id = await factories.insert_note(material_id=material_id, page=2)
    await factories.set_columns(models.Notes, deleted_note_id, is_deleted=True)
    for _ in range(3):
        await factories.insert_card(material_id=material_id, note_id=note_id)

    assert await repeating_queue() == [
        db.RepeatingQueue(
            material_id=material_id,
            title="To repeat",
            pages=321,
            material_type=ARTICLE,
            is_outlined=False,
            notes_count=1,
            cards_count=3,
            repeats_count=0,
            completed_at=helpers.at(days_before(sql_today, 45)),
            last_repeated_at=None,
            priority_days=45,
            priority_months=1.5,
        ),
    ]


async def test_repeating_queue_item_of_a_repeated_material(clock, sql_today):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 200),
    )
    last_repeated_at = datetime.datetime.combine(
        days_before(sql_today, 90), datetime.time(7)
    )
    await h.repeat(clock, material_id, at=last_repeated_at - datetime.timedelta(days=30))
    await h.repeat(clock, material_id, at=last_repeated_at)

    [item] = await repeating_queue()

    assert (item.material_id, item.repeats_count) == (material_id, 2)
    assert item.last_repeated_at == last_repeated_at
    assert item.completed_at == helpers.at(days_before(sql_today, 200))
    assert (item.priority_days, item.priority_months) == (90, 1.0)
    assert (item.notes_count, item.cards_count) == (0, 0)


@pytest.mark.parametrize(
    ("completed_days_ago", "repeated_days_ago", "is_listed"),
    [
        (30, [], True),
        (29, [], False),
        (0, [], False),
        (200, [60], True),
        (200, [59], False),
        (200, [120, 90], True),
        (200, [120, 89], False),
    ],
    ids=[
        "a month after completion",
        "a day short of a month",
        "completed today",
        "two months after the only repeat",
        "a day short after the only repeat",
        "three months after the second repeat",
        "a day short after the second repeat",
    ],
)
async def test_repeating_queue_lists_a_material_a_month_per_repeat_after_it_was_seen(
    clock,
    sql_today,
    completed_days_ago,
    repeated_days_ago,
    is_listed,
):
    material_id = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, completed_days_ago),
    )
    for days in repeated_days_ago:
        at = datetime.datetime.combine(days_before(sql_today, days), datetime.time(12))
        await h.repeat(clock, material_id, at=at)

    items = await repeating_queue()

    assert [item.material_id for item in items] == ([material_id] if is_listed else [])


async def test_repeating_queue_skips_queued_and_reading_materials(clock, sql_today):
    await h.queued(clock)
    await h.reading(clock, started=days_before(sql_today, 100))

    assert await repeating_queue() == []


async def test_repeating_queue_skips_outlined_materials_without_live_notes(
    clock, sql_today
):
    dates = {
        "started": days_before(sql_today, 90),
        "finished": days_before(sql_today, 60),
    }
    without_notes = await h.completed(clock, **dates)
    with_deleted_note = await h.completed(clock, **dates)
    with_note = await h.completed(clock, **dates)
    not_outlined = await h.completed(clock, **dates)
    for material_id in (without_notes, with_deleted_note, with_note):
        await db.outline_material(material_id=material_id)
    deleted_note_id = await factories.insert_note(material_id=with_deleted_note)
    await factories.set_columns(models.Notes, deleted_note_id, is_deleted=True)
    await factories.insert_note(material_id=with_note)

    everything = await repeating_queue(is_outlined=False)
    outlined_only = await repeating_queue(is_outlined=True)

    assert [item.material_id for item in everything] == [with_note, not_outlined]
    assert [item.material_id for item in outlined_only] == [with_note]
    assert [item.notes_count for item in everything] == [1, 0]


async def test_repeating_queue_goes_from_the_most_overdue_material(clock, sql_today):
    completed_long_ago = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 90),
    )
    repeated_once = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 100),
    )
    completed_recently = await h.completed(
        clock,
        started=days_before(sql_today, 300),
        finished=days_before(sql_today, 40),
    )
    repeated_at = datetime.datetime.combine(days_before(sql_today, 65), datetime.time(12))
    await h.repeat(clock, repeated_once, at=repeated_at)

    items = await repeating_queue()

    assert [(item.material_id, item.priority_months) for item in items] == [
        (completed_long_ago, 3.0),
        (completed_recently, pytest.approx(40 / 30)),
        (repeated_once, pytest.approx(35 / 30)),
    ]
