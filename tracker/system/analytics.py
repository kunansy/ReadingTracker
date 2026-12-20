"""Calculations of the System page: trends over a span of days and the overview."""

import asyncio
import calendar
import datetime as dt
import statistics
from collections.abc import Callable, Collection, Coroutine, Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Any

from pydantic import NonNegativeInt, computed_field, model_validator

from tracker.common import database, settings
from tracker.common.schemas import CustomBaseModel
from tracker.system import db


PACE_WINDOW_DAYS = 30
ONE_DAY = dt.timedelta(days=1)

type AmountsReader = Callable[..., Coroutine[Any, Any, dict[dt.date, int]]]


class TrendException(database.DatabaseException):
    pass


class DayStatistics(CustomBaseModel):
    date: dt.date
    amount: int

    def format(self) -> str:
        return self.date.strftime(settings.DATE_FORMAT)

    def __str__(self) -> str:
        return f"{self.date.strftime(settings.DATE_FORMAT)}: {self.amount}"


class SpanStatistics(CustomBaseModel):
    data: list[DayStatistics]
    span_size: NonNegativeInt

    @model_validator(mode="before")
    @classmethod
    def validate_span_size(cls, data: dict[str, Any]) -> dict[str, Any]:
        if len(data["data"]) != (span_size := data["span_size"]):
            raise TrendException(
                f"Wrong span size: expected={span_size}, found={len(data['data'])}",
            )
        return data

    @property
    def start(self) -> dt.date:
        if not self.data:
            raise TrendException("Span statistics is empty")

        return self.data[0].date

    @property
    def stop(self) -> dt.date:
        if not self.data:
            raise TrendException("Span statistics is empty")

        return self.data[-1].date

    @property
    def days(self) -> list[str]:
        return [day.format() for day in self.data]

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

    def __str__(self) -> str:
        return "\n".join(str(day) for day in self.data)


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

    def format(self) -> str:
        return (
            f"{self.start.strftime(settings.DATE_FORMAT)}_"
            f"{self.stop.strftime(settings.DATE_FORMAT)}"
        )

    def iter(self) -> Iterator[dt.date]:
        for days in range(self.span_size):
            yield self.start + dt.timedelta(days=days)

    def __str__(self) -> str:
        return (
            f"[{self.start.strftime(settings.DATE_FORMAT)}; "
            f"{self.stop.strftime(settings.DATE_FORMAT)}]"
        )


def _get_span(size: int) -> TimeSpan:
    now = database.utcnow().date()
    start = now - dt.timedelta(days=size - 1)

    return TimeSpan(start=start, stop=now, span_size=size)


def _get_span_statistics(
    *,
    stat: Mapping[dt.date, int],
    span: TimeSpan,
) -> SpanStatistics:
    """Fill the days of the span that have nothing with zeros."""
    days = [DayStatistics(date=date, amount=stat.get(date, 0)) for date in span.iter()]

    return SpanStatistics(data=days, span_size=span.span_size)


async def get_span_statistics(read: AmountsReader, *, span_size: int) -> SpanStatistics:
    """Read the amounts by day of the last `span_size` days and fill the empty days."""
    span = _get_span(span_size)
    stat = await read(from_date=span.start, to_date=span.stop)

    return _get_span_statistics(stat=stat, span=span)


async def get_span_total_read_statistics(*, span_size: int) -> db.TotalRead:
    span = _get_span(span_size)
    return await db.get_total_read(start=span.start, stop=span.stop)


class Streak(CustomBaseModel):
    current: NonNegativeInt
    longest: NonNegativeInt


class Overview(CustomBaseModel):
    today: dt.date
    pages_today: NonNegativeInt
    notes_today: NonNegativeInt
    reading_streak: Streak
    notes_streak: Streak
    pages_this_month: NonNegativeInt
    projected_pages: NonNegativeInt
    notes_this_month: NonNegativeInt
    best_notes_month: db.MonthAmount | None
    outline_ready: NonNegativeInt
    total_pages: NonNegativeInt
    total_notes: NonNegativeInt
    active_days: NonNegativeInt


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


def project_month_rest(amounts: Sequence[int], *, today: dt.date) -> int:
    """Amount the usual pace of `amounts`, one per day, adds by the end of the month."""
    active = [amount for amount in amounts if amount]
    if not active:
        return 0

    days_left = calendar.monthrange(today.year, today.month)[1] - today.day
    usual_day = statistics.median(active) * len(active) / len(amounts)
    return round(usual_day * days_left)


def _recent_start(today: dt.date) -> dt.date:
    """Find the first day of a range covering the month of `today` and the pace window."""
    return min(today.replace(day=1), today - ONE_DAY * (PACE_WINDOW_DAYS - 1))


def _pace_window(
    by_day: Mapping[dt.date, int],
    *,
    first_day: dt.date | None,
    today: dt.date,
) -> list[int]:
    """Amounts of the last days up to `today`, the empty ones included."""
    if first_day is None:
        return []

    # The days before the first session are not days off: they would only dilute the pace.
    tracked_days = (today - first_day).days + 1
    window_days = max(1, min(PACE_WINDOW_DAYS, tracked_days))
    return [by_day.get(today - ONE_DAY * shift, 0) for shift in range(window_days)]


def _sum_this_month(by_day: Mapping[dt.date, int], *, today: dt.date) -> int:
    start = today.replace(day=1)
    return sum(amount for day, amount in by_day.items() if start <= day <= today)


async def get_overview(*, today: dt.date) -> Overview:
    recent_start = _recent_start(today)

    # Eight reads at once: `settings.DB_POOL_SIZE` must not be less.
    async with asyncio.TaskGroup() as tg:
        pages_totals_task = tg.create_task(db.get_pages_totals())
        notes_totals_task = tg.create_task(db.get_notes_totals())
        recent_pages_task = tg.create_task(
            db.get_pages_by_day(from_date=recent_start, to_date=today),
        )
        recent_notes_task = tg.create_task(
            db.get_notes_by_day(from_date=recent_start, to_date=today),
        )
        reading_days_task = tg.create_task(db.list_reading_days())
        note_days_task = tg.create_task(db.list_note_days())
        best_notes_month_task = tg.create_task(db.get_best_notes_month())
        outline_ready_task = tg.create_task(db.count_outline_ready())

    pages_totals, notes_totals = pages_totals_task.result(), notes_totals_task.result()
    recent_pages, recent_notes = recent_pages_task.result(), recent_notes_task.result()
    pace_window = _pace_window(
        recent_pages,
        first_day=pages_totals.first_day,
        today=today,
    )
    pages_today = recent_pages.get(today, 0)
    notes_today = recent_notes.get(today, 0)
    reading_streak = calculate_streak(reading_days_task.result(), today=today)
    notes_streak = calculate_streak(note_days_task.result(), today=today)
    pages_this_month = _sum_this_month(recent_pages, today=today)
    notes_this_month = _sum_this_month(recent_notes, today=today)
    projected_pages = project_month_rest(pace_window, today=today)

    return Overview(
        today=today,
        pages_today=pages_today,
        notes_today=notes_today,
        reading_streak=reading_streak,
        notes_streak=notes_streak,
        pages_this_month=pages_this_month,
        projected_pages=projected_pages,
        notes_this_month=notes_this_month,
        best_notes_month=best_notes_month_task.result(),
        outline_ready=outline_ready_task.result(),
        total_pages=pages_totals.total,
        total_notes=notes_totals.total,
        active_days=pages_totals.active_days,
    )
