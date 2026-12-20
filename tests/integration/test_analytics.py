import datetime
import uuid
from decimal import Decimal

import pytest

from tests.integration import factories, helpers
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.notes import db as notes_db
from tracker.system import (
    analytics,
    db as system_db,
)


SPAN_SIZE = 7
FIRST_DAY = helpers.day(-6)
LAST_DAY = helpers.day(0)
DAY_BEFORE = helpers.day(-7)
DAY_AFTER = helpers.day(1)
SPAN = analytics.TimeSpan(start=FIRST_DAY, stop=LAST_DAY, span_size=SPAN_SIZE)
ONE_DAY_SPAN = analytics.TimeSpan(start=LAST_DAY, stop=LAST_DAY, span_size=1)


pytestmark = pytest.mark.usefixtures("frozen_clock")


async def _read(read, span: analytics.TimeSpan) -> dict[datetime.date, int]:
    return await read(from_date=span.start, to_date=span.stop)


def _days(
    amounts: dict[datetime.date, int],
    *,
    size: int = SPAN_SIZE,
) -> list[analytics.DayStatistics]:
    return [
        analytics.DayStatistics(
            date=helpers.day(offset),
            amount=amounts.get(helpers.day(offset), 0),
        )
        for offset in range(1 - size, 1)
    ]


async def _log(material_id: uuid.UUID, date: datetime.date, count: int) -> None:
    await factories.insert_log(material_id=material_id, count=count, date=date)


async def _note(material_id: uuid.UUID, added_at: datetime.datetime) -> uuid.UUID:
    return await factories.insert_raw_note(material_id=material_id, added_at=added_at)


async def _completed(
    completed_at: datetime.datetime,
    material_type: enums.MaterialTypesEnum = enums.MaterialTypesEnum.book,
) -> uuid.UUID:
    material_id = await factories.insert_material(material_type=material_type)
    await factories.set_columns(
        models.Materials,
        material_id,
        started_at=helpers.at(helpers.day(-30)),
        completed_at=completed_at,
    )
    return material_id


async def _seed_reading_log() -> tuple[uuid.UUID, uuid.UUID]:
    book = await factories.start_material(material_type=enums.MaterialTypesEnum.book)
    article = await factories.start_material(
        material_type=enums.MaterialTypesEnum.article,
    )
    await _log(book, DAY_BEFORE, 1000)
    await _log(book, FIRST_DAY, 10)
    await _log(book, helpers.day(-3), 20)
    await _log(article, helpers.day(-3), 5)
    await _log(article, LAST_DAY, 7)
    await _log(book, DAY_AFTER, 2000)
    return book, article


READING_IN_SPAN = {FIRST_DAY: 10, helpers.day(-3): 25, LAST_DAY: 7}


async def test_reading_statistics_sum_the_log_per_day_inside_the_inclusive_span():
    await _seed_reading_log()

    stat = await _read(system_db.get_pages_by_day, SPAN)

    assert stat == READING_IN_SPAN


async def test_reading_statistics_of_a_one_day_span():
    await _seed_reading_log()

    assert await _read(system_db.get_pages_by_day, ONE_DAY_SPAN) == {LAST_DAY: 7}


async def _seed_notes() -> None:
    material_id = await factories.insert_material()
    await _note(material_id, helpers.at(DAY_BEFORE, 23, 59, 59))
    await _note(material_id, helpers.at(FIRST_DAY, 0, 0, 0))
    await _note(material_id, helpers.at(helpers.day(-2), 9))
    await _note(material_id, helpers.at(helpers.day(-2), 18))
    await _note(material_id, helpers.at(LAST_DAY, 23, 59, 59))
    await _note(material_id, helpers.at(DAY_AFTER, 0, 0, 0))
    deleted = await _note(material_id, helpers.at(helpers.day(-2), 12))
    await notes_db.delete_note(note_id=deleted)


NOTES_IN_SPAN = {FIRST_DAY: 1, helpers.day(-2): 2, LAST_DAY: 1}


async def test_notes_statistics_count_live_notes_per_day_inside_the_inclusive_span():
    await _seed_notes()

    assert await _read(system_db.get_notes_by_day, SPAN) == NOTES_IN_SPAN


