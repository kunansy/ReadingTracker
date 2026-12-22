import datetime
import logging
import uuid

import pytest

from tests.unit.api import factories
from tracker.api.v1 import system as system_api
from tracker.backup import client as backup_client
from tracker.common import database, workers
from tracker.models import enums
from tracker.reading_log import statistics
from tracker.system import (
    analytics,
    db as system_db,
    schemas,
)


BASE = "/api/v1/system"
DAY = datetime.date(2026, 1, 3)
TODAY = datetime.date(2024, 3, 10)
TABLES_STAT = {
    "materials_count": 5,
    "reading_log_count": 40,
    "notes_count": 0,
    "cards_count": 3,
    "repeats_count": 2,
    "note_repeats_history_count": 1,
    "users_count": 1,
    "achievements_count": 4,
}


def _trend(*amounts: int, completed: tuple[int, ...] = ()) -> analytics.Trend:
    """Trend of the days ending at `DAY`, `completed` are the indexes of the marked days."""
    first = DAY - datetime.timedelta(days=len(amounts) - 1)
    data = [
        analytics.DayStatistics(date=first + datetime.timedelta(days=i), amount=amount)
        for i, amount in enumerate(amounts)
    ]
    days = [
        analytics.TrendDay(date=day.date, amount=day.amount, has_completion=i in completed)
        for i, day in enumerate(data)
    ]
    summary = analytics.SpanStatistics(data=data, span_size=len(amounts))
    return analytics.Trend(days=days, summary=summary)


def _tracker_statistics() -> statistics.TrackerStatistics:
    return statistics.TrackerStatistics(
        started_at=DAY,
        finished_at=DAY,
        duration=1,
        active_days=1,
        mean=1.5,
        median=1.0,
        pages_read={enums.MaterialTypesEnum.book: 2},
        materials_completed={},
        total_materials_completed=0,
        max_log_record=None,
    )


@pytest.fixture
def summary(mocker):
    return {
        "get_tracker_statistics": mocker.patch.object(
            statistics,
            "get_tracker_statistics",
            mocker.AsyncMock(return_value=_tracker_statistics()),
        ),
    }


async def test_summary(client, summary):
    response = await client.get(f"{BASE}/summary")

    assert response.status_code == 200
    assert response.json() == {
        "tracker_statistics": {
            "started_at": "2026-01-03",
            "finished_at": "2026-01-03",
            "duration": 1,
            "active_days": 1,
            "mean": 1.5,
            "median": 1.0,
            "pages_read": {"book": 2},
            "materials_completed": {},
            "total_materials_completed": 0,
            "max_log_record": None,
            "duration_period": "1 days",
            "total_pages_read": 2,
        },
    }
    summary["get_tracker_statistics"].assert_awaited_once_with()


async def test_summary_of_an_empty_reading_log_has_no_tracker_statistics(client, summary):
    summary["get_tracker_statistics"].return_value = None

    response = await client.get(f"{BASE}/summary")

    assert response.status_code == 200
    assert response.json() == {"tracker_statistics": None}


LAST_DAYS_ENDPOINTS = [
    ("analytics/trend", {"kind": "reading"}),
    ("analytics/total-read", {}),
    ("analytics/knowledge-growth", {}),
    ("analytics/reading-progress", {"material_id": str(factories.MATERIAL_ID)}),
]


TREND_KINDS = {
    "reading": "get_pages_by_day",
    "notes": "get_notes_by_day",
    "completed_materials": "get_completed_materials_by_day",
    "repeated_materials": "get_repeated_materials_by_day",
    "outlined_materials": "get_outlined_materials_by_day",
}


def _reader(kind: str):
    return system_api.TREND_READERS[schemas.TrendKind(kind)]


def test_every_trend_kind_reads_its_own_amounts():
    assert {
        str(kind): read.__name__ for kind, read in system_api.TREND_READERS.items()
    } == TREND_KINDS


@pytest.fixture
def analytics_layer(mocker):
    """Every service and db function the analytics endpoints read from."""
    mocks = {
        f"analytics.{name}": mocker.patch.object(analytics, name, mocker.AsyncMock())
        for name in (
            "get_trend",
            "get_span_total_read_statistics",
            "get_overview",
        )
    }
    mocks |= {
        f"db.{name}": mocker.patch.object(system_db, name, mocker.AsyncMock())
        for name in (
            "get_reading_progress",
            "get_outline_share",
            "get_activity_calendar",
            "list_outline_candidates",
            "get_note_density",
            "get_knowledge_growth",
        )
    }
    return mocks


