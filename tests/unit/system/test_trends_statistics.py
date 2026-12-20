import datetime

import pytest
from pydantic import ValidationError

from tests.unit.system.conftest import build_statistics
from tracker.common import database
from tracker.models import enums
from tracker.system import trends


D = datetime.date
TODAY = D(2024, 1, 7)
WEEK = trends.TimeSpan(start=D(2024, 1, 1), stop=TODAY, span_size=7)


@pytest.fixture
def frozen_clock(mocker):
    mocker.patch.object(
        database,
        "utcnow",
        return_value=datetime.datetime(2024, 1, 7, 12, 0, 0),  # noqa: DTZ001
    )


SPAN_STATISTICS = [
    (trends.get_span_reading_statistics, "_calculate_span_reading_statistics"),
    (trends.get_span_notes_statistics, "_calculate_span_notes_statistics"),
    (
        trends.get_span_completed_materials_statistics,
        "_calculate_span_completed_materials_statistics",
    ),
    (
        trends.get_span_repeated_materials_statistics,
        "_calculate_span_repeated_materials_statistics",
    ),
    (
        trends.get_span_outlined_materials_statistics,
        "_calculate_span_outlined_materials_statistics",
    ),
]


@pytest.mark.usefixtures("frozen_clock")
@pytest.mark.parametrize(
    ("get_statistics", "calculate_name"),
    SPAN_STATISTICS,
    ids=[name for _, name in SPAN_STATISTICS],
)
class TestGetSpanStatisticsWrappers:
    async def test_statistics_cover_the_span_ending_today(
        self,
        mocker,
        get_statistics,
        calculate_name,
    ):
        calculate = mocker.patch.object(
            trends,
            calculate_name,
            mocker.AsyncMock(return_value={D(2024, 1, 1): 3, TODAY: 4}),
        )

        result = await get_statistics(span_size=7)

        assert result == build_statistics([3, 0, 0, 0, 0, 0, 4])
        calculate.assert_awaited_once_with(span=WEEK)

    async def test_one_day_span_is_today(self, mocker, get_statistics, calculate_name):
        calculate = mocker.patch.object(
            trends,
            calculate_name,
            mocker.AsyncMock(return_value={}),
        )

        result = await get_statistics(span_size=1)

        assert result == build_statistics([0], start=TODAY)
        calculate.assert_awaited_once_with(
            span=trends.TimeSpan(start=TODAY, stop=TODAY, span_size=1),
        )

    async def test_zero_span_size_is_rejected_before_any_query(
        self,
        mocker,
        get_statistics,
        calculate_name,
    ):
        calculate = mocker.patch.object(trends, calculate_name, mocker.AsyncMock())

        with pytest.raises(trends.TrendException):
            await get_statistics(span_size=0)

        calculate.assert_not_awaited()


@pytest.mark.usefixtures("frozen_clock")
async def test_get_span_total_read_statistics_passes_the_span(mocker):
    total_read = trends.TotalRead(dates=[TODAY], series={enums.MaterialTypesEnum.book: [10]})
    calculate = mocker.patch.object(
        trends,
        "_calculate_span_total_read",
        mocker.AsyncMock(return_value=total_read),
    )

    result = await trends.get_span_total_read_statistics(span_size=7)

    assert result is total_read
    calculate.assert_awaited_once_with(span=WEEK)


@pytest.mark.usefixtures("frozen_clock")
async def test_get_span_total_read_statistics_rejects_a_zero_span_before_any_query(mocker):
    calculate = mocker.patch.object(trends, "_calculate_span_total_read", mocker.AsyncMock())

    with pytest.raises(trends.TrendException):
        await trends.get_span_total_read_statistics(span_size=0)

    calculate.assert_not_awaited()


class TestTotalRead:
    def test_series_are_keyed_by_the_material_type(self):
        total_read = trends.TotalRead(dates=[TODAY], series={"book": [10], "article": [3]})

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
            trends.TotalRead(dates=[TODAY], series={"podcast": [1]})
