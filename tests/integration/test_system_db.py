import datetime
import re
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.integration import factories, helpers
from tracker.common import database
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.system import (
    analytics,
    db as system_db,
    schemas,
)


D = datetime.date
BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article
COURSE = enums.MaterialTypesEnum.course
MISSING_ID = uuid.UUID("00000000-0000-4000-8000-000000000000")


pytestmark = pytest.mark.usefixtures("frozen_clock")

_log = factories.log_pages
_note = factories.write_note


async def _material_with_logs(*, pages: int = 100) -> uuid.UUID:
    """Read 10, 20 and 5 pages five, four and two days before the frozen today."""
    material_id = await factories.start_material(pages=pages, started_days_ago=6)
    for days_ago, count in [(5, 10), (4, 20), (2, 5)]:
        await factories.insert_log(
            material_id=material_id,
            count=count,
            date=helpers.day(-days_ago),
        )
    return material_id


async def test_material_pages_by_day_hold_every_record_of_the_material():
    material_id = await _material_with_logs()

    by_day = await system_db.get_material_pages_by_day(material_id=material_id)

    assert by_day == {helpers.day(-5): 10, helpers.day(-4): 20, helpers.day(-2): 5}


async def test_material_pages_by_day_skip_the_records_of_other_materials():
    first = await factories.start_material(started_days_ago=6)
    second = await factories.start_material(started_days_ago=6)
    await factories.insert_log(material_id=first, count=10, date=helpers.day(-5))
    await factories.insert_log(material_id=second, count=7, date=helpers.day(-5))
    await factories.insert_log(material_id=second, count=6, date=helpers.day(0))

    assert await system_db.get_material_pages_by_day(material_id=first) == {
        helpers.day(-5): 10,
    }
    assert await system_db.get_material_pages_by_day(material_id=second) == {
        helpers.day(-5): 7,
        helpers.day(0): 6,
    }


async def test_material_pages_by_day_of_a_material_without_logs_are_empty():
    await _material_with_logs()
    without_logs = await factories.start_material()

    assert await system_db.get_material_pages_by_day(material_id=without_logs) == {}
    assert await system_db.get_material_pages_by_day(material_id=MISSING_ID) == {}


def _progress_days(*totals: tuple[int, int]) -> list[system_db.ProgressDay]:
    return [
        system_db.ProgressDay(date=helpers.day(offset), total=total)
        for offset, total in totals
    ]


async def test_reading_progress_covers_the_days_from_the_first_to_the_last_record():
    material_id = await _material_with_logs(pages=100)

    progress = await system_db.get_reading_progress(material_id=material_id, last_days=100)

    assert progress == system_db.ReadingProgress(
        pages=100,
        days=_progress_days((-5, 10), (-4, 30), (-3, 30), (-2, 35)),
    )


@pytest.mark.parametrize(
    ("last_days", "expected"),
    [
        (1, [(-2, 35)]),
        (3, [(-4, 30), (-3, 30), (-2, 35)]),
        (4, [(-5, 10), (-4, 30), (-3, 30), (-2, 35)]),
        (5, [(-5, 10), (-4, 30), (-3, 30), (-2, 35)]),
    ],
    ids=["one", "one-less-than-the-log", "exactly-the-log", "more-than-the-log"],
)
async def test_reading_progress_keeps_the_last_days(last_days, expected):
    material_id = await _material_with_logs()

    progress = await system_db.get_reading_progress(
        material_id=material_id,
        last_days=last_days,
    )

    assert progress.days == _progress_days(*expected)


async def test_reading_progress_keeps_the_days_another_material_was_read_in():
    first = await factories.start_material(started_days_ago=6)
    second = await factories.start_material(started_days_ago=6)
    await factories.insert_log(material_id=first, count=10, date=helpers.day(-5))
    await factories.insert_log(material_id=second, count=7, date=helpers.day(-3))
    await factories.insert_log(material_id=first, count=5, date=helpers.day(-2))

    progress = await system_db.get_reading_progress(material_id=first, last_days=100)

    assert progress.days == _progress_days((-5, 10), (-4, 10), (-3, 10), (-2, 15))


async def test_reading_progress_of_a_material_without_logs_has_no_days():
    await _material_with_logs()
    material_id = await factories.start_material(pages=50)

    progress = await system_db.get_reading_progress(material_id=material_id, last_days=7)

    assert progress == system_db.ReadingProgress(pages=50, days=[])


async def test_reading_progress_raises_not_found_for_a_missing_material():
    with pytest.raises(ExceptionGroup) as error:
        await system_db.get_reading_progress(material_id=MISSING_ID, last_days=7)

    assert error.group_contains(database.NotFoundException, match=str(MISSING_ID))


async def _complete(
    material_type: enums.MaterialTypesEnum,
    *,
    outlined: int,
    not_outlined: int,
):
    for index in range(outlined + not_outlined):
        material_id = await factories.complete_material(material_type=material_type)
        if index < outlined:
            await materials_db.outline_material(material_id=material_id)


