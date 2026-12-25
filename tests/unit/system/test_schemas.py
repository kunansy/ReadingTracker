import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.unit.system.conftest import build_statistics
from tracker.models import enums
from tracker.reading_log import db as logs_db, statistics
from tracker.system import analytics, db, schemas


LAST_DAYS_REQUESTS = [
    (schemas.GetTrendRequest, {"kind": "notes"}),
    (schemas.GetTotalReadRequest, {}),
    (schemas.GetKnowledgeGrowthRequest, {}),
    (schemas.GetReadingProgressRequest, {"material_id": UUID(int=1)}),
]


@pytest.mark.parametrize(
    ("model", "fields"),
    LAST_DAYS_REQUESTS,
    ids=[model.__name__ for model, _ in LAST_DAYS_REQUESTS],
)
class TestLastDaysRequests:
    @pytest.mark.parametrize("last_days", [1, 7, 3650])
    def test_positive_last_days_is_accepted(self, model, fields, last_days):
        assert model(last_days=last_days, **fields).last_days == last_days

    @pytest.mark.parametrize("last_days", [0, -1, 3651, 10**9, 1.5, "x", None])
    def test_non_positive_or_non_int_last_days_is_rejected(self, model, fields, last_days):
        with pytest.raises(ValidationError, match="last_days"):
            model(last_days=last_days, **fields)

    def test_last_days_is_required(self, model, fields):
        with pytest.raises(ValidationError, match="last_days"):
            model(**fields)


class TestGetTrendRequest:
    @pytest.mark.parametrize(
        "kind",
        [
            "reading",
            "notes",
            "completed_materials",
            "repeated_materials",
            "outlined_materials",
        ],
    )
    def test_kind_is_parsed(self, kind):
        request = schemas.GetTrendRequest(kind=kind, last_days=1)

        assert request.kind is schemas.TrendKind(kind)
        assert request.kind == kind

    def test_there_are_five_kinds(self):
        assert len(schemas.TrendKind) == 5

    @pytest.mark.parametrize("kind", ["cards", "Reading", "reading-trend", "", None])
    def test_unknown_kind_is_rejected(self, kind):
        with pytest.raises(ValidationError, match="kind"):
            schemas.GetTrendRequest(kind=kind, last_days=1)

    def test_kind_is_required(self):
        with pytest.raises(ValidationError, match="kind"):
            schemas.GetTrendRequest(last_days=1)


class TestGetReadingProgressRequest:
    def test_valid_request(self):
        request = schemas.GetReadingProgressRequest(
            material_id=str(UUID(int=1)),
            last_days=1,
        )

        assert (request.material_id, request.last_days) == (UUID(int=1), 1)

    @pytest.mark.parametrize("material_id", ["x", "", None, 1])
    def test_invalid_material_id_is_rejected(self, material_id):
        with pytest.raises(ValidationError, match="material_id"):
            schemas.GetReadingProgressRequest(material_id=material_id, last_days=1)

    def test_material_id_is_required(self):
        with pytest.raises(ValidationError, match="material_id"):
            schemas.GetReadingProgressRequest(last_days=1)


class TestGetNoteDensityRequest:
    def test_months_default_to_a_year(self):
        assert schemas.GetNoteDensityRequest().months == 12

    @pytest.mark.parametrize("months", [1, 12, 60])
    def test_months_within_the_range_are_accepted(self, months):
        assert schemas.GetNoteDensityRequest(months=months).months == months

    @pytest.mark.parametrize("months", [0, -1, 61, 1.5, "x", None])
    def test_months_out_of_the_range_or_non_int_are_rejected(self, months):
        with pytest.raises(ValidationError, match="months"):
            schemas.GetNoteDensityRequest(months=months)


