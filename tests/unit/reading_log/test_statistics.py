import datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest

from tests.unit.helpers import day, midnight, uid
from tracker.common import database
from tracker.models import enums
from tracker.reading_log import db, statistics as st


A, B = uid(0xA), uid(0xB)
BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article
COURSE = enums.MaterialTypesEnum.course


def _log(material_id: UUID, offset: int, count: int = 10, *, log_id: int = 0) -> db.LogRecord:
    return db.LogRecord(
        log_id=UUID(int=log_id or 1000 + offset),
        material_id=material_id,
        count=count,
        date=day(offset),
    )


def _filler(material_id: UUID, offset: int) -> db.LogRecord:
    return db.LogRecord(material_id=material_id, count=0, date=day(offset))


def _tracker_statistics(**overrides) -> st.TrackerStatistics:
    fields = {
        "started_at": day(-9),
        "finished_at": day(0),
        "duration": 10,
        "active_days": 6,
        "mean": 12.5,
        "median": 10.0,
        "pages_read": {BOOK: 60, ARTICLE: 11},
        "materials_completed": {BOOK: 1},
        "total_materials_completed": 1,
        "max_log_record": None,
    }
    return st.TrackerStatistics(**(fields | overrides))


@pytest.mark.parametrize(
    ("total", "duration", "expected"),
    [
        (0, 0, 0),
        (10, 0, 10),
        (0, 5, 0),
        (10, 3, 3),
        (11, 3, 4),
        (5, 2, 2),
        (7, 2, 4),
        (100, 1, 100),
    ],
    ids=[
        "nothing-read",
        "zero-duration-is-one-day",
        "zero-total",
        "rounds-down",
        "rounds-up",
        "half-to-even-down",
        "half-to-even-up",
        "single-day",
    ],
)
def test_log_statistics_mean(total, duration, expected):
    stat = st.LogStatistics(material_id=A, total=total, lost_time=0, duration=duration)

    assert stat.mean == expected
    assert stat.model_dump()["mean"] == expected


def test_tracker_statistics_period_and_total():
    stat = _tracker_statistics(duration=706)

    assert stat.duration_period == "1 years, 11 months, 11 days"
    assert stat.total_pages_read == 71


def test_tracker_statistics_dump_has_no_lost_time_fields():
    assert _tracker_statistics().model_dump().keys() == {
        "started_at",
        "finished_at",
        "duration",
        "active_days",
        "mean",
        "median",
        "pages_read",
        "materials_completed",
        "total_materials_completed",
        "max_log_record",
        "duration_period",
        "total_pages_read",
    }


def test_total_pages_read_of_nothing_is_zero():
    assert _tracker_statistics(pages_read={}).total_pages_read == 0


@pytest.mark.parametrize(
    ("started_at", "finished_at", "expected"),
    [
        (datetime.date(2024, 3, 10), datetime.date(2024, 3, 10), 1),
        (datetime.date(2024, 3, 9), datetime.date(2024, 3, 10), 2),
        (datetime.date(2024, 2, 28), datetime.date(2024, 3, 1), 3),
        (datetime.date(2023, 2, 28), datetime.date(2023, 3, 1), 2),
        (datetime.date(2023, 1, 1), datetime.date(2023, 12, 31), 365),
    ],
    ids=["one-day", "two-days", "leap-february", "common-february", "whole-year"],
)
def test_log_duration_includes_both_ends(started_at, finished_at, expected):
    assert st._calc_log_duration(started_at, finished_at) == expected


@pytest.mark.parametrize(
    ("means", "expected"),
    [
        ({}, 0.0),
        ({COURSE: Decimal(50)}, 0.0),
        ({BOOK: Decimal(20)}, 20.0),
        ({BOOK: Decimal(20), ARTICLE: Decimal(5)}, 12.5),
        ({BOOK: Decimal(20), ARTICLE: Decimal(5), COURSE: Decimal(500)}, 12.5),
        ({BOOK: Decimal("10.01"), ARTICLE: Decimal("10.02"), enums.MaterialTypesEnum.lecture: Decimal(10)}, 10.01),
    ],
    ids=["empty", "only-course", "single", "two-types", "course-is-ignored", "rounded"],
)
def test_tracker_mean_averages_types_except_courses(means, expected):
    source = dict(means)

    assert st._tracker_mean(means) == expected
    assert means == source


