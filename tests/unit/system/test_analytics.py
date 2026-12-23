import datetime
import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from tracker.common import database
from tracker.materials import db as materials_db
from tracker.models.enums import MaterialTypesEnum
from tracker.system import analytics, db


D = datetime.date
TODAY = D(2024, 3, 15)
MATERIAL_ID = uuid.UUID("018e0000-0000-7000-8000-000000000001")
OTHER_ID = uuid.UUID("018e0000-0000-7000-8000-000000000002")
MEANS = {
    MaterialTypesEnum.book: Decimal("20.00"),
    MaterialTypesEnum.lecture: Decimal("60.00"),
    MaterialTypesEnum.course: Decimal("1.50"),
}


def _days(*days: int) -> list[datetime.date]:
    """Days of March 2024."""
    return [D(2024, 3, day) for day in days]


class TestCalculateStreak:
    def test_no_active_days_give_no_streaks(self):
        streak = analytics.calculate_streak([], today=TODAY)

        assert streak == analytics.Streak(current=0, longest=0)

    def test_today_only(self):
        streak = analytics.calculate_streak(_days(15), today=TODAY)

        assert streak == analytics.Streak(current=1, longest=1)

    def test_run_ending_today(self):
        streak = analytics.calculate_streak(_days(13, 14, 15), today=TODAY)

        assert streak == analytics.Streak(current=3, longest=3)

    def test_run_ending_yesterday_is_not_broken_by_today(self):
        streak = analytics.calculate_streak(_days(12, 13, 14), today=TODAY)

        assert streak == analytics.Streak(current=3, longest=3)

    def test_run_ending_two_days_ago_is_broken(self):
        streak = analytics.calculate_streak(_days(11, 12, 13), today=TODAY)

        assert streak == analytics.Streak(current=0, longest=3)

    def test_longest_run_is_in_the_past(self):
        streak = analytics.calculate_streak(_days(1, 2, 3, 4, 6, 7, 14, 15), today=TODAY)

        assert streak == analytics.Streak(current=2, longest=4)

    def test_current_run_is_the_longest(self):
        streak = analytics.calculate_streak(_days(1, 2, 10, 11, 12, 13, 14), today=TODAY)

        assert streak == analytics.Streak(current=5, longest=5)

    def test_a_gap_of_one_day_splits_the_runs(self):
        streak = analytics.calculate_streak(_days(11, 12, 14, 15), today=TODAY)

        assert streak == analytics.Streak(current=2, longest=2)

    def test_run_crosses_month_and_year_borders(self):
        active = [D(2023, 12, 30), D(2023, 12, 31), D(2024, 1, 1), D(2024, 1, 2)]

        streak = analytics.calculate_streak(active, today=D(2024, 1, 2))

        assert streak == analytics.Streak(current=4, longest=4)

    def test_run_crosses_the_leap_day(self):
        active = [D(2024, 2, 28), D(2024, 2, 29), D(2024, 3, 1)]

        streak = analytics.calculate_streak(active, today=D(2024, 3, 2))

        assert streak == analytics.Streak(current=3, longest=3)

    def test_days_after_today_extend_only_the_longest_run(self):
        streak = analytics.calculate_streak(_days(14, 15, 16, 17), today=TODAY)

        assert streak == analytics.Streak(current=2, longest=4)

    def test_order_and_duplicates_do_not_matter(self):
        streak = analytics.calculate_streak(_days(15, 13, 14, 13, 15), today=TODAY)

        assert streak == analytics.Streak(current=3, longest=3)

    def test_keys_of_a_mapping_are_accepted(self):
        streak = analytics.calculate_streak({D(2024, 3, 15): 10}.keys(), today=TODAY)

        assert streak == analytics.Streak(current=1, longest=1)


