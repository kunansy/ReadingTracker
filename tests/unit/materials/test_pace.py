import datetime
from decimal import Decimal

import pytest

from tracker.materials import pace


TODAY = datetime.date(2024, 3, 10)


@pytest.mark.parametrize(
    ("pages", "per_day", "expected"),
    [
        (90, 39, 3),
        (105, Decimal(39), 3),
        (78, 39, 2),
        (79, 39, 3),
        (1, 39, 1),
        (30, Decimal("7.50"), 4),
        (0, 39, 0),
        (-10, 39, 0),
        (0, 0, 0),
        (1, 0, None),
        (1, Decimal("0.00"), None),
    ],
)
def test_days_to_read_is_the_fewest_whole_days(pages, per_day, expected):
    assert pace.days_to_read(pages, per_day) == expected


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (0, TODAY),
        (1, TODAY),
        (3, datetime.date(2024, 3, 12)),
    ],
)
def test_today_is_the_first_day_of_the_reading(days, expected):
    assert pace.last_day(days, today=TODAY) == expected


@pytest.mark.parametrize(
    ("pages_read", "read_days", "type_mean", "expected"),
    [
        (15, 2, Decimal(50), 8),
        (5, 2, None, 2),
        (1, 2, None, 0),
        (1, 3, Decimal(50), 0),
        (0, 0, Decimal("20.4"), 20),
        (0, 0, Decimal("0.4"), 0),
        (0, 0, None, 1),
    ],
    ids=[
        "own-pace",
        "half-rounds-to-even-down",
        "half-of-a-page-rounds-to-zero",
        "own-pace-rounds-to-zero",
        "pace-of-the-type",
        "pace-of-the-type-rounds-to-zero",
        "type-never-read",
    ],
)
def test_daily_pace_is_of_the_material_else_of_its_type(
    pages_read, read_days, type_mean, expected
):
    assert (
        pace.daily_pace(pages_read=pages_read, read_days=read_days, type_mean=type_mean)
        == expected
    )


@pytest.mark.parametrize(
    ("pages_read", "pages", "expected"),
    [(0, 100, 0.0), (1, 3, 33.33), (2, 3, 66.67), (3, 3, 100.0), (4, 3, 133.33), (5, 0, 0.0)],
)
def test_percent_read_is_rounded_and_zero_without_pages(pages_read, pages, expected):
    assert pace.percent_read(pages_read=pages_read, pages=pages) == expected
