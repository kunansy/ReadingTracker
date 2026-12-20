import datetime

import pytest
from pydantic import ValidationError

from tests.unit.system.conftest import build_statistics
from tracker.common import database
from tracker.models import enums
from tracker.reading_log import db as logs_db
from tracker.system import (
    analytics,
    db as system_db,
)


D = datetime.date
TODAY = D(2024, 1, 7)
WEEK = analytics.TimeSpan(start=D(2024, 1, 1), stop=TODAY, span_size=7)


class TestGetSpanStatistics:
    async def test_statistics_cover_the_span_ending_today(self, mocker):
        read = mocker.AsyncMock(return_value={D(2024, 1, 1): 3, TODAY: 4})

        result = await analytics.get_span_statistics(read, span_size=7, today=TODAY)

        assert result == build_statistics([3, 0, 0, 0, 0, 0, 4])
        read.assert_awaited_once_with(from_date=WEEK.start, to_date=WEEK.stop)

    async def test_one_day_span_is_today(self, mocker):
        read = mocker.AsyncMock(return_value={})

        result = await analytics.get_span_statistics(read, span_size=1, today=TODAY)

        assert result == build_statistics([0], start=TODAY)
        read.assert_awaited_once_with(from_date=TODAY, to_date=TODAY)

    async def test_zero_span_size_is_rejected_before_any_query(self, mocker):
        read = mocker.AsyncMock()

        with pytest.raises(analytics.TrendException):
            await analytics.get_span_statistics(read, span_size=0, today=TODAY)

        read.assert_not_awaited()


class TestGetTrend:
    @pytest.fixture
    def completions(self, mocker):
        completed_at = {
            "first": datetime.datetime(2024, 1, 6, 23, 59),  # noqa: DTZ001
            "second": datetime.datetime(2023, 12, 31, 10, 0),  # noqa: DTZ001
        }
        return mocker.patch.object(
            logs_db,
            "get_completion_dates",
            mocker.AsyncMock(return_value=completed_at),
        )

    async def test_days_a_material_was_completed_in_are_marked(self, mocker, completions):
        read = mocker.AsyncMock(return_value={D(2024, 1, 5): 4, TODAY: 5})

        trend = await analytics.get_trend(
            read,
            span_size=3,
            today=TODAY,
            marks_completions=True,
        )

        assert trend.days == [
            analytics.TrendDay(date=D(2024, 1, 5), amount=4, has_completion=False),
            analytics.TrendDay(date=D(2024, 1, 6), amount=0, has_completion=True),
            analytics.TrendDay(date=TODAY, amount=5, has_completion=False),
        ]
        assert trend.summary == build_statistics([4, 0, 5], start=D(2024, 1, 5))
        completions.assert_awaited_once_with()

    async def test_completions_are_not_read_when_they_are_not_marked(
        self,
        mocker,
        completions,
    ):
        read = mocker.AsyncMock(return_value={D(2024, 1, 6): 2})

        trend = await analytics.get_trend(
            read,
            span_size=2,
            today=TODAY,
            marks_completions=False,
        )

        assert [day.has_completion for day in trend.days] == [False, False]
        assert [day.amount for day in trend.days] == [2, 0]
        completions.assert_not_awaited()

    async def test_a_failed_read_of_completions_fails_the_trend(self, mocker, completions):
        completions.side_effect = database.DatabaseException("lost")
        read = mocker.AsyncMock(return_value={})

        with pytest.raises(ExceptionGroup) as error:
            await analytics.get_trend(
                read,
                span_size=2,
                today=TODAY,
                marks_completions=True,
            )

        assert error.group_contains(database.DatabaseException, match="lost")


async def test_get_span_total_read_statistics_passes_the_span(mocker):
    total_read = system_db.TotalRead(
        dates=[TODAY],
        series={enums.MaterialTypesEnum.book: [10]},
    )
    calculate = mocker.patch.object(
        system_db,
        "get_total_read",
        mocker.AsyncMock(return_value=total_read),
    )

    result = await analytics.get_span_total_read_statistics(span_size=7, today=TODAY)

    assert result is total_read
    calculate.assert_awaited_once_with(start=WEEK.start, stop=WEEK.stop)


async def test_get_span_total_read_statistics_rejects_a_zero_span_before_any_query(mocker):
    calculate = mocker.patch.object(system_db, "get_total_read", mocker.AsyncMock())

    with pytest.raises(analytics.TrendException):
        await analytics.get_span_total_read_statistics(span_size=0, today=TODAY)

    calculate.assert_not_awaited()


class TestTotalRead:
    def test_series_are_keyed_by_the_material_type(self):
        total_read = system_db.TotalRead(
            dates=[TODAY],
            series={"book": [10], "article": [3]},
        )

        assert total_read.series == {
            enums.MaterialTypesEnum.book: [10],
            enums.MaterialTypesEnum.article: [3],
        }
        assert total_read.model_dump(mode="json") == {
            "dates": ["2024-01-07"],
            "series": {"book": [10], "article": [3]},
        }

    def test_unknown_material_type_is_rejected(self):
        with pytest.raises(ValidationError, match="series"):
            system_db.TotalRead(dates=[TODAY], series={"podcast": [1]})