class TestProjectMonthRest:
    def test_nothing_read_projects_nothing(self):
        assert analytics.project_month_rest([0, 0, 0], days_left=16) == 0

    def test_no_amounts_project_nothing(self):
        assert analytics.project_month_rest([], days_left=16) == 0

    def test_every_day_active_projects_the_median_for_every_day_left(self):
        assert analytics.project_month_rest([10, 20, 60], days_left=16) == 320

    def test_median_is_scaled_by_the_share_of_active_days(self):
        # median 20, half of the days active: 10 a day
        assert analytics.project_month_rest([20, 0, 20, 0], days_left=16) == 160

    def test_one_active_day_of_thirty(self):
        amounts = [30] + [0] * 29

        assert analytics.project_month_rest(amounts, days_left=16) == 16

    def test_no_days_left_project_nothing(self):
        assert analytics.project_month_rest([10, 20], days_left=0) == 0

    def test_projection_is_rounded(self):
        # 7 * 1 / 3 * 16 = 37.33
        assert analytics.project_month_rest([7, 0, 0], days_left=16) == 37


class TestSumThisMonth:
    def test_only_days_of_the_month_up_to_today_are_summed(self):
        by_day = {
            D(2024, 2, 29): 100,
            D(2024, 3, 1): 1,
            D(2024, 3, 15): 2,
            D(2024, 3, 16): 100,
            D(2023, 3, 15): 100,
        }

        assert analytics._sum_this_month(by_day, today=TODAY) == 3

    def test_no_days_sum_to_zero(self):
        assert analytics._sum_this_month({}, today=TODAY) == 0


class TestPaceWindow:
    def test_nothing_read_gives_no_window(self):
        assert analytics._pace_window({}, last_day=TODAY) == []

    def test_window_starts_at_the_first_session(self):
        by_day = {D(2024, 3, 13): 30, D(2024, 3, 15): 10}

        assert analytics._pace_window(by_day, last_day=TODAY) == [10, 0, 30]

    def test_window_is_not_longer_than_30_days(self):
        by_day = {D(2023, 1, 1): 5, D(2024, 2, 15): 7, D(2024, 2, 14): 9}

        window = analytics._pace_window(by_day, last_day=TODAY)

        assert window == [0] * 29 + [7]

    def test_a_first_session_after_the_last_day_keeps_one_day(self):
        window = analytics._pace_window({D(2024, 3, 16): 30}, last_day=TODAY)

        assert window == [0]


class TestBestMonth:
    def test_no_days_have_no_best_month(self):
        assert analytics.best_month({}) is None

    def test_days_are_summed_by_month(self):
        by_day = {D(2024, 1, 5): 4, D(2024, 1, 31): 3, D(2024, 2, 1): 6}

        best = analytics.best_month(by_day)

        assert best == analytics.MonthAmount(month=D(2024, 1, 1), amount=7)

    def test_the_earliest_of_equal_months_wins(self):
        by_day = {D(2024, 3, 2): 5, D(2023, 12, 31): 5, D(2024, 1, 1): 5}

        best = analytics.best_month(by_day)

        assert best == analytics.MonthAmount(month=D(2023, 12, 1), amount=5)

    def test_same_month_of_different_years_is_not_merged(self):
        by_day = {D(2023, 3, 1): 4, D(2024, 3, 1): 3, D(2024, 3, 2): 2}

        best = analytics.best_month(by_day)

        assert best == analytics.MonthAmount(month=D(2024, 3, 1), amount=5)