def _awaited(mocks: dict) -> list[str]:
    return [name for name, mock in mocks.items() if mock.await_count]


@pytest.mark.parametrize(
    ("path", "params"), LAST_DAYS_ENDPOINTS, ids=[path for path, _ in LAST_DAYS_ENDPOINTS]
)
@pytest.mark.parametrize(
    "last_days",
    [{}, {"last_days": 0}, {"last_days": -1}, {"last_days": "week"}, {"last_days": 1.5}],
    ids=["missing", "zero", "negative", "not-int", "fractional"],
)
async def test_last_days_must_be_a_positive_integer(
    client, analytics_layer, path, params, last_days
):
    response = await client.get(f"{BASE}/{path}", params=params | last_days)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.last_days: ")
    assert _awaited(analytics_layer) == []


async def test_summary_reports_a_database_failure_as_json(lenient_client, summary):
    summary["get_tracker_statistics"].side_effect = database.DatabaseException(
        "connection lost"
    )

    response = await lenient_client.get(f"{BASE}/summary")

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'


@pytest.mark.parametrize(
    "path",
    [
        "graphics/reading-trend",
        "graphics/notes-trend",
        "graphics/completed-materials-trend",
        "graphics/repeated-materials-trend",
        "graphics/outlined-materials-trend",
        "graphics/total-read",
        "graphics/reading-progress",
        "graphics/outline-percentage",
    ],
)
async def test_graphics_endpoints_are_gone(client, path):
    response = await client.get(
        f"{BASE}/{path}",
        params={"last_days": 7, "material_id": str(factories.MATERIAL_ID)},
    )

    assert response.status_code == 404


def _overview(**fields) -> analytics.Overview:
    empty = {
        "today": datetime.date(2024, 3, 10),
        "pages_today": 0,
        "notes_today": 0,
        "reading_streak": analytics.Streak(current=0, longest=0),
        "notes_streak": analytics.Streak(current=0, longest=0),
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
        "repeat_streak": analytics.Streak(current=0, longest=0),
        "repeats_today": 0,
        "repeat_due": 0,
        "pages_last_7_days": 0,
        "pages_previous_7_days": 0,
        "notes_last_7_days": 0,
        "notes_previous_7_days": 0,
        "best_pages_month": None,
        "closest_material": None,
    }
    return analytics.Overview(**empty | fields)


@pytest.mark.usefixtures("frozen_now")
async def test_overview(client, analytics_layer):
    analytics_layer["analytics.get_overview"].return_value = _overview(
        pages_today=20,
        reading_streak=analytics.Streak(current=3, longest=5),
        notes_streak=analytics.Streak(current=1, longest=2),
        pages_this_month=60,
        projected_pages=420,
        notes_this_month=2,
        best_notes_month=analytics.MonthAmount(month=datetime.date(2024, 2, 1), amount=5),
        outline_ready=4,
        total_pages=60,
        total_notes=7,
        active_days=3,
        pages_goal=25,
        repeat_streak=analytics.Streak(current=2, longest=4),
        repeats_today=1,
        repeat_due=6,
        pages_last_7_days=60,
        pages_previous_7_days=45,
        notes_last_7_days=2,
        notes_previous_7_days=1,
        best_pages_month=analytics.MonthAmount(
            month=datetime.date(2024, 1, 1), amount=90
        ),
        closest_material=system_db.ReadingRemaining(
            material_id=uuid.UUID("018e0000-0000-7000-8000-000000000001"),
            title="Near",
            remaining_pages=12,
        ),
    )

    response = await client.get(f"{BASE}/analytics/overview")

    assert response.status_code == 200
    assert response.json() == {
        "today": "2024-03-10",
        "pages_today": 20,
        "notes_today": 0,
        "reading_streak": {"current": 3, "longest": 5},
        "notes_streak": {"current": 1, "longest": 2},
        "pages_this_month": 60,
        "projected_pages": 420,
        "notes_this_month": 2,
        "best_notes_month": {"month": "2024-02-01", "amount": 5},
        "outline_ready": 4,
        "total_pages": 60,
        "total_notes": 7,
        "active_days": 3,
        "pages_goal": 25,
        "notes_goal": 1,
        "repeat_streak": {"current": 2, "longest": 4},
        "repeats_today": 1,
        "repeat_due": 6,
        "pages_last_7_days": 60,
        "pages_previous_7_days": 45,
        "notes_last_7_days": 2,
        "notes_previous_7_days": 1,
        "best_pages_month": {"month": "2024-01-01", "amount": 90},
        "closest_material": {
            "material_id": "018e0000-0000-7000-8000-000000000001",
            "title": "Near",
            "remaining_pages": 12,
        },
    }
    analytics_layer["analytics.get_overview"].assert_awaited_once_with(
        today=datetime.date(2024, 3, 10),
    )