async def _seed_completed_materials() -> None:
    await _completed(helpers.at(DAY_BEFORE, 23, 59, 59))
    await _completed(helpers.at(FIRST_DAY))
    await _completed(helpers.at(helpers.day(-1), 8), enums.MaterialTypesEnum.article)
    await _completed(helpers.at(helpers.day(-1), 20), enums.MaterialTypesEnum.article)
    await _completed(helpers.at(LAST_DAY, 23, 59, 59), enums.MaterialTypesEnum.course)
    await _completed(helpers.at(DAY_AFTER))
    await factories.start_material()
    await factories.insert_material()


COMPLETED_IN_SPAN = {FIRST_DAY: 1, helpers.day(-1): 2, LAST_DAY: 1}


async def test_completed_materials_statistics_count_completions_per_day_inside_the_span():
    await _seed_completed_materials()

    stat = await _read(system_db.get_completed_materials_by_day, SPAN)

    assert stat == COMPLETED_IN_SPAN


async def _seed_repeats() -> tuple[uuid.UUID, uuid.UUID]:
    first, second = uuid.uuid4(), uuid.uuid4()
    await factories.insert_repeat(
        material_id=first,
        repeated_at=helpers.at(DAY_BEFORE, 23, 59, 59),
    )
    await factories.insert_repeat(material_id=first, repeated_at=helpers.at(FIRST_DAY))
    await factories.insert_repeat(
        material_id=first,
        repeated_at=helpers.at(helpers.day(-4), 7),
    )
    await factories.insert_repeat(
        material_id=first,
        repeated_at=helpers.at(helpers.day(-4), 8),
    )
    await factories.insert_repeat(
        material_id=second,
        repeated_at=helpers.at(helpers.day(-4), 9),
    )
    await factories.insert_repeat(
        material_id=second,
        repeated_at=helpers.at(LAST_DAY, 23, 59, 59),
    )
    await factories.insert_repeat(material_id=second, repeated_at=helpers.at(DAY_AFTER))
    return first, second


REPEATS_IN_SPAN = {FIRST_DAY: 1, helpers.day(-4): 3, LAST_DAY: 1}


async def test_repeated_materials_statistics_count_repeats_per_day_inside_the_span():
    await _seed_repeats()

    stat = await _read(system_db.get_repeated_materials_by_day, SPAN)

    assert stat == REPEATS_IN_SPAN


async def _outlined_material(
    *note_dates: datetime.datetime,
    is_outlined: bool = True,
    deleted: list[datetime.datetime] | None = None,
) -> None:
    material_id = await factories.insert_material()
    if is_outlined:
        await materials_db.outline_material(material_id=material_id)
    for added_at in note_dates:
        await _note(material_id, added_at)
    for added_at in deleted or []:
        await notes_db.delete_note(note_id=await _note(material_id, added_at))


async def _seed_outlined_materials() -> None:
    await _outlined_material(helpers.at(FIRST_DAY), helpers.at(helpers.day(-5), 10))
    await _outlined_material(helpers.at(helpers.day(-5), 22))
    await _outlined_material(helpers.at(LAST_DAY, 23, 59, 59))
    # the last note inside the span counts, the later one outside it is ignored
    await _outlined_material(helpers.at(FIRST_DAY, 1), helpers.at(DAY_AFTER))
    await _outlined_material(helpers.at(DAY_BEFORE, 23, 59, 59))
    await _outlined_material(helpers.at(helpers.day(-3)), is_outlined=False)
    await _outlined_material()
    # a deleted note neither counts the material nor moves its day
    await _outlined_material(deleted=[helpers.at(helpers.day(-4))])
    await _outlined_material(
        helpers.at(helpers.day(-5), 3),
        deleted=[helpers.at(helpers.day(-1))],
    )


OUTLINED_IN_SPAN = {FIRST_DAY: 1, helpers.day(-5): 3, LAST_DAY: 1}


async def test_outlined_materials_statistics_use_the_last_note_inside_the_span():
    await _seed_outlined_materials()

    stat = await _read(system_db.get_outlined_materials_by_day, SPAN)

    assert stat == OUTLINED_IN_SPAN


SPAN_STATISTICS = [
    system_db.get_pages_by_day,
    system_db.get_notes_by_day,
    system_db.get_completed_materials_by_day,
    system_db.get_repeated_materials_by_day,
    system_db.get_outlined_materials_by_day,
]


@pytest.mark.parametrize("calculate", SPAN_STATISTICS, ids=lambda fn: fn.__name__)
async def test_span_statistics_on_an_empty_database_are_empty(calculate):
    assert await _read(calculate, SPAN) == {}


