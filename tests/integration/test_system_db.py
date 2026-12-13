import base64
import datetime
import uuid

import pytest
from matplotlib.axes import Axes

from tests.integration import factories, helpers
from tracker.common import database
from tracker.common.theme import Theme
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.system import (
    db as system_db,
    schemas,
)


MISSING_ID = uuid.UUID("00000000-0000-4000-8000-000000000000")


pytestmark = pytest.mark.usefixtures("frozen_clock")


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


def _is_svg(image: str) -> bool:
    return base64.b64decode(image).startswith(b"<?xml")


def _svg(image: str) -> str:
    return base64.b64decode(image, validate=True).decode("utf-8")


async def test_get_graphic_data_accumulates_pages_over_every_day_up_to_today():
    material_id = await _material_with_logs()

    data = await system_db._get_graphic_data(material_id=material_id, last_days=100)

    assert data == system_db.ReadingData(
        counts=[10, 30, 30, 35, 35, 35],
        dates=[helpers.day(offset) for offset in range(-5, 1)],
    )


@pytest.mark.parametrize(
    ("last_days", "expected_counts"),
    [
        (1, [35]),
        (2, [35, 35]),
        (5, [30, 30, 35, 35, 35]),
        (6, [10, 30, 30, 35, 35, 35]),
        (7, [10, 30, 30, 35, 35, 35]),
    ],
    ids=["one", "two", "one-less-than-the-log", "exactly-the-log", "more-than-the-log"],
)
async def test_get_graphic_data_keeps_the_last_days(last_days, expected_counts):
    material_id = await _material_with_logs()

    data = await system_db._get_graphic_data(material_id=material_id, last_days=last_days)

    assert data.counts == expected_counts
    assert data.dates == [
        helpers.day(offset) for offset in range(1 - len(expected_counts), 1)
    ]


async def test_get_graphic_data_with_zero_last_days_returns_everything_current_behaviour():
    material_id = await _material_with_logs()

    data = await system_db._get_graphic_data(material_id=material_id, last_days=0)

    # counts[-0:] is the whole list
    assert data.counts == [10, 30, 30, 35, 35, 35]


async def test_get_graphic_data_skips_days_of_other_materials():
    first = await factories.start_material(started_days_ago=6)
    second = await factories.start_material(started_days_ago=6)
    await factories.insert_log(material_id=first, count=10, date=helpers.day(-5))
    await factories.insert_log(material_id=first, count=20, date=helpers.day(-4))
    await factories.insert_log(material_id=second, count=7, date=helpers.day(-3))
    await factories.insert_log(material_id=first, count=5, date=helpers.day(-2))

    first_data = await system_db._get_graphic_data(material_id=first, last_days=100)
    second_data = await system_db._get_graphic_data(material_id=second, last_days=100)

    assert first_data == system_db.ReadingData(
        counts=[10, 30, 35, 35, 35],
        dates=[
            helpers.day(-5),
            helpers.day(-4),
            helpers.day(-2),
            helpers.day(-1),
            helpers.day(0),
        ],
    )
    assert second_data == system_db.ReadingData(counts=[7], dates=[helpers.day(-3)])


async def test_get_graphic_data_sums_two_materials_read_on_the_same_day():
    first = await factories.start_material(started_days_ago=3)
    second = await factories.start_material(started_days_ago=3)
    await factories.insert_log(material_id=first, count=4, date=helpers.day(0))
    await factories.insert_log(material_id=second, count=6, date=helpers.day(0))

    assert await system_db._get_graphic_data(material_id=first, last_days=5) == (
        [4],
        [helpers.day(0)],
    )
    assert await system_db._get_graphic_data(material_id=second, last_days=5) == (
        [6],
        [helpers.day(0)],
    )


async def test_get_graphic_data_of_a_material_without_logs_is_empty():
    await _material_with_logs()
    without_logs = await factories.start_material()

    data = await system_db._get_graphic_data(material_id=without_logs, last_days=7)

    assert data == system_db.ReadingData(counts=[], dates=[])


async def test_get_graphic_data_on_an_empty_database_is_empty():
    data = await system_db._get_graphic_data(material_id=MISSING_ID, last_days=7)

    assert data == system_db.ReadingData(counts=[], dates=[])


