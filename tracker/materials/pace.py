"""How fast a material is read and how long the rest of it takes."""

import datetime as dt
import math
from decimal import Decimal
from typing import Final


# A type without a pace yet goes by one page, minute or lecture a day.
_DEFAULT_PACE: Final[int] = 1


def daily_pace(*, pages_read: int, read_days: int, type_mean: Decimal | None) -> int:
    """Pace of the material itself, else of its type; 0 when it rounds down to nothing."""
    if read_days > 0:
        return round(pages_read / read_days)
    if type_mean is None:
        return _DEFAULT_PACE
    return round(type_mean)


def days_to_read(pages: int, per_day: int | Decimal) -> int | None:
    """Fewest whole days the pages fit in, None when the pace is zero."""
    if pages <= 0:
        return 0
    if per_day <= 0:
        return None
    return math.ceil(pages / per_day)


def percent_read(*, pages_read: int, pages: int) -> float:
    """Over 100 when more pages are read than there are; 0 when there are none."""
    if pages == 0:
        return 0.0
    return round(pages_read / pages * 100, 2)


def last_day(days: int, *, today: dt.date) -> dt.date:
    """Date of the last of the reading days, the first of which is today."""
    return today + dt.timedelta(days=max(0, days - 1))