async def test_calculate_outline_percentage_counts_completed_materials_by_type():
    await _complete(enums.MaterialTypesEnum.book, outlined=2, not_outlined=1)
    await _complete(enums.MaterialTypesEnum.article, outlined=0, not_outlined=3)
    await _complete(enums.MaterialTypesEnum.course, outlined=1, not_outlined=0)
    queued = await factories.insert_material(
        material_type=enums.MaterialTypesEnum.lecture,
    )
    reading = await factories.start_material(
        material_type=enums.MaterialTypesEnum.audiobook,
    )
    await materials_db.outline_material(material_id=queued)
    await materials_db.outline_material(material_id=reading)

    stat = await system_db._calculate_outline_percentage()

    assert stat == {
        enums.MaterialTypesEnum.book: {True: 2, False: 1},
        enums.MaterialTypesEnum.article: {False: 3},
        enums.MaterialTypesEnum.course: {True: 1},
    }


async def test_calculate_outline_percentage_on_an_empty_database_is_empty():
    assert await system_db._calculate_outline_percentage() == {}


async def test_outline_share_lists_the_types_with_completed_materials_in_name_order():
    await _complete(BOOK, outlined=2, not_outlined=1)
    await _complete(ARTICLE, outlined=0, not_outlined=3)
    await _complete(COURSE, outlined=1, not_outlined=0)
    queued = await factories.insert_material(material_type=enums.MaterialTypesEnum.lecture)
    reading = await factories.start_material(
        material_type=enums.MaterialTypesEnum.audiobook,
    )
    await materials_db.outline_material(material_id=queued)
    await materials_db.outline_material(material_id=reading)

    share = await system_db.get_outline_share()

    assert share == [
        system_db.OutlineShare(material_type=ARTICLE, outlined=0, total=3),
        system_db.OutlineShare(material_type=BOOK, outlined=2, total=3),
        system_db.OutlineShare(material_type=COURSE, outlined=1, total=1),
    ]


async def test_outline_share_on_an_empty_database_is_empty():
    assert await system_db.get_outline_share() == []


async def _seed_pages() -> uuid.UUID:
    """Seed the logs of two materials and return the id of the second one."""
    first = await factories.start_material(started_days_ago=30)
    second = await factories.start_material(started_days_ago=30, title="Second")
    await _log(first, helpers.day(-6), 100)
    await _log(first, helpers.day(-5), 10)
    await _log(second, helpers.day(-5), 5)
    await _log(MISSING_ID, helpers.day(-5), 1)
    # a zero record alone does not make the day
    await _log(first, helpers.day(-4), 0)
    await _log(first, helpers.day(-3), 0)
    await _log(second, helpers.day(-3), 7)
    await _log(first, helpers.day(0), 20)
    await _log(first, helpers.day(1), 40)
    return second


async def test_pages_by_day_sum_every_material_and_skip_the_days_of_zero_records():
    await _seed_pages()

    pages = await system_db.get_pages_by_day()

    assert pages == {
        helpers.day(-6): 100,
        helpers.day(-5): 16,
        helpers.day(-3): 7,
        helpers.day(0): 20,
        helpers.day(1): 40,
    }


async def test_whole_history_by_day_skips_the_rows_without_a_day():
    await factories.start_material()
    completed = await factories.complete_material(completed=helpers.day(-2))
    await factories.insert_repeat(
        material_id=completed, repeated_at=helpers.at(helpers.day(-1))
    )

    completions = await system_db.get_completed_materials_by_day(
        from_date=None, to_date=None
    )
    repeats = await system_db.get_repeated_materials_by_day(from_date=None, to_date=None)

    assert completions == {helpers.day(-2): 1}
    assert repeats == {helpers.day(-1): 1}


async def test_pages_by_day_start_from_the_inclusive_date():
    await _seed_pages()

    pages = await system_db.get_pages_by_day(from_date=helpers.day(-5))

    assert pages == {
        helpers.day(-5): 16,
        helpers.day(-3): 7,
        helpers.day(0): 20,
        helpers.day(1): 40,
    }


async def test_pages_by_day_stop_at_the_inclusive_date():
    await _seed_pages()

    pages = await system_db.get_pages_by_day(
        from_date=helpers.day(-5),
        to_date=helpers.day(0),
    )

    assert pages == {helpers.day(-5): 16, helpers.day(-3): 7, helpers.day(0): 20}
    assert await system_db.get_pages_by_day(to_date=helpers.day(-6)) == {
        helpers.day(-6): 100,
    }


async def test_pages_by_day_after_the_last_log_are_empty():
    await _seed_pages()

    assert await system_db.get_pages_by_day(from_date=helpers.day(2)) == {}


async def _seed_notes() -> None:
    first = await factories.insert_material()
    second = await factories.insert_material()
    await _note(first, helpers.at(helpers.day(-6), 23, 59, 59))
    await _note(first, helpers.at(helpers.day(-5), 0, 0, 0))
    await _note(second, helpers.at(helpers.day(-5), 12))
    await _note(MISSING_ID, helpers.at(helpers.day(-5), 23, 59, 59))
    await _note(first, helpers.at(helpers.day(-5), 13), is_deleted=True)
    # a deleted note alone does not make the day
    await _note(first, helpers.at(helpers.day(-4), 13), is_deleted=True)
    await _note(first, helpers.at(helpers.day(0), 8))
    await _note(first, helpers.at(helpers.day(1), 0, 0, 0))


