"""Calculations of the System page: trends over a span of days and the overview."""

import asyncio
import calendar
import datetime as dt
import math
import statistics
from collections.abc import Collection, Coroutine, Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from pydantic import NonNegativeInt, PositiveInt, computed_field, model_validator

from tracker.common import database
from tracker.common.schemas import CustomBaseModel
from tracker.materials import (
    db as materials_db,
    pace,
)
from tracker.models import enums
from tracker.reading_log import db as logs_db
from tracker.system import db


PACE_WINDOW_DAYS = 30
WEEK_DAYS = 7
NOTES_GOAL = 1
ONE_DAY = dt.timedelta(days=1)


class AmountsReader(Protocol):
    def __call__(
        self,
        *,
        from_date: dt.date,
        to_date: dt.date,
    ) -> Coroutine[Any, Any, dict[dt.date, int]]: ...


class TrendException(database.DatabaseException):
    pass


class DayStatistics(CustomBaseModel):
    date: dt.date
    amount: int


class SpanStatistics(CustomBaseModel):
    data: list[DayStatistics]
    span_size: NonNegativeInt

    @model_validator(mode="before")
    @classmethod
    def validate_span_size(cls, data: dict[str, Any]) -> dict[str, Any]:
        if not data["data"]:
            raise TrendException("Span statistics is empty")
        if len(data["data"]) != (span_size := data["span_size"]):
            raise TrendException(
                f"Wrong span size: expected={span_size}, found={len(data['data'])}",
            )
        return data

    @property
    def values(self) -> list[int]:
        return [day.amount for day in self.data]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def mean(self) -> Decimal:
        value = Decimal(self.total) / self.span_size
        return round(value, 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def median(self) -> float:
        return round(statistics.median(self.values), 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total(self) -> int:
        return sum(day.amount for day in self.data)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def active_days(self) -> int:
        return sum(1 for day in self.data if day.amount != 0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def best_day(self) -> DayStatistics | None:
        """The first of the days with the largest amount, None when every day is empty."""
        if not self.active_days:
            return None
        return max(self.data, key=lambda day: day.amount)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def typical_day(self) -> float:
        """Median of the days something was done in."""
        active = [day.amount for day in self.data if day.amount != 0]
        if not active:
            return 0.0
        return round(statistics.median(active), 2)


class TimeSpan(CustomBaseModel):
    start: dt.date
    stop: dt.date
    span_size: NonNegativeInt

    @model_validator(mode="before")
    @classmethod
    def validate_span_size_equality(cls, data: dict[str, Any]) -> dict[str, Any]:
        start, stop = data["start"], data["stop"]

        # + 1 because the border is included to the range
        if (stop - start).days + 1 != (span_size := data["span_size"]):
            raise TrendException(f"Wrong span got: [{start}; {stop}; {span_size}]")

        return data

    @model_validator(mode="before")
    @classmethod
    def validate_start_stop_order(cls, data: dict[str, Any]) -> dict[str, Any]:
        if (start := data["start"]) > (stop := data["stop"]):
            raise TrendException(f"Start is better than stop: {start} > {stop}")
        return data

    def iter(self) -> Iterator[dt.date]:
        for days in range(self.span_size):
            yield self.start + dt.timedelta(days=days)


def _get_span(size: int, *, today: dt.date) -> TimeSpan:
    start = today - dt.timedelta(days=size - 1)

    return TimeSpan(start=start, stop=today, span_size=size)


def _get_span_statistics(
    *,
    stat: Mapping[dt.date, int],
    span: TimeSpan,
) -> SpanStatistics:
    """Fill the days of the span that have nothing with zeros."""
    days = [DayStatistics(date=date, amount=stat.get(date, 0)) for date in span.iter()]

    return SpanStatistics(data=days, span_size=span.span_size)


async def get_span_statistics(
    read: AmountsReader,
    *,
    span_size: int,
    today: dt.date,
) -> SpanStatistics:
    """Read the amounts by day of the last `span_size` days and fill the empty days."""
    span = _get_span(span_size, today=today)
    stat = await read(from_date=span.start, to_date=span.stop)

    return _get_span_statistics(stat=stat, span=span)


class TrendDay(DayStatistics):
    has_completion: bool


class Trend(CustomBaseModel):
    days: list[TrendDay]
    summary: SpanStatistics


async def _list_completion_days() -> set[dt.date]:
    completion_dates = await logs_db.get_completion_dates()
    return {completed_at.date() for completed_at in completion_dates.values()}


async def _no_days() -> set[dt.date]:
    return set()


async def get_trend(
    read: AmountsReader,
    *,
    span_size: int,
    today: dt.date,
    marks_completions: bool,
) -> Trend:
    """Statistics of the last days, the days a material was completed in marked."""
    read_completion_days = _no_days
    if marks_completions:
        read_completion_days = _list_completion_days

    async with asyncio.TaskGroup() as tg:
        summary_task = tg.create_task(
            get_span_statistics(read, span_size=span_size, today=today),
        )
        completion_days_task = tg.create_task(read_completion_days())
    summary, completion_days = summary_task.result(), completion_days_task.result()

    days = []
    for day in summary.data:
        has_completion = day.date in completion_days
        days.append(
            TrendDay(date=day.date, amount=day.amount, has_completion=has_completion),
        )
    return Trend(days=days, summary=summary)


async def get_span_total_read_statistics(
    *,
    span_size: int,
    today: dt.date,
) -> db.TotalRead:
    span = _get_span(span_size, today=today)
    return await db.get_total_read(start=span.start, stop=span.stop)


class MonthAmount(CustomBaseModel):
    month: dt.date
    amount: NonNegativeInt


class Streak(CustomBaseModel):
    current: NonNegativeInt
    longest: NonNegativeInt


class ClosestMaterial(CustomBaseModel):
    material_id: UUID
    title: str
    material_type: enums.MaterialTypesEnum
    remaining_pages: PositiveInt
    remaining_days: PositiveInt


class Overview(CustomBaseModel):
    today: dt.date
    pages_today: NonNegativeInt
    notes_today: NonNegativeInt
    reading_streak: Streak
    notes_streak: Streak
    pages_this_month: NonNegativeInt
    projected_pages: NonNegativeInt
    notes_this_month: NonNegativeInt
    best_notes_month: MonthAmount | None
    outline_ready: NonNegativeInt
    total_pages: NonNegativeInt
    total_notes: NonNegativeInt
    active_days: NonNegativeInt
    pages_goal: NonNegativeInt
    notes_goal: NonNegativeInt
    repeat_streak: Streak
    repeats_today: NonNegativeInt
    repeat_due: NonNegativeInt
    pages_last_7_days: NonNegativeInt
    pages_previous_7_days: NonNegativeInt
    closest_material: ClosestMaterial | None


def calculate_streak(active: Collection[dt.date], *, today: dt.date) -> Streak:
    """Measure the runs of consecutive active days.

    The current run may end yesterday: today is not over, so it has not broken the run.
    """
    days = set(active)

    longest = 0
    for day in days:
        if day - ONE_DAY in days:
            continue
        length = 1
        while day + ONE_DAY * length in days:
            length += 1
        longest = max(longest, length)

    last = today
    if today not in days:
        last = today - ONE_DAY
    current = 0
    while last - ONE_DAY * current in days:
        current += 1

    return Streak(current=current, longest=longest)


def project_month_rest(amounts: Sequence[int], *, days_left: int) -> int:
    """Amount the usual pace of `amounts`, one per day, adds in `days_left` days."""
    active = [amount for amount in amounts if amount]
    if not active:
        return 0

    usual_day = statistics.median(active) * len(active) / len(amounts)
    return round(usual_day * days_left)


def _pace_window(by_day: Mapping[dt.date, int], *, last_day: dt.date) -> list[int]:
    """Amounts of the last days up to `last_day`, the empty ones included."""
    if not by_day:
        return []

    # The days before the first session are not days off: they would only dilute the pace.
    tracked_days = (last_day - min(by_day)).days + 1
    window_days = max(1, min(PACE_WINDOW_DAYS, tracked_days))
    return [by_day.get(last_day - ONE_DAY * shift, 0) for shift in range(window_days)]


def until(by_day: Mapping[dt.date, int], *, today: dt.date) -> dict[dt.date, int]:
    """Drop the days after `today`: a session dated ahead is not done yet."""
    return {day: amount for day, amount in by_day.items() if day <= today}


def _sum_this_month(by_day: Mapping[dt.date, int], *, today: dt.date) -> int:
    start = today.replace(day=1)
    return sum(amount for day, amount in by_day.items() if start <= day <= today)


def best_month(by_day: Mapping[dt.date, int]) -> MonthAmount | None:
    """Find the month with the largest amount, the earliest of equal ones."""
    by_month: dict[dt.date, int] = {}
    for day, amount in by_day.items():
        month = day.replace(day=1)
        by_month[month] = by_month.get(month, 0) + amount
    if not by_month:
        return None

    month = min(by_month, key=lambda month: (-by_month[month], month))
    amount = by_month[month]
    return MonthAmount(month=month, amount=amount)


def _project_pages(pages: Mapping[dt.date, int], *, today: dt.date) -> int:
    """Pages the usual pace adds by the end of the month of `today`."""
    last_day = today
    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    # A day with nothing read yet is still ahead, not a day off.
    if not pages.get(today):
        last_day = today - ONE_DAY
        days_left += 1

    return project_month_rest(_pace_window(pages, last_day=last_day), days_left=days_left)


def calculate_pages_goal(pages: Mapping[dt.date, int], *, today: dt.date) -> int:
    """Calculate the pages of a usual active day: the goal of today.

    Today is left out of the pace, or the goal would move while it is being reached.
    """
    active = [
        amount for amount in _pace_window(pages, last_day=today - ONE_DAY) if amount
    ]
    if not active:
        return 0
    return max(1, round(statistics.median(active)))


def sum_week(by_day: Mapping[dt.date, int], *, last_day: dt.date) -> int:
    """Sum the seven days ending with `last_day`."""
    return sum(by_day.get(last_day - ONE_DAY * shift, 0) for shift in range(WEEK_DAYS))


def _daily_pace(material: materials_db.ReadingRemaining, *, means: enums.MEANS) -> int:
    return pace.daily_pace(
        pages_read=material.pages_read,
        read_days=material.read_days,
        type_mean=means.get(material.material_type),
    )


def _days_left(material: materials_db.ReadingRemaining, *, means: enums.MEANS) -> float:
    return material.remaining_pages / _daily_pace(material, means=means)


def find_closest_material(
    materials: Collection[materials_db.ReadingRemaining],
    *,
    means: enums.MEANS,
) -> ClosestMaterial | None:
    """Find the material with the fewest days left, the first of equal ones.

    The amounts are not compared: they are pages, minutes or lectures.
    A material whose pace is zero is skipped: nobody knows when it ends.
    """
    unfinished = [
        material
        for material in materials
        if material.remaining_pages > 0 and _daily_pace(material, means=means) > 0
    ]
    if not unfinished:
        return None

    closest = min(unfinished, key=lambda material: _days_left(material, means=means))
    remaining_days = math.ceil(_days_left(closest, means=means))
    return ClosestMaterial(
        material_id=closest.material_id,
        title=closest.title,
        material_type=closest.material_type,
        remaining_pages=closest.remaining_pages,
        remaining_days=remaining_days,
    )


async def get_overview(*, today: dt.date) -> Overview:
    async with asyncio.TaskGroup() as tg:
        pages_task = tg.create_task(db.get_pages_by_day())
        notes_task = tg.create_task(db.get_notes_by_day())
        repeats_task = tg.create_task(
            db.get_repeated_materials_by_day(from_date=None, to_date=None),
        )
        outline_ready_task = tg.create_task(db.count_outline_ready())
        repeat_due_task = tg.create_task(materials_db.count_repeating_queue())
        remaining_task = tg.create_task(materials_db.list_reading_remaining())
        means_task = tg.create_task(materials_db.get_means())
    pages = until(pages_task.result(), today=today)
    notes = until(notes_task.result(), today=today)
    repeats = until(repeats_task.result(), today=today)
    week_ago = today - ONE_DAY * WEEK_DAYS

    pages_today = pages.get(today, 0)
    notes_today = notes.get(today, 0)
    reading_streak = calculate_streak(pages.keys(), today=today)
    notes_streak = calculate_streak(notes.keys(), today=today)
    pages_this_month = _sum_this_month(pages, today=today)
    notes_this_month = _sum_this_month(notes, today=today)
    projected_pages = _project_pages(pages, today=today)
    best_notes_month = best_month(notes)
    total_pages = sum(pages.values())
    total_notes = sum(notes.values())
    active_days = len(pages)
    pages_goal = calculate_pages_goal(pages, today=today)
    repeat_streak = calculate_streak(repeats.keys(), today=today)
    repeats_today = repeats.get(today, 0)
    pages_last_7_days = sum_week(pages, last_day=today)
    pages_previous_7_days = sum_week(pages, last_day=week_ago)
    closest_material = find_closest_material(
        remaining_task.result(),
        means=means_task.result(),
    )

    return Overview(
        today=today,
        pages_today=pages_today,
        notes_today=notes_today,
        reading_streak=reading_streak,
        notes_streak=notes_streak,
        pages_this_month=pages_this_month,
        projected_pages=projected_pages,
        notes_this_month=notes_this_month,
        best_notes_month=best_notes_month,
        outline_ready=outline_ready_task.result(),
        total_pages=total_pages,
        total_notes=total_notes,
        active_days=active_days,
        pages_goal=pages_goal,
        notes_goal=NOTES_GOAL,
        repeat_streak=repeat_streak,
        repeats_today=repeats_today,
        repeat_due=repeat_due_task.result(),
        pages_last_7_days=pages_last_7_days,
        pages_previous_7_days=pages_previous_7_days,
        closest_material=closest_material,
    )
