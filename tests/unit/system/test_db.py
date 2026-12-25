import datetime
import types
from contextlib import asynccontextmanager
from uuid import UUID

import pytest
from pydantic import ValidationError

from tracker.common import database
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.system import db


D = datetime.date
MATERIAL_ID = UUID(int=1)
Types = enums.MaterialTypesEnum


TODAY = D(2024, 3, 15)


def _progress(*totals: tuple[int, int]) -> list[db.ProgressDay]:
    """Days of January 2024 with their totals."""
    return [db.ProgressDay(date=D(2024, 1, day), total=total) for day, total in totals]


class TestRunningTotals:
    def test_no_days_give_no_totals(self):
        assert db._running_totals({}, last_days=7) == []

    def test_totals_accumulate_in_date_order(self):
        by_day = {D(2024, 1, 2): 5, D(2024, 1, 1): 10, D(2024, 1, 3): 1}

        days = db._running_totals(by_day, last_days=7)

        assert days == _progress((1, 10), (2, 15), (3, 16))

    def test_days_without_reading_repeat_the_total(self):
        by_day = {D(2024, 1, 1): 10, D(2024, 1, 4): 5}

        days = db._running_totals(by_day, last_days=7)

        assert days == _progress((1, 10), (2, 10), (3, 10), (4, 15))

    def test_exactly_the_requested_days_are_all_returned(self):
        by_day = {D(2024, 1, 1): 10, D(2024, 1, 2): 5, D(2024, 1, 3): 1}

        days = db._running_totals(by_day, last_days=3)

        assert days == _progress((1, 10), (2, 15), (3, 16))

    def test_more_days_than_requested_keep_the_last_ones_with_full_totals(self):
        by_day = {D(2024, 1, 1): 10, D(2024, 1, 2): 5, D(2024, 1, 3): 1, D(2024, 1, 4): 4}

        days = db._running_totals(by_day, last_days=2)

        assert days == _progress((3, 16), (4, 20))

    def test_last_day_only(self):
        by_day = {D(2024, 1, 1): 10, D(2024, 1, 2): 5}

        assert db._running_totals(by_day, last_days=1) == _progress((2, 15))

    def test_one_day_of_reading(self):
        assert db._running_totals({D(2024, 1, 9): 3}, last_days=7) == _progress((9, 3))

    def test_days_cross_the_month_border(self):
        by_day = {D(2024, 1, 31): 1, D(2024, 2, 2): 2}

        days = db._running_totals(by_day, last_days=7)

        assert [(day.date, day.total) for day in days] == [
            (D(2024, 1, 31), 1),
            (D(2024, 2, 1), 1),
            (D(2024, 2, 2), 3),
        ]


class TestGetReadingProgress:
    @pytest.fixture
    def material(self, mocker):
        def install(pages: int):
            return mocker.patch.object(
                materials_db,
                "get_material",
                mocker.AsyncMock(return_value=mocker.Mock(pages=pages)),
            )

        return install

    @pytest.fixture
    def pages_by_day(self, mocker):
        def install(by_day: dict[datetime.date, int]):
            return mocker.patch.object(
                db,
                "get_material_pages_by_day",
                mocker.AsyncMock(return_value=by_day),
            )

        return install

    async def test_running_totals_come_with_the_material_size(self, material, pages_by_day):
        get_material = material(100)
        get_pages = pages_by_day({D(2024, 1, 1): 10, D(2024, 1, 2): 20})

        progress = await db.get_reading_progress(material_id=MATERIAL_ID, last_days=7)

        assert progress == db.ReadingProgress(pages=100, days=_progress((1, 10), (2, 30)))
        get_material.assert_awaited_once_with(material_id=MATERIAL_ID)
        get_pages.assert_awaited_once_with(material_id=MATERIAL_ID)

    async def test_last_days_limit_the_days_but_not_the_totals(self, material, pages_by_day):
        material(100)
        pages_by_day({D(2024, 1, 1): 10, D(2024, 1, 2): 20, D(2024, 1, 3): 30})

        progress = await db.get_reading_progress(material_id=MATERIAL_ID, last_days=1)

        assert progress.days == _progress((3, 60))

    async def test_total_may_exceed_the_material_size(self, material, pages_by_day):
        material(25)
        pages_by_day({D(2024, 1, 1): 10, D(2024, 1, 2): 20})

        progress = await db.get_reading_progress(material_id=MATERIAL_ID, last_days=7)

        assert progress.pages == 25
        assert [day.total for day in progress.days] == [10, 30]

    async def test_material_without_logs_has_no_days(self, material, pages_by_day):
        material(100)
        pages_by_day({})

        progress = await db.get_reading_progress(material_id=MATERIAL_ID, last_days=7)

        assert progress == db.ReadingProgress(pages=100, days=[])

    async def test_missing_material_error_is_propagated(self, mocker, pages_by_day):
        mocker.patch.object(
            materials_db,
            "get_material",
            mocker.AsyncMock(side_effect=database.NotFoundException("not found")),
        )
        pages_by_day({})

        with pytest.raises(ExceptionGroup) as error:
            await db.get_reading_progress(material_id=MATERIAL_ID, last_days=7)

        assert error.group_contains(database.NotFoundException, match="not found")


