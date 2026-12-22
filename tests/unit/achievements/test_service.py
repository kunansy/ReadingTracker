import datetime
import uuid

import pytest

from tracker.achievements import db, service
from tracker.models.enums import AchievementKind as K
from tracker.system import db as system_db


D = datetime.date
# A Friday.
TODAY = D(2024, 3, 15)
NOW = datetime.datetime(2024, 3, 15, 12, 30)
MONDAY = D(2024, 3, 11)
MONTH = D(2024, 3, 1)
LADDER = service.Ladder(start=(1, 5), step=10)


def _activity(**amounts) -> service.Activity:
    empty = dict.fromkeys(("pages", "notes", "repeats", "completed", "outlined"), {})
    return service.Activity(**empty | amounts)


def _earned(kind, threshold, earned_at, period=None) -> service.Earned:
    return service.Earned(
        kind=kind, threshold=threshold, period=period, earned_at=earned_at
    )


def _stored(kind, threshold, earned_at, *, period=None, seen_at=None) -> db.Achievement:
    return db.Achievement(
        achievement_id=uuid.uuid7(),
        kind=kind,
        threshold=threshold,
        period=period,
        earned_at=earned_at,
        seen_at=seen_at,
    )


class TestLadder:
    @pytest.mark.parametrize(
        ("value", "reached"),
        [
            (0, []),
            (1, [1]),
            (4, [1]),
            (5, [1, 5]),
            (9, [1, 5]),
            (10, [1, 5, 10]),
            (25, [1, 5, 10, 20]),
        ],
    )
    def test_reached(self, value, reached):
        assert LADDER.reached(value) == reached

    @pytest.mark.parametrize(
        ("above", "value", "reached"),
        [
            (1, 5, [5]),
            (5, 5, []),
            (5, 10, [10]),
            (10, 30, [20, 30]),
            (19, 20, [20]),
            (20, 29, []),
            (3, 12, [5, 10]),
        ],
    )
    def test_reached_above(self, above, value, reached):
        assert LADDER.reached(value, above=above) == reached

    def test_step_starts_after_the_last_of_the_first_thresholds(self):
        ladder = service.Ladder(start=(100, 250, 500), step=1000)

        assert ladder.reached(2100) == [100, 250, 500, 1000, 2000]

    def test_a_first_threshold_above_the_step_skips_the_smaller_multiples(self):
        ladder = service.Ladder(start=(2, 365), step=100)

        assert ladder.reached(500) == [2, 365, 400, 500]

    @pytest.mark.parametrize(
        ("value", "next_threshold"),
        [(0, 1), (1, 5), (4, 5), (5, 10), (9, 10), (10, 20), (3359, 3360)],
    )
    def test_next_after(self, value, next_threshold):
        assert LADDER.next_after(value) == next_threshold

    def test_next_after_the_last_of_the_first_thresholds_is_a_multiple_above_it(self):
        ladder = service.Ladder(start=(2, 365), step=100)

        assert ladder.next_after(365) == 400


class TestPeriodStarts:
    @pytest.mark.parametrize(
        ("today", "start"),
        [(TODAY, MONDAY), (MONDAY, MONDAY), (D(2024, 3, 17), MONDAY)],
        ids=["friday", "monday", "sunday"],
    )
    def test_week_starts_on_monday(self, today, start):
        assert service.week_start(today) == start

    def test_month_start(self):
        assert service.month_start(TODAY) == MONTH

    @pytest.mark.parametrize(
        ("today", "last"),
        [(TODAY, 31), (D(2024, 2, 10), 29), (D(2023, 2, 10), 28), (D(2024, 4, 1), 30)],
    )
    def test_last_month_threshold_is_every_day_of_the_month(self, today, last):
        assert service.month_reading_days_thresholds(today) == (20, 25, last)