class TestProjectPages:
    def test_today_with_pages_is_the_last_day_of_the_pace(self):
        pages = {D(2024, 3, 14): 30, D(2024, 3, 15): 10}

        # median 20 on both tracked days, 16 days after the 15th
        assert analytics._project_pages(pages, today=TODAY) == 320

    def test_empty_today_is_ahead_and_not_a_day_off(self):
        pages = {D(2024, 3, 13): 30, D(2024, 3, 14): 30}

        # 30 a day for today and the 16 days after it
        assert analytics._project_pages(pages, today=TODAY) == 510

    @pytest.mark.parametrize(
        ("today", "projected"),
        [
            (D(2024, 3, 1), 310),
            (D(2024, 2, 29), 10),
            (D(2023, 12, 31), 10),
            (D(2024, 1, 1), 310),
        ],
        ids=["first-day", "leap-day", "last-day-of-the-year", "first-day-of-the-year"],
    )
    def test_empty_today_counts_into_the_days_left(self, today, projected):
        pages = {today - datetime.timedelta(days=1): 10}

        assert analytics._project_pages(pages, today=today) == projected

    @pytest.mark.parametrize(
        ("today", "projected"),
        [
            (D(2024, 3, 1), 300),
            (D(2024, 2, 29), 0),
            (D(2023, 12, 31), 0),
            (D(2024, 2, 1), 280),
            (D(2023, 2, 1), 270),
        ],
        ids=["first-day", "leap-day", "last-day-of-the-year", "leap-february", "february"],
    )
    def test_today_with_pages_is_not_in_the_days_left(self, today, projected):
        assert analytics._project_pages({today: 10}, today=today) == projected

    def test_nothing_read_projects_nothing(self):
        assert analytics._project_pages({}, today=TODAY) == 0


class TestCalculatePagesGoal:
    def test_nothing_read_gives_no_goal(self):
        assert analytics.calculate_pages_goal({}, today=TODAY) == 0

    def test_goal_is_the_median_of_the_active_days(self):
        pages = dict(zip(_days(10, 12, 14), [10, 40, 30], strict=True))

        assert analytics.calculate_pages_goal(pages, today=TODAY) == 30

    def test_pages_of_today_do_not_move_the_goal(self):
        pages = {D(2024, 3, 14): 20, TODAY: 500}

        assert analytics.calculate_pages_goal(pages, today=TODAY) == 20

    def test_only_today_read_gives_no_goal_yet(self):
        assert analytics.calculate_pages_goal({TODAY: 50}, today=TODAY) == 0

    def test_days_before_the_window_are_not_in_the_goal(self):
        pages = {D(2024, 2, 13): 300, D(2024, 3, 14): 20}

        assert analytics.calculate_pages_goal(pages, today=TODAY) == 20

    def test_goal_is_rounded(self):
        pages = dict(zip(_days(13, 14), [10, 15], strict=True))

        # banker's rounding of 12.5
        assert analytics.calculate_pages_goal(pages, today=TODAY) == 12


class TestSumWeek:
    def test_seven_days_ending_with_the_last_day_are_summed(self):
        by_day = dict(zip(_days(8, 9, 15, 16), [1, 2, 4, 8], strict=True))

        assert analytics.sum_week(by_day, last_day=TODAY) == 6

    def test_no_days_sum_to_zero(self):
        assert analytics.sum_week({}, last_day=TODAY) == 0