async def test_notes_by_day_count_the_live_notes_of_every_material():
    await _seed_notes()

    notes = await system_db.get_notes_by_day()

    assert notes == {
        helpers.day(-6): 1,
        helpers.day(-5): 3,
        helpers.day(0): 1,
        helpers.day(1): 1,
    }


async def test_notes_by_day_start_from_the_inclusive_date():
    await _seed_notes()

    notes = await system_db.get_notes_by_day(from_date=helpers.day(-5))

    assert notes == {helpers.day(-5): 3, helpers.day(0): 1, helpers.day(1): 1}


async def test_notes_by_day_stop_at_the_inclusive_date():
    await _seed_notes()

    notes = await system_db.get_notes_by_day(
        from_date=helpers.day(-5),
        to_date=helpers.day(0),
    )

    assert notes == {helpers.day(-5): 3, helpers.day(0): 1}
    assert await system_db.get_notes_by_day(to_date=helpers.day(-6)) == {
        helpers.day(-6): 1,
    }


@pytest.mark.parametrize("get_by_day", [system_db.get_pages_by_day, system_db.get_notes_by_day])
async def test_the_last_day_there_is_leaves_the_range_open(get_by_day):
    await _seed_notes()
    await _seed_pages()

    assert await get_by_day(to_date=D.max) == await get_by_day()


async def test_notes_of_the_last_moment_of_a_day_belong_to_it():
    material_id = await factories.insert_material()
    last_moment = helpers.at(helpers.day(-1)) + datetime.timedelta(days=1, microseconds=-1)
    await _note(material_id, last_moment)

    yesterday = await system_db.get_notes_by_day(to_date=helpers.day(-1))
    today = await system_db.get_notes_by_day(from_date=helpers.day(0))

    assert yesterday == {helpers.day(-1): 1}
    assert today == {}


NOTES_INDEX = "ix_notes_added_at"
LAST_WEEK = {"from_date": helpers.day(-6), "to_date": helpers.day(0)}
HISTORY_DAYS = 2000


async def _fill_with_history(conn: AsyncConnection) -> None:
    """Add a completed material, a note and a repeat for each day: a range selects few rows.

    On an almost empty table every index costs the same, and the planner takes any.
    """
    materials, notes, repeats = [], [], []
    for days_ago in range(HISTORY_DAYS):
        row_id = uuid.uuid4()
        moment = helpers.at(helpers.day(-days_ago))
        materials.append(
            {
                "material_id": row_id,
                "title": str(row_id),
                "authors": "Author",
                "pages": 1,
                "added_at": moment,
                "started_at": moment,
                "completed_at": moment,
                "sort_key": str(row_id),
            }
        )
        notes.append(
            {
                "note_id": row_id,
                "note_number": days_ago + 1,
                "material_id": row_id,
                "content": "Note.",
                "chapter": "",
                "page": 1,
                "added_at": moment,
                "sort_key": str(row_id),
            }
        )
        repeats.append(
            {"repeat_id": row_id, "material_id": row_id, "repeated_at": moment},
        )
    await conn.execute(models.Materials.insert(), materials)
    await conn.execute(models.Notes.insert(), notes)
    await conn.execute(models.Repeats.insert(), repeats)
    await conn.exec_driver_sql("ANALYZE materials, notes, repeats")


# `_running_count` is not here: it reads the whole history, which no index narrows.
@pytest.mark.parametrize(
    ("read", "table", "index"),
    [
        (lambda: system_db.get_notes_by_day(**LAST_WEEK), "notes", NOTES_INDEX),
        (
            lambda: system_db.get_outlined_materials_by_day(**LAST_WEEK),
            "notes",
            NOTES_INDEX,
        ),
        (
            lambda: system_db.get_note_density(months=2, today=helpers.TODAY),
            "notes",
            NOTES_INDEX,
        ),
        (
            lambda: system_db.get_completed_materials_by_day(**LAST_WEEK),
            "materials",
            "ix_materials_completed_at_sort_key",
        ),
        (
            lambda: system_db.get_repeated_materials_by_day(**LAST_WEEK),
            "repeats",
            "ix_repeats_repeated_at",
        ),
    ],
    ids=["notes", "outlined", "density", "completed", "repeated"],
)
async def test_a_range_of_days_is_read_from_the_index(read, table, index):
    with helpers.captured_statements() as statements:
        await read()

    ranges = [
        (statement, parameters)
        for statement, parameters in statements
        if f"FROM {table}" in statement
    ]
    assert ranges
    async with database.engine.connect() as conn:
        await _fill_with_history(conn)
        plans = [
            await helpers.explain_on(conn, statement, parameters)
            for statement, parameters in ranges
        ]
        await conn.rollback()

    for plan in plans:
        assert index in plan, plan
        # the bounds are an index condition, not a filter over the whole index
        [condition] = re.findall(r"Index Cond: .*_at .*", plan)
        assert len(re.findall(r"(?:added|completed|repeated)_at [<>]", condition)) == 2, plan