class TestGetOutlineShare:
    @pytest.fixture
    def outline(self, mocker):
        def install(stat: dict[Types, dict[bool, int]]):
            return mocker.patch.object(
                db,
                "_calculate_outline_percentage",
                mocker.AsyncMock(return_value=stat),
            )

        return install

    async def test_types_come_in_name_order_with_outlined_and_total(self, outline):
        outline(
            {
                Types.book: {True: 1, False: 3},
                Types.article: {True: 1, False: 1},
                Types.course: {False: 1, True: 2},
                Types.lecture: {True: 9, False: 1},
                Types.audiobook: {True: 1, False: 9},
            },
        )

        share = await db.get_outline_share()

        assert [item.model_dump() for item in share] == [
            {"material_type": Types.article, "outlined": 1, "total": 2},
            {"material_type": Types.audiobook, "outlined": 1, "total": 10},
            {"material_type": Types.book, "outlined": 1, "total": 4},
            {"material_type": Types.course, "outlined": 2, "total": 3},
            {"material_type": Types.lecture, "outlined": 9, "total": 10},
        ]

    async def test_type_with_only_outlined_materials(self, outline):
        outline({Types.book: {True: 5}})

        assert await db.get_outline_share() == [
            db.OutlineShare(material_type=Types.book, outlined=5, total=5),
        ]

    async def test_type_with_only_not_outlined_materials(self, outline):
        outline({Types.book: {False: 5}})

        assert await db.get_outline_share() == [
            db.OutlineShare(material_type=Types.book, outlined=0, total=5),
        ]

    async def test_types_without_completed_materials_are_omitted(self, outline):
        outline({Types.course: {True: 1, False: 3}, Types.article: {False: 2}})

        share = await db.get_outline_share()

        assert [item.material_type for item in share] == [Types.article, Types.course]

    async def test_no_completed_materials_give_no_items(self, outline):
        outline({})

        assert await db.get_outline_share() == []


class TestGetActivityCalendar:
    @pytest.fixture
    def activity(self, mocker):
        def install(pages: dict[datetime.date, int], notes: dict[datetime.date, int]):
            return (
                mocker.patch.object(
                    db,
                    "get_pages_by_day",
                    mocker.AsyncMock(return_value=pages),
                ),
                mocker.patch.object(
                    db,
                    "get_notes_by_day",
                    mocker.AsyncMock(return_value=notes),
                ),
            )

        return install

    async def test_calendar_covers_53_weeks_ending_today(self, activity):
        get_pages, get_notes = activity({}, {})

        calendar = await db.get_activity_calendar(today=TODAY)

        assert calendar == db.ActivityCalendar(start=D(2023, 3, 11), stop=TODAY, days=[])
        assert (calendar.stop - calendar.start).days == 370
        get_pages.assert_awaited_once_with(from_date=D(2023, 3, 11), to_date=TODAY)
        get_notes.assert_awaited_once_with(from_date=D(2023, 3, 11), to_date=TODAY)

    async def test_days_merge_pages_and_notes_in_date_order(self, activity):
        activity(
            {D(2024, 3, 14): 30, D(2024, 3, 10): 5},
            {D(2024, 3, 15): 2, D(2024, 3, 14): 1},
        )

        calendar = await db.get_activity_calendar(today=TODAY)

        assert calendar.days == [
            db.ActivityDay(date=D(2024, 3, 10), pages=5, notes=0),
            db.ActivityDay(date=D(2024, 3, 14), pages=30, notes=1),
            db.ActivityDay(date=D(2024, 3, 15), pages=0, notes=2),
        ]