class TestEarnTotals:
    def test_nothing_done_earns_nothing(self):
        assert service.earn_totals(K.notes_total, {}, LADDER) == []

    def test_threshold_is_earned_in_the_day_the_total_reached_it(self):
        by_day = {D(2024, 3, 1): 4, D(2024, 3, 3): 1, D(2024, 3, 9): 4}

        earned = service.earn_totals(K.notes_total, by_day, LADDER)

        assert earned == [
            _earned(K.notes_total, 1, D(2024, 3, 1)),
            _earned(K.notes_total, 5, D(2024, 3, 3)),
        ]

    def test_one_day_earns_every_threshold_it_passes(self):
        earned = service.earn_totals(K.notes_total, {TODAY: 21}, LADDER)

        assert [achievement.threshold for achievement in earned] == [1, 5, 10, 20]
        assert {achievement.earned_at for achievement in earned} == {TODAY}

    def test_days_are_read_in_order(self):
        by_day = {D(2024, 3, 9): 4, D(2024, 3, 1): 1}

        earned = service.earn_totals(K.notes_total, by_day, LADDER)

        assert earned == [
            _earned(K.notes_total, 1, D(2024, 3, 1)),
            _earned(K.notes_total, 5, D(2024, 3, 9)),
        ]


class TestEarnStreaks:
    ladder = service.Ladder(start=(2, 3), step=5)

    def test_no_days_earn_nothing(self):
        assert service.earn_streaks(K.notes_streak, [], self.ladder) == []

    def test_single_days_earn_nothing(self):
        days = [D(2024, 3, 1), D(2024, 3, 3), D(2024, 3, 5)]

        assert service.earn_streaks(K.notes_streak, days, self.ladder) == []

    def test_threshold_is_earned_in_the_day_the_run_reached_it(self):
        days = [D(2024, 3, day) for day in range(1, 6)]

        earned = service.earn_streaks(K.notes_streak, days, self.ladder)

        assert earned == [
            _earned(K.notes_streak, 2, D(2024, 3, 2)),
            _earned(K.notes_streak, 3, D(2024, 3, 3)),
            _earned(K.notes_streak, 5, D(2024, 3, 5)),
        ]

    def test_a_later_run_earns_only_what_the_longest_has_not(self):
        days = [
            D(2024, 3, 1),
            D(2024, 3, 2),
            D(2024, 3, 10),
            D(2024, 3, 11),
            D(2024, 3, 12),
        ]

        earned = service.earn_streaks(K.notes_streak, days, self.ladder)

        assert earned == [
            _earned(K.notes_streak, 2, D(2024, 3, 2)),
            _earned(K.notes_streak, 3, D(2024, 3, 12)),
        ]

    def test_order_and_duplicates_do_not_matter(self):
        days = [D(2024, 3, 2), D(2024, 3, 1), D(2024, 3, 2)]

        earned = service.earn_streaks(K.notes_streak, days, self.ladder)

        assert earned == [_earned(K.notes_streak, 2, D(2024, 3, 2))]

    def test_run_crosses_the_month_border(self):
        days = [D(2024, 2, 29), D(2024, 3, 1)]

        earned = service.earn_streaks(K.notes_streak, days, self.ladder)

        assert earned == [_earned(K.notes_streak, 2, D(2024, 3, 1))]


class TestEarnRecords:
    def test_no_days_earn_nothing(self):
        assert service.earn_records(K.best_day_pages, {}) == []

    def test_every_day_above_all_the_days_before_is_a_record(self):
        by_day = {
            D(2024, 3, 1): 30,
            D(2024, 3, 2): 20,
            D(2024, 3, 3): 30,
            D(2024, 3, 4): 31,
        }

        earned = service.earn_records(K.best_day_pages, by_day)

        assert earned == [
            _earned(K.best_day_pages, 30, D(2024, 3, 1)),
            _earned(K.best_day_pages, 31, D(2024, 3, 4)),
        ]


class TestEarnPeriod:
    def test_threshold_is_earned_in_the_day_the_period_reached_it(self):
        by_day = {MONDAY: 100, D(2024, 3, 13): 160, TODAY: 100}

        earned = service.earn_period(
            K.week_pages, by_day, (250, 350, 500), start=MONDAY, today=TODAY
        )

        assert earned == [
            _earned(K.week_pages, 250, D(2024, 3, 13), period=MONDAY),
            _earned(K.week_pages, 350, TODAY, period=MONDAY),
        ]

    def test_days_outside_the_period_are_not_summed(self):
        by_day = {D(2024, 3, 10): 900, D(2024, 3, 16): 900, TODAY: 10}

        earned = service.earn_period(
            K.week_pages, by_day, (250,), start=MONDAY, today=TODAY
        )

        assert earned == []

    def test_period_of_one_day(self):
        earned = service.earn_period(
            K.week_notes, {MONDAY: 1}, (1, 3), start=MONDAY, today=MONDAY
        )

        assert earned == [_earned(K.week_notes, 1, MONDAY, period=MONDAY)]