@pytest.mark.parametrize(
    "get_by_day",
    [system_db.get_pages_by_day, system_db.get_notes_by_day],
    ids=lambda fn: fn.__name__,
)
async def test_amounts_by_day_on_an_empty_database_are_empty(get_by_day):
    assert await get_by_day() == {}
    assert await get_by_day(from_date=helpers.day(-5)) == {}


CALENDAR_START = D(2023, 3, 11)


async def test_activity_calendar_holds_the_active_days_of_the_53_weeks_up_to_today():
    material_id = await factories.start_material(started=D(2023, 1, 1))
    await _log(material_id, D(2023, 3, 10), 1000)
    await _log(material_id, CALENDAR_START, 11)
    await _log(material_id, helpers.day(-1), 0)
    await _log(material_id, helpers.day(0), 15)
    await _log(material_id, helpers.day(1), 2000)
    await _note(material_id, helpers.at(D(2023, 3, 10), 23, 59, 59))
    await _note(material_id, helpers.at(D(2023, 3, 12), 0, 0, 0))
    await _note(material_id, helpers.at(helpers.day(-2), 9))
    await _note(material_id, helpers.at(helpers.day(-2), 10))
    await _note(material_id, helpers.at(helpers.day(-2), 11), is_deleted=True)
    await _note(material_id, helpers.at(helpers.day(0), 23, 59, 59))
    await _note(material_id, helpers.at(helpers.day(1), 0, 0, 0))

    calendar = await system_db.get_activity_calendar(today=helpers.TODAY)

    assert calendar == system_db.ActivityCalendar(
        start=CALENDAR_START,
        stop=helpers.TODAY,
        days=[
            system_db.ActivityDay(date=CALENDAR_START, pages=11, notes=0),
            system_db.ActivityDay(date=D(2023, 3, 12), pages=0, notes=1),
            system_db.ActivityDay(date=helpers.day(-2), pages=0, notes=2),
            system_db.ActivityDay(date=helpers.day(0), pages=15, notes=1),
        ],
    )
    assert (calendar.stop - calendar.start).days + 1 == 53 * 7


async def test_activity_calendar_on_an_empty_database_has_no_days():
    calendar = await system_db.get_activity_calendar(today=helpers.TODAY)

    assert calendar == system_db.ActivityCalendar(
        start=CALENDAR_START,
        stop=helpers.TODAY,
        days=[],
    )


async def _outline_ready() -> int:
    return await system_db.count_outline_ready()


async def _completed(
    *,
    notes: int = 0,
    deleted_notes: int = 0,
    completed_at: datetime.datetime | None = None,
    is_outlined: bool = False,
    title: str | None = None,
    material_type: enums.MaterialTypesEnum = BOOK,
) -> uuid.UUID:
    material_id = await factories.insert_material(title=title, material_type=material_type)
    await factories.set_columns(
        models.Materials,
        material_id,
        started_at=helpers.at(helpers.day(-60)),
        completed_at=completed_at or helpers.at(helpers.day(-30)),
        is_outlined=is_outlined,
    )
    for _ in range(notes):
        await _note(material_id, helpers.at(helpers.day(-40)))
    for _ in range(deleted_notes):
        await _note(material_id, helpers.at(helpers.day(-40)), is_deleted=True)
    return material_id


async def _with_notes(material_id: uuid.UUID, notes: int) -> uuid.UUID:
    for _ in range(notes):
        await _note(material_id, helpers.at(helpers.day(-40)))
    return material_id


async def test_outline_candidates_have_most_live_notes_first_then_the_latest_completed():
    one_note_older = await _completed(notes=1, completed_at=helpers.at(helpers.day(-9)))
    three_notes = await _completed(
        notes=3,
        completed_at=helpers.at(helpers.day(-20), 10, 20, 30),
        title="Three notes",
        material_type=ARTICLE,
    )
    without_notes_latest = await _completed(completed_at=helpers.at(helpers.day(0)))
    one_note_newer = await _completed(notes=1, completed_at=helpers.at(helpers.day(-8)))
    # the deleted notes leave it behind the material with three live ones
    two_live_notes = await _completed(
        notes=2,
        deleted_notes=5,
        completed_at=helpers.at(helpers.day(-1)),
    )
    only_deleted_notes = await _completed(
        deleted_notes=4,
        completed_at=helpers.at(helpers.day(-2)),
    )

    candidates = await system_db.list_outline_candidates()

    assert [(c.material_id, c.notes_count) for c in candidates] == [
        (three_notes, 3),
        (two_live_notes, 2),
        (one_note_newer, 1),
        (one_note_older, 1),
        (without_notes_latest, 0),
        (only_deleted_notes, 0),
    ]
    assert candidates[0] == system_db.OutlineCandidate(
        material_id=three_notes,
        title="Three notes",
        material_type=ARTICLE,
        notes_count=3,
        completed_at=helpers.at(helpers.day(-20), 10, 20, 30),
    )


