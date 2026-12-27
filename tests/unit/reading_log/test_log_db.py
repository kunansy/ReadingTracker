import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from tests.unit.helpers import compile_sql, day, make_material, midnight, uid
from tracker.common import database, pagination
from tracker.common.sort_keys import SEPARATOR
from tracker.materials import db as materials_db
from tracker.reading_log import db


MATERIAL_ID = uid(1)
LOG_COLUMNS = (
    "SELECT reading_log.log_id, reading_log.material_id, reading_log.count, "
    "reading_log.date, reading_log.reread_id, reading_log.sort_key FROM reading_log"
)


@pytest.mark.parametrize(
    ("lst", "index", "default", "expected"),
    [
        ([], 0, None, None),
        ([], -1, None, None),
        ([], 1, -1, -1),
        ([1], 0, -1, 1),
        ([1], 1, -1, -1),
        ([1], -1, -1, 1),
        ([1], -2, -1, -1),
        ([3, 4, 5], -1, -1, 5),
        ([3, 4, 5], 2, -1, 5),
        ([3, 4, 5], 3, -1, -1),
        ([None], 0, "default", None),
    ],
    ids=[
        "empty-first",
        "empty-last",
        "empty-with-default",
        "first",
        "one-past-the-end",
        "last",
        "one-before-the-start",
        "negative-index",
        "last-by-index",
        "past-the-end",
        "stored-none-is-returned",
    ],
)
def test_safe_list_get(lst, index, default, expected):
    assert db._safe_list_get(lst, index, default) == expected


def test_safe_list_get_default_is_none():
    assert db._safe_list_get([], 5) is None


def test_log_records_without_filters_are_ordered_by_date_desc():
    assert compile_sql(db._list_log_records_stmt()) == (
        f"{LOG_COLUMNS} ORDER BY reading_log.date DESC"
    )


@pytest.mark.parametrize(
    ("filters", "expected_where"),
    [
        ({"material_id": MATERIAL_ID}, f"reading_log.material_id = '{MATERIAL_ID}'"),
        ({"from_date": day(-1)}, "reading_log.date >= '2024-03-09'"),
        ({"to_date": day(0)}, "reading_log.date <= '2024-03-10'"),
        (
            {"from_date": day(0), "to_date": day(0)},
            "reading_log.date >= '2024-03-10' AND reading_log.date <= '2024-03-10'",
        ),
        (
            {"material_id": MATERIAL_ID, "from_date": day(-1), "to_date": day(0)},
            f"reading_log.material_id = '{MATERIAL_ID}' "
            "AND reading_log.date >= '2024-03-09' AND reading_log.date <= '2024-03-10'",
        ),
    ],
    ids=["material", "from-inclusive", "to-inclusive", "one-day-range", "all-filters"],
)
def test_log_records_filters(filters, expected_where):
    assert compile_sql(db._list_log_records_stmt(**filters)) == (
        f"{LOG_COLUMNS} WHERE {expected_where} ORDER BY reading_log.date DESC"
    )


def _reading_material(**overrides):
    fields = {"material_id": MATERIAL_ID, "pages": 100, "started_at": midnight(-5)}
    return make_material(**(fields | overrides))


def _logs(*counts: int) -> list[db.LogRecord]:
    return [
        db.LogRecord(material_id=MATERIAL_ID, count=count, date=day(-index - 1))
        for index, count in enumerate(counts)
    ]


@pytest.fixture
def lookups(mocker, frozen_now):
    return SimpleNamespace(
        get_reading_materials=mocker.patch.object(
            materials_db,
            "get_reading_materials",
            mocker.AsyncMock(
                return_value=[
                    _reading_material(material_id=uid(2), pages=1),
                    _reading_material(),
                ],
            ),
        ),
        list_first_reading_records=mocker.patch.object(
            db,
            "list_first_reading_records",
            mocker.AsyncMock(return_value=_logs(60, 30)),
        ),
    )


@pytest.mark.parametrize(
    ("date", "count"),
    [(day(0), 1), (day(-5), 1), (day(-1), 10), (day(-1), 9)],
    ids=["today", "on-the-start-day", "exactly-the-remaining-pages", "below-the-remaining"],
)
async def test_valid_record_is_accepted(lookups, date, count):
    await db.check_record_correct(material_id=MATERIAL_ID, date=date, count=count, today=day(0))

    lookups.get_reading_materials.assert_awaited_once_with()
    lookups.list_first_reading_records.assert_awaited_once_with(material_id=MATERIAL_ID)