@pytest.mark.usefixtures("frozen_now")
async def test_overview_of_an_empty_tracker(client, analytics_layer):
    analytics_layer["analytics.get_overview"].return_value = _overview()

    response = await client.get(f"{BASE}/analytics/overview")

    assert response.status_code == 200
    body = response.json()
    assert body["best_notes_month"] is None
    assert body["reading_streak"] == body["notes_streak"] == {"current": 0, "longest": 0}
    assert body["projected_pages"] == 0


@pytest.mark.usefixtures("frozen_now")
async def test_overview_reports_a_database_failure_as_json(lenient_client, analytics_layer):
    analytics_layer["analytics.get_overview"].side_effect = database.DatabaseException(
        "connection lost"
    )

    response = await lenient_client.get(f"{BASE}/analytics/overview")

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'


@pytest.mark.usefixtures("frozen_now")
async def test_reading_trend_marks_the_completions(client, analytics_layer):
    analytics_layer["analytics.get_trend"].return_value = _trend(4, 0, 5, completed=(1,))

    response = await client.get(
        f"{BASE}/analytics/trend", params={"kind": "reading", "last_days": 3}
    )

    assert response.status_code == 200
    assert response.json() == {
        "days": [
            {"date": "2026-01-01", "amount": 4, "has_completion": False},
            {"date": "2026-01-02", "amount": 0, "has_completion": True},
            {"date": "2026-01-03", "amount": 5, "has_completion": False},
        ],
        "summary": {
            "total": 9,
            "active_days": 2,
            "mean": 3.0,
            "median": 4.0,
            "typical_day": 4.5,
            "best_day": {"date": "2026-01-03", "amount": 5},
        },
    }
    analytics_layer["analytics.get_trend"].assert_awaited_once_with(
        system_db.get_pages_by_day,
        span_size=3,
        today=TODAY,
        marks_completions=True,
    )


@pytest.mark.usefixtures("frozen_now")
@pytest.mark.parametrize(
    "kind",
    ["notes", "completed_materials", "repeated_materials", "outlined_materials"],
)
class TestOtherTrends:
    async def test_completions_are_not_marked(self, client, analytics_layer, kind):
        analytics_layer["analytics.get_trend"].return_value = _trend(1, 2, 3)

        response = await client.get(
            f"{BASE}/analytics/trend", params={"kind": kind, "last_days": 3}
        )

        assert response.status_code == 200
        assert response.json() == {
            "days": [
                {"date": "2026-01-01", "amount": 1, "has_completion": False},
                {"date": "2026-01-02", "amount": 2, "has_completion": False},
                {"date": "2026-01-03", "amount": 3, "has_completion": False},
            ],
            "summary": {
                "total": 6,
                "active_days": 3,
                "mean": 2.0,
                "median": 2.0,
                "typical_day": 2.0,
                "best_day": {"date": "2026-01-03", "amount": 3},
            },
        }
        analytics_layer["analytics.get_trend"].assert_awaited_once_with(
            _reader(kind),
            span_size=3,
            today=TODAY,
            marks_completions=False,
        )

    async def test_summary_of_an_all_zero_span_has_no_best_day(
        self, client, analytics_layer, kind
    ):
        analytics_layer["analytics.get_trend"].return_value = _trend(0)

        response = await client.get(
            f"{BASE}/analytics/trend", params={"kind": kind, "last_days": 1}
        )

        assert response.json() == {
            "days": [{"date": "2026-01-03", "amount": 0, "has_completion": False}],
            "summary": {
                "total": 0,
                "active_days": 0,
                "mean": 0.0,
                "median": 0.0,
                "typical_day": 0.0,
                "best_day": None,
            },
        }

    async def test_reports_a_trend_failure(self, client, analytics_layer, kind):
        analytics_layer["analytics.get_trend"].side_effect = analytics.TrendException(
            "Wrong span size"
        )

        response = await client.get(
            f"{BASE}/analytics/trend", params={"kind": kind, "last_days": 3}
        )

        assert response.status_code == 500
        assert response.json() == {"detail": "Database error"}


