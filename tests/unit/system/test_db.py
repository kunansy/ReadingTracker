import datetime
from contextlib import asynccontextmanager
from uuid import UUID

import matplotlib.pyplot as plt
import pytest
from matplotlib.colors import to_hex

from tests.unit.system.conftest import decode_svg
from tracker.common import database
from tracker.common.theme import Theme
from tracker.materials import db as materials_db
from tracker.models import enums
from tracker.reading_log import db as logs_db
from tracker.system import db
from tracker.system import figures


D = datetime.date
MATERIAL_ID = UUID(int=1)
OTHER_MATERIAL_ID = UUID(int=2)
Types = enums.MaterialTypesEnum


def _record(day: int, count: int, material_id: UUID = MATERIAL_ID):
    date = D(2024, 1, day)
    return date, logs_db.LogRecord(date=date, count=count, material_id=material_id)


@pytest.fixture
def reading_log(mocker):
    def install(records: list) -> None:
        async def data():
            for record in records:
                yield record

        mocker.patch.object(logs_db, "data", data)

    return install


@pytest.fixture
def axes(mocker):
    create = mocker.spy(figures, "create_figure")
    return lambda: create.spy_return[1]


class TestGetGraphicData:
    async def test_no_logs_give_empty_data(self, reading_log):
        reading_log([])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=7)

        assert result == db.ReadingData(counts=[], dates=[])

    async def test_fewer_days_than_requested_are_all_returned(self, reading_log):
        reading_log([_record(1, 10), _record(2, 5)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=7)

        assert result == db.ReadingData(counts=[10, 15], dates=[D(2024, 1, 1), D(2024, 1, 2)])

    async def test_exactly_the_requested_days_are_all_returned(self, reading_log):
        reading_log([_record(1, 10), _record(2, 5), _record(3, 1)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=3)

        assert result == db.ReadingData(
            counts=[10, 15, 16],
            dates=[D(2024, 1, 1), D(2024, 1, 2), D(2024, 1, 3)],
        )

    async def test_more_days_than_requested_keep_the_last_ones_with_full_totals(
        self,
        reading_log,
    ):
        reading_log([_record(1, 10), _record(2, 5), _record(3, 1), _record(4, 4)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=2)

        assert result == db.ReadingData(counts=[16, 20], dates=[D(2024, 1, 3), D(2024, 1, 4)])

    async def test_last_day_only(self, reading_log):
        reading_log([_record(1, 10), _record(2, 5)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=1)

        assert result == db.ReadingData(counts=[15], dates=[D(2024, 1, 2)])

    async def test_other_materials_are_skipped(self, reading_log):
        reading_log(
            [
                _record(1, 10),
                _record(2, 100, OTHER_MATERIAL_ID),
                _record(3, 5),
                _record(4, 100, OTHER_MATERIAL_ID),
            ],
        )

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=7)

        assert result == db.ReadingData(counts=[10, 15], dates=[D(2024, 1, 1), D(2024, 1, 3)])

    async def test_material_without_logs_gives_empty_data(self, reading_log):
        reading_log([_record(1, 10, OTHER_MATERIAL_ID)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=7)

        assert result == db.ReadingData(counts=[], dates=[])

    async def test_zero_count_days_repeat_the_total(self, reading_log):
        reading_log([_record(1, 10), _record(2, 0), _record(3, 0)])

        result = await db._get_graphic_data(material_id=MATERIAL_ID, last_days=7)

        assert result.counts == [10, 10, 10]


class TestCreateReadingGraphic:
    @pytest.fixture
    def material(self, mocker):
        def install(pages: int):
            return mocker.patch.object(
                materials_db,
                "get_material",
                mocker.AsyncMock(return_value=mocker.Mock(pages=pages)),
            )

        return install

    async def test_returns_base64_svg(self, material, reading_log):
        get_material = material(100)
        reading_log([_record(1, 10), _record(2, 20)])

        image = await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.light,
        )

        svg = decode_svg(image)
        assert svg.startswith("<?xml")
        assert "<svg" in svg
        get_material.assert_awaited_once_with(material_id=MATERIAL_ID)

    async def test_unfinished_material_shows_remaining_pages(
        self,
        material,
        reading_log,
        axes,
    ):
        material(100)
        reading_log([_record(1, 10), _record(2, 20)])

        await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.light,
        )

        ax = axes()
        assert [bar.get_height() for bar in ax.patches] == [10, 30]
        assert [text.get_text() for text in ax.get_legend().get_texts()] == [
            "Overall 100 items",
            "70 items remains",
        ]
        assert ax.get_ylim() == (0, pytest.approx(110))
        assert ax.get_title() == "Total items completed"
        assert ax.get_xlabel() == "Date"
        assert ax.get_ylabel() == "Items count"

    @pytest.mark.parametrize("pages", [30, 25], ids=["exactly-read", "over-read"])
    async def test_finished_material_has_no_remaining_line(
        self,
        material,
        reading_log,
        axes,
        pages,
    ):
        material(pages)
        reading_log([_record(1, 10), _record(2, 20)])

        await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.light,
        )

        legend = axes().get_legend()
        assert [text.get_text() for text in legend.get_texts()] == [f"Overall {pages} items"]

    async def test_last_days_limit_the_bars_but_not_the_total(
        self,
        material,
        reading_log,
        axes,
    ):
        material(100)
        reading_log([_record(1, 10), _record(2, 20), _record(3, 30)])

        await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=1,
            theme=Theme.light,
        )

        ax = axes()
        assert [bar.get_height() for bar in ax.patches] == [60]
        assert ax.get_legend().get_texts()[1].get_text() == "40 items remains"

    @pytest.mark.parametrize(
        ("theme", "limit_line", "marker_line", "background"),
        [
            (Theme.light, "#ff0000", "#000000", "#ffffff"),
            (Theme.dark, "#ff6b6b", "#e6e6e6", "#121416"),
        ],
    )
    async def test_lines_and_bars_follow_the_theme(
        self,
        material,
        reading_log,
        axes,
        theme,
        limit_line,
        marker_line,
        background,
    ):
        material(100)
        reading_log([_record(1, 10), _record(2, 20)])

        image = await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=theme,
        )

        ax = axes()
        [limit] = ax.lines
        [marker] = ax.collections
        assert to_hex(limit.get_color()) == limit_line
        assert [to_hex(color) for color in marker.get_colors()] == [marker_line]
        assert {to_hex(bar.get_edgecolor()) for bar in ax.patches} == {background}
        svg = decode_svg(image)
        assert f"stroke: {limit_line}" in svg
        assert f"stroke: {marker_line}" in svg
        assert svg.count(f"fill: {background}") == 3

    async def test_dark_graphic_has_no_light_theme_colors(self, material, reading_log):
        material(100)
        reading_log([_record(1, 10), _record(2, 20)])

        image = await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.dark,
        )

        svg = decode_svg(image)
        assert "#ff0000" not in svg
        assert "#000000" not in svg
        assert "#ffffff" not in svg

    async def test_material_without_logs_is_rendered(self, material, reading_log):
        material(100)
        reading_log([])

        image = await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.light,
        )

        assert "<svg" in decode_svg(image)

    async def test_missing_material_error_is_propagated(self, mocker, reading_log):
        mocker.patch.object(
            materials_db,
            "get_material",
            mocker.AsyncMock(side_effect=ValueError("not found")),
        )
        reading_log([])

        with pytest.raises(ValueError, match="not found"):
            await db.create_reading_graphic(
                material_id=MATERIAL_ID,
                last_days=7,
                theme=Theme.light,
            )

    async def test_figure_is_not_registered_in_pyplot(self, material, reading_log):
        material(100)
        reading_log([_record(1, 10)])

        await db.create_reading_graphic(
            material_id=MATERIAL_ID,
            last_days=7,
            theme=Theme.light,
        )

        assert plt.get_fignums() == []