async def test_first_record_may_cover_the_whole_material(lookups):
    lookups.list_first_reading_records.return_value = []

    result = await db.check_record_correct(material_id=MATERIAL_ID, date=day(0), count=100, today=day(0))

    assert result is None
    lookups.get_reading_materials.assert_awaited_once_with()
    lookups.list_first_reading_records.assert_awaited_once_with(material_id=MATERIAL_ID)


@pytest.mark.parametrize("offset", [1, 400], ids=["tomorrow", "far-future"])
async def test_future_date_is_rejected_before_any_lookup(lookups, offset):
    with pytest.raises(ValueError, match=r"^Date could not be in the future$"):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(offset), count=1, today=day(0))

    lookups.get_reading_materials.assert_not_awaited()
    lookups.list_first_reading_records.assert_not_awaited()


async def test_date_is_compared_with_the_given_today_not_with_the_clock(lookups, mocker):
    mocker.patch.object(database, "utcnow", side_effect=AssertionError("ambient clock"))

    with pytest.raises(ValueError, match=r"^Date could not be in the future$"):
        await db.check_record_correct(
            material_id=MATERIAL_ID, date=day(-1), count=1, today=day(-2)
        )

    assert (
        await db.check_record_correct(
            material_id=MATERIAL_ID, date=day(-1), count=1, today=day(-1)
        )
    ) is None


@pytest.mark.parametrize("count", [0, -1, -100])
async def test_non_positive_count_is_rejected_before_any_lookup(lookups, count):
    with pytest.raises(ValueError, match=r"^Count must be greater than 0$"):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(0), count=count, today=day(0))

    lookups.get_reading_materials.assert_not_awaited()


@pytest.mark.parametrize(
    "reading",
    [[], [_reading_material(material_id=uid(2))]],
    ids=["nothing-is-read", "another-material-is-read"],
)
async def test_material_that_is_not_being_read_is_rejected(lookups, reading):
    lookups.get_reading_materials.return_value = reading

    with pytest.raises(ValueError, match=f"^No reading material id={MATERIAL_ID} found$"):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(0), count=1, today=day(0))


async def test_material_without_start_date_is_rejected(lookups):
    lookups.get_reading_materials.return_value = [_reading_material(started_at=None)]

    with pytest.raises(ValueError, match=f"^Material id={MATERIAL_ID} is not started$"):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(0), count=1, today=day(0))


async def test_date_before_the_material_start_is_rejected(lookups):
    with pytest.raises(ValueError, match=r"^Date 2024-03-04 is before the material start"):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(-6), count=1, today=day(0))


async def test_date_of_start_is_compared_without_time_of_day(lookups):
    lookups.get_reading_materials.return_value = [
        _reading_material(started_at=midnight(-5).replace(hour=18)),
    ]

    result = await db.check_record_correct(material_id=MATERIAL_ID, date=day(-5), count=1, today=day(0))

    assert result is None
    lookups.list_first_reading_records.assert_awaited_once_with(material_id=MATERIAL_ID)


@pytest.mark.parametrize("count", [11, 1000], ids=["one-page-over", "far-over"])
async def test_more_pages_than_remain_is_rejected(lookups, count):
    with pytest.raises(
        ValueError,
        match=(
            r"^There are more pages than the material remains: "
            r"total pages read 90, material pages 100$"
        ),
    ):
        await db.check_record_correct(material_id=MATERIAL_ID, date=day(0), count=count, today=day(0))


async def test_record_for_an_already_logged_date_is_accepted_current_behaviour(lookups):
    """The (material_id, date) uniqueness is left to the `uix_reading_log` constraint."""
    result = await db.check_record_correct(material_id=MATERIAL_ID, date=day(-1), count=1, today=day(0))

    assert result is None
    lookups.list_first_reading_records.assert_awaited_once_with(material_id=MATERIAL_ID)


def _data_of(*material_ids):
    async def _data():
        for index, material_id in enumerate(material_ids):
            date = day(index - len(material_ids))
            yield date, SimpleNamespace(material_id=material_id, log_id=uid(100 + index))

    return _data


@pytest.fixture
def reading_now(mocker):
    return SimpleNamespace(
        is_log_empty=mocker.patch.object(
            db,
            "is_log_empty",
            mocker.AsyncMock(return_value=False),
        ),
        get_last_material_started=mocker.patch.object(
            materials_db,
            "get_last_material_started",
            mocker.AsyncMock(return_value=uid(9)),
        ),
        get_material=mocker.patch.object(
            materials_db,
            "get_material",
            mocker.AsyncMock(return_value=_started_material(-1)),
        ),
        get_last_open_reread_record=mocker.patch.object(
            db,
            "get_last_open_reread_record",
            mocker.AsyncMock(return_value=None),
        ),
    )