class TestCalculateEarned:
    def test_empty_activity_earns_nothing(self):
        assert service.calculate_earned(_activity(), today=TODAY) == []

    def test_every_kind_is_earned_from_its_amounts(self):
        week = {MONDAY + datetime.timedelta(days=shift): 60 for shift in range(5)}
        activity = _activity(
            pages=week,
            notes={TODAY: 5},
            repeats={D(2024, 3, 13): 1, D(2024, 3, 14): 1},
            completed={TODAY: 1},
            outlined={TODAY: 1},
        )

        earned = service.calculate_earned(activity, today=TODAY)

        found = {
            (achievement.kind, achievement.threshold, achievement.period)
            for achievement in earned
        }
        assert found == {
            (K.pages_total, 100, None),
            (K.pages_total, 250, None),
            (K.materials_completed, 1, None),
            (K.notes_total, 1, None),
            (K.notes_total, 5, None),
            (K.repeats_total, 1, None),
            (K.outlines_total, 1, None),
            (K.reading_streak, 2, None),
            (K.reading_streak, 3, None),
            (K.reading_streak, 5, None),
            (K.repeat_streak, 2, None),
            (K.best_day_pages, 60, None),
            (K.best_day_notes, 5, None),
            (K.week_reading_days, 5, MONDAY),
            (K.week_pages, 250, MONDAY),
            (K.week_notes, 1, MONDAY),
            (K.week_notes, 3, MONDAY),
            (K.week_repeats, 1, MONDAY),
            (K.month_notes, 5, MONTH),
        }
        assert len(earned) == len(found)

    @pytest.mark.parametrize(
        ("kind", "threshold", "last_day", "period"),
        [
            # TODAY is a Friday: the Sunday before it closes the week of March 4.
            (K.week_notes, 1, D(2024, 3, 10), D(2024, 3, 4)),
            (K.month_notes, 5, D(2024, 2, 29), D(2024, 2, 1)),
        ],
        ids=["week", "month"],
    )
    def test_day_logged_after_its_period_has_ended_counts_for_that_period(
        self, kind, threshold, last_day, period
    ):
        activity = _activity(notes={last_day: threshold})

        earned = service.calculate_earned(activity, today=TODAY)

        assert _earned(kind, threshold, last_day, period=period) in earned

    def test_month_before_has_its_own_number_of_days(self):
        february = {
            D(2024, 2, 1) + datetime.timedelta(days=shift): 1 for shift in range(29)
        }

        earned = service.calculate_earned(_activity(pages=february), today=TODAY)

        assert (
            _earned(K.month_reading_days, 29, D(2024, 2, 29), period=D(2024, 2, 1))
            in earned
        )

    def test_periods_before_the_last_ones_are_not_earned(self):
        activity = _activity(notes={D(2024, 1, 10): 9})

        earned = service.calculate_earned(activity, today=TODAY)

        assert [achievement for achievement in earned if achievement.period] == []

    def test_reading_days_count_days_and_not_pages(self):
        activity = _activity(pages={MONDAY: 900})

        earned = service.calculate_earned(activity, today=TODAY)

        assert K.week_reading_days not in {achievement.kind for achievement in earned}

    def test_every_day_of_the_month_read_earns_the_last_threshold(self):
        today = D(2024, 2, 29)
        pages = {D(2024, 2, day): 1 for day in range(1, 30)}

        earned = service.calculate_earned(_activity(pages=pages), today=today)

        month_days = [
            (achievement.threshold, achievement.earned_at)
            for achievement in earned
            if achievement.kind == K.month_reading_days
        ]
        assert month_days == [(20, D(2024, 2, 20)), (25, D(2024, 2, 25)), (29, today)]

    def test_every_kind_has_its_thresholds(self):
        kinds = {
            *service.TOTALS,
            *service.STREAKS,
            *service.RECORDS,
            *service.WEEKLY,
            *service.MONTHLY,
            K.month_reading_days,
        }

        assert kinds == set(K)


