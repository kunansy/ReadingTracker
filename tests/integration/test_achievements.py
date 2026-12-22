import asyncio
import datetime
import uuid

import pytest

from tests.integration import factories, helpers
from tracker.achievements import db, service
from tracker.common import database
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.models.enums import AchievementKind as K
from tracker.system import (
    analytics,
    db as system_db,
)


pytestmark = pytest.mark.usefixtures("frozen_clock")

TODAY = helpers.TODAY
MONDAY = service.week_start(TODAY)


def _new(
    kind: K = K.notes_total,
    threshold: int = 1,
    *,
    period: datetime.date | None = None,
    seen_at: datetime.datetime | None = None,
) -> db.NewAchievement:
    return db.NewAchievement(
        kind=kind,
        threshold=threshold,
        period=period,
        earned_at=TODAY,
        seen_at=seen_at,
    )


async def test_no_achievements_are_listed_from_an_empty_table():
    assert await db.list_achievements() == []


async def test_inserting_nothing_stores_nothing():
    assert await db.insert_achievements([]) == 0
    assert await factories.count_rows(models.Achievements) == 0


async def test_inserted_achievements_are_listed_by_day_and_threshold():
    first_day = helpers.day(-3)
    achievements = [
        _new(threshold=5),
        _new(threshold=1),
        _new(K.week_notes, 3, period=MONDAY, seen_at=helpers.NOW).model_copy(
            update={"earned_at": first_day},
        ),
    ]

    assert await db.insert_achievements(achievements) == 3

    stored = await db.list_achievements()
    assert [
        (
            achievement.kind,
            achievement.threshold,
            achievement.period,
            achievement.earned_at,
        )
        for achievement in stored
    ] == [
        (K.week_notes, 3, MONDAY, first_day),
        (K.notes_total, 1, None, TODAY),
        (K.notes_total, 5, None, TODAY),
    ]
    assert [achievement.seen_at for achievement in stored] == [helpers.NOW, None, None]


@pytest.mark.parametrize("period", [None, MONDAY], ids=["total", "week"])
async def test_a_stored_achievement_is_not_inserted_again(period):
    await db.insert_achievements([_new(K.week_notes, 1, period=period)])

    inserted = await db.insert_achievements(
        [_new(K.week_notes, 1, period=period), _new(K.week_notes, 3, period=period)],
    )

    assert inserted == 1
    assert await factories.count_rows(models.Achievements) == 2


async def test_same_threshold_of_another_period_is_another_achievement():
    await db.insert_achievements([_new(K.week_notes, 1, period=MONDAY)])

    inserted = await db.insert_achievements(
        [_new(K.week_notes, 1, period=MONDAY - datetime.timedelta(days=7))],
    )

    assert inserted == 1


async def test_mark_seen_stamps_only_the_given_achievements():
    await db.insert_achievements([_new(threshold=1), _new(threshold=5)])
    first, second = await db.list_achievements()

    await db.mark_seen(achievement_ids=[first.achievement_id], seen_at=helpers.NOW)

    stored = {a.achievement_id: a.seen_at for a in await db.list_achievements()}
    assert stored == {first.achievement_id: helpers.NOW, second.achievement_id: None}


async def test_mark_seen_of_a_missing_achievement_is_a_conflict_and_changes_nothing():
    await db.insert_achievements([_new()])
    [stored] = await db.list_achievements()

    with pytest.raises(database.ConflictException, match="missing or already seen"):
        await db.mark_seen(
            achievement_ids=[stored.achievement_id, uuid.uuid4()],
            seen_at=helpers.NOW,
        )

    [after] = await db.list_achievements()
    assert after.seen_at is None


async def test_mark_seen_of_a_seen_achievement_is_a_conflict():
    earlier = helpers.NOW - datetime.timedelta(hours=1)
    await db.insert_achievements([_new(seen_at=earlier)])
    [stored] = await db.list_achievements()

    with pytest.raises(database.ConflictException):
        await db.mark_seen(achievement_ids=[stored.achievement_id], seen_at=helpers.NOW)

    [after] = await db.list_achievements()
    assert after.seen_at == earlier


async def test_concurrent_mark_seen_of_the_same_achievement_succeeds_once():
    await db.insert_achievements([_new()])
    [stored] = await db.list_achievements()

    results = await asyncio.gather(
        *(
            db.mark_seen(achievement_ids=[stored.achievement_id], seen_at=helpers.NOW)
            for _ in range(2)
        ),
        return_exceptions=True,
    )

    assert sorted(type(result) for result in results if result is not None) == [
        database.ConflictException,
    ]
    assert results.count(None) == 1


async def _read_five_days() -> uuid.UUID:
    """Start a material and log 60 pages in every day from Monday to today, a Friday."""
    material_id = await factories.start_material(pages=1000)
    for offset in range(-4, 1):
        await factories.insert_log(
            material_id=material_id, count=60, date=helpers.day(offset)
        )
    return material_id