@pytest.mark.parametrize(
    "params",
    [
        {"last_days": 7},
        {"kind": "cards", "last_days": 7},
        {"kind": "Reading", "last_days": 7},
        {"kind": "reading-trend", "last_days": 7},
        {"kind": "", "last_days": 7},
    ],
    ids=["missing", "unknown", "case", "old-path", "empty"],
)
async def test_trend_rejects_an_unknown_kind(client, analytics_layer, params):
    response = await client.get(f"{BASE}/analytics/trend", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.kind: ")
    assert _awaited(analytics_layer) == []


@pytest.mark.usefixtures("frozen_now")
async def test_total_read(client, analytics_layer):
    analytics_layer["analytics.get_span_total_read_statistics"].return_value = system_db.TotalRead(
        dates=[DAY - datetime.timedelta(days=1), DAY],
        series={
            enums.MaterialTypesEnum.article: [0, 3],
            enums.MaterialTypesEnum.book: [100, 110],
        },
    )

    response = await client.get(f"{BASE}/analytics/total-read", params={"last_days": 2})

    assert response.status_code == 200
    assert response.json() == {
        "dates": ["2026-01-02", "2026-01-03"],
        "series": {"article": [0, 3], "book": [100, 110]},
    }
    analytics_layer["analytics.get_span_total_read_statistics"].assert_awaited_once_with(
        span_size=2,
        today=TODAY,
    )


async def test_reading_progress(client, analytics_layer):
    analytics_layer["db.get_reading_progress"].return_value = system_db.ReadingProgress(
        pages=100,
        days=[
            system_db.ProgressDay(date=DAY - datetime.timedelta(days=1), total=10),
            system_db.ProgressDay(date=DAY, total=30),
        ],
    )

    response = await client.get(
        f"{BASE}/analytics/reading-progress",
        params={"material_id": str(factories.MATERIAL_ID), "last_days": 7},
    )

    assert response.status_code == 200
    assert response.json() == {
        "pages": 100,
        "days": [
            {"date": "2026-01-02", "total": 10},
            {"date": "2026-01-03", "total": 30},
        ],
    }
    analytics_layer["db.get_reading_progress"].assert_awaited_once_with(
        material_id=factories.MATERIAL_ID, last_days=7
    )


@pytest.mark.parametrize(
    ("params", "location"),
    [
        ({"last_days": 7}, "query.material_id"),
        ({"material_id": "x", "last_days": 7}, "query.material_id"),
        ({"material_id": "", "last_days": 7}, "query.material_id"),
        ({"material_id": str(factories.MATERIAL_ID)}, "query.last_days"),
        ({"material_id": str(factories.MATERIAL_ID), "last_days": 0}, "query.last_days"),
    ],
    ids=["no-material", "bad-uuid", "empty-uuid", "no-last-days", "zero-last-days"],
)
async def test_reading_progress_rejects_invalid_query(
    client, analytics_layer, params, location
):
    response = await client.get(f"{BASE}/analytics/reading-progress", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith(f"{location}: ")
    assert _awaited(analytics_layer) == []


async def test_reading_progress_of_a_missing_material_is_404(client, analytics_layer):
    analytics_layer["db.get_reading_progress"].side_effect = database.NotFoundException(
        "Material not found"
    )

    response = await client.get(
        f"{BASE}/analytics/reading-progress",
        params={"material_id": str(factories.MATERIAL_ID), "last_days": 7},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "NotFoundError: Material not found"}


async def test_outline_share(client, analytics_layer):
    analytics_layer["db.get_outline_share"].return_value = [
        system_db.OutlineShare(
            material_type=enums.MaterialTypesEnum.article, outlined=0, total=2
        ),
        system_db.OutlineShare(
            material_type=enums.MaterialTypesEnum.book, outlined=3, total=4
        ),
    ]

    response = await client.get(f"{BASE}/analytics/outline-share")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"material_type": "article", "outlined": 0, "total": 2},
            {"material_type": "book", "outlined": 3, "total": 4},
        ],
    }
    analytics_layer["db.get_outline_share"].assert_awaited_once_with()