class TestFindNew:
    def test_stored_ones_are_not_new(self):
        earned = [_earned(K.notes_total, 1, TODAY), _earned(K.notes_total, 5, TODAY)]
        stored = [_stored(K.notes_total, 1, TODAY)]

        new = service.find_new(earned, stored, now=NOW)

        assert new == [
            db.NewAchievement(
                kind=K.notes_total,
                threshold=5,
                period=None,
                earned_at=TODAY,
                seen_at=None,
            )
        ]

    def test_first_award_stores_the_days_before_today_as_seen(self):
        yesterday = D(2024, 3, 14)
        earned = [_earned(K.notes_total, 1, yesterday), _earned(K.notes_total, 5, TODAY)]

        new = service.find_new(earned, [], now=NOW)

        assert [achievement.seen_at for achievement in new] == [NOW, None]

    @pytest.mark.parametrize(
        ("stored", "earned", "seen_at"),
        [
            (
                [(K.notes_total, 1, D(2024, 1, 5))],
                (K.notes_total, 5, D(2024, 3, 14)),
                None,
            ),
            (
                [(K.best_day_notes, 3, D(2024, 1, 5)), (K.best_day_notes, 4, TODAY)],
                (K.best_day_notes, 5, TODAY),
                NOW,
            ),
            (
                [(K.best_day_notes, 3, D(2024, 1, 5))],
                (K.best_day_notes, 4, TODAY),
                None,
            ),
            (
                [
                    (K.best_day_pages, 10, D(2024, 1, 5)),
                    (K.best_day_pages, 100, D(2024, 3, 1)),
                ],
                (K.best_day_pages, 50, D(2024, 2, 1)),
                NOW,
            ),
            (
                [(K.best_day_notes, 4, TODAY)],
                (K.notes_total, 5, TODAY),
                None,
            ),
        ],
        ids=[
            "backdated-action-after-the-first-award-is-announced",
            "record-beaten-again-in-its-day-is-not-announced-again",
            "record-of-a-new-day-is-announced",
            "backdated-record-below-the-stored-best-is-not-announced",
            "total-earned-in-a-record-day-is-announced",
        ],
    )
    def test_new_one_is_announced_or_stored_as_seen(self, stored, earned, seen_at):
        stored = [_stored(*achievement, seen_at=NOW) for achievement in stored]

        [new] = service.find_new([_earned(*earned)], stored, now=NOW)

        assert new.seen_at == seen_at

    def test_same_threshold_of_another_period_is_new(self):
        last_week = D(2024, 3, 4)
        earned = [_earned(K.week_notes, 1, TODAY, period=MONDAY)]
        stored = [_stored(K.week_notes, 1, D(2024, 3, 5), period=last_week)]

        new = service.find_new(earned, stored, now=NOW)

        assert [achievement.period for achievement in new] == [MONDAY]

    def test_same_threshold_of_another_kind_is_new(self):
        earned = [_earned(K.notes_total, 1, TODAY)]
        stored = [_stored(K.repeats_total, 1, TODAY)]

        assert len(service.find_new(earned, stored, now=NOW)) == 1


def _ladder(state: service.Achievements, kind: K) -> service.LadderState:
    [found] = [ladder for ladder in state.ladders if ladder.kind == kind]
    return found


def _period(state: service.Achievements, kind: K) -> service.PeriodState:
    [found] = [period for period in state.periods if period.kind == kind]
    return found