async def test_outline_candidates_skip_outlined_and_not_completed_materials():
    candidate = await _completed(notes=1)
    await _completed(notes=9, is_outlined=True)
    await _with_notes(await factories.start_material(), 9)
    await _with_notes(await factories.insert_material(), 9)
    outlined_while_reading = await _with_notes(await factories.start_material(), 9)
    await materials_db.outline_material(material_id=outlined_while_reading)

    candidates = await system_db.list_outline_candidates()

    assert [c.material_id for c in candidates] == [candidate]
    assert await _outline_ready() == 1


async def test_outline_candidates_of_equal_rank_follow_the_sort_key():
    material_ids = [await _completed(notes=1) for _ in range(4)]
    rows = await helpers.fetch_table(models.Materials, models.Materials.c.sort_key)

    candidates = await system_db.list_outline_candidates()

    assert [c.material_id for c in candidates] == [row["material_id"] for row in rows]
    assert {c.material_id for c in candidates} == set(material_ids)


@pytest.mark.parametrize("extra", [0, 1], ids=["exactly-the-limit", "one-over-the-limit"])
async def test_outline_candidates_are_limited_to_ten(extra):
    material_ids = [
        await _completed(notes=1, completed_at=helpers.at(helpers.day(-number)))
        for number in range(10 + extra)
    ]
    await _completed(notes=5, is_outlined=True)

    candidates = await system_db.list_outline_candidates()

    assert [c.material_id for c in candidates] == material_ids[:10]
    assert await _outline_ready() == 10 + extra


async def test_outline_candidates_with_more_notes_push_out_the_latest_completed():
    latest = [
        await _completed(completed_at=helpers.at(helpers.day(-number)))
        for number in range(10)
    ]
    old_with_note = await _completed(notes=1, completed_at=helpers.at(helpers.day(-300)))

    candidates = await system_db.list_outline_candidates()

    assert [c.material_id for c in candidates] == [old_with_note, *latest[:9]]


async def test_outline_candidates_on_an_empty_database_are_empty():
    assert await system_db.list_outline_candidates() == []


async def test_outline_ready_counts_completed_not_outlined_materials_with_live_notes():
    await _completed(notes=1)
    await _completed(notes=3, deleted_notes=2)
    await _completed()
    await _completed(deleted_notes=2)
    await _completed(notes=2, is_outlined=True)
    await _with_notes(await factories.start_material(), 2)
    await _with_notes(await factories.insert_material(), 2)
    await _note(MISSING_ID, helpers.at(helpers.day(-1)))

    assert await system_db.count_outline_ready() == 2


async def test_overview_on_an_empty_database_is_empty():
    overview = await analytics.get_overview(today=helpers.TODAY)

    assert overview == analytics.Overview(
        today=helpers.TODAY,
        pages_today=0,
        notes_today=0,
        reading_streak=analytics.Streak(current=0, longest=0),
        notes_streak=analytics.Streak(current=0, longest=0),
        pages_this_month=0,
        projected_pages=0,
        notes_this_month=0,
        best_notes_month=None,
        outline_ready=0,
        total_pages=0,
        total_notes=0,
        active_days=0,
        pages_goal=0,
        notes_goal=1,
        repeat_streak=analytics.Streak(current=0, longest=0),
        repeats_today=0,
        repeat_due=0,
        pages_last_7_days=0,
        pages_previous_7_days=0,
        closest_material=None,
    )


async def test_overview_folds_the_days_of_reading_and_of_notes():
    second_id = await _seed_pages()
    await _seed_notes()

    overview = await analytics.get_overview(today=helpers.TODAY)

    assert overview == analytics.Overview(
        today=helpers.TODAY,
        pages_today=20,
        notes_today=1,
        reading_streak=analytics.Streak(current=1, longest=2),
        notes_streak=analytics.Streak(current=1, longest=2),
        # the day after today counts nowhere: a session dated ahead is not done yet
        pages_this_month=143,
        # 7 tracked days hold 100, 16, 7 and 20: median 18, 4 of 7 days, 16 days left
        projected_pages=165,
        notes_this_month=5,
        best_notes_month=analytics.MonthAmount(month=D(2024, 3, 1), amount=5),
        outline_ready=0,
        total_pages=143,
        total_notes=5,
        active_days=4,
        # the 6 days up to yesterday hold 100, 16 and 7
        pages_goal=16,
        notes_goal=1,
        repeat_streak=analytics.Streak(current=0, longest=0),
        repeats_today=0,
        repeat_due=0,
        pages_last_7_days=143,
        pages_previous_7_days=0,
        # the first material is read past its end, the second has 12 of 100 pages read
        closest_material=analytics.ClosestMaterial(
            material_id=second_id,
            title="Second",
            material_type=BOOK,
            remaining_pages=88,
            # 12 pages in 2 days: 6 a day
            remaining_days=15,
        ),
    )