class TestFindClosestMaterial:
    def _remaining(
        self,
        material_id,
        amount,
        material_type=MaterialTypesEnum.book,
        *,
        pages_read=0,
        read_days=0,
    ):
        return materials_db.ReadingRemaining(
            material_id=material_id,
            title="Title",
            material_type=material_type,
            pages=amount + pages_read,
            remaining_pages=amount,
            pages_read=pages_read,
            read_days=read_days,
        )

    def test_nothing_being_read(self):
        assert analytics.find_closest_material([], means=MEANS) is None

    def test_fewest_pages_left_wins(self):
        far = self._remaining(MATERIAL_ID, 45)
        near = self._remaining(OTHER_ID, 35)

        found = analytics.find_closest_material([far, near], means=MEANS)

        assert found == analytics.ClosestMaterial(
            material_id=OTHER_ID,
            title="Title",
            material_type=MaterialTypesEnum.book,
            remaining_pages=35,
            remaining_days=2,
        )

    @pytest.mark.parametrize(
        ("near_type", "near_amount", "far_type", "far_amount"),
        [
            (MaterialTypesEnum.book, 20, MaterialTypesEnum.course, 3),
            (MaterialTypesEnum.lecture, 60, MaterialTypesEnum.book, 25),
        ],
        ids=["book-before-course", "lecture-before-book"],
    )
    def test_days_left_are_compared_and_not_the_amounts(
        self, near_type, near_amount, far_type, far_amount
    ):
        near = self._remaining(MATERIAL_ID, near_amount, near_type)
        far = self._remaining(OTHER_ID, far_amount, far_type)

        found = analytics.find_closest_material([far, near], means=MEANS)

        assert found is not None
        assert found.material_id == MATERIAL_ID
        assert found.material_type == near_type
        assert found.remaining_days == 1

    def test_first_of_equal_ones_wins(self):
        first = self._remaining(MATERIAL_ID, 5)

        found = analytics.find_closest_material(
            [first, self._remaining(OTHER_ID, 5)], means=MEANS
        )

        assert found is not None
        assert found.material_id == MATERIAL_ID

    def test_own_pace_of_a_material_goes_before_the_pace_of_its_type(self):
        slow = self._remaining(MATERIAL_ID, 30, pages_read=15, read_days=3)

        found = analytics.find_closest_material([slow], means=MEANS)

        assert found is not None
        assert found.remaining_days == 6

    def test_own_pace_decides_which_material_is_closest(self):
        slow = self._remaining(MATERIAL_ID, 30, pages_read=15, read_days=3)
        fast = self._remaining(OTHER_ID, 90, pages_read=90, read_days=2)

        found = analytics.find_closest_material([slow, fast], means=MEANS)

        assert found is not None
        assert found.material_id == OTHER_ID
        assert found.remaining_days == 2

    @pytest.mark.parametrize(
        ("amount", "days"),
        [(1, 1), (20, 1), (21, 2), (40, 2)],
        ids=["part-of-a-day", "whole-day", "a-page-over", "two-whole-days"],
    )
    def test_days_are_the_fewest_to_read_the_rest(self, amount, days):
        found = analytics.find_closest_material(
            [self._remaining(MATERIAL_ID, amount)], means=MEANS
        )

        assert found is not None
        assert found.remaining_days == days

    def test_a_type_never_read_goes_by_one_a_day(self):
        found = analytics.find_closest_material(
            [self._remaining(MATERIAL_ID, 3)], means={}
        )

        assert found is not None
        assert found.remaining_days == 3

    def test_materials_of_unknown_pace_are_skipped(self):
        means = {MaterialTypesEnum.book: Decimal(0), MaterialTypesEnum.article: Decimal(1)}
        unknown = self._remaining(MATERIAL_ID, 3)
        slow = self._remaining(MATERIAL_ID, 3, pages_read=1, read_days=3)
        known = self._remaining(OTHER_ID, 50, MaterialTypesEnum.article)

        found = analytics.find_closest_material([unknown, slow, known], means=means)

        assert found is not None
        assert found.material_id == OTHER_ID
        assert analytics.find_closest_material([unknown, slow], means=means) is None

    @pytest.mark.parametrize("pages", [0, -3], ids=["all-read", "over-read"])
    def test_materials_read_to_the_end_are_skipped(self, pages):
        remaining = [self._remaining(MATERIAL_ID, pages)]

        assert analytics.find_closest_material(remaining, means=MEANS) is None