def _data_of(*records: db.LogRecord):
    async def _data():
        for record in records:
            yield record.date, record

    return _data


async def test_materials_stat_counts_reading_and_lost_days(mocker):
    mocker.patch.object(
        db,
        "data",
        _data_of(
            _log(A, -4, 10, log_id=1),
            _filler(A, -3),
            _log(A, -2, 5, log_id=2),
            _log(A, -1, 20, log_id=3),
            _filler(A, 0),
        ),
    )

    stat = await st.calculate_materials_stat({A})

    assert stat == {
        A: st.LogStatistics(
            material_id=A,
            total=35,
            lost_time=2,
            duration=3,
            min_record=database.MinMax(log_id=UUID(int=2), material_id=A, date=day(-2), count=5),
            max_record=database.MinMax(log_id=UUID(int=3), material_id=A, date=day(-1), count=20),
        ),
    }
    assert stat[A].mean == 12


async def test_materials_stat_keeps_the_first_of_equal_min_and_max_records(mocker):
    mocker.patch.object(
        db,
        "data",
        _data_of(_log(A, -2, 7, log_id=1), _log(A, -1, 7, log_id=2), _log(A, 0, 7, log_id=3)),
    )

    stat = await st.calculate_materials_stat({A})

    assert stat[A].min_record.log_id == UUID(int=1)
    assert stat[A].max_record.log_id == UUID(int=1)
    assert stat[A].min_record.date == stat[A].max_record.date == day(-2)


async def test_materials_stat_of_a_single_record(mocker):
    mocker.patch.object(db, "data", _data_of(_log(A, 0, 3, log_id=1)))

    stat = await st.calculate_materials_stat({A})

    assert (stat[A].total, stat[A].duration, stat[A].lost_time, stat[A].mean) == (3, 1, 0, 3)
    assert stat[A].min_record == stat[A].max_record
    assert stat[A].min_record.material_title == ""


async def test_materials_stat_separates_materials_and_skips_unrequested_ones(mocker):
    mocker.patch.object(
        db,
        "data",
        _data_of(
            _log(A, -3, 10),
            _log(B, -2, 4),
            _filler(B, -1),
            _log(uid(0xC), -1, 99),
            _log(A, 0, 30),
        ),
    )

    stat = await st.calculate_materials_stat({A, B, uid(0xD)})

    assert stat.keys() == {A, B}
    assert (stat[A].total, stat[A].duration, stat[A].lost_time) == (40, 2, 0)
    assert (stat[B].total, stat[B].duration, stat[B].lost_time) == (4, 1, 1)
    assert (stat[A].min_record.count, stat[A].max_record.count) == (10, 30)
    assert (stat[B].min_record.count, stat[B].max_record.count) == (4, 4)


@pytest.mark.parametrize("material_ids", [set(), {uid(0xD)}], ids=["no-ids", "unknown-id"])
async def test_materials_stat_of_unknown_materials_is_empty(mocker, material_ids):
    mocker.patch.object(db, "data", _data_of(_log(A, 0)))

    assert await st.calculate_materials_stat(material_ids) == {}


async def test_materials_stat_of_empty_log_is_empty(mocker):
    mocker.patch.object(db, "data", _data_of())

    assert await st.calculate_materials_stat({A}) == {}


async def test_zero_count_record_stays_the_minimum_current_behaviour(mocker):
    mocker.patch.object(
        db,
        "data",
        _data_of(_log(A, -1, 0, log_id=1), _log(A, 0, 5, log_id=2)),
    )

    stat = await st.calculate_materials_stat({A})

    assert stat[A].min_record.count == 0
    assert stat[A].max_record.count == 5
    assert (stat[A].duration, stat[A].lost_time) == (1, 1)


