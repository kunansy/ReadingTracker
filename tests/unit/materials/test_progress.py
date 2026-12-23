from decimal import Decimal

import pytest

from tests.unit.helpers import uid
from tracker.materials import db
from tracker.models import enums


BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article


def _remaining(number, *, remaining_pages, pages_read=0, read_days=0, material_type=BOOK):
    return db.ReadingRemaining(
        material_id=uid(number),
        title="Title",
        material_type=material_type,
        pages=remaining_pages + pages_read,
        remaining_pages=remaining_pages,
        pages_read=pages_read,
        read_days=read_days,
    )


@pytest.mark.parametrize(
    ("material", "expected"),
    [
        (
            {"remaining_pages": 90, "pages_read": 78, "read_days": 2},
            {"percent_completed": 46.43, "remaining_pages": 90, "remaining_days": 3},
        ),
        (
            {"remaining_pages": 100},
            {"percent_completed": 0.0, "remaining_pages": 100, "remaining_days": 5},
        ),
        (
            {"remaining_pages": 7, "material_type": ARTICLE},
            {"percent_completed": 0.0, "remaining_pages": 7, "remaining_days": 7},
        ),
        (
            {"remaining_pages": 9, "pages_read": 1, "read_days": 3},
            {"percent_completed": 10.0, "remaining_pages": 9, "remaining_days": None},
        ),
        (
            {"remaining_pages": 0, "pages_read": 40, "read_days": 2},
            {"percent_completed": 100.0, "remaining_pages": 0, "remaining_days": 0},
        ),
        (
            {"remaining_pages": -10, "pages_read": 40, "read_days": 2},
            {"percent_completed": 133.33, "remaining_pages": 0, "remaining_days": 0},
        ),
        (
            {"remaining_pages": 0},
            {"percent_completed": 0.0, "remaining_pages": 0, "remaining_days": 0},
        ),
    ],
    ids=[
        "own-pace",
        "pace-of-the-type",
        "type-never-read",
        "zero-pace",
        "read-to-the-end",
        "read-past-the-end",
        "no-pages",
    ],
)
async def test_progress_of_a_material(mocker, material, expected):
    mocker.patch.object(
        db,
        "list_reading_remaining",
        mocker.AsyncMock(return_value=[_remaining(1, **material)]),
    )
    mocker.patch.object(
        db, "get_means", mocker.AsyncMock(return_value={BOOK: Decimal("20.4")})
    )

    assert await db.list_reading_progress() == [
        db.ReadingProgress(material_id=uid(1), **expected),
    ]


async def test_progress_of_no_materials(mocker):
    mocker.patch.object(
        db, "list_reading_remaining", mocker.AsyncMock(return_value=[])
    )
    mocker.patch.object(db, "get_means", mocker.AsyncMock(return_value={}))

    assert await db.list_reading_progress() == []
