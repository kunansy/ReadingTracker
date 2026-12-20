import datetime

import pytest
from pydantic import ValidationError

from tracker.system import analytics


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


class TestBestMonth:
    def test_no_days_give_no_month(self):
        assert analytics._best_month({}) is None

    def test_days_are_summed_per_month(self):
        by_day = {
            D(2024, 1, 31): 2,
            D(2024, 2, 1): 2,
            D(2024, 2, 29): 3,
            D(2023, 2, 10): 4,
        }

        assert analytics._best_month(by_day) == analytics.MonthRecord(
            month=D(2024, 2, 1),
            amount=5,
        )

    @pytest.mark.parametrize(
        "days",
        [
            [D(2024, 3, 1), D(2023, 11, 5), D(2024, 1, 9)],
            [D(2024, 1, 9), D(2024, 3, 1), D(2023, 11, 5)],
        ],
        ids=["latest-first", "earliest-last"],
    )
    def test_the_earliest_of_equal_months_wins(self, days):
        by_day = dict.fromkeys(days, 3)

        assert analytics._best_month(by_day) == analytics.MonthRecord(
            month=D(2023, 11, 1),
            amount=3,
        )


class TestThisMonth:
    def test_only_days_of_the_month_of_today_are_summed(self):
        by_day = {
            D(2024, 2, 29): 100,
            D(2024, 3, 1): 1,
            D(2024, 3, 15): 2,
            D(2024, 3, 31): 4,
            D(2024, 4, 1): 100,
            D(2023, 3, 15): 100,
        }

        assert analytics._this_month(by_day, TODAY) == 7

    def test_no_days_sum_to_zero(self):
        assert analytics._this_month({}, TODAY) == 0


class TestBuildOverview:
    def test_empty_tracker(self):
        overview = analytics.build_overview(pages={}, notes={}, outline_ready=0, today=TODAY)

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

    def test_days_before_the_first_session_do_not_dilute_the_pace(self):
        pages = {D(2024, 3, 13): 30, D(2024, 3, 14): 30, D(2024, 3, 15): 30}

        overview = analytics.build_overview(
            pages=pages, notes={}, outline_ready=0, today=TODAY
        )

        # 3 tracked days, all active: 30 a day for the 16 days left
        assert overview.projected_pages == 480

    def test_a_session_dated_after_today_keeps_the_window_of_today(self):
        pages = {TODAY + datetime.timedelta(days=1): 30}

        overview = analytics.build_overview(
            pages=pages, notes={}, outline_ready=0, today=TODAY
        )

        assert overview.projected_pages == 0

    def test_overview_of_pages_and_notes(self):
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

        overview = analytics.build_overview(
            pages=pages,
            notes=notes,
            outline_ready=3,
            today=TODAY,
        )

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

    def test_pace_window_is_the_30_days_ending_today(self):
        # 2024-02-15 is the first day of the window, 2024-02-14 is outside it
        inside = analytics.build_overview(
            pages={D(2024, 2, 15): 30},
            notes={},
            outline_ready=0,
            today=TODAY,
        )
        outside = analytics.build_overview(
            pages={D(2024, 2, 14): 30},
            notes={},
            outline_ready=0,
            today=TODAY,
        )

        assert inside.projected_pages == 16
        assert outside.projected_pages == 0

    def test_negative_outline_ready_is_rejected(self):
        with pytest.raises(ValidationError, match="outline_ready"):
            analytics.build_overview(pages={}, notes={}, outline_ready=-1, today=TODAY)


def test_pace_window_is_30_days():
    assert analytics.PACE_WINDOW_DAYS == 30