@pytest.fixture
def tracker(mocker):
    """Replace the reads of the overview with the given days."""

    def fill(
        *,
        pages=None,
        notes=None,
        repeats=None,
        outline_ready=0,
        repeat_due=0,
        remaining=(),
        means=None,
    ):
        results = {
            "get_pages_by_day": pages or {},
            "get_notes_by_day": notes or {},
            "get_repeated_materials_by_day": repeats or {},
            "count_outline_ready": outline_ready,
        }
        mocks = {
            name: mocker.patch.object(db, name, mocker.AsyncMock(return_value=result))
            for name, result in results.items()
        }
        mocks["count_repeating_queue"] = mocker.patch.object(
            materials_db,
            "count_repeating_queue",
            mocker.AsyncMock(return_value=repeat_due),
        )
        mocks["list_reading_remaining"] = mocker.patch.object(
            materials_db,
            "list_reading_remaining",
            mocker.AsyncMock(return_value=list(remaining)),
        )
        mocks["get_means"] = mocker.patch.object(
            materials_db, "get_means", mocker.AsyncMock(return_value=means or {})
        )
        return mocks

    return fill


class TestGetOverview:
    async def test_empty_tracker(self, tracker):
        tracker()

        overview = await analytics.get_overview(today=TODAY)

        assert overview.model_dump() == {
            "today": TODAY,
            "pages_today": 0,
            "notes_today": 0,
            "reading_streak": {"current": 0, "longest": 0},
            "notes_streak": {"current": 0, "longest": 0},
            "pages_this_month": 0,
            "projected_pages": 0,
            "notes_this_month": 0,
            "best_notes_month": None,
            "outline_ready": 0,
            "total_pages": 0,
            "total_notes": 0,
            "active_days": 0,
            "pages_goal": 0,
            "notes_goal": 1,
            "repeat_streak": {"current": 0, "longest": 0},
            "repeats_today": 0,
            "repeat_due": 0,
            "pages_last_7_days": 0,
            "pages_previous_7_days": 0,
            "closest_material": None,
        }

    async def test_every_day_is_read_once(self, tracker):
        mocks = tracker()

        await analytics.get_overview(today=TODAY)

        repeats = mocks.pop("get_repeated_materials_by_day")
        repeats.assert_awaited_once_with(from_date=None, to_date=None)
        for mock in mocks.values():
            mock.assert_awaited_once_with()

    async def test_weeks_are_the_seven_days_up_to_today_and_the_seven_before(
        self, tracker
    ):
        by_day = {
            D(2024, 3, 1): 1,
            D(2024, 3, 2): 2,
            D(2024, 3, 8): 4,
            D(2024, 3, 9): 8,
            D(2024, 3, 15): 16,
        }
        tracker(pages=by_day)

        overview = await analytics.get_overview(today=TODAY)

        assert overview.pages_previous_7_days == 6
        assert overview.pages_last_7_days == 24

    async def test_days_before_the_first_session_do_not_dilute_the_pace(self, tracker):
        tracker(pages={D(2024, 3, 13): 30, D(2024, 3, 14): 30, D(2024, 3, 15): 30})

        overview = await analytics.get_overview(today=TODAY)

        # 3 tracked days, all active: 30 a day for the 16 days left
        assert overview.projected_pages == 480

    async def test_a_morning_without_pages_does_not_lower_the_projection(self, tracker):
        tracker(pages={D(2024, 3, 13): 30, D(2024, 3, 14): 30})

        overview = await analytics.get_overview(today=TODAY)

        assert overview.pages_today == 0
        assert overview.projected_pages == 510

    async def test_a_session_dated_after_today_is_not_in_the_numbers_of_today(
        self, tracker
    ):
        tomorrow = TODAY + datetime.timedelta(days=1)
        tracker(pages={tomorrow: 30}, notes={tomorrow: 2})

        overview = await analytics.get_overview(today=TODAY)

        assert overview.projected_pages == 0
        assert overview.pages_this_month == 0
        assert overview.reading_streak == analytics.Streak(current=0, longest=0)
        assert overview.total_pages == 0
        assert overview.active_days == 0
        assert overview.notes_this_month == 0
        assert overview.notes_streak == analytics.Streak(current=0, longest=0)
        assert overview.total_notes == 0
        assert overview.best_notes_month is None

    async def test_overview_of_pages_and_notes(self, tracker):
        pages = {
            D(2023, 12, 31): 100,
            D(2024, 2, 14): 40,
            D(2024, 2, 15): 60,
            D(2024, 3, 13): 20,
            D(2024, 3, 14): 30,
            D(2024, 3, 15): 10,
        }
        notes = {
            D(2024, 1, 5): 4,
            D(2024, 1, 6): 3,
            D(2024, 3, 12): 2,
            D(2024, 3, 14): 1,
        }
        repeats = {D(2024, 3, 14): 2, D(2024, 3, 15): 1}
        remaining = [
            materials_db.ReadingRemaining(
                material_id=MATERIAL_ID,
                title="Far",
                material_type=MaterialTypesEnum.book,
                pages=90,
                remaining_pages=90,
                pages_read=0,
                read_days=0,
            ),
            materials_db.ReadingRemaining(
                material_id=OTHER_ID,
                title="Near",
                material_type=MaterialTypesEnum.course,
                pages=2,
                remaining_pages=2,
                pages_read=0,
                read_days=0,
            ),
        ]
        tracker(
            pages=pages,
            notes=notes,
            repeats=repeats,
            outline_ready=3,
            repeat_due=4,
            remaining=remaining,
            means=MEANS,
        )

        overview = await analytics.get_overview(today=TODAY)

        assert overview.model_dump() == {
            "today": TODAY,
            "pages_today": 10,
            "notes_today": 0,
            "reading_streak": {"current": 3, "longest": 3},
            "notes_streak": {"current": 1, "longest": 2},
            "pages_this_month": 60,
            # the 30 days up to today hold 60, 20, 30 and 10: median 25, 4 of 30 days, 16 left
            "projected_pages": 53,
            "notes_this_month": 3,
            "best_notes_month": {"month": D(2024, 1, 1), "amount": 7},
            "outline_ready": 3,
            "total_pages": 260,
            "total_notes": 10,
            "active_days": 6,
            # the 30 days up to yesterday hold 40, 60, 20 and 30
            "pages_goal": 35,
            "notes_goal": 1,
            "repeat_streak": {"current": 2, "longest": 2},
            "repeats_today": 1,
            "repeat_due": 4,
            "pages_last_7_days": 60,
            "pages_previous_7_days": 0,
            "closest_material": {
                "material_id": OTHER_ID,
                "title": "Near",
                "material_type": "course",
                "remaining_pages": 2,
                "remaining_days": 1,
            },
        }

    @pytest.mark.parametrize(
        ("day", "projected"),
        [(D(2024, 2, 15), 32), (D(2024, 2, 14), 16)],
        ids=["first-day-of-the-window", "day-before-the-window"],
    )
    async def test_pace_window_is_the_30_days_ending_today(self, tracker, day, projected):
        tracker(pages={day: 30, TODAY: 30})

        overview = await analytics.get_overview(today=TODAY)

        assert overview.projected_pages == projected

    async def test_month_longer_than_the_window_is_summed_whole(self, tracker):
        today = D(2024, 3, 31)
        tracker(pages={D(2024, 3, 1): 5, D(2024, 3, 31): 7, D(2024, 2, 29): 100})

        overview = await analytics.get_overview(today=today)

        assert overview.pages_this_month == 12

    async def test_negative_outline_ready_is_rejected(self, tracker):
        tracker(outline_ready=-1)

        with pytest.raises(ValidationError, match="outline_ready"):
            await analytics.get_overview(today=TODAY)

    async def test_a_failed_read_fails_the_overview(self, tracker):
        mocks = tracker()
        mocks["get_notes_by_day"].side_effect = database.DatabaseException("lost")

        with pytest.raises(ExceptionGroup) as error:
            await analytics.get_overview(today=TODAY)

        assert error.group_contains(database.DatabaseException, match="lost")
