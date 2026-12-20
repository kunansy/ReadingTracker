import datetime

import pytest
from pydantic import ValidationError

from tests.unit.system.conftest import build_statistics
from tracker.common import database
from tracker.models import enums
from tracker.system import (
    analytics,
    db as system_db,
)


D = datetime.date
TODAY = D(2024, 1, 7)
WEEK = analytics.TimeSpan(start=D(2024, 1, 1), stop=TODAY, span_size=7)


@pytest.fixture
def frozen_clock(mocker):
    mocker.patch.object(
        database,
        "utcnow",
        return_value=datetime.datetime(2024, 1, 7, 12, 0, 0),  # noqa: DTZ001
    )


@pytest.mark.usefixtures("frozen_clock")
class TestGetSpanStatistics:
    async def test_statistics_cover_the_span_ending_today(self, mocker):
        read = mocker.AsyncMock(return_value={D(2024, 1, 1): 3, TODAY: 4})

        result = await analytics.get_span_statistics(read, span_size=7)

        assert result == build_statistics([3, 0, 0, 0, 0, 0, 4])
        read.assert_awaited_once_with(from_date=WEEK.start, to_date=WEEK.stop)

    async def test_one_day_span_is_today(self, mocker):
        read = mocker.AsyncMock(return_value={})

        result = await analytics.get_span_statistics(read, span_size=1)

        assert result == build_statistics([0], start=TODAY)
        read.assert_awaited_once_with(from_date=TODAY, to_date=TODAY)

    async def test_zero_span_size_is_rejected_before_any_query(self, mocker):
        read = mocker.AsyncMock()

        with pytest.raises(analytics.TrendException):
            await analytics.get_span_statistics(read, span_size=0)

        read.assert_not_awaited()


@pytest.mark.usefixtures("frozen_clock")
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

    result = await analytics.get_span_total_read_statistics(span_size=7)

    assert result is total_read
    calculate.assert_awaited_once_with(start=WEEK.start, stop=WEEK.stop)


@pytest.mark.usefixtures("frozen_clock")
async def test_get_span_total_read_statistics_rejects_a_zero_span_before_any_query(mocker):
    calculate = mocker.patch.object(system_db, "get_total_read", mocker.AsyncMock())

    with pytest.raises(analytics.TrendException):
        await analytics.get_span_total_read_statistics(span_size=0)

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
