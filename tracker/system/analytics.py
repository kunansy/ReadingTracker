import calendar
import datetime as dt
import statistics
from collections.abc import Collection, Mapping, Sequence

from pydantic import NonNegativeInt

from tracker.common.schemas import CustomBaseModel


PACE_WINDOW_DAYS = 30
ONE_DAY = dt.timedelta(days=1)


class Streak(CustomBaseModel):
    current: NonNegativeInt
    longest: NonNegativeInt


class MonthRecord(CustomBaseModel):
    month: dt.date
    amount: NonNegativeInt


class Overview(CustomBaseModel):
    today: dt.date
    pages_today: NonNegativeInt
    notes_today: NonNegativeInt
    reading_streak: Streak
    notes_streak: Streak
    pages_this_month: NonNegativeInt
    projected_pages: NonNegativeInt
    notes_this_month: NonNegativeInt
    best_notes_month: MonthRecord | None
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

    last = today if today in days else today - ONE_DAY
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


def _best_month(by_day: Mapping[dt.date, int]) -> MonthRecord | None:
    months: dict[dt.date, int] = {}
    for day, amount in by_day.items():
        month = day.replace(day=1)
        months[month] = months.get(month, 0) + amount

    if not months:
        return None
    # The earliest of equal months, so the answer does not depend on the row order.
    month = min(months, key=lambda month: (-months[month], month))
    return MonthRecord(month=month, amount=months[month])


def _this_month(by_day: Mapping[dt.date, int], today: dt.date) -> int:
    return sum(
        amount
        for day, amount in by_day.items()
        if (day.year, day.month) == (today.year, today.month)
    )


def build_overview(
    *,
    pages: Mapping[dt.date, int],
    notes: Mapping[dt.date, int],
    outline_ready: int,
    today: dt.date,
) -> Overview:
    """`pages` and `notes` hold only the days with something read or written."""
    # The days before the first session are not days off: they would only dilute the pace.
    tracked_days = (today - min(pages, default=today)).days + 1
    window_days = max(1, min(PACE_WINDOW_DAYS, tracked_days))
    window = [pages.get(today - ONE_DAY * shift, 0) for shift in range(window_days)]

    return Overview(
        today=today,
        pages_today=pages.get(today, 0),
        notes_today=notes.get(today, 0),
        reading_streak=calculate_streak(pages.keys(), today=today),
        notes_streak=calculate_streak(notes.keys(), today=today),
        pages_this_month=_this_month(pages, today),
        projected_pages=project_month_rest(window, today=today),
        notes_this_month=_this_month(notes, today),
        best_notes_month=_best_month(notes),
        outline_ready=outline_ready,
        total_pages=sum(pages.values()),
        total_notes=sum(notes.values()),
        active_days=len(pages),
    )