def _started_material(days: int) -> materials_db.Material:
    """Started late in the day, so that a comparison with the time of day is seen."""
    return make_material(material_id=uid(9), started_at=midnight(days).replace(hour=18))


def _reread_record(*, date: datetime.date) -> db.LogRecord:
    return db.LogRecord(material_id=uid(7), count=5, date=date, reread_id=uid(70))


@pytest.mark.parametrize(
    ("first_reading_id", "first_reading_date", "reread_date", "expected"),
    [
        (uid(2), day(-1), None, uid(2)),
        (None, None, None, None),
        (None, None, day(-3), uid(7)),
        (None, day(-1), day(-3), uid(7)),
        (uid(2), None, day(-3), uid(7)),
        (uid(2), day(-1), day(0), uid(7)),
        (uid(2), day(-1), day(-1), uid(2)),
        (uid(2), day(-1), day(-2), uid(2)),
    ],
    ids=[
        "no-reread",
        "nothing",
        "only-the-reread",
        "first-readings-are-completed",
        "first-reading-without-records",
        "reread-is-later",
        "same-day",
        "first-reading-is-later",
    ],
)
def test_pick_reading_now(first_reading_id, first_reading_date, reread_date, expected):
    reread_record = None
    if reread_date is not None:
        reread_record = _reread_record(date=reread_date)

    reading_now = db._pick_reading_now(
        first_reading_id=first_reading_id,
        first_reading_date=first_reading_date,
        reread_record=reread_record,
        last_started=None,
    )

    assert reading_now == expected


@pytest.mark.parametrize(
    ("started", "first_reading_id", "expected"),
    [
        (-2, None, uid(9)),
        (-3, None, uid(9)),
        (-4, None, uid(7)),
        (-2, uid(2), uid(7)),
    ],
    ids=["later", "same-day", "earlier", "first-reading-is-current"],
)
def test_pick_reading_now_with_a_started_material(started, first_reading_id, expected):
    reading_now = db._pick_reading_now(
        first_reading_id=first_reading_id,
        first_reading_date=day(-5),
        reread_record=_reread_record(date=day(-3)),
        last_started=_started_material(started),
    )

    assert reading_now == expected


def test_pick_reading_now_ignores_a_material_without_a_start_date():
    reading_now = db._pick_reading_now(
        first_reading_id=None,
        first_reading_date=None,
        reread_record=_reread_record(date=day(-3)),
        last_started=make_material(started_at=None),
    )

    assert reading_now == uid(7)


async def test_nothing_is_read_now_when_the_log_is_empty(mocker, reading_now):
    reading_now.is_log_empty.return_value = True
    data = mocker.patch.object(db, "data")

    assert await db.get_material_reading_now() is None
    data.assert_not_called()
    reading_now.get_last_material_started.assert_not_awaited()


async def test_material_of_the_last_log_day_is_read_now(mocker, reading_now):
    mocker.patch.object(db, "data", _data_of(uid(1), uid(2), uid(3)))

    assert await db.get_material_reading_now() == uid(3)
    reading_now.get_last_material_started.assert_not_awaited()


async def test_material_reread_after_the_last_first_reading_is_read_now(
    mocker,
    reading_now,
):
    mocker.patch.object(db, "data", _data_of(uid(1), uid(2)))
    reading_now.get_last_open_reread_record.return_value = _reread_record(date=day(0))

    assert await db.get_material_reading_now() == uid(7)
    reading_now.get_last_material_started.assert_not_awaited()
    reading_now.get_material.assert_not_awaited()


async def test_first_reading_wins_the_day_it_shares_with_a_reread(mocker, reading_now):
    mocker.patch.object(db, "data", _data_of(uid(1), uid(2)))
    reading_now.get_last_open_reread_record.return_value = _reread_record(date=day(-1))

    assert await db.get_material_reading_now() == uid(2)


async def test_reread_material_is_read_now_when_nothing_else_is_logged(
    mocker,
    reading_now,
):
    mocker.patch.object(db, "data", _data_of())
    reading_now.get_last_open_reread_record.return_value = _reread_record(date=day(-3))
    reading_now.get_last_material_started.return_value = None

    assert await db.get_material_reading_now() == uid(7)
    reading_now.get_last_material_started.assert_awaited_once_with()
    reading_now.get_material.assert_not_awaited()