class TestFirstMonth:
    @pytest.mark.parametrize(
        ("today", "months", "expected"),
        [
            (D(2024, 3, 15), 1, D(2024, 3, 1)),
            (D(2024, 3, 15), 3, D(2024, 1, 1)),
            (D(2024, 3, 15), 4, D(2023, 12, 1)),
            (D(2024, 3, 15), 12, D(2023, 4, 1)),
            (D(2024, 3, 15), 60, D(2019, 4, 1)),
            (D(2024, 1, 31), 1, D(2024, 1, 1)),
            (D(2024, 1, 31), 2, D(2023, 12, 1)),
            (D(2024, 1, 1), 13, D(2023, 1, 1)),
            (D(2024, 1, 1), 14, D(2022, 12, 1)),
            (D(2023, 12, 31), 1, D(2023, 12, 1)),
            (D(2023, 12, 1), 12, D(2023, 1, 1)),
            (D(2023, 12, 1), 13, D(2022, 12, 1)),
            (D(2023, 12, 1), 24, D(2022, 1, 1)),
        ],
    )
    def test_first_day_of_the_month_months_minus_one_back(self, today, months, expected):
        assert db._first_month(today, months) == expected


class TestDensity:
    @pytest.mark.parametrize(
        ("notes", "pages", "expected"),
        [(5, 100, 5.0), (1, 3, 33.33), (2, 3, 66.67), (7, 50, 14.0), (0, 10, 0.0)],
    )
    def test_notes_per_100_pages_is_rounded_to_two_places(self, notes, pages, expected):
        density = db.MonthDensity(month=D(2024, 1, 1), notes=notes, pages=pages)

        assert density.notes_per_100_pages == expected

    def test_notes_without_pages_have_zero_density(self):
        density = db.TypeDensity(material_type=Types.book, notes=4, pages=0)

        assert density.notes_per_100_pages == 0.0

    def test_density_is_dumped(self):
        density = db.TypeDensity(material_type=Types.book, notes=1, pages=4)

        assert density.model_dump() == {
            "material_type": Types.book,
            "notes": 1,
            "pages": 4,
            "notes_per_100_pages": 25.0,
        }

    @pytest.mark.parametrize("field", ["notes", "pages"])
    def test_negative_amount_is_rejected(self, field):
        with pytest.raises(ValidationError, match=field):
            db.MonthDensity(**({"month": D(2024, 1, 1), "notes": 0, "pages": 0} | {field: -1}))


def _row(date: datetime.date, material_type: str | None, cnt: int) -> types.SimpleNamespace:
    return types.SimpleNamespace(date=date, material_type=material_type, cnt=cnt)


class TestGetNoteDensity:
    @pytest.fixture
    def amounts(self, mocker):
        def install(pages: list, notes: list):
            return mocker.patch.object(
                db,
                "_list_amounts_by_day_and_type",
                mocker.AsyncMock(side_effect=[pages, notes]),
            )

        return install

    async def test_every_month_is_listed_oldest_first_even_when_empty(self, amounts):
        amounts([], [])

        density = await db.get_note_density(months=4, today=TODAY)

        assert density == db.NoteDensity(
            months=[
                db.MonthDensity(month=D(2023, 12, 1), notes=0, pages=0),
                db.MonthDensity(month=D(2024, 1, 1), notes=0, pages=0),
                db.MonthDensity(month=D(2024, 2, 1), notes=0, pages=0),
                db.MonthDensity(month=D(2024, 3, 1), notes=0, pages=0),
            ],
            by_type=[],
        )

    async def test_days_are_summed_per_month_and_per_type(self, amounts):
        amounts(
            [
                _row(D(2024, 2, 1), "book", 40),
                _row(D(2024, 2, 29), "book", 60),
                _row(D(2024, 2, 29), "article", 10),
                _row(D(2024, 3, 1), "article", 30),
            ],
            [
                _row(D(2024, 2, 10), "book", 3),
                _row(D(2024, 3, 15), "book", 2),
                _row(D(2024, 3, 15), "course", 1),
            ],
        )

        density = await db.get_note_density(months=2, today=TODAY)

        assert [month.model_dump() for month in density.months] == [
            {"month": D(2024, 2, 1), "notes": 3, "pages": 110, "notes_per_100_pages": 2.73},
            {"month": D(2024, 3, 1), "notes": 3, "pages": 30, "notes_per_100_pages": 10.0},
        ]
        assert [item.model_dump() for item in density.by_type] == [
            {
                "material_type": Types.article,
                "notes": 0,
                "pages": 40,
                "notes_per_100_pages": 0.0,
            },
            {
                "material_type": Types.book,
                "notes": 5,
                "pages": 100,
                "notes_per_100_pages": 5.0,
            },
            {
                "material_type": Types.course,
                "notes": 1,
                "pages": 0,
                "notes_per_100_pages": 0.0,
            },
        ]

    async def test_rows_without_a_material_count_for_the_month_only(self, amounts):
        amounts([_row(D(2024, 3, 2), None, 50)], [_row(D(2024, 3, 3), None, 4)])

        density = await db.get_note_density(months=1, today=TODAY)

        assert density.months == [db.MonthDensity(month=D(2024, 3, 1), notes=4, pages=50)]
        assert density.by_type == []

    async def test_rows_are_queried_from_the_first_month_to_today(self, amounts):
        query = amounts([], [])

        await db.get_note_density(months=3, today=TODAY)

        pages_call, notes_call = query.await_args_list
        assert [str(clause.right.value) for clause in pages_call.args[3:5]] == [
            "2024-01-01",
            str(TODAY),
        ]
        assert [str(clause.right.value) for clause in notes_call.args[4:]] == [
            "2024-01-01",
            str(TODAY),
        ]


    async def test_pages_of_a_reread_are_left_out(self, amounts):
        query = amounts([], [])

        await db.get_note_density(months=3, today=TODAY)

        pages_call, _ = query.await_args_list
        assert pages_call.args[5] is models.LOG_IS_FIRST_READING