COUNTERS = {
    "materials_count": 1,
    "reading_log_count": 2,
    "notes_count": 3,
    "cards_count": 4,
    "repeats_count": 5,
    "rereads_count": 1,
    "note_repeats_history_count": 0,
    "users_count": 1,
    "achievements_count": 6,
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


class TestSpanStatsResponse:
    VALUES = {
        "total": 0,
        "active_days": 0,
        "mean": 0,
        "median": 0,
        "typical_day": 0,
        "best_day": None,
    }

    def test_a_span_without_a_best_day_is_accepted(self):
        assert schemas.SpanStatsResponse(**self.VALUES).best_day is None

    def test_span_statistics_are_validated_from_attributes(self):
        response = schemas.SpanStatsResponse.model_validate(
            build_statistics([4, 0, 6, 2]),
            from_attributes=True,
        )

        assert response.model_dump() == {
            "total": 12,
            "active_days": 3,
            "mean": 3.0,
            "median": 3.0,
            "typical_day": 4.0,
            "best_day": {"date": datetime.date(2024, 1, 3), "amount": 6},
        }

    @pytest.mark.parametrize("field", ["total", "active_days", "mean", "median", "typical_day"])
    def test_negative_value_is_rejected(self, field):
        with pytest.raises(ValidationError, match=field):
            schemas.SpanStatsResponse(**(self.VALUES | {field: -1}))

    def test_negative_best_day_amount_is_rejected(self):
        best_day = {"date": datetime.date(2024, 1, 1), "amount": -1}

        with pytest.raises(ValidationError, match="amount"):
            schemas.SpanStatsResponse(**(self.VALUES | {"best_day": best_day}))


def test_trend_day_requires_the_completion_mark():
    day = {"date": datetime.date(2024, 1, 1), "amount": 3}

    assert schemas.TrendDay(**day, has_completion=True).has_completion is True
    with pytest.raises(ValidationError, match="has_completion"):
        schemas.TrendDay(**day)


# A schema copies the fields of the model it answers with: it does not inherit them.
SCHEMA_SOURCES = [
    (schemas.MaxRecord, logs_db.MaxRecord),
    (schemas.TrackerStatistics, statistics.TrackerStatistics),
    (schemas.GetTotalReadResponse, db.TotalRead),
    (schemas.ProgressDay, db.ProgressDay),
    (schemas.GetReadingProgressResponse, db.ReadingProgress),
    (schemas.OutlineShare, db.OutlineShare),
    (schemas.ActivityDay, db.ActivityDay),
    (schemas.GetActivityCalendarResponse, db.ActivityCalendar),
    (schemas.OutlineCandidate, db.OutlineCandidate),
    (schemas.MonthDensity, db.MonthDensity),
    (schemas.TypeDensity, db.TypeDensity),
    (schemas.GetNoteDensityResponse, db.NoteDensity),
    (schemas.GetKnowledgeGrowthResponse, db.KnowledgeGrowth),
    (schemas.Streak, analytics.Streak),
    (schemas.MonthRecord, analytics.MonthAmount),
    (schemas.ClosestMaterial, analytics.ClosestMaterial),
    (schemas.TrendDay, analytics.TrendDay),
    (schemas.GetOverviewResponse, analytics.Overview),
]


@pytest.mark.parametrize(
    ("schema", "source"),
    SCHEMA_SOURCES,
    ids=[schema.__name__ for schema, _ in SCHEMA_SOURCES],
)
class TestSchemaSources:
    def test_schema_has_the_fields_of_its_source(self, schema, source):
        source_fields = set(source.model_fields) | set(source.model_computed_fields)

        assert set(schema.model_fields) == source_fields

    def test_schema_does_not_inherit_its_source(self, schema, source):
        assert not issubclass(schema, source)
        assert schema.__module__ == schemas.__name__


def test_summary_is_serialized_from_the_tracker_statistics():
    book = enums.MaterialTypesEnum.book
    record = logs_db.MaxRecord(
        log_id=UUID(int=1),
        material_id=UUID(int=2),
        material_title="Title",
        count=50,
        date=datetime.date(2024, 1, 2),
    )
    tracker_statistics = statistics.TrackerStatistics(
        started_at=datetime.date(2024, 1, 1),
        finished_at=datetime.date(2024, 1, 10),
        duration=10,
        active_days=3,
        mean=10.25,
        median=15.0,
        pages_read={book: 61},
        materials_completed={book: 2},
        total_materials_completed=2,
        max_log_record=record,
    )

    response = schemas.GetSystemSummaryResponse.model_validate(
        {"tracker_statistics": tracker_statistics.model_dump()},
    )

    assert response.model_dump() == {"tracker_statistics": tracker_statistics.model_dump()}
    assert response.tracker_statistics.duration_period == "10 days"
    assert response.tracker_statistics.total_pages_read == 61


def test_note_density_is_serialized_with_the_computed_ratio():
    density = db.NoteDensity(
        months=[db.MonthDensity(month=datetime.date(2024, 1, 1), notes=3, pages=200)],
        by_type=[db.TypeDensity(material_type="book", notes=0, pages=0)],
    )

    response = schemas.GetNoteDensityResponse.model_validate(density.model_dump())

    assert response.months[0].notes_per_100_pages == 1.5
    assert response.by_type[0].notes_per_100_pages == 0.0
    assert response.model_dump() == density.model_dump()