@pytest.mark.parametrize(
    ("started", "expected"),
    [(-2, uid(9)), (-3, uid(9)), (-4, uid(7))],
    ids=["later", "same-day", "earlier"],
)
async def test_started_material_competes_with_the_open_reread(
    mocker,
    reading_now,
    started,
    expected,
):
    mocker.patch.object(db, "data", _data_of(uid(1), None))
    reading_now.get_last_open_reread_record.return_value = _reread_record(date=day(-3))
    reading_now.get_material.return_value = _started_material(started)

    assert await db.get_material_reading_now() == expected
    reading_now.get_last_material_started.assert_awaited_once_with()
    reading_now.get_material.assert_awaited_once_with(material_id=uid(9))


async def test_reread_material_is_read_now_when_the_later_material_is_completed(
    mocker,
    reading_now,
):
    """`data()` gives no material once the one logged last is completed."""
    mocker.patch.object(db, "data", _data_of(uid(1), None))
    reading_now.get_last_open_reread_record.return_value = _reread_record(date=day(-9))
    reading_now.get_last_material_started.return_value = None

    assert await db.get_material_reading_now() == uid(7)
    reading_now.get_last_material_started.assert_awaited_once_with()


async def test_last_started_material_is_assumed_when_no_day_is_yielded(mocker, reading_now):
    mocker.patch.object(db, "data", _data_of())

    assert await db.get_material_reading_now() == uid(9)
    reading_now.get_last_material_started.assert_awaited_once_with()
    reading_now.get_material.assert_not_awaited()


async def test_nothing_is_read_now_when_nothing_was_started(mocker, reading_now):
    mocker.patch.object(db, "data", _data_of())
    reading_now.get_last_material_started.return_value = None

    assert await db.get_material_reading_now() is None


@pytest.mark.parametrize("material_id", [MATERIAL_ID, None], ids=["material", "all"])
async def test_log_records_page_is_bound_to_the_material_filter(mocker, material_id):
    expected = pagination.Page(items=[], next_token=None, total_count=0)
    fetch_page = mocker.patch.object(
        pagination,
        "fetch_page",
        mocker.AsyncMock(return_value=expected),
    )

    page = await db.list_log_records_page(
        material_id=material_id,
        params=pagination.PageParams(page_size=2),
    )

    assert page is expected
    kwargs = fetch_page.await_args.kwargs
    assert compile_sql(fetch_page.await_args.args[0]) == compile_sql(
        db._list_log_records_stmt(material_id=material_id),
    )
    assert kwargs["request"].params == {
        "order": "desc",
        "max_items": "2",
        "material_id": str(material_id) if material_id else "",
        "from_date": "",
        "to_date": "",
    }
    key = kwargs["key"]
    assert compile_sql(key.text) == (
        f"to_char(reading_log.date, 'YYYY-MM-DD') || '{SEPARATOR}' "
        '|| reading_log.sort_key COLLATE "C"'
    )
    assert [part.column.name for part in key.parts] == ["date", "sort_key"]
    row = SimpleNamespace(log_id=uid(5), material_id=MATERIAL_ID, count=3, date=day(0))
    assert kwargs["to_item"](row) == db.LogRecord(
        log_id=uid(5),
        material_id=MATERIAL_ID,
        count=3,
        date=day(0),
    )


async def test_log_records_page_is_bound_to_the_date_filters(mocker):
    fetch_page = mocker.patch.object(pagination, "fetch_page", mocker.AsyncMock())

    await db.list_log_records_page(
        material_id=None,
        from_date=day(-3),
        to_date=day(-1),
        params=pagination.PageParams(page_size=2),
    )

    assert compile_sql(fetch_page.await_args.args[0]) == compile_sql(
        db._list_log_records_stmt(from_date=day(-3), to_date=day(-1)),
    )
    assert fetch_page.await_args.kwargs["request"].params == {
        "order": "desc",
        "max_items": "2",
        "material_id": "",
        "from_date": day(-3).isoformat(),
        "to_date": day(-1).isoformat(),
    }


async def test_log_records_page_rejects_token_of_another_material(mocker):
    fetch_page = mocker.patch.object(pagination, "fetch_page", mocker.AsyncMock())
    token = pagination.encode_next_token(
        {"order": "desc", "max_items": "20", "material_id": str(uid(2))},
        {"cursor": "c"},
    )

    with pytest.raises(database.InvalidNextTokenException):
        await db.list_log_records_page(
            material_id=MATERIAL_ID,
            params=pagination.PageParams(next_token=token),
        )

    fetch_page.assert_not_awaited()


def test_max_record_requires_every_field():
    with pytest.raises(ValidationError) as exc_info:
        db.MaxRecord()

    assert sorted(error["loc"] for error in exc_info.value.errors()) == [
        ("count",),
        ("date",),
        ("log_id",),
        ("material_id",),
        ("material_title",),
    ]