@pytest.mark.usefixtures("frozen_now")
async def test_activity_calendar(client, analytics_layer):
    analytics_layer["db.get_activity_calendar"].return_value = system_db.ActivityCalendar(
        start=datetime.date(2025, 1, 1),
        stop=DAY,
        days=[system_db.ActivityDay(date=DAY, pages=12, notes=0)],
    )

    response = await client.get(f"{BASE}/analytics/activity-calendar")

    assert response.status_code == 200
    assert response.json() == {
        "start": "2025-01-01",
        "stop": "2026-01-03",
        "days": [{"date": "2026-01-03", "pages": 12, "notes": 0}],
    }
    analytics_layer["db.get_activity_calendar"].assert_awaited_once_with(today=TODAY)


async def test_outline_candidates(client, analytics_layer):
    analytics_layer["db.list_outline_candidates"].return_value = [
        system_db.OutlineCandidate(
            material_id=factories.MATERIAL_ID,
            title="Clean Code",
            material_type=enums.MaterialTypesEnum.book,
            notes_count=7,
            completed_at=datetime.datetime(2026, 1, 2, 10, 20, 30),
        ),
    ]

    response = await client.get(f"{BASE}/analytics/outline-candidates")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "material_id": str(factories.MATERIAL_ID),
                "title": "Clean Code",
                "material_type": "book",
                "notes_count": 7,
                "completed_at": "2026-01-02T10:20:30Z",
            },
        ],
    }
    analytics_layer["db.list_outline_candidates"].assert_awaited_once_with()


async def test_no_outline_candidates(client, analytics_layer):
    analytics_layer["db.list_outline_candidates"].return_value = []

    response = await client.get(f"{BASE}/analytics/outline-candidates")

    assert response.json() == {"items": []}


def _note_density() -> system_db.NoteDensity:
    return system_db.NoteDensity(
        months=[
            system_db.MonthDensity(month=datetime.date(2025, 12, 1), notes=0, pages=0),
            system_db.MonthDensity(month=datetime.date(2026, 1, 1), notes=3, pages=40),
        ],
        by_type=[
            system_db.TypeDensity(
                material_type=enums.MaterialTypesEnum.book, notes=3, pages=40
            ),
        ],
    )


@pytest.mark.usefixtures("frozen_now")
async def test_note_density(client, analytics_layer):
    analytics_layer["db.get_note_density"].return_value = _note_density()

    response = await client.get(f"{BASE}/analytics/note-density", params={"months": 2})

    assert response.status_code == 200
    assert response.json() == {
        "months": [
            {"month": "2025-12-01", "notes": 0, "pages": 0, "notes_per_100_pages": 0.0},
            {"month": "2026-01-01", "notes": 3, "pages": 40, "notes_per_100_pages": 7.5},
        ],
        "by_type": [
            {"material_type": "book", "notes": 3, "pages": 40, "notes_per_100_pages": 7.5},
        ],
    }
    analytics_layer["db.get_note_density"].assert_awaited_once_with(months=2, today=TODAY)


@pytest.mark.usefixtures("frozen_now")
@pytest.mark.parametrize(
    ("params", "months"),
    [({}, 12), ({"months": 1}, 1), ({"months": 60}, 60)],
    ids=["default", "lowest", "highest"],
)
async def test_note_density_months_within_the_range(client, analytics_layer, params, months):
    analytics_layer["db.get_note_density"].return_value = _note_density()

    response = await client.get(f"{BASE}/analytics/note-density", params=params)

    assert response.status_code == 200
    analytics_layer["db.get_note_density"].assert_awaited_once_with(
        months=months,
        today=TODAY,
    )


@pytest.mark.parametrize(
    "months", [0, -1, 61, "year", 1.5], ids=["zero", "negative", "61", "not-int", "fraction"]
)
async def test_note_density_rejects_months_out_of_the_range(client, analytics_layer, months):
    response = await client.get(
        f"{BASE}/analytics/note-density", params={"months": months}
    )

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.months: ")
    assert _awaited(analytics_layer) == []