class TestGetKnowledgeGrowth:
    async def test_series_cover_the_last_days_ending_today(self, mocker):
        running_count = mocker.patch.object(
            db,
            "_running_count",
            mocker.AsyncMock(side_effect=[[5, 6, 8], [1, 1, 2], [0, 0, 3]]),
        )

        growth = await db.get_knowledge_growth(last_days=3, today=TODAY)

        dates = [D(2024, 3, 13), D(2024, 3, 14), TODAY]
        assert growth == db.KnowledgeGrowth(
            dates=dates,
            notes=[5, 6, 8],
            links=[1, 1, 2],
            cards=[0, 0, 3],
        )
        notes_call, links_call, cards_call = running_count.await_args_list
        assert [call.args[1] for call in running_count.await_args_list] == [dates] * 3
        assert [len(call.args) for call in (notes_call, links_call, cards_call)] == [3, 4, 2]
        assert notes_call.args[0].table.name == links_call.args[0].table.name == "notes"
        assert cards_call.args[0].table.name == "cards"

    async def test_one_day_is_today(self, mocker):
        mocker.patch.object(db, "_running_count", mocker.AsyncMock(return_value=[4]))

        growth = await db.get_knowledge_growth(last_days=1, today=TODAY)

        assert growth.dates == [TODAY]


class TestGetTotalRead:
    START, STOP = D(2024, 1, 1), D(2024, 1, 3)

    @pytest.fixture
    def read(self, mocker):
        def install(*rows: tuple[str, datetime.date | None, int]):
            result = mocker.Mock()
            result.all.return_value = [
                types.SimpleNamespace(material_type=material_type, day=day, cnt=cnt)
                for material_type, day, cnt in rows
            ]
            session = mocker.Mock(execute=mocker.AsyncMock(return_value=result))

            @asynccontextmanager
            async def open_session(**_kwargs):
                yield session

            mocker.patch.object(database, "session", open_session)

        return install

    async def test_totals_start_from_everything_read_before_the_span(self, read):
        read(("book", None, 50), ("book", D(2024, 1, 1), 5), ("book", D(2024, 1, 3), 2))

        total_read = await db.get_total_read(start=self.START, stop=self.STOP)

        assert total_read == db.TotalRead(
            dates=[D(2024, 1, 1), D(2024, 1, 2), D(2024, 1, 3)],
            series={Types.book: [55, 55, 57]},
        )

    async def test_a_type_read_only_before_the_span_keeps_a_flat_series(self, read):
        read(("article", None, 7))

        total_read = await db.get_total_read(start=self.START, stop=self.STOP)

        assert total_read.series == {Types.article: [7, 7, 7]}

    async def test_types_come_in_name_order_and_empty_ones_are_omitted(self, read):
        read(
            ("lecture", D(2024, 1, 2), 3),
            ("book", D(2024, 1, 2), 0),
            ("article", D(2024, 1, 3), 1),
        )

        total_read = await db.get_total_read(start=self.START, stop=self.STOP)

        assert list(total_read.series.items()) == [
            (Types.article, [0, 0, 1]),
            (Types.lecture, [0, 3, 3]),
        ]

    async def test_nothing_read_gives_the_dates_without_series(self, read):
        read()

        total_read = await db.get_total_read(start=self.START, stop=self.START)

        assert total_read == db.TotalRead(dates=[self.START], series={})


MODEL_TABLES = (
    "achievements",
    "cards",
    "materials",
    "note_repeats_history",
    "notes",
    "reading_log",
    "repeats",
    "rereads",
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