async def test_filler_days_of_the_real_log_never_reach_min_max_records(mocker, frozen_now):
    """A material enters `db.data()` through a real record, so a filler day (log_id=None)
    can never be the first record of a material and never builds a MinMax.
    """
    mocker.patch.object(
        db,
        "list_log_records",
        mocker.AsyncMock(
            return_value=[
                _log(A, -6, 10, log_id=1),
                _log(B, -4, 4, log_id=2),
                _log(A, -1, 2, log_id=3),
            ],
        ),
    )
    mocker.patch.object(
        db,
        "get_completion_dates",
        mocker.AsyncMock(return_value={B: midnight(-3)}),
    )

    stat = await st.calculate_materials_stat({A, B})

    assert (stat[A].total, stat[A].duration, stat[A].lost_time) == (12, 2, 3)
    assert (stat[B].total, stat[B].duration, stat[B].lost_time) == (4, 1, 1)
    assert stat[A].min_record.log_id == UUID(int=3)
    assert stat[A].max_record.log_id == UUID(int=1)
    assert stat[B].min_record.log_id == stat[B].max_record.log_id == UUID(int=2)


MAX_RECORD = database.MinMax(
    log_id=uid(2),
    material_id=B,
    material_title="b",
    count=50,
    date=day(0),
)


@pytest.fixture
def tracker_totals(mocker):
    """The four reads the tracker statistics are assembled from."""
    results = {
        "get_log_totals": db.LogTotals(
            started_at=day(-9),
            finished_at=day(0),
            active_days=3,
            median=15.004,
        ),
        "get_type_totals": {
            BOOK: db.TypeTotals(pages=61, mean_per_day=Decimal("15.5")),
            ARTICLE: db.TypeTotals(pages=20, mean_per_day=Decimal(5)),
        },
        "get_completed_counts": {BOOK: 2, ARTICLE: 3},
        "get_max_record": MAX_RECORD,
    }
    return {
        name: mocker.patch.object(db, name, mocker.AsyncMock(return_value=result))
        for name, result in results.items()
    }


async def test_tracker_statistics_are_assembled_from_the_totals(tracker_totals):
    stat = await st.get_tracker_statistics()

    assert stat == st.TrackerStatistics(
        started_at=day(-9),
        finished_at=day(0),
        duration=10,
        active_days=3,
        mean=10.25,
        median=15.0,
        pages_read={BOOK: 61, ARTICLE: 20},
        materials_completed={BOOK: 2, ARTICLE: 3},
        total_materials_completed=5,
        max_log_record=MAX_RECORD,
    )
    assert stat.total_pages_read == 81
    assert stat.duration_period == "10 days"
    for read in tracker_totals.values():
        read.assert_awaited_once_with()


async def test_tracker_statistics_of_a_single_log_day(tracker_totals):
    tracker_totals["get_log_totals"].return_value = db.LogTotals(
        started_at=day(0),
        finished_at=day(0),
        active_days=1,
        median=8,
    )
    tracker_totals["get_type_totals"].return_value = {
        BOOK: db.TypeTotals(pages=8, mean_per_day=Decimal(8)),
    }
    tracker_totals["get_completed_counts"].return_value = {}
    tracker_totals["get_max_record"].return_value = None

    stat = await st.get_tracker_statistics()

    assert (stat.started_at, stat.finished_at, stat.duration) == (day(0), day(0), 1)
    assert (stat.active_days, stat.median) == (1, 8)
    assert stat.total_materials_completed == 0
    assert stat.materials_completed == {}
    assert stat.max_log_record is None


async def test_tracker_statistics_of_empty_log_are_none(tracker_totals):
    tracker_totals["get_log_totals"].return_value = None

    assert await st.get_tracker_statistics() is None


async def test_tracker_statistics_without_types_have_a_zero_mean(tracker_totals):
    """Reachable only when every log record points to a material that no longer exists."""
    tracker_totals["get_type_totals"].return_value = {}

    stat = await st.get_tracker_statistics()

    assert stat.mean == 0.0
    assert stat.pages_read == {}
    assert stat.active_days == 3


async def test_tracker_mean_of_the_statistics_ignores_courses(tracker_totals):
    tracker_totals["get_type_totals"].return_value = {
        BOOK: db.TypeTotals(pages=30, mean_per_day=Decimal(10)),
        COURSE: db.TypeTotals(pages=4, mean_per_day=Decimal(1)),
    }

    stat = await st.get_tracker_statistics()

    assert stat.mean == 10.0
    assert stat.pages_read == {BOOK: 30, COURSE: 4}