@pytest.mark.parametrize("last_days", [2, 6, 100], ids=["smaller", "equal", "larger"])
async def test_create_reading_graphic_marks_the_remaining_pages(mocker, last_days):
    material_id = await _material_with_logs(pages=100)
    vlines = mocker.spy(Axes, "vlines")
    bar = mocker.spy(Axes, "bar")

    image = await system_db.create_reading_graphic(
        material_id=material_id,
        last_days=last_days,
        theme=Theme.light,
    )

    assert _is_svg(image)
    assert vlines.call_count == 1
    assert vlines.call_args.kwargs["label"] == "65 items remains"
    assert vlines.call_args.kwargs["ymax"] == 100
    expected_counts = [10, 30, 30, 35, 35, 35][-last_days:]
    assert bar.call_args.args[2] == expected_counts
    assert bar.call_args.args[1] == [
        helpers.day(offset) for offset in range(1 - len(expected_counts), 1)
    ]


async def test_create_reading_graphic_of_a_fully_read_material_has_no_remains_line(
    mocker,
):
    material_id = await _material_with_logs(pages=35)
    vlines = mocker.spy(Axes, "vlines")

    image = await system_db.create_reading_graphic(
        material_id=material_id,
        last_days=7,
        theme=Theme.light,
    )

    assert _is_svg(image)
    assert vlines.call_count == 0


THEMES = [
    pytest.param(Theme.light, "#ff0000", "#000000", "#ffffff", id="light"),
    pytest.param(Theme.dark, "#ff6b6b", "#e6e6e6", "#121416", id="dark"),
]


@pytest.mark.parametrize(("theme", "limit_line", "marker_line", "background"), THEMES)
async def test_create_reading_graphic_is_drawn_in_the_theme(
    mocker,
    theme,
    limit_line,
    marker_line,
    background,
):
    material_id = await _material_with_logs()
    axhline = mocker.spy(Axes, "axhline")
    vlines = mocker.spy(Axes, "vlines")
    bar = mocker.spy(Axes, "bar")

    image = await system_db.create_reading_graphic(
        material_id=material_id,
        last_days=7,
        theme=theme,
    )

    assert axhline.call_args.kwargs["color"] == limit_line
    assert vlines.call_args.kwargs["color"] == marker_line
    assert bar.call_args.kwargs["edgecolor"] == background
    svg = _svg(image)
    assert svg.count(f"fill: {background}") == 3
    assert f"stroke: {limit_line}" in svg


async def test_create_reading_graphic_in_the_dark_theme_has_no_light_colours():
    material_id = await _material_with_logs()

    image = await system_db.create_reading_graphic(
        material_id=material_id,
        last_days=7,
        theme=Theme.dark,
    )

    svg = _svg(image)
    assert "#ffffff" not in svg
    assert "#000000" not in svg
    assert "#ff0000" not in svg


async def test_create_reading_graphic_raises_not_found_for_a_missing_material():
    with pytest.raises(database.NotFoundException, match=str(MISSING_ID)):
        await system_db.create_reading_graphic(
            material_id=MISSING_ID,
            last_days=7,
            theme=Theme.light,
        )


async def test_create_reading_graphic_of_a_material_without_logs():
    material_id = await factories.start_material(pages=50)

    image = await system_db.create_reading_graphic(
        material_id=material_id,
        last_days=7,
        theme=Theme.light,
    )

    assert _is_svg(image)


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


async def test_create_outline_percentage_graphic_stacks_the_percents_of_every_type(
    mocker,
):
    counts = {
        enums.MaterialTypesEnum.article: (1, 3),
        enums.MaterialTypesEnum.audiobook: (1, 1),
        enums.MaterialTypesEnum.book: (3, 1),
        enums.MaterialTypesEnum.course: (1, 2),
        enums.MaterialTypesEnum.lecture: (2, 2),
    }
    for material_type, (outlined, not_outlined) in counts.items():
        await _complete(material_type, outlined=outlined, not_outlined=not_outlined)
    bar = mocker.spy(Axes, "bar")

    image = await system_db.create_outline_percentage_graphic(theme=Theme.light)

    assert _is_svg(image)
    outlined_call, not_outlined_call = bar.call_args_list
    species = ["article", "audiobook", "book", "course", "lecture"]
    assert outlined_call.args[1] == species
    assert outlined_call.args[2] == pytest.approx([25.0, 50.0, 75.0, 33.33, 50.0])
    assert outlined_call.kwargs["label"] == "outlined"
    assert not_outlined_call.args[1] == species
    assert not_outlined_call.args[2] == pytest.approx([75.0, 50.0, 25.0, 66.67, 50.0])
    assert not_outlined_call.kwargs["label"] == "not_outlined"