async def test_award_stores_what_the_history_earned_and_shows_only_today():
    await _read_five_days()

    state = await service.award(now=helpers.NOW)

    stored = await db.list_achievements()
    assert {(a.kind, a.threshold, a.period) for a in stored} == {
        (K.pages_total, 100, None),
        (K.pages_total, 250, None),
        (K.reading_streak, 2, None),
        (K.reading_streak, 3, None),
        (K.reading_streak, 5, None),
        (K.best_day_pages, 60, None),
        (K.week_reading_days, 5, MONDAY),
        (K.week_pages, 250, MONDAY),
    }
    assert {(a.kind, a.threshold) for a in state.unseen} == {
        (K.pages_total, 250),
        (K.reading_streak, 5),
        (K.week_reading_days, 5),
        (K.week_pages, 250),
    }
    assert {a.seen_at for a in stored if a.earned_at < TODAY} == {helpers.NOW}


async def test_backdated_log_after_the_first_award_is_announced():
    await _read_five_days()
    await service.award(now=helpers.NOW)
    other_id = await factories.start_material(pages=1000)

    # 240 pages by Thursday; the 260 more reach the total of 500 in the day before today.
    await factories.insert_log(material_id=other_id, count=260, date=helpers.day(-1))
    state = await service.award(now=helpers.NOW)

    assert (K.pages_total, 500, helpers.day(-1)) in {
        (a.kind, a.threshold, a.earned_at) for a in state.unseen
    }


async def test_log_of_the_week_before_is_awarded_to_that_week():
    material_id = await factories.start_material(pages=1000)
    await factories.insert_log(material_id=material_id, count=10, date=TODAY)
    await service.award(now=helpers.NOW)
    last_sunday = MONDAY - datetime.timedelta(days=1)

    await factories.insert_log(material_id=material_id, count=260, date=last_sunday)
    state = await service.award(now=helpers.NOW)

    last_week = service.week_start(last_sunday)
    assert (K.week_pages, 250, last_week) in {
        (a.kind, a.threshold, a.period) for a in state.unseen
    }


async def test_concurrent_inserts_of_the_same_achievements_store_each_once():
    achievements = [_new(K.notes_total, threshold) for threshold in range(1, 21)]

    inserted = await asyncio.gather(
        *(db.insert_achievements(achievements) for _ in range(8)),
    )

    assert sum(inserted) == len(achievements)
    assert await factories.count_rows(models.Achievements) == len(achievements)


async def test_award_twice_stores_nothing_new():
    await _read_five_days()
    first = await service.award(now=helpers.NOW)

    second = await service.award(now=helpers.NOW)

    assert second == first
    assert await factories.count_rows(models.Achievements) == 8


async def test_award_counts_notes_repeats_completions_and_outlines():
    material_id = await factories.complete_material()
    await factories.insert_raw_note(material_id=material_id, added_at=helpers.NOW)
    await factories.insert_repeat(material_id=material_id, repeated_at=helpers.NOW)
    await materials_db.outline_material(material_id=material_id)

    await service.award(now=helpers.NOW)

    kinds = {a.kind for a in await db.list_achievements()}
    assert {
        K.notes_total,
        K.repeats_total,
        K.materials_completed,
        K.outlines_total,
        K.week_notes,
        K.week_repeats,
        K.best_day_notes,
    } <= kinds


async def test_get_achievements_reads_without_storing():
    await _read_five_days()

    state = await service.get_achievements(today=TODAY)

    [pages] = [ladder for ladder in state.ladders if ladder.kind == K.pages_total]
    assert (pages.value, pages.level, pages.next_threshold) == (300, 0, 100)
    assert await factories.count_rows(models.Achievements) == 0


async def test_remaining_pages_of_the_materials_being_read():
    read = await factories.start_material(title="Read", pages=100)
    await factories.insert_log(material_id=read, count=30, date=helpers.day(-1))
    await factories.insert_log(material_id=read, count=25, date=TODAY)
    untouched = await factories.start_material(
        title="Untouched", pages=40, material_type=enums.MaterialTypesEnum.lecture
    )
    await factories.insert_material(title="Queued")
    await factories.complete_material(title="Completed")

    remaining = await system_db.list_reading_remaining()

    assert [
        (item.material_id, item.title, item.material_type, item.remaining_pages)
        for item in remaining
    ] == [
        (read, "Read", enums.MaterialTypesEnum.book, 45),
        (untouched, "Untouched", enums.MaterialTypesEnum.lecture, 40),
    ]
    assert [(item.pages_read, item.read_days) for item in remaining] == [(55, 2), (0, 0)]


async def test_closest_material_of_equal_ones_is_the_first_in_the_reading_order():
    first = await factories.start_material(title="First", pages=40)
    await factories.start_material(title="Second", pages=40)

    remaining = await system_db.list_reading_remaining()

    closest = analytics.find_closest_material(remaining, means={})
    assert closest is not None
    assert closest.material_id == first


async def test_no_materials_being_read_have_no_remaining_pages():
    assert await system_db.list_reading_remaining() == []


async def test_repeating_queue_is_counted():
    assert await materials_db.count_repeating_queue() == 0

    for _ in range(2):
        material_id = await factories.complete_material(completed_days_ago=40)
        await factories.insert_raw_note(material_id=material_id, added_at=helpers.NOW)
    await factories.complete_material(completed_days_ago=3)

    page = await materials_db.get_repeating_queue_page(
        is_outlined=False,
        params=helpers.PageParams(page_size=10),
    )
    assert len(page.items) == 2
    assert await materials_db.count_repeating_queue() == 2
