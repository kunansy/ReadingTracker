import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.unit.system.conftest import frozen_datetime_module
from tracker.common.theme import Theme
from tracker.system import schemas


START = datetime.date(2024, 1, 10)
NOW = datetime.datetime(2024, 3, 5, 23, 59, 59)  # noqa: DTZ001


@pytest.fixture
def frozen_now(mocker):
    mocker.patch.object(schemas, "datetime", frozen_datetime_module(NOW))




LAST_DAYS_REQUESTS = [
    schemas.GetReadingTrendGraphicRequest,
    schemas.GetNotesTrendGraphicRequest,
    schemas.GetCompletedMaterialsTrendGraphicRequest,
    schemas.GetRepeatedMaterialsTrendGraphicRequest,
    schemas.GetOutlinedMaterialsTrendGraphicRequest,
    schemas.GetTotalReadGraphicRequest,
]


@pytest.mark.parametrize("model", LAST_DAYS_REQUESTS)
class TestLastDaysRequests:
    @pytest.mark.parametrize("last_days", [1, 7, 10**6])
    def test_positive_last_days_is_accepted(self, model, last_days):
        assert model(last_days=last_days).last_days == last_days

    @pytest.mark.parametrize("last_days", [0, -1, 1.5, "x", None])
    def test_non_positive_or_non_int_last_days_is_rejected(self, model, last_days):
        with pytest.raises(ValidationError, match="last_days"):
            model(last_days=last_days)

    def test_last_days_is_required(self, model):
        with pytest.raises(ValidationError, match="last_days"):
            model()

    def test_theme_defaults_to_light(self, model):
        assert model(last_days=1).theme is Theme.light

    @pytest.mark.parametrize(("value", "theme"), [("light", Theme.light), ("dark", Theme.dark)])
    def test_theme_is_parsed(self, model, value, theme):
        assert model(last_days=1, theme=value).theme is theme

    @pytest.mark.parametrize("value", ["sepia", "Dark", "", None])
    def test_unknown_theme_is_rejected(self, model, value):
        with pytest.raises(ValidationError, match="theme"):
            model(last_days=1, theme=value)


class TestGetReadingProgressGraphicRequest:
    def test_valid_request(self):
        request = schemas.GetReadingProgressGraphicRequest(
            material_id=str(UUID(int=1)),
            last_days=1,
        )

        assert (request.material_id, request.last_days) == (UUID(int=1), 1)

    def test_theme_defaults_to_light(self):
        request = schemas.GetReadingProgressGraphicRequest(
            material_id=UUID(int=1),
            last_days=1,
        )

        assert request.theme is Theme.light

    def test_dark_theme_is_parsed(self):
        request = schemas.GetReadingProgressGraphicRequest(
            material_id=UUID(int=1),
            last_days=1,
            theme="dark",
        )

        assert request.theme is Theme.dark

    def test_unknown_theme_is_rejected(self):
        with pytest.raises(ValidationError, match="theme"):
            schemas.GetReadingProgressGraphicRequest(
                material_id=UUID(int=1),
                last_days=1,
                theme="sepia",
            )

    @pytest.mark.parametrize("last_days", [0, -1])
    def test_non_positive_last_days_is_rejected(self, last_days):
        with pytest.raises(ValidationError, match="last_days"):
            schemas.GetReadingProgressGraphicRequest(
                material_id=UUID(int=1),
                last_days=last_days,
            )

    def test_invalid_material_id_is_rejected(self):
        with pytest.raises(ValidationError, match="material_id"):
            schemas.GetReadingProgressGraphicRequest(material_id="x", last_days=1)


COUNTERS = {
    "materials_count": 1,
    "reading_log_count": 2,
    "notes_count": 3,
    "cards_count": 4,
    "repeats_count": 5,
    "note_repeats_history_count": 0,
    "users_count": 1,
}


@pytest.mark.parametrize("model", [schemas.BackupResponse, schemas.RestoreResponse])
class TestCountersResponses:
    def test_zero_and_positive_counters_are_accepted(self, model):
        assert model(**COUNTERS).model_dump() == COUNTERS

    @pytest.mark.parametrize("field", list(COUNTERS))
    def test_negative_counter_is_rejected(self, model, field):
        with pytest.raises(ValidationError, match=field):
            model(**(COUNTERS | {field: -1}))

    @pytest.mark.parametrize("field", list(COUNTERS))
    def test_counter_is_required(self, model, field):
        counters = {name: value for name, value in COUNTERS.items() if name != field}

        with pytest.raises(ValidationError, match=field):
            model(**counters)


def test_span_stats_response_rejects_negative_values():
    record = {"date": datetime.date(2024, 1, 1), "amount": 0}
    values = {
        "total": 0,
        "would_be_total": 0,
        "zero_days": 0,
        "mean": 0,
        "median": 0,
        "max_record": record,
        "min_record": record,
    }

    assert schemas.SpanStatsResponse(**values).max_record.amount == 0
    with pytest.raises(ValidationError, match="mean"):
        schemas.SpanStatsResponse(**(values | {"mean": -0.01}))
    with pytest.raises(ValidationError, match="amount"):
        schemas.SpanStatsResponse(**(values | {"min_record": record | {"amount": -1}}))