async def test_closest_material_has_the_days_left_of_the_reading_page():
    slow_id = await factories.start_material(pages=45, started_days_ago=6)
    fast_id = await factories.start_material(pages=500, started_days_ago=6)
    await _log(slow_id, helpers.day(-3), 5)
    await _log(slow_id, helpers.day(-2), 0)
    await _log(slow_id, helpers.day(-1), 10)
    await _log(fast_id, helpers.day(-1), 100)

    overview = await analytics.get_overview(today=helpers.TODAY)

    page = {
        item.material_id: item.remaining_days
        for item in await materials_db.list_reading_progress()
    }
    assert page == {slow_id: 4, fast_id: 4}
    assert overview.closest_material is not None
    assert overview.closest_material.remaining_days == page[slow_id]


@pytest.mark.parametrize(
    ("offsets", "current", "longest"),
    [
        ([0, -1, -2], 3, 3),
        ([-1, -2], 2, 2),
        ([-2, -3], 0, 2),
        ([0, -2, -3, -4], 1, 3),
        ([-1, -3, -4, -5, -6], 1, 4),
        ([1, 0, -1], 2, 2),
        ([1], 0, 0),
        ([2, 1, -1], 1, 1),
        (list(range(-16, 1)), 17, 17),
        (list(range(-80, -74)), 0, 6),
    ],
    ids=[
        "up-to-today",
        "up-to-yesterday",
        "broken-two-days-ago",
        "gap-before-today",
        "longest-in-the-past",
        "a-day-after-today-is-not-counted",
        "only-after-today-is-no-run",
        "after-today-and-yesterday",
        "over-a-month-border",
        "over-a-year-border",
    ],
)
async def test_overview_measures_the_runs_of_consecutive_days(offsets, current, longest):
    material_id = await factories.start_material(started=D(2023, 1, 1))
    for offset in offsets:
        await _log(material_id, helpers.day(offset), 5)
        await _note(material_id, helpers.at(helpers.day(offset), 12))

    overview = await analytics.get_overview(today=helpers.TODAY)

    streak = analytics.Streak(current=current, longest=longest)
    assert overview.reading_streak == streak
    assert overview.notes_streak == streak


async def test_overview_takes_the_pace_from_the_last_30_days():
    material_id = await factories.start_material(started=D(2023, 1, 1))
    await _log(material_id, helpers.day(-30), 1000)
    await _log(material_id, helpers.day(-29), 10)
    await _log(material_id, helpers.day(-1), 30)
    await _log(material_id, helpers.day(0), 70)
    await _log(material_id, helpers.day(1), 2000)

    overview = await analytics.get_overview(today=helpers.TODAY)

    # 10, 30 and 70: median 30, 3 of 30 days, 16 days left
    assert overview.projected_pages == 48


async def test_overview_keeps_the_month_inside_its_borders():
    material_id = await factories.start_material(started=D(2023, 1, 1))
    await _log(material_id, D(2024, 2, 29), 1000)
    await _log(material_id, D(2024, 3, 1), 10)
    await _log(material_id, helpers.TODAY, 5)
    await _log(material_id, helpers.day(1), 2000)
    await _note(material_id, helpers.at(D(2024, 2, 29), 23, 59, 59))
    await _note(material_id, helpers.at(D(2024, 3, 1), 0, 0, 0))

    overview = await analytics.get_overview(today=helpers.TODAY)

    assert overview.pages_this_month == 15
    assert overview.notes_this_month == 1


async def test_best_notes_month_is_the_earliest_of_the_equal_ones():
    material_id = await factories.start_material(started=D(2022, 1, 1))
    for added_at in [
        helpers.at(D(2023, 12, 31), 23, 59, 59),
        helpers.at(D(2024, 1, 1), 0, 0, 0),
        helpers.at(D(2024, 1, 31), 12),
        helpers.at(D(2023, 5, 1), 12),
        helpers.at(D(2023, 5, 31), 12),
    ]:
        await _note(material_id, added_at)
    await _note(material_id, helpers.at(D(2024, 2, 1), 12), is_deleted=True)

    overview = await analytics.get_overview(today=helpers.TODAY)

    assert overview.best_notes_month == analytics.MonthAmount(month=D(2023, 5, 1), amount=2)


async def _seed_density() -> None:
    """Rows on both sides of the four months ending in the frozen March 2024."""
    book = await factories.start_material(material_type=BOOK, started=D(2023, 1, 1))
    article = await factories.start_material(material_type=ARTICLE, started=D(2023, 1, 1))
    for material_id, date, count in [
        (book, D(2023, 11, 30), 1000),
        (book, D(2023, 12, 1), 10),
        (book, D(2023, 12, 31), 20),
        (article, D(2023, 12, 31), 5),
        (book, D(2024, 1, 1), 40),
        (article, D(2024, 2, 29), 50),
        (MISSING_ID, D(2024, 2, 29), 7),
        (book, D(2024, 3, 1), 0),
        (book, D(2024, 3, 15), 60),
        (book, D(2024, 3, 16), 2000),
    ]:
        await _log(material_id, date, count)
    for material_id, added_at in [
        (book, helpers.at(D(2023, 11, 30), 23, 59, 59)),
        (book, helpers.at(D(2023, 12, 1), 0, 0, 0)),
        (book, helpers.at(D(2023, 12, 31), 23, 59, 59)),
        (article, helpers.at(D(2024, 1, 1), 0, 0, 0)),
        (article, helpers.at(D(2024, 1, 31), 23, 59, 59)),
        (MISSING_ID, helpers.at(D(2024, 1, 15), 12)),
        (book, helpers.at(D(2024, 3, 15), 23, 59, 59)),
        (book, helpers.at(D(2024, 3, 16), 0, 0, 0)),
    ]:
        await _note(material_id, added_at)
    await _note(book, helpers.at(D(2024, 2, 10), 12), is_deleted=True)