@pytest.mark.parametrize("calculate", SPAN_STATISTICS, ids=lambda fn: fn.__name__)
async def test_span_statistics_ignore_rows_outside_the_span(calculate):
    material_id = await factories.start_material()
    await materials_db.outline_material(material_id=material_id)
    for date in (DAY_BEFORE, DAY_AFTER):
        await _log(material_id, date, 5)
        await _note(material_id, helpers.at(date, 12))
        await _completed(helpers.at(date, 12))
        await factories.insert_repeat(
            material_id=material_id,
            repeated_at=helpers.at(date, 12),
        )

    assert await _read(calculate, SPAN) == {}














SPAN_DATES = [helpers.day(offset) for offset in range(-6, 1)]
BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article
COURSE = enums.MaterialTypesEnum.course


async def test_span_total_read_accumulates_per_type_from_everything_read_before_the_span():
    await _seed_reading_log()

    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total == system_db.TotalRead(
        dates=SPAN_DATES,
        series={
            ARTICLE: [0, 0, 0, 5, 5, 5, 12],
            BOOK: [1010, 1010, 1010, 1030, 1030, 1030, 1030],
        },
    )
    assert list(total.series) == [ARTICLE, BOOK]


async def test_span_total_read_sums_materials_of_one_type_and_records_of_one_day():
    first = await factories.start_material(material_type=BOOK)
    second = await factories.start_material(material_type=BOOK)
    for material_id, date, count in [
        (first, helpers.day(-20), 100),
        (second, DAY_BEFORE, 200),
        (first, FIRST_DAY, 1),
        (second, FIRST_DAY, 2),
        (second, helpers.day(-1), 4),
        (first, LAST_DAY, 8),
    ]:
        await _log(material_id, date, count)

    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total.series == {BOOK: [303, 303, 303, 303, 303, 307, 315]}


async def test_span_total_read_keeps_a_type_read_only_before_the_span():
    course = await factories.start_material(material_type=COURSE)
    await _log(course, DAY_BEFORE, 40)

    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total.series == {COURSE: [40] * 7}


async def test_span_total_read_omits_types_read_only_after_the_span_or_never():
    book = await factories.start_material(material_type=BOOK)
    await factories.start_material(material_type=ARTICLE)
    await _log(book, DAY_AFTER, 40)

    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total == system_db.TotalRead(dates=SPAN_DATES, series={})


async def test_span_total_read_omits_a_type_with_only_zero_counts():
    book = await factories.start_material(material_type=BOOK)
    await _log(book, FIRST_DAY, 0)

    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total.series == {}


async def test_span_total_read_skips_logs_of_a_missing_material():
    book = await factories.start_material(material_type=BOOK)
    await _log(book, LAST_DAY, 3)
    await _log(uuid.uuid4(), LAST_DAY, 500)

    total = await system_db.get_total_read(start=ONE_DAY_SPAN.start, stop=ONE_DAY_SPAN.stop)

    assert total == system_db.TotalRead(dates=[LAST_DAY], series={BOOK: [3]})


async def test_span_total_read_of_a_one_day_span():
    await _seed_reading_log()

    total = await system_db.get_total_read(start=ONE_DAY_SPAN.start, stop=ONE_DAY_SPAN.stop)

    assert total == system_db.TotalRead(
        dates=[LAST_DAY],
        series={ARTICLE: [12], BOOK: [1030]},
    )


async def test_span_total_read_on_an_empty_database_has_no_series():
    total = await system_db.get_total_read(start=SPAN.start, stop=SPAN.stop)

    assert total == system_db.TotalRead(dates=SPAN_DATES, series={})


WRAPPERS = {
    "reading": (system_db.get_pages_by_day, _seed_reading_log, READING_IN_SPAN),
    "notes": (system_db.get_notes_by_day, _seed_notes, NOTES_IN_SPAN),
    "completed": (
        system_db.get_completed_materials_by_day,
        _seed_completed_materials,
        COMPLETED_IN_SPAN,
    ),
    "repeated": (
        system_db.get_repeated_materials_by_day,
        _seed_repeats,
        REPEATS_IN_SPAN,
    ),
    "outlined": (
        system_db.get_outlined_materials_by_day,
        _seed_outlined_materials,
        OUTLINED_IN_SPAN,
    ),
}