class TestBuildState:
    def test_empty_tracker(self):
        state = service.build_state(_activity(), [], today=TODAY)

        assert [ladder.kind for ladder in state.ladders] == [
            K.pages_total,
            K.materials_completed,
            K.notes_total,
            K.repeats_total,
            K.outlines_total,
            K.reading_streak,
            K.notes_streak,
            K.repeat_streak,
            K.best_day_pages,
            K.best_day_notes,
        ]
        assert _ladder(state, K.pages_total) == service.LadderState(
            kind=K.pages_total,
            value=0,
            level=0,
            last_threshold=None,
            last_earned_at=None,
            next_threshold=100,
        )
        assert _ladder(state, K.best_day_pages).next_threshold == 1
        assert [period.kind for period in state.periods] == [
            K.week_reading_days,
            K.week_pages,
            K.week_notes,
            K.week_repeats,
            K.month_pages,
            K.month_notes,
            K.month_completed,
            K.month_reading_days,
        ]
        assert _period(state, K.week_notes) == service.PeriodState(
            kind=K.week_notes,
            period=MONDAY,
            value=0,
            thresholds=[
                service.PeriodThreshold(threshold=1, earned_at=None),
                service.PeriodThreshold(threshold=3, earned_at=None),
                service.PeriodThreshold(threshold=7, earned_at=None),
            ],
        )
        assert state.unseen == []

    def test_total_ladder_reports_the_last_and_the_next_threshold(self):
        activity = _activity(notes={D(2024, 3, 1): 7})
        stored = [
            _stored(K.notes_total, 5, D(2024, 3, 1), seen_at=NOW),
            _stored(K.notes_total, 1, D(2024, 3, 1), seen_at=NOW),
        ]

        state = service.build_state(activity, stored, today=TODAY)

        assert _ladder(state, K.notes_total) == service.LadderState(
            kind=K.notes_total,
            value=7,
            level=2,
            last_threshold=5,
            last_earned_at=D(2024, 3, 1),
            next_threshold=10,
        )

    def test_streak_ladder_reports_the_current_run(self):
        pages = {D(2024, 3, 1): 1, D(2024, 3, 2): 1, D(2024, 3, 3): 1, TODAY: 1}
        stored = [_stored(K.reading_streak, 3, D(2024, 3, 3), seen_at=NOW)]

        state = service.build_state(_activity(pages=pages), stored, today=TODAY)

        ladder = _ladder(state, K.reading_streak)
        assert (ladder.value, ladder.last_threshold, ladder.next_threshold) == (1, 3, 5)

    def test_record_reports_today_and_the_amount_to_beat(self):
        pages = {D(2024, 3, 1): 90, TODAY: 40}
        stored = [_stored(K.best_day_pages, 90, D(2024, 3, 1), seen_at=NOW)]

        state = service.build_state(_activity(pages=pages), stored, today=TODAY)

        ladder = _ladder(state, K.best_day_pages)
        assert (ladder.value, ladder.last_threshold, ladder.next_threshold) == (
            40,
            90,
            91,
        )

    def test_day_that_beat_the_record_several_times_is_one_level(self):
        stored = [
            _stored(K.best_day_notes, 3, D(2024, 1, 5), seen_at=NOW),
            _stored(K.best_day_notes, 4, TODAY, seen_at=NOW),
            _stored(K.best_day_notes, 5, TODAY, seen_at=NOW),
        ]

        state = service.build_state(_activity(notes={TODAY: 5}), stored, today=TODAY)

        record = _ladder(state, K.best_day_notes)
        assert record.level == 2
        assert record.last_threshold == 5

    def test_period_reports_its_amount_and_the_thresholds_earned_in_it(self):
        notes = {D(2024, 3, 10): 9, MONDAY: 2, TODAY: 1}
        stored = [
            _stored(K.week_notes, 1, MONDAY, period=MONDAY, seen_at=NOW),
            _stored(K.week_notes, 3, TODAY, period=MONDAY),
            _stored(K.week_notes, 7, D(2024, 3, 8), period=D(2024, 3, 4), seen_at=NOW),
        ]

        state = service.build_state(_activity(notes=notes), stored, today=TODAY)

        period = _period(state, K.week_notes)
        assert period.value == 3
        assert period.thresholds == [
            service.PeriodThreshold(threshold=1, earned_at=MONDAY),
            service.PeriodThreshold(threshold=3, earned_at=TODAY),
            service.PeriodThreshold(threshold=7, earned_at=None),
        ]
        assert _period(state, K.month_notes).value == 12

    def test_reading_days_of_a_period_count_days(self):
        pages = {MONDAY: 300, TODAY: 200}

        state = service.build_state(_activity(pages=pages), [], today=TODAY)

        assert _period(state, K.week_reading_days).value == 2
        assert _period(state, K.week_pages).value == 500

    def test_only_unseen_ones_are_reported_as_unseen(self):
        unseen = _stored(K.notes_total, 5, TODAY)
        stored = [_stored(K.notes_total, 1, TODAY, seen_at=NOW), unseen]

        state = service.build_state(_activity(), stored, today=TODAY)

        assert state.unseen == [unseen]


