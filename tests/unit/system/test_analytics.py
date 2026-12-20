import datetime

import pytest
from pydantic import ValidationError

from tracker.common import database
from tracker.system import analytics, db


D = datetime.date
TODAY = D(2024, 3, 15)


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
        assert analytics.project_month_rest([0, 0, 0], today=TODAY) == 0

    def test_no_amounts_project_nothing(self):
        assert analytics.project_month_rest([], today=TODAY) == 0

    def test_every_day_active_projects_the_median_for_every_day_left(self):
        # 16 days are left in March after the 15th
        assert analytics.project_month_rest([10, 20, 60], today=TODAY) == 320

    def test_median_is_scaled_by_the_share_of_active_days(self):
        # median 20, half of the days active: 10 a day
        assert analytics.project_month_rest([20, 0, 20, 0], today=TODAY) == 160

    def test_one_active_day_of_thirty(self):
        amounts = [30] + [0] * 29

        assert analytics.project_month_rest(amounts, today=TODAY) == 16

    def test_last_day_of_the_month_has_nothing_left(self):
        assert analytics.project_month_rest([10, 20], today=D(2024, 3, 31)) == 0

    @pytest.mark.parametrize(
        ("today", "projected"),
        [
            (D(2024, 2, 1), 280),
            (D(2023, 2, 1), 270),
            (D(2024, 12, 1), 300),
            (D(2024, 4, 29), 10),
        ],
        ids=["leap-february", "february", "december", "one-day-left"],
    )
    def test_days_left_follow_the_month_length(self, today, projected):
        assert analytics.project_month_rest([10], today=today) == projected

    def test_projection_is_rounded(self):
        # 7 * 1 / 3 * 16 = 37.33
        assert analytics.project_month_rest([7, 0, 0], today=TODAY) == 37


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


class TestRecentStart:
    @pytest.mark.parametrize(
        ("today", "start"),
        [
            (D(2024, 3, 15), D(2024, 2, 15)),
            (D(2024, 3, 30), D(2024, 3, 1)),
            (D(2024, 3, 31), D(2024, 3, 1)),
            (D(2024, 3, 1), D(2024, 2, 1)),
            (D(2024, 1, 10), D(2023, 12, 12)),
        ],
        ids=["window", "day-30", "day-31", "first-day", "year-border"],
    )
    def test_range_covers_the_month_and_the_pace_window(self, today, start):
        assert analytics._recent_start(today) == start


class TestPaceWindow:
    def test_nothing_read_gives_no_window(self):
        assert analytics._pace_window({}, first_day=None, today=TODAY) == []

    def test_window_starts_at_the_first_session(self):
        by_day = {D(2024, 3, 13): 30, D(2024, 3, 15): 10}

        window = analytics._pace_window(by_day, first_day=D(2024, 3, 13), today=TODAY)

        assert window == [10, 0, 30]

    def test_window_is_not_longer_than_30_days(self):
        window = analytics._pace_window({}, first_day=D(2023, 1, 1), today=TODAY)

        assert window == [0] * 30

    def test_a_first_session_after_today_keeps_the_day_of_today(self):
        window = analytics._pace_window({}, first_day=D(2024, 3, 16), today=TODAY)

        assert window == [0]


def _in_range(by_day, from_date, to_date):
    return {day: amount for day, amount in by_day.items() if from_date <= day <= to_date}


def _totals(by_day) -> db.ActivityTotals:
    return db.ActivityTotals(
        total=sum(by_day.values()),
        active_days=len(by_day),
        first_day=min(by_day, default=None),
    )


@pytest.fixture
def tracker(mocker):
    """Replace the reads of the overview with reads of the given days."""

    def fill(*, pages=None, notes=None, best_notes_month=None, outline_ready=0):
        pages, notes = pages or {}, notes or {}

        async def get_pages_by_day(*, from_date, to_date):
            return _in_range(pages, from_date, to_date)

        async def get_notes_by_day(*, from_date, to_date):
            return _in_range(notes, from_date, to_date)

        results = {
            "get_pages_totals": mocker.AsyncMock(return_value=_totals(pages)),
            "get_notes_totals": mocker.AsyncMock(return_value=_totals(notes)),
            "get_pages_by_day": mocker.AsyncMock(side_effect=get_pages_by_day),
            "get_notes_by_day": mocker.AsyncMock(side_effect=get_notes_by_day),
            "list_reading_days": mocker.AsyncMock(return_value=list(pages)),
            "list_note_days": mocker.AsyncMock(return_value=list(notes)),
            "get_best_notes_month": mocker.AsyncMock(return_value=best_notes_month),
            "count_outline_ready": mocker.AsyncMock(return_value=outline_ready),
        }
        return {
            name: mocker.patch.object(db, name, mock) for name, mock in results.items()
        }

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
        }

    async def test_recent_days_are_read_from_the_window_start_to_today(self, tracker):
        mocks = tracker()

        await analytics.get_overview(today=TODAY)

        for name in ("get_pages_by_day", "get_notes_by_day"):
            mocks[name].assert_awaited_once_with(from_date=D(2024, 2, 15), to_date=TODAY)
        for name in mocks.keys() - {"get_pages_by_day", "get_notes_by_day"}:
            mocks[name].assert_awaited_once_with()

    async def test_days_before_the_first_session_do_not_dilute_the_pace(self, tracker):
        tracker(pages={D(2024, 3, 13): 30, D(2024, 3, 14): 30, D(2024, 3, 15): 30})

        overview = await analytics.get_overview(today=TODAY)

        # 3 tracked days, all active: 30 a day for the 16 days left
        assert overview.projected_pages == 480

    async def test_a_session_dated_after_today_is_not_in_the_numbers_of_today(
        self, tracker
    ):
        tracker(pages={TODAY + datetime.timedelta(days=1): 30})

        overview = await analytics.get_overview(today=TODAY)

        assert overview.projected_pages == 0
        assert overview.pages_this_month == 0
        assert overview.reading_streak == analytics.Streak(current=0, longest=1)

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
        best_month = db.MonthAmount(month=D(2024, 1, 1), amount=7)
        tracker(pages=pages, notes=notes, best_notes_month=best_month, outline_ready=3)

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
        }

    @pytest.mark.parametrize(
        ("day", "projected"),
        [(D(2024, 2, 15), 16), (D(2024, 2, 14), 0)],
        ids=["first-day-of-the-window", "day-before-the-window"],
    )
    async def test_pace_window_is_the_30_days_ending_today(self, tracker, day, projected):
        tracker(pages={day: 30})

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
        mocks["list_note_days"].side_effect = database.DatabaseException("lost")

        with pytest.raises(ExceptionGroup) as error:
            await analytics.get_overview(today=TODAY)

        assert error.group_contains(database.DatabaseException, match="lost")


def test_pace_window_is_30_days():
    assert analytics.PACE_WINDOW_DAYS == 30