def _every_type(counts: dict[bool, int]) -> dict[Types, dict[bool, int]]:
    return {material_type: dict(counts) for material_type in Types}


class TestCreateOutlinePercentageGraphic:
    @pytest.fixture
    def outline(self, mocker):
        def install(stat: dict[Types, dict[bool, int]]):
            return mocker.patch.object(
                db,
                "_calculate_outline_percentage",
                mocker.AsyncMock(return_value=stat),
            )

        return install

    @staticmethod
    def _bars(ax) -> dict[str, list[float]]:
        return {
            container.get_label(): [bar.get_height() for bar in container]
            for container in ax.containers
        }

    async def test_returns_base64_svg(self, outline):
        outline(_every_type({True: 1, False: 3}))

        image = await db.create_outline_percentage_graphic(theme=Theme.light)

        svg = decode_svg(image)
        assert svg.startswith("<?xml")
        assert "<svg" in svg

    async def test_bars_are_percentages_per_material_type_in_name_order(self, outline, axes):
        outline(
            {
                Types.book: {True: 1, False: 3},
                Types.article: {True: 1, False: 1},
                Types.course: {False: 1, True: 2},
                Types.lecture: {True: 9, False: 1},
                Types.audiobook: {True: 1, False: 9},
            },
        )

        await db.create_outline_percentage_graphic(theme=Theme.light)

        ax = axes()
        assert [label.get_text() for label in ax.get_xticklabels()] == [
            "article",
            "audiobook",
            "book",
            "course",
            "lecture",
        ]
        bars = self._bars(ax)
        assert bars["outlined"] == pytest.approx([50, 10, 25, 66.67, 90])
        assert bars["not_outlined"] == pytest.approx([50, 90, 75, 33.33, 10])
        assert ax.get_title() == "Outline percentage"

    async def test_type_with_only_outlined_materials_is_100_percent(self, outline, axes):
        outline(_every_type({True: 1, False: 1}) | {Types.book: {True: 5}})

        await db.create_outline_percentage_graphic(theme=Theme.light)

        bars = self._bars(axes())
        assert bars["outlined"] == pytest.approx([50, 50, 100, 50, 50])
        assert bars["not_outlined"] == pytest.approx([50, 50, 0, 50, 50])

    async def test_type_with_only_not_outlined_materials_is_0_percent(self, outline, axes):
        outline(_every_type({True: 1, False: 1}) | {Types.book: {False: 5}})

        await db.create_outline_percentage_graphic(theme=Theme.light)

        bars = self._bars(axes())
        assert bars["outlined"] == pytest.approx([50, 50, 0, 50, 50])
        assert bars["not_outlined"] == pytest.approx([50, 50, 100, 50, 50])

    async def test_type_without_completed_materials_has_empty_bars(self, outline, axes):
        outline({Types.book: {True: 1, False: 3}})

        await db.create_outline_percentage_graphic(theme=Theme.light)

        bars = self._bars(axes())
        assert bars["outlined"] == pytest.approx([0, 0, 25, 0, 0])
        assert bars["not_outlined"] == pytest.approx([0, 0, 75, 0, 0])

    async def test_only_first_type_completed_does_not_fill_other_types(self, outline, axes):
        outline({Types.article: {True: 1, False: 3}})

        await db.create_outline_percentage_graphic(theme=Theme.light)

        assert self._bars(axes())["outlined"] == pytest.approx([25, 0, 0, 0, 0])

    @pytest.mark.parametrize(
        ("theme", "outlined", "not_outlined", "background", "label"),
        [
            (Theme.light, "#1f77b4", "#ff7f0e", "#ffffff", "#000000"),
            (Theme.dark, "#6cb6e6", "#f2a65a", "#121416", "#121416"),
        ],
    )
    async def test_series_and_background_follow_the_theme(
        self,
        outline,
        axes,
        theme,
        outlined,
        not_outlined,
        background,
        label,
    ):
        outline(_every_type({True: 1, False: 3}))

        image = await db.create_outline_percentage_graphic(theme=theme)

        colors = {
            container.get_label(): {to_hex(bar.get_facecolor()) for bar in container}
            for container in axes().containers
        }
        assert colors == {"outlined": {outlined}, "not_outlined": {not_outlined}}
        assert to_hex(axes().get_facecolor()) == background
        assert {to_hex(text.get_color()) for text in axes().texts} == {label}
        assert f"fill: {background}" in decode_svg(image)

    async def test_no_completed_materials_are_rendered(self, outline):
        outline({})

        image = await db.create_outline_percentage_graphic(theme=Theme.light)

        assert "<svg" in decode_svg(image)

    async def test_figure_is_not_registered_in_pyplot(self, outline):
        outline(_every_type({True: 1, False: 3}))

        await db.create_outline_percentage_graphic(theme=Theme.light)

        assert plt.get_fignums() == []