async def test_note_density_buckets_the_months_across_the_year_boundary():
    await _seed_density()

    density = await system_db.get_note_density(months=4, today=helpers.TODAY)

    assert [month.model_dump() for month in density.months] == [
        {"month": D(2023, 12, 1), "notes": 2, "pages": 35, "notes_per_100_pages": 5.71},
        {"month": D(2024, 1, 1), "notes": 3, "pages": 40, "notes_per_100_pages": 7.5},
        {"month": D(2024, 2, 1), "notes": 0, "pages": 57, "notes_per_100_pages": 0.0},
        {"month": D(2024, 3, 1), "notes": 1, "pages": 60, "notes_per_100_pages": 1.67},
    ]


async def test_note_density_by_type_leaves_out_the_rows_of_missing_materials():
    await _seed_density()

    density = await system_db.get_note_density(months=4, today=helpers.TODAY)

    assert [item.model_dump() for item in density.by_type] == [
        {"material_type": ARTICLE, "notes": 2, "pages": 55, "notes_per_100_pages": 3.64},
        {"material_type": BOOK, "notes": 3, "pages": 130, "notes_per_100_pages": 2.31},
    ]


async def test_note_density_of_one_month_is_the_current_month_up_to_today():
    await _seed_density()

    density = await system_db.get_note_density(months=1, today=helpers.TODAY)

    assert density == system_db.NoteDensity(
        months=[system_db.MonthDensity(month=D(2024, 3, 1), notes=1, pages=60)],
        by_type=[system_db.TypeDensity(material_type=BOOK, notes=1, pages=60)],
    )


async def test_note_density_reaches_the_month_before_the_span_when_asked():
    await _seed_density()

    density = await system_db.get_note_density(months=5, today=helpers.TODAY)

    assert density.months[0] == system_db.MonthDensity(
        month=D(2023, 11, 1),
        notes=1,
        pages=1000,
    )
    assert len(density.months) == 5


@pytest.mark.parametrize(
    ("now", "months", "expected"),
    [
        (
            datetime.datetime(2024, 1, 10, 9, 0, tzinfo=datetime.UTC),
            3,
            # the notes of January 15 and 31 are still ahead
            [(D(2023, 11, 1), 1, 1000), (D(2023, 12, 1), 2, 35), (D(2024, 1, 1), 1, 40)],
        ),
        (
            datetime.datetime(2023, 12, 31, 23, 59, 59, tzinfo=datetime.UTC),
            2,
            [(D(2023, 11, 1), 1, 1000), (D(2023, 12, 1), 2, 35)],
        ),
        (
            datetime.datetime(2023, 12, 31, 23, 59, 59, tzinfo=datetime.UTC),
            13,
            [(D(2022, 12, 1), 0, 0), *[(D(2023, month, 1), 0, 0) for month in range(1, 11)]]
            + [(D(2023, 11, 1), 1, 1000), (D(2023, 12, 1), 2, 35)],
        ),
        (
            datetime.datetime(2024, 1, 1, 0, 0, 0, tzinfo=datetime.UTC),
            12,
            [(D(2023, month, 1), 0, 0) for month in range(2, 11)]
            + [(D(2023, 11, 1), 1, 1000), (D(2023, 12, 1), 2, 35), (D(2024, 1, 1), 1, 40)],
        ),
    ],
    ids=["january", "december", "december-13-months", "january-12-months"],
)
async def test_note_density_months_in_january_and_december(now, months, expected):
    await _seed_density()

    density = await system_db.get_note_density(months=months, today=now.date())

    assert [(m.month, m.notes, m.pages) for m in density.months] == expected


async def test_note_density_on_an_empty_database_lists_empty_months():
    density = await system_db.get_note_density(months=2, today=helpers.TODAY)

    assert density == system_db.NoteDensity(
        months=[
            system_db.MonthDensity(month=D(2024, 2, 1), notes=0, pages=0),
            system_db.MonthDensity(month=D(2024, 3, 1), notes=0, pages=0),
        ],
        by_type=[],
    )


async def _card(material_id: uuid.UUID, note_id: uuid.UUID, added_at: datetime.datetime):
    card_id = await factories.insert_card(material_id=material_id, note_id=note_id)
    await factories.set_columns(models.Cards, card_id, added_at=added_at)