@pytest.fixture
def tracker(mocker):
    """Replace the reads and the writes of the achievements."""

    def fill(*, stored=(), inserted=0, **amounts):
        reads = {
            "get_pages_by_day": amounts.get("pages", {}),
            "get_notes_by_day": amounts.get("notes", {}),
            "get_repeated_materials_by_day": amounts.get("repeats", {}),
            "get_completed_materials_by_day": amounts.get("completed", {}),
            "get_outlined_materials_by_day": amounts.get("outlined", {}),
        }
        mocks = {
            name: mocker.patch.object(
                system_db, name, mocker.AsyncMock(return_value=result)
            )
            for name, result in reads.items()
        }
        mocks["list_achievements"] = mocker.patch.object(
            db, "list_achievements", mocker.AsyncMock(return_value=list(stored))
        )
        mocks["insert_achievements"] = mocker.patch.object(
            db, "insert_achievements", mocker.AsyncMock(return_value=inserted)
        )
        return mocks

    return fill


class TestGetAchievements:
    async def test_state_is_built_from_the_activity_and_the_stored_ones(self, tracker):
        mocks = tracker(
            notes={TODAY: 2},
            stored=[_stored(K.notes_total, 1, TODAY)],
        )

        state = await service.get_achievements(today=TODAY)

        assert _ladder(state, K.notes_total).value == 2
        assert _ladder(state, K.notes_total).level == 1
        assert len(state.unseen) == 1
        mocks["insert_achievements"].assert_not_awaited()

    @pytest.mark.parametrize(
        ("amounts", "kind"),
        [
            ("pages", K.pages_total),
            ("notes", K.notes_total),
            ("repeats", K.repeats_total),
            ("completed", K.materials_completed),
            ("outlined", K.outlines_total),
        ],
    )
    async def test_days_after_today_are_not_counted(self, tracker, amounts, kind):
        tracker(**{amounts: {TODAY + datetime.timedelta(days=1): 2}})

        state = await service.get_achievements(today=TODAY)

        assert _ladder(state, kind).value == 0

    async def test_whole_history_is_read(self, tracker):
        mocks = tracker()

        await service.get_achievements(today=TODAY)

        mocks["get_pages_by_day"].assert_awaited_once_with()
        mocks["get_notes_by_day"].assert_awaited_once_with()
        for name in (
            "get_repeated_materials_by_day",
            "get_completed_materials_by_day",
            "get_outlined_materials_by_day",
        ):
            mocks[name].assert_awaited_once_with(from_date=None, to_date=None)


class TestAward:
    async def test_new_ones_are_stored_and_the_state_is_read_again(self, tracker):
        mocks = tracker(notes={TODAY: 1}, inserted=4)
        after = [_stored(K.notes_total, 1, TODAY)]
        mocks["list_achievements"].side_effect = [[], after]

        state = await service.award(now=NOW)

        [new] = mocks["insert_achievements"].await_args.args
        assert [(achievement.kind, achievement.threshold) for achievement in new] == [
            (K.notes_total, 1),
            (K.best_day_notes, 1),
            (K.week_notes, 1),
        ]
        assert state.unseen == after
        assert mocks["list_achievements"].await_count == 2

    async def test_nothing_new_keeps_the_stored_ones(self, tracker):
        stored = [
            _stored(K.notes_total, 1, TODAY, seen_at=NOW),
            _stored(K.best_day_notes, 1, TODAY, seen_at=NOW),
            _stored(K.week_notes, 1, TODAY, period=MONDAY, seen_at=NOW),
        ]
        mocks = tracker(notes={TODAY: 1}, stored=stored)

        state = await service.award(now=NOW)

        mocks["insert_achievements"].assert_not_awaited()
        assert mocks["list_achievements"].await_count == 1
        assert _ladder(state, K.notes_total).level == 1
        assert state.unseen == []

    async def test_ones_stored_by_a_concurrent_award_are_read_again(self, tracker):
        mocks = tracker(notes={TODAY: 1}, inserted=0)
        after = [_stored(K.notes_total, 1, TODAY)]
        mocks["list_achievements"].side_effect = [[], after]

        state = await service.award(now=NOW)

        assert state.unseen == after

    async def test_history_is_stored_as_seen(self, tracker):
        mocks = tracker(notes={D(2024, 1, 5): 1})

        await service.award(now=NOW)

        [new] = mocks["insert_achievements"].await_args.args
        assert new
        assert {achievement.seen_at for achievement in new} == {NOW}
