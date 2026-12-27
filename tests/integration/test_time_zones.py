"""No day, sort key or cursor depends on the time zone of the session or of the process."""

import datetime
import time
import uuid

import pytest
import sqlalchemy.sql as sa

from tests.integration import factories, helpers
from tracker.common import pagination, sort_keys
from tracker.common.pagination import PageParams
from tracker.materials import db as materials_db
from tracker.models import models
from tracker.system import db as system_db


DAY = datetime.date(2024, 3, 10)
FIRST_MOMENT = datetime.datetime(2024, 3, 10, tzinfo=datetime.UTC)
LAST_MOMENT = datetime.datetime(2024, 3, 10, 23, 59, 59, 999_999, datetime.UTC)
MATERIAL_IDS = [uuid.UUID(int=number) for number in range(1, 4)]

pytestmark = pytest.mark.parametrize("time_zone", helpers.TIME_ZONES)


@pytest.fixture(autouse=True)
def other_time_zone(time_zone, session_time_zone, monkeypatch):
    session_time_zone(time_zone)
    with monkeypatch.context() as patch:
        patch.setenv("TZ", time_zone)
        time.tzset()
        yield
    time.tzset()


async def _insert_materials(*moments: datetime.datetime) -> None:
    for material_id, moment in zip(MATERIAL_IDS, moments, strict=False):
        await helpers.execute(
            models.Materials.insert().values(
                material_id=material_id,
                title=f"Material {material_id}",
                authors="Author",
                pages=10,
                added_at=moment,
                started_at=moment,
                completed_at=moment,
                sort_key=sort_keys.material_sort_key(
                    added_at=moment, material_id=material_id
                ),
            )
        )


async def test_the_session_and_the_process_are_in_the_zone(time_zone):
    assert await helpers.scalar("SHOW timezone") == time_zone
    assert datetime.datetime.now().astimezone().utcoffset()


async def test_the_sql_twin_builds_the_stored_sort_key():
    await _insert_materials(FIRST_MOMENT, LAST_MOMENT)
    twin = pagination.cursor(
        pagination.datetime_part(models.Materials.c.added_at),
        sa.cast(models.Materials.c.material_id, sa.sqltypes.Text),
    )

    rows = await helpers.fetch_all(
        str(
            sa.select(models.Materials.c.sort_key, twin)
            .order_by(models.Materials.c.sort_key)
            .compile(compile_kwargs={"literal_binds": True})
        )
    )

    assert [tuple(row) for row in rows] == [
        (f"2024-03-10T00:00:00.000000$${MATERIAL_IDS[0]}",) * 2,
        (f"2024-03-10T23:59:59.999999$${MATERIAL_IDS[1]}",) * 2,
    ]


async def test_a_walk_over_moments_returns_every_row_once():
    await _insert_materials(FIRST_MOMENT, LAST_MOMENT, LAST_MOMENT)

    pages = await helpers.walk_pages(
        lambda params: materials_db.get_completed_page(params=params), page_size=1
    )

    assert [item.material_id for item in helpers.page_items(pages)] == MATERIAL_IDS[::-1]
    assert helpers.decode_token(pages[0].next_token)["continue_from"] == {
        "cursor": (
            "2024-03-10T23:59:59.999999$$2024-03-10T23:59:59.999999$$"
            f"{MATERIAL_IDS[1]}"
        )
    }


async def test_a_given_date_is_stored_as_its_midnight_in_utc():
    material_id = await factories.insert_material()

    await materials_db.start_material(material_id=material_id, started_at=DAY)
    await materials_db.complete_material(material_id=material_id, completed_at=DAY)

    material = await materials_db.get_material(material_id=material_id)
    assert (material.started_at, material.completed_at) == (FIRST_MOMENT, FIRST_MOMENT)
    assert material.started_at.date() == DAY


async def test_the_amounts_are_counted_by_the_day_in_utc():
    await _insert_materials(FIRST_MOMENT, LAST_MOMENT)
    for moment in (FIRST_MOMENT, LAST_MOMENT):
        await factories.write_note(MATERIAL_IDS[0], moment)
        await factories.insert_repeat(material_id=MATERIAL_IDS[0], repeated_at=moment)
    borders = {"from_date": DAY, "to_date": DAY}

    assert await system_db.get_notes_by_day(**borders) == {DAY: 2}
    assert await system_db.get_completed_materials_by_day(**borders) == {DAY: 2}
    assert await system_db.get_repeated_materials_by_day(**borders) == {DAY: 2}


async def test_the_notes_grow_by_the_day_in_utc():
    await _insert_materials(FIRST_MOMENT)
    before = FIRST_MOMENT - datetime.timedelta(microseconds=1)
    after = LAST_MOMENT + datetime.timedelta(microseconds=1)
    for moment in (before, FIRST_MOMENT, LAST_MOMENT, after):
        await factories.write_note(MATERIAL_IDS[0], moment)

    growth = await system_db.get_knowledge_growth(last_days=2, today=DAY)

    assert growth.notes == [1, 3]


async def test_the_repeat_queue_counts_the_days_in_utc():
    await _insert_materials(LAST_MOMENT)

    page = await materials_db.get_repeating_queue_page(
        is_outlined=False, params=PageParams()
    )
    [item] = page.items

    expected = (datetime.datetime.now(datetime.UTC).date() - DAY).days
    assert item.priority_days == expected