@pytest.mark.usefixtures("frozen_now")
async def test_knowledge_growth(client, analytics_layer):
    analytics_layer["db.get_knowledge_growth"].return_value = system_db.KnowledgeGrowth(
        dates=[DAY - datetime.timedelta(days=1), DAY],
        notes=[10, 12],
        links=[4, 4],
        cards=[0, 1],
    )

    response = await client.get(
        f"{BASE}/analytics/knowledge-growth", params={"last_days": 2}
    )

    assert response.status_code == 200
    assert response.json() == {
        "dates": ["2026-01-02", "2026-01-03"],
        "notes": [10, 12],
        "links": [4, 4],
        "cards": [0, 1],
    }
    analytics_layer["db.get_knowledge_growth"].assert_awaited_once_with(
        last_days=2,
        today=TODAY,
    )


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("trend", {"kind": "reading", "last_days": 2}),
        ("total-read", {"last_days": 2}),
        ("reading-progress", {"material_id": str(factories.MATERIAL_ID), "last_days": 7}),
        ("outline-share", {}),
        ("activity-calendar", {}),
        ("outline-candidates", {}),
        ("note-density", {}),
        ("knowledge-growth", {"last_days": 2}),
        ("overview", {}),
    ],
)
async def test_analytics_require_a_session(anonymous_client, analytics_layer, path, params):
    response = await anonymous_client.get(f"{BASE}/analytics/{path}", params=params)

    assert response.status_code == 401
    assert _awaited(analytics_layer) == []


@pytest.fixture
def service(mocker):
    calls = mocker.Mock()
    mocks = {
        "backup": mocker.patch.object(
            backup_client, "backup", mocker.AsyncMock(return_value="dump.json")
        ),
        "restore": mocker.patch.object(backup_client, "restore", mocker.AsyncMock()),
        "reload": mocker.patch.object(workers, "reload_workers", mocker.Mock()),
        "analytics": mocker.patch.object(
            system_db, "get_tables_analytics", mocker.AsyncMock(return_value=TABLES_STAT)
        ),
    }
    for name, mock in mocks.items():
        calls.attach_mock(mock, name)
    return {**mocks, "calls": calls}


async def test_backup_counts_the_rows_after_the_backup(client, service, mocker):
    response = await client.post(f"{BASE}/backup")

    assert response.status_code == 200
    assert response.json() == TABLES_STAT
    assert service["calls"].mock_calls == [mocker.call.backup(), mocker.call.analytics()]


async def test_backup_reports_a_database_failure_as_json_and_names_the_backup(
    lenient_client,
    service,
    tracker_log,
):
    service["analytics"].side_effect = database.DatabaseException("connection lost")

    response = await lenient_client.post(f"{BASE}/backup")

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'
    messages = [record.getMessage() for record in tracker_log(logging.ERROR)]
    assert "Backup 'dump.json' created, but its row counts failed" in messages


async def test_backup_service_failure_is_503_as_json_and_does_not_count_rows(
    client,
    service,
    tracker_log,
):
    service["backup"].side_effect = backup_client.BackupException("no quota")

    response = await client.post(f"{BASE}/backup")

    assert response.status_code == 503
    assert response.json() == {"detail": "Backup service failed"}
    service["analytics"].assert_not_awaited()
    errors = tracker_log(logging.ERROR)
    assert len(errors) == 1
    assert "no quota" in errors[0].getMessage()


async def test_restore_counts_the_rows_then_reloads_the_workers(client, service, mocker):
    response = await client.post(f"{BASE}/restore")

    assert response.status_code == 200
    assert response.json() == TABLES_STAT
    assert service["calls"].mock_calls == [
        mocker.call.restore(),
        mocker.call.analytics(),
        mocker.call.reload(),
    ]


async def test_workers_are_reloaded_when_counting_fails_after_a_restore(
    lenient_client,
    service,
):
    service["analytics"].side_effect = database.DatabaseException("Missing row counts: x")

    response = await lenient_client.post(f"{BASE}/restore")

    assert response.status_code == 500
    assert response.json() == {"detail": "Database error"}
    service["reload"].assert_called_once_with()


async def test_restore_failure_is_503_as_json_and_does_not_count_rows(
    client,
    service,
    tracker_log,
):
    service["restore"].side_effect = backup_client.BackupException("no dump")

    response = await client.post(f"{BASE}/restore")

    assert response.status_code == 503
    assert response.json() == {"detail": "Backup service failed"}
    service["analytics"].assert_not_awaited()
    service["reload"].assert_not_called()
    errors = tracker_log(logging.ERROR)
    assert len(errors) == 1
    assert "no dump" in errors[0].getMessage()


@pytest.mark.parametrize("endpoint", ["backup", "restore"])
async def test_negative_counter_is_a_server_error(lenient_client, service, endpoint):
    service["analytics"].return_value = {**TABLES_STAT, "notes_count": -1}

    response = await lenient_client.post(f"{BASE}/{endpoint}")

    assert response.status_code == 500