async def _seed_knowledge() -> None:
    """Rows on both sides of the three days ending in the frozen today."""
    material_id = await factories.insert_material()
    target = await _note(material_id, helpers.at(helpers.day(-10)))
    await _note(material_id, helpers.at(helpers.day(-10), 1), link_id=target)
    await _note(material_id, helpers.at(helpers.day(-3), 23, 59, 59))
    await _note(material_id, helpers.at(helpers.day(-9)), link_id=target, is_deleted=True)
    await _note(material_id, helpers.at(helpers.day(-2), 0, 0, 0), link_id=target)
    await _note(material_id, helpers.at(helpers.day(-1), 12), link_id=target, is_deleted=True)
    await _note(MISSING_ID, helpers.at(helpers.day(0), 23, 59, 59))
    await _note(material_id, helpers.at(helpers.day(1), 0, 0, 0), link_id=target)

    await _card(material_id, target, helpers.at(helpers.day(-3), 23, 59, 59))
    await _card(material_id, target, helpers.at(helpers.day(-1), 0, 0, 0))
    await _card(material_id, target, helpers.at(helpers.day(-1), 23, 59, 59))
    await _card(material_id, target, helpers.at(helpers.day(1), 0, 0, 0))


async def test_knowledge_growth_accumulates_from_everything_added_before_the_span():
    await _seed_knowledge()

    growth = await system_db.get_knowledge_growth(last_days=3, today=helpers.TODAY)

    assert growth == system_db.KnowledgeGrowth(
        dates=[helpers.day(-2), helpers.day(-1), helpers.day(0)],
        notes=[4, 4, 5],
        links=[2, 2, 2],
        cards=[1, 3, 3],
    )


async def test_knowledge_growth_of_one_day_is_the_total_by_the_end_of_today():
    await _seed_knowledge()

    growth = await system_db.get_knowledge_growth(last_days=1, today=helpers.TODAY)

    assert growth == system_db.KnowledgeGrowth(
        dates=[helpers.day(0)],
        notes=[5],
        links=[2],
        cards=[3],
    )


async def test_knowledge_growth_before_the_first_row_is_zero():
    await _seed_knowledge()

    growth = await system_db.get_knowledge_growth(last_days=12, today=helpers.TODAY)

    assert growth.dates[0] == helpers.day(-11)
    assert growth.notes == [0, 2, 2, 2, 2, 2, 2, 2, 3, 4, 4, 5]
    assert growth.links == [0, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2]
    assert growth.cards == [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 3, 3]


async def test_knowledge_growth_on_an_empty_database_is_all_zero():
    growth = await system_db.get_knowledge_growth(last_days=2, today=helpers.TODAY)

    assert growth == system_db.KnowledgeGrowth(
        dates=[helpers.day(-1), helpers.day(0)],
        notes=[0, 0],
        links=[0, 0],
        cards=[0, 0],
    )


async def test_get_tables_analytics_on_an_empty_database_is_all_zero():
    assert await system_db.get_tables_analytics() == {
        "materials_count": 0,
        "reading_log_count": 0,
        "notes_count": 0,
        "cards_count": 0,
        "repeats_count": 0,
        "rereads_count": 0,
        "note_repeats_history_count": 0,
        "users_count": 0,
        "achievements_count": 0,
    }


async def test_get_tables_analytics_counts_every_row_including_deleted_notes():
    repeated_at = datetime.datetime(2024, 1, 1, 10, 20, 30, tzinfo=datetime.UTC)
    material_id = await factories.start_material()
    await factories.insert_material()
    note_id = await factories.insert_note(material_id=material_id)
    deleted = await factories.insert_note(material_id=material_id)
    await helpers.execute(
        models.Notes.update()
        .values(is_deleted=True)
        .where(models.Notes.c.note_id == deleted),
    )
    for days_ago in (1, 2, 3):
        await factories.insert_log(
            material_id=material_id,
            date=factories.days_ago(days_ago),
        )
    await factories.insert_card(material_id=material_id, note_id=note_id)
    await factories.insert_repeat(material_id=material_id, repeated_at=repeated_at)
    await factories.insert_repeat(material_id=material_id, repeated_at=repeated_at)
    await factories.insert_note_repeat(note_id=note_id, repeated_at=repeated_at)

    assert await system_db.get_tables_analytics() == {
        "materials_count": 2,
        "reading_log_count": 3,
        "notes_count": 2,
        "cards_count": 1,
        "repeats_count": 2,
        "rereads_count": 0,
        "note_repeats_history_count": 1,
        "users_count": 0,
        "achievements_count": 0,
    }


async def test_get_tables_analytics_counts_only_the_model_tables():
    analytics = await system_db.get_tables_analytics()

    assert analytics.keys() == {f"{name}_count" for name in models.metadata.tables}
    assert "alembic_version_count" not in analytics


async def test_get_tables_analytics_validates_as_the_backup_responses():
    stat = await system_db.get_tables_analytics()

    for response in (schemas.BackupResponse, schemas.RestoreResponse):
        assert response.model_validate(stat).model_dump() == stat
    assert set(stat.values()) == {0}