@pytest.mark.parametrize("name", WRAPPERS)
async def test_get_span_statistics_cover_the_days_up_to_today(name):
    get_statistics, seed, expected = WRAPPERS[name]
    await seed()

    stat = await analytics.get_span_statistics(get_statistics, span_size=SPAN_SIZE, today=helpers.TODAY)

    assert stat.span_size == SPAN_SIZE
    assert stat.data == _days(expected)
    assert (stat.start, stat.stop) == (FIRST_DAY, LAST_DAY)
    assert stat.total == sum(expected.values())
    assert stat.active_days == len(expected)


@pytest.mark.parametrize("name", WRAPPERS)
async def test_get_span_statistics_of_one_day_is_today_only(name):
    get_statistics, seed, expected = WRAPPERS[name]
    await seed()

    stat = await analytics.get_span_statistics(get_statistics, span_size=1, today=helpers.TODAY)

    assert stat.data == [analytics.DayStatistics(date=LAST_DAY, amount=expected[LAST_DAY])]


@pytest.mark.parametrize("name", WRAPPERS)
async def test_get_span_statistics_on_an_empty_database_are_all_zero(name):
    get_statistics, _, _ = WRAPPERS[name]

    stat = await analytics.get_span_statistics(get_statistics, span_size=3, today=helpers.TODAY)

    assert stat.data == _days({}, size=3)
    assert stat.total == 0
    assert stat.mean == Decimal("0.00")
    assert stat.active_days == 0
    assert stat.best_day is None
    assert stat.typical_day == 0.0


@pytest.mark.parametrize("name", WRAPPERS)
async def test_get_span_statistics_reject_an_empty_span(name):
    get_statistics, _, _ = WRAPPERS[name]

    with pytest.raises(analytics.TrendException, match="Start is better than stop"):
        await analytics.get_span_statistics(get_statistics, span_size=0, today=helpers.TODAY)


async def test_get_span_reading_statistics_derives_the_aggregates():
    await _seed_reading_log()

    stat = await analytics.get_span_statistics(system_db.get_pages_by_day, span_size=SPAN_SIZE, today=helpers.TODAY)

    assert (stat.total, stat.active_days) == (42, 3)
    assert (stat.mean, stat.median, stat.typical_day) == (Decimal("6.00"), 0, 10)
    assert stat.best_day == analytics.DayStatistics(date=helpers.day(-3), amount=25)


async def test_get_span_total_read_statistics_covers_the_days_up_to_today():
    await _seed_reading_log()

    total = await analytics.get_span_total_read_statistics(span_size=3, today=helpers.TODAY)

    assert total == system_db.TotalRead(
        dates=[helpers.day(-2), helpers.day(-1), helpers.day(0)],
        series={ARTICLE: [5, 5, 12], BOOK: [1030, 1030, 1030]},
    )


async def test_get_span_total_read_statistics_rejects_an_empty_span():
    with pytest.raises(analytics.TrendException, match="Start is better than stop"):
        await analytics.get_span_total_read_statistics(span_size=0, today=helpers.TODAY)


async def test_span_statistics_render_as_text():
    await _seed_reading_log()

    stat = await analytics.get_span_statistics(system_db.get_pages_by_day, span_size=2, today=helpers.TODAY)

    assert str(stat) == f"{helpers.day(-1)}: 0\n{LAST_DAY}: 7"
    assert stat.days == [str(helpers.day(-1)), str(LAST_DAY)]
    assert stat.values == [0, 7]
    assert stat.data[1].format() == str(LAST_DAY)


def test_span_statistics_reject_a_size_that_differs_from_the_data():
    with pytest.raises(
        analytics.TrendException,
        match="Wrong span size: expected=2, found=1",
    ):
        analytics.SpanStatistics(data=_days({}, size=1), span_size=2)


def test_empty_span_statistics_are_rejected():
    with pytest.raises(analytics.TrendException, match="Span statistics is empty"):
        analytics.SpanStatistics(data=[], span_size=0)


def test_time_span_renders_and_iterates_its_inclusive_days():
    assert SPAN.format() == f"{FIRST_DAY}_{LAST_DAY}"
    assert str(SPAN) == f"[{FIRST_DAY}; {LAST_DAY}]"
    assert list(SPAN.iter()) == [helpers.day(offset) for offset in range(-6, 1)]


def test_time_span_rejects_a_size_that_differs_from_the_dates():
    with pytest.raises(analytics.TrendException, match="Wrong span got"):
        analytics.TimeSpan(start=FIRST_DAY, stop=LAST_DAY, span_size=SPAN_SIZE + 1)