MODEL_TABLES = (
    "cards",
    "materials",
    "note_repeats_history",
    "notes",
    "reading_log",
    "repeats",
    "users",
)


class TestGetTablesAnalytics:
    @pytest.fixture
    def counted(self, mocker):
        def install(counts: dict[str, int]):
            rows = []
            for name, cnt in counts.items():
                row = mocker.Mock(cnt=cnt)
                row.name = name
                rows.append(row)
            result = mocker.Mock()
            result.all.return_value = rows
            session = mocker.Mock(execute=mocker.AsyncMock(return_value=result))

            @asynccontextmanager
            async def open_session(**_kwargs):
                yield session

            mocker.patch.object(database, "session", open_session)
            return session

        return install

    async def test_counts_rows_of_every_model_table_in_one_query(self, counted):
        counts = {f"{table}_count": index for index, table in enumerate(MODEL_TABLES)}
        session = counted(counts)

        assert await db.get_tables_analytics() == counts
        [call] = session.execute.await_args_list
        assert call.args[0].compile().params == {"names": list(MODEL_TABLES)}

    async def test_rows_of_other_tables_are_dropped(self, counted):
        counts = {f"{table}_count": 1 for table in MODEL_TABLES}
        counted({**counts, "alembic_version_count": 1})

        assert await db.get_tables_analytics() == counts

    @pytest.mark.parametrize("missing", MODEL_TABLES)
    async def test_a_missing_table_is_named(self, counted, missing):
        counted({f"{table}_count": 1 for table in MODEL_TABLES if table != missing})

        with pytest.raises(
            database.DatabaseException,
            match=f"^Missing row counts: {missing}_count$",
        ):
            await db.get_tables_analytics()

    async def test_no_rows_name_every_table(self, counted):
        counted({})

        with pytest.raises(database.DatabaseException) as e:
            await db.get_tables_analytics()

        assert str(e.value) == "Missing row counts: " + ", ".join(
            f"{table}_count" for table in MODEL_TABLES
        )
