"""Achievements: the thresholds the pages, notes, materials and repeats have reached."""

import asyncio
import calendar
import datetime as dt
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from tracker.achievements import db
from tracker.common.schemas import CustomBaseModel
from tracker.models.enums import AchievementKind
from tracker.system import (
    analytics,
    db as system_db,
)


ONE_DAY = analytics.ONE_DAY


@dataclass(frozen=True)
class Ladder:
    """Thresholds without an end: the first ones, then every multiple of the step."""

    start: tuple[int, ...]
    step: int

    def _first_multiple(self) -> int:
        return (self.start[-1] // self.step + 1) * self.step

    def reached(self, value: int, *, above: int = 0) -> list[int]:
        """List the thresholds in `(above; value]`."""
        thresholds = [threshold for threshold in self.start if above < threshold <= value]
        first = max(self._first_multiple(), (above // self.step + 1) * self.step)
        thresholds.extend(range(first, value + 1, self.step))
        return thresholds

    def next_after(self, value: int) -> int:
        for threshold in self.start:
            if threshold > value:
                return threshold
        return max(self._first_multiple(), (value // self.step + 1) * self.step)


K = AchievementKind

TOTALS: Final[dict[AchievementKind, Ladder]] = {
    K.pages_total: Ladder(start=(100, 250, 500), step=1000),
    K.materials_completed: Ladder(start=(1, 5, 10), step=25),
    K.notes_total: Ladder(start=(1, 5), step=10),
    K.repeats_total: Ladder(start=(1,), step=5),
    K.outlines_total: Ladder(start=(1,), step=5),
}
STREAKS: Final[dict[AchievementKind, Ladder]] = {
    K.reading_streak: Ladder(
        start=(2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 90, 120, 180, 270, 365),
        step=100,
    ),
    K.notes_streak: Ladder(start=(2, 3, 4, 5, 7, 10, 14, 21, 30, 45, 60), step=30),
    K.repeat_streak: Ladder(start=(2, 3, 5, 7, 10, 14, 21, 30), step=30),
}
RECORDS: Final = (K.best_day_pages, K.best_day_notes)
WEEKLY: Final[dict[AchievementKind, tuple[int, ...]]] = {
    K.week_reading_days: (5, 7),
    K.week_pages: (250, 350, 500, 750),
    K.week_notes: (1, 3, 7),
    K.week_repeats: (1, 3),
}
MONTHLY: Final[dict[AchievementKind, tuple[int, ...]]] = {
    K.month_pages: (1000, 1500, 2000, 3000),
    K.month_notes: (5, 10, 20, 40),
    K.month_completed: (20, 35, 50),
}
MONTH_READING_DAYS: Final = (20, 25)


class Activity(CustomBaseModel):
    """Amounts by day, the days up to today only."""

    pages: dict[dt.date, int]
    notes: dict[dt.date, int]
    repeats: dict[dt.date, int]
    completed: dict[dt.date, int]
    outlined: dict[dt.date, int]


class Earned(CustomBaseModel):
    kind: AchievementKind
    threshold: int
    period: dt.date | None
    earned_at: dt.date


class LadderState(CustomBaseModel):
    kind: AchievementKind
    value: int
    level: int
    last_threshold: int | None
    last_earned_at: dt.date | None
    next_threshold: int


class PeriodThreshold(CustomBaseModel):
    threshold: int
    earned_at: dt.date | None


class PeriodState(CustomBaseModel):
    kind: AchievementKind
    period: dt.date
    value: int
    thresholds: list[PeriodThreshold]


class Achievements(CustomBaseModel):
    ladders: list[LadderState]
    periods: list[PeriodState]
    unseen: list[db.Achievement]


def week_start(today: dt.date) -> dt.date:
    return today - ONE_DAY * today.weekday()


def month_start(today: dt.date) -> dt.date:
    return today.replace(day=1)


def month_reading_days_thresholds(today: dt.date) -> tuple[int, ...]:
    """List the thresholds of the month of `today`, the last is its every day."""
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return (*MONTH_READING_DAYS, days_in_month)


def _active_days(by_day: Mapping[dt.date, int]) -> dict[dt.date, int]:
    return dict.fromkeys(by_day, 1)


def earn_totals(
    kind: AchievementKind,
    by_day: Mapping[dt.date, int],
    ladder: Ladder,
) -> list[Earned]:
    """List the thresholds of the running total with the day it reached each in."""
    earned: list[Earned] = []
    total = 0
    for day in sorted(by_day):
        before = total
        total += by_day[day]
        earned.extend(
            Earned(kind=kind, threshold=threshold, period=None, earned_at=day)
            for threshold in ladder.reached(total, above=before)
        )
    return earned


def earn_streaks(
    kind: AchievementKind,
    days: Collection[dt.date],
    ladder: Ladder,
) -> list[Earned]:
    """List the thresholds of the longest run with the day a run first reached each in."""
    earned: list[Earned] = []
    longest = 0
    length = 0
    previous: dt.date | None = None
    for day in sorted(set(days)):
        if previous is not None and day - previous == ONE_DAY:
            length += 1
        else:
            length = 1
        previous = day
        if length > longest:
            earned.extend(
                Earned(kind=kind, threshold=threshold, period=None, earned_at=day)
                for threshold in ladder.reached(length, above=longest)
            )
            longest = length
    return earned


def earn_records(kind: AchievementKind, by_day: Mapping[dt.date, int]) -> list[Earned]:
    """List the days that beat all the days before; the threshold is the amount."""
    earned: list[Earned] = []
    best = 0
    for day in sorted(by_day):
        if by_day[day] > best:
            best = by_day[day]
            earned.append(Earned(kind=kind, threshold=best, period=None, earned_at=day))
    return earned


def _period_days(start: dt.date, today: dt.date) -> list[dt.date]:
    return [start + ONE_DAY * shift for shift in range((today - start).days + 1)]


def earn_period(
    kind: AchievementKind,
    by_day: Mapping[dt.date, int],
    thresholds: Iterable[int],
    *,
    start: dt.date,
    today: dt.date,
) -> list[Earned]:
    """List the thresholds the total of the days from `start` to `today` has reached."""
    earned: list[Earned] = []
    total = 0
    for day in _period_days(start, today):
        before = total
        total += by_day.get(day, 0)
        earned.extend(
            Earned(kind=kind, threshold=threshold, period=start, earned_at=day)
            for threshold in thresholds
            if before < threshold <= total
        )
    return earned


def _total_amounts(activity: Activity) -> dict[AchievementKind, dict[dt.date, int]]:
    return {
        K.pages_total: activity.pages,
        K.materials_completed: activity.completed,
        K.notes_total: activity.notes,
        K.repeats_total: activity.repeats,
        K.outlines_total: activity.outlined,
    }


def _streak_amounts(activity: Activity) -> dict[AchievementKind, dict[dt.date, int]]:
    return {
        K.reading_streak: activity.pages,
        K.notes_streak: activity.notes,
        K.repeat_streak: activity.repeats,
    }


def _record_amounts(activity: Activity) -> dict[AchievementKind, dict[dt.date, int]]:
    return {K.best_day_pages: activity.pages, K.best_day_notes: activity.notes}


def _week_amounts(activity: Activity) -> dict[AchievementKind, dict[dt.date, int]]:
    return {
        K.week_reading_days: _active_days(activity.pages),
        K.week_pages: activity.pages,
        K.week_notes: activity.notes,
        K.week_repeats: activity.repeats,
    }


def _month_amounts(activity: Activity) -> dict[AchievementKind, dict[dt.date, int]]:
    return {
        K.month_pages: activity.pages,
        K.month_notes: activity.notes,
        K.month_completed: activity.completed,
        K.month_reading_days: _active_days(activity.pages),
    }


def _month_thresholds(today: dt.date) -> dict[AchievementKind, tuple[int, ...]]:
    return MONTHLY | {K.month_reading_days: month_reading_days_thresholds(today)}


def _earn_week(activity: Activity, *, last_day: dt.date) -> list[Earned]:
    start = week_start(last_day)
    earned: list[Earned] = []
    for kind, by_day in _week_amounts(activity).items():
        earned.extend(
            earn_period(kind, by_day, WEEKLY[kind], start=start, today=last_day),
        )
    return earned


def _earn_month(activity: Activity, *, last_day: dt.date) -> list[Earned]:
    start = month_start(last_day)
    thresholds = _month_thresholds(last_day)
    earned: list[Earned] = []
    for kind, by_day in _month_amounts(activity).items():
        earned.extend(
            earn_period(kind, by_day, thresholds[kind], start=start, today=last_day),
        )
    return earned


def calculate_earned(activity: Activity, *, today: dt.date) -> list[Earned]:
    """List what the activity has earned.

    The periodic ones are of this week and month and of the ones before them: a day
    logged after its period has ended still counts for that period.
    """
    earned: list[Earned] = []
    for kind, by_day in _total_amounts(activity).items():
        earned.extend(earn_totals(kind, by_day, TOTALS[kind]))
    for kind, by_day in _streak_amounts(activity).items():
        earned.extend(earn_streaks(kind, by_day.keys(), STREAKS[kind]))
    for kind, by_day in _record_amounts(activity).items():
        earned.extend(earn_records(kind, by_day))

    earned.extend(_earn_week(activity, last_day=week_start(today) - ONE_DAY))
    earned.extend(_earn_week(activity, last_day=today))
    earned.extend(_earn_month(activity, last_day=month_start(today) - ONE_DAY))
    earned.extend(_earn_month(activity, last_day=today))
    return earned


def _key(
    achievement: Earned | db.Achievement,
) -> tuple[AchievementKind, int, dt.date | None]:
    return achievement.kind, achievement.threshold, achievement.period


def find_new(
    earned: Iterable[Earned],
    stored: Iterable[db.Achievement],
    *,
    now: dt.datetime,
) -> list[db.NewAchievement]:
    """List the earned ones not stored yet.

    The first award fills the table from the history: what it finds in the days before
    today is stored as seen. Later, a day before today is a backdated action of the
    reader and is announced. A record day is announced once: the records it keeps
    beating are stored as seen. So is a backdated record below the stored best.
    """
    stored = list(stored)
    stored_keys = {_key(achievement) for achievement in stored}
    is_backfill = not stored_keys
    record_days: set[tuple[AchievementKind, dt.date]] = set()
    best_records: dict[AchievementKind, int] = {}
    for record in stored:
        if record.kind not in RECORDS:
            continue
        record_days.add((record.kind, record.earned_at))
        best_records[record.kind] = max(
            best_records.get(record.kind, 0),
            record.threshold,
        )
    new = []
    for achievement in earned:
        if _key(achievement) in stored_keys:
            continue
        seen_at = None
        if is_backfill and achievement.earned_at < now.date():
            seen_at = now
        if achievement.kind in RECORDS:
            record_day = (achievement.kind, achievement.earned_at)
            is_below_best = achievement.threshold <= best_records.get(achievement.kind, 0)
            if record_day in record_days or is_below_best:
                seen_at = now
        new.append(
            db.NewAchievement(
                kind=achievement.kind,
                threshold=achievement.threshold,
                period=achievement.period,
                earned_at=achievement.earned_at,
                seen_at=seen_at,
            ),
        )
    return new


def _sum_since(by_day: Mapping[dt.date, int], start: dt.date) -> int:
    return sum(amount for day, amount in by_day.items() if day >= start)


def _ladder_state(
    kind: AchievementKind,
    *,
    value: int,
    stored: Collection[db.Achievement],
    ladder: Ladder | None,
) -> LadderState:
    last = max(stored, key=lambda achievement: achievement.threshold, default=None)
    last_threshold = None
    last_earned_at = None
    if last is not None:
        last_threshold = last.threshold
        last_earned_at = last.earned_at

    # A record has no ladder: the next one is anything above the last.
    next_threshold = (last_threshold or 0) + 1
    if ladder is not None:
        next_threshold = ladder.next_after(last_threshold or 0)

    level = len(stored)
    if ladder is None:
        # A day that beat the record several times is one record.
        level = len({achievement.earned_at for achievement in stored})

    return LadderState(
        kind=kind,
        value=value,
        level=level,
        last_threshold=last_threshold,
        last_earned_at=last_earned_at,
        next_threshold=next_threshold,
    )


def _period_state(
    kind: AchievementKind,
    *,
    by_day: Mapping[dt.date, int],
    thresholds: Iterable[int],
    period: dt.date,
    stored: Collection[db.Achievement],
) -> PeriodState:
    earned_at = {
        achievement.threshold: achievement.earned_at
        for achievement in stored
        if achievement.period == period
    }
    states = []
    for threshold in thresholds:
        threshold_earned_at = earned_at.get(threshold)
        states.append(
            PeriodThreshold(threshold=threshold, earned_at=threshold_earned_at),
        )
    value = _sum_since(by_day, period)
    return PeriodState(kind=kind, period=period, value=value, thresholds=states)


def build_state(
    activity: Activity,
    stored: Collection[db.Achievement],
    *,
    today: dt.date,
) -> Achievements:
    by_kind: dict[AchievementKind, list[db.Achievement]] = {}
    for achievement in stored:
        by_kind.setdefault(achievement.kind, []).append(achievement)

    ladders = [
        _ladder_state(
            kind,
            value=sum(by_day.values()),
            stored=by_kind.get(kind, []),
            ladder=TOTALS[kind],
        )
        for kind, by_day in _total_amounts(activity).items()
    ]
    ladders.extend(
        _ladder_state(
            kind,
            value=analytics.calculate_streak(by_day.keys(), today=today).current,
            stored=by_kind.get(kind, []),
            ladder=STREAKS[kind],
        )
        for kind, by_day in _streak_amounts(activity).items()
    )
    ladders.extend(
        _ladder_state(
            kind,
            value=by_day.get(today, 0),
            stored=by_kind.get(kind, []),
            ladder=None,
        )
        for kind, by_day in _record_amounts(activity).items()
    )

    week = week_start(today)
    periods = [
        _period_state(
            kind,
            by_day=by_day,
            thresholds=WEEKLY[kind],
            period=week,
            stored=by_kind.get(kind, []),
        )
        for kind, by_day in _week_amounts(activity).items()
    ]
    month = month_start(today)
    month_thresholds = _month_thresholds(today)
    periods.extend(
        _period_state(
            kind,
            by_day=by_day,
            thresholds=month_thresholds[kind],
            period=month,
            stored=by_kind.get(kind, []),
        )
        for kind, by_day in _month_amounts(activity).items()
    )

    unseen = [achievement for achievement in stored if achievement.seen_at is None]
    return Achievements(ladders=ladders, periods=periods, unseen=unseen)


async def _read_activity(*, today: dt.date) -> Activity:
    async with asyncio.TaskGroup() as tg:
        pages_task = tg.create_task(system_db.get_pages_by_day())
        notes_task = tg.create_task(system_db.get_notes_by_day())
        repeats_task = tg.create_task(
            system_db.get_repeated_materials_by_day(from_date=None, to_date=None),
        )
        completed_task = tg.create_task(
            system_db.get_completed_materials_by_day(from_date=None, to_date=None),
        )
        outlined_task = tg.create_task(
            system_db.get_outlined_materials_by_day(from_date=None, to_date=None),
        )

    pages = analytics.until(pages_task.result(), today=today)
    notes = analytics.until(notes_task.result(), today=today)
    repeats = analytics.until(repeats_task.result(), today=today)
    completed = analytics.until(completed_task.result(), today=today)
    outlined = analytics.until(outlined_task.result(), today=today)
    return Activity(
        pages=pages,
        notes=notes,
        repeats=repeats,
        completed=completed,
        outlined=outlined,
    )


async def _read_activity_and_stored(
    *,
    today: dt.date,
) -> tuple[Activity, list[db.Achievement]]:
    async with asyncio.TaskGroup() as tg:
        activity = tg.create_task(_read_activity(today=today))
        stored = tg.create_task(db.list_achievements())

    return activity.result(), stored.result()


async def get_achievements(*, today: dt.date) -> Achievements:
    activity, stored = await _read_activity_and_stored(today=today)
    return build_state(activity, stored, today=today)


async def award(*, now: dt.datetime) -> Achievements:
    """Store the achievements earned by now and report all of them."""
    today = now.date()
    activity, stored = await _read_activity_and_stored(today=today)

    earned = calculate_earned(activity, today=today)
    new = find_new(earned, stored, now=now)
    if new:
        # Read again even when nothing was inserted: a concurrent award has stored them.
        await db.insert_achievements(new)
        stored = await db.list_achievements()

    return build_state(activity, stored, today=today)