@pytest.mark.parametrize(
    ("theme", "background", "outlined_fill", "not_outlined_fill"),
    [
        pytest.param(Theme.light, "#ffffff", "#1f77b4", "#ff7f0e", id="light"),
        pytest.param(Theme.dark, "#121416", "#6cb6e6", "#f2a65a", id="dark"),
    ],
)
async def test_create_outline_percentage_graphic_is_drawn_in_the_theme(
    theme,
    background,
    outlined_fill,
    not_outlined_fill,
):
    for material_type in enums.MaterialTypesEnum:
        await _complete(material_type, outlined=1, not_outlined=1)

    image = await system_db.create_outline_percentage_graphic(theme=theme)

    svg = _svg(image)
    # figure, axes and legend; the dark theme also draws the bar labels in the background colour
    assert svg.count(f"fill: {background}") == {Theme.light: 3, Theme.dark: 13}[theme]
    # five bars of a series and its legend handle
    assert svg.count(f"fill: {outlined_fill}") == 6
    assert svg.count(f"fill: {not_outlined_fill}") == 6


async def test_create_outline_percentage_graphic_on_an_empty_database():
    assert _is_svg(await system_db.create_outline_percentage_graphic(theme=Theme.light))


@pytest.mark.parametrize(
    ("outlined", "not_outlined"),
    [(2, 0), (0, 2)],
    ids=["only-outlined", "only-not-outlined"],
)
async def test_create_outline_percentage_graphic_with_a_type_having_one_kind(
    mocker,
    outlined,
    not_outlined,
):
    for material_type in enums.MaterialTypesEnum:
        if material_type == enums.MaterialTypesEnum.book:
            await _complete(material_type, outlined=outlined, not_outlined=not_outlined)
        else:
            await _complete(material_type, outlined=1, not_outlined=1)
    bar = mocker.spy(Axes, "bar")

    image = await system_db.create_outline_percentage_graphic(theme=Theme.light)

    assert _is_svg(image)
    book_percent = 100.0 if outlined else 0.0
    assert bar.call_args_list[0].args[2] == pytest.approx(
        [50.0, 50.0, book_percent, 50.0, 50.0],
    )


async def test_create_outline_percentage_graphic_with_a_type_never_completed(mocker):
    for material_type in enums.MaterialTypesEnum:
        if material_type != enums.MaterialTypesEnum.article:
            await _complete(material_type, outlined=1, not_outlined=1)
    bar = mocker.spy(Axes, "bar")

    image = await system_db.create_outline_percentage_graphic(theme=Theme.light)

    assert _is_svg(image)
    assert bar.call_args_list[0].args[2] == pytest.approx([0.0, 50.0, 50.0, 50.0, 50.0])


async def test_get_tables_analytics_on_an_empty_database_is_all_zero():
    assert await system_db.get_tables_analytics() == {
        "materials_count": 0,
        "reading_log_count": 0,
        "notes_count": 0,
        "cards_count": 0,
        "repeats_count": 0,
        "note_repeats_history_count": 0,
        "users_count": 0,
    }


async def test_get_tables_analytics_counts_every_row_including_deleted_notes():
    repeated_at = datetime.datetime(2024, 1, 1, 10, 20, 30)  # noqa: DTZ001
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
        "note_repeats_history_count": 1,
        "users_count": 0,
    }


async def test_get_tables_analytics_counts_only_the_model_tables():
    analytics = await system_db.get_tables_analytics()

    assert analytics.keys() == {f"{name}_count" for name in models.metadata.tables}
    assert "alembic_version_count" not in analytics
    assert "mvw_repeat_notes_count" not in analytics


async def test_get_tables_analytics_validates_as_the_backup_responses():
    stat = await system_db.get_tables_analytics()

    for response in (schemas.BackupResponse, schemas.RestoreResponse):
        assert response.model_validate(stat).model_dump() == stat
    assert set(stat.values()) == {0}
