import datetime
import logging
from decimal import Decimal

import pytest

from tests.unit.api import factories
from tracker.backup import client as backup_client
from tracker.common import database, workers
from tracker.common.theme import Theme
from tracker.models import enums
from tracker.reading_log import (
    db as logs_db,
    statistics,
)
from tracker.system import (
    db as system_db,
    schemas,
    trends,
)


BASE = "/api/v1/system"
DAY = datetime.date(2026, 1, 3)
IMAGE = "aW1hZ2U="
TABLES_STAT = {
    "materials_count": 5,
    "reading_log_count": 40,
    "notes_count": 0,
    "cards_count": 3,
    "repeats_count": 2,
    "note_repeats_history_count": 1,
    "users_count": 1,
}


def _span(*amounts: int) -> trends.SpanStatistics:
    first = DAY - datetime.timedelta(days=len(amounts) - 1)
    return trends.SpanStatistics(
        data=[
            trends.DayStatistics(date=first + datetime.timedelta(days=i), amount=amount)
            for i, amount in enumerate(amounts)
        ],
        span_size=len(amounts),
    )


def _summary_of(stat: trends.SpanStatistics) -> dict:
    return schemas.SpanStatsResponse.model_validate(stat, from_attributes=True).model_dump(
        mode="json"
    )


def _tracker_statistics() -> statistics.TrackerStatistics:
    return statistics.TrackerStatistics(
        started_at=DAY,
        finished_at=DAY,
        duration=1,
        lost_time=0,
        mean=1.5,
        median=1.0,
        pages_read={enums.MaterialTypesEnum.book: 2},
        materials_completed={},
        total_materials_completed=0,
        would_be_total=3,
        min_log_record=None,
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
            "lost_time": 0,
            "mean": 1.5,
            "median": 1.0,
            "pages_read": {"book": 2},
            "materials_completed": {},
            "total_materials_completed": 0,
            "would_be_total": 3,
            "min_log_record": None,
            "max_log_record": None,
            "duration_period": "1 days",
            "total_pages_read": 2,
            "lost_time_period": "",
            "lost_time_percent": 0.0,
            "would_be_total_percent": 150.0,
        },
    }
    summary["get_tracker_statistics"].assert_awaited_once_with()


async def test_summary_of_an_empty_reading_log_has_no_tracker_statistics(client, summary):
    summary["get_tracker_statistics"].return_value = None

    response = await client.get(f"{BASE}/summary")

    assert response.status_code == 200
    assert response.json() == {"tracker_statistics": None}


LAST_DAYS_ENDPOINTS = [
    "graphics/reading-trend",
    "graphics/notes-trend",
    "graphics/completed-materials-trend",
    "graphics/repeated-materials-trend",
    "graphics/outlined-materials-trend",
    "graphics/total-read",
]


@pytest.mark.parametrize("path", LAST_DAYS_ENDPOINTS)
@pytest.mark.parametrize(
    "params",
    [{}, {"last_days": 0}, {"last_days": -1}, {"last_days": "week"}, {"last_days": 1.5}],
    ids=["missing", "zero", "negative", "not-int", "fractional"],
)
async def test_last_days_must_be_a_positive_integer(client, path, params):
    response = await client.get(f"{BASE}/{path}", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.last_days: ")


async def test_summary_reports_a_database_failure_as_json(lenient_client, summary):
    summary["get_tracker_statistics"].side_effect = database.DatabaseException(
        "connection lost"
    )

    response = await lenient_client.get(f"{BASE}/summary")

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'


async def test_reading_progress_graphic(client, mocker):
    create = mocker.patch.object(
        system_db, "create_reading_graphic", mocker.AsyncMock(return_value="aW1hZ2U=")
    )

    response = await client.get(
        f"{BASE}/graphics/reading-progress",
        params={"material_id": str(factories.MATERIAL_ID), "last_days": 7},
    )

    assert response.status_code == 200
    assert response.json() == {"image": "aW1hZ2U="}
    create.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID, last_days=7, theme=Theme.light
    )


@pytest.mark.parametrize(
    ("params", "location"),
    [
        ({"last_days": 7}, "query.material_id"),
        ({"material_id": "x", "last_days": 7}, "query.material_id"),
        ({"material_id": str(factories.MATERIAL_ID)}, "query.last_days"),
        ({"material_id": str(factories.MATERIAL_ID), "last_days": 0}, "query.last_days"),
    ],
    ids=["no-material", "bad-uuid", "no-last-days", "zero-last-days"],
)
async def test_reading_progress_graphic_rejects_invalid_query(
    client, mocker, params, location
):
    create = mocker.patch.object(system_db, "create_reading_graphic", mocker.AsyncMock())

    response = await client.get(f"{BASE}/graphics/reading-progress", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith(f"{location}: ")
    create.assert_not_awaited()


async def test_reading_progress_graphic_of_a_missing_material_is_404(client, mocker):
    mocker.patch.object(
        system_db,
        "create_reading_graphic",
        mocker.AsyncMock(side_effect=database.NotFoundException("Material not found")),
    )

    response = await client.get(
        f"{BASE}/graphics/reading-progress",
        params={"material_id": str(factories.MATERIAL_ID), "last_days": 7},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "NotFoundError: Material not found"}


async def test_outline_percentage_graphic(client, mocker):
    create = mocker.patch.object(
        system_db,
        "create_outline_percentage_graphic",
        mocker.AsyncMock(return_value="aW1hZ2U="),
    )

    response = await client.get(f"{BASE}/graphics/outline-percentage")

    assert response.status_code == 200
    assert response.json() == {"image": "aW1hZ2U="}
    create.assert_awaited_once_with(theme=Theme.light)


@pytest.fixture
def reading_trend(mocker):
    stat = _span(4, 5)
    completion_dates = {factories.MATERIAL_ID: datetime.datetime(2026, 1, 2, 10, 0)}
    return {
        "stat": stat,
        "completion_dates": completion_dates,
        "get_stat": mocker.patch.object(
            trends, "get_span_reading_statistics", mocker.AsyncMock(return_value=stat)
        ),
        "get_dates": mocker.patch.object(
            logs_db,
            "get_completion_dates",
            mocker.AsyncMock(return_value=completion_dates),
        ),
        "create": mocker.patch.object(
            trends, "create_reading_graphic", mocker.Mock(return_value="aW1hZ2U=")
        ),
    }


async def test_reading_trend_graphic(client, reading_trend):
    response = await client.get(f"{BASE}/graphics/reading-trend", params={"last_days": 2})

    assert response.status_code == 200
    assert response.json() == {
        "image": IMAGE,
        "summary": _summary_of(reading_trend["stat"]),
    }
    reading_trend["get_stat"].assert_awaited_once_with(span_size=2)
    reading_trend["get_dates"].assert_awaited_once_with()
    reading_trend["create"].assert_called_once_with(
        reading_trend["stat"],
        theme=Theme.light,
        completion_dates=reading_trend["completion_dates"],
    )


async def test_reading_trend_graphic_reports_a_database_failure_as_json(
    lenient_client, reading_trend
):
    reading_trend["get_dates"].side_effect = database.DatabaseException("connection lost")

    response = await lenient_client.get(
        f"{BASE}/graphics/reading-trend", params={"last_days": 2}
    )

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'
    reading_trend["create"].assert_not_called()


async def test_total_read_graphic(client, mocker):
    stat = {DAY: 10}
    get_stat = mocker.patch.object(
        trends, "get_span_total_read_statistics", mocker.AsyncMock(return_value=stat)
    )
    create = mocker.patch.object(
        trends, "create_total_read_graphic", mocker.Mock(return_value=IMAGE)
    )

    response = await client.get(f"{BASE}/graphics/total-read", params={"last_days": 3})

    assert response.status_code == 200
    assert response.json() == {"image": IMAGE}
    get_stat.assert_awaited_once_with(span_size=3)
    create.assert_called_once_with(stat, theme=Theme.light)


@pytest.mark.parametrize(
    ("path", "get_statistics", "create_graphic"),
    [
        ("notes-trend", "get_span_notes_statistics", "create_notes_graphic"),
        (
            "completed-materials-trend",
            "get_span_completed_materials_statistics",
            "create_completed_materials_graphic",
        ),
        (
            "repeated-materials-trend",
            "get_span_repeated_materials_statistics",
            "create_repeated_materials_graphic",
        ),
        (
            "outlined-materials-trend",
            "get_span_outlined_materials_statistics",
            "create_outlined_materials_graphic",
        ),
    ],
)
class TestTrendGraphic:
    async def test_draws_the_span_statistics(
        self, client, mocker, path, get_statistics, create_graphic
    ):
        stat = _span(1, 2, 3)
        get_stat = mocker.patch.object(
            trends, get_statistics, mocker.AsyncMock(return_value=stat)
        )
        create = mocker.patch.object(
            trends, create_graphic, mocker.Mock(return_value="aW1hZ2U=")
        )

        response = await client.get(f"{BASE}/graphics/{path}", params={"last_days": 3})

        assert response.status_code == 200
        assert response.json() == {
            "image": IMAGE,
            "summary": {
                "total": 6,
                "would_be_total": 6,
                "zero_days": 0,
                "mean": 2.0,
                "median": 2.0,
                "max_record": {"date": "2026-01-03", "amount": 3},
                "min_record": {"date": "2026-01-01", "amount": 1},
            },
        }
        get_stat.assert_awaited_once_with(span_size=3)
        create.assert_called_once_with(stat, theme=Theme.light)

    async def test_summary_of_an_all_zero_span(
        self, client, mocker, path, get_statistics, create_graphic
    ):
        mocker.patch.object(
            trends, get_statistics, mocker.AsyncMock(return_value=_span(0))
        )
        mocker.patch.object(trends, create_graphic, mocker.Mock(return_value=IMAGE))

        response = await client.get(f"{BASE}/graphics/{path}", params={"last_days": 1})

        assert response.json()["summary"] == {
            "total": 0,
            "would_be_total": 0,
            "zero_days": 1,
            "mean": 0.0,
            "median": 0.0,
            "max_record": {"date": "2026-01-03", "amount": 0},
            "min_record": {"date": "2026-01-03", "amount": 0},
        }

    async def test_reports_a_trend_failure(
        self, client, mocker, path, get_statistics, create_graphic
    ):
        mocker.patch.object(
            trends,
            get_statistics,
            mocker.AsyncMock(side_effect=trends.TrendException("Wrong span size")),
        )
        create = mocker.patch.object(trends, create_graphic, mocker.Mock())

        response = await client.get(f"{BASE}/graphics/{path}", params={"last_days": 3})

        assert response.status_code == 500
        assert response.json() == {"detail": "Database error"}
        create.assert_not_called()


PROGRESS_PARAMS = {"material_id": str(factories.MATERIAL_ID), "last_days": 7}
THEMED_GRAPHICS = [
    ("reading-progress", PROGRESS_PARAMS, "db.create_reading_graphic"),
    ("outline-percentage", {}, "db.create_outline_percentage_graphic"),
    ("reading-trend", {"last_days": 2}, "trends.create_reading_graphic"),
    ("notes-trend", {"last_days": 2}, "trends.create_notes_graphic"),
    (
        "completed-materials-trend",
        {"last_days": 2},
        "trends.create_completed_materials_graphic",
    ),
    (
        "repeated-materials-trend",
        {"last_days": 2},
        "trends.create_repeated_materials_graphic",
    ),
    (
        "outlined-materials-trend",
        {"last_days": 2},
        "trends.create_outlined_materials_graphic",
    ),
    ("total-read", {"last_days": 2}, "trends.create_total_read_graphic"),
]


@pytest.fixture
def graphics(mocker):
    """Every graphic renderer, keyed like `THEMED_GRAPHICS`, with its statistics stubbed."""
    for get_statistics in (
        "get_span_reading_statistics",
        "get_span_notes_statistics",
        "get_span_completed_materials_statistics",
        "get_span_repeated_materials_statistics",
        "get_span_outlined_materials_statistics",
    ):
        mocker.patch.object(
            trends, get_statistics, mocker.AsyncMock(return_value=_span(4, 5))
        )
    mocker.patch.object(
        trends, "get_span_total_read_statistics", mocker.AsyncMock(return_value={DAY: 10})
    )
    mocker.patch.object(logs_db, "get_completion_dates", mocker.AsyncMock(return_value={}))

    renderers = {}
    for name in ("create_reading_graphic", "create_outline_percentage_graphic"):
        renderers[f"db.{name}"] = mocker.patch.object(
            system_db, name, mocker.AsyncMock(return_value=IMAGE)
        )
    for name in (
        "create_reading_graphic",
        "create_notes_graphic",
        "create_completed_materials_graphic",
        "create_repeated_materials_graphic",
        "create_outlined_materials_graphic",
        "create_total_read_graphic",
    ):
        renderers[f"trends.{name}"] = mocker.patch.object(
            trends, name, mocker.Mock(return_value=IMAGE)
        )
    return renderers


@pytest.mark.parametrize(
    ("path", "params", "renderer"),
    THEMED_GRAPHICS,
    ids=[path for path, _, _ in THEMED_GRAPHICS],
)
class TestGraphicTheme:
    @pytest.mark.parametrize(
        ("query", "theme"),
        [({}, Theme.light), ({"theme": "light"}, Theme.light), ({"theme": "dark"}, Theme.dark)],
        ids=["omitted", "light", "dark"],
    )
    async def test_theme_is_passed_to_the_renderer(
        self, client, graphics, path, params, renderer, query, theme
    ):
        response = await client.get(f"{BASE}/graphics/{path}", params=params | query)

        assert response.status_code == 200
        assert response.json()["image"] == IMAGE
        [call] = graphics[renderer].call_args_list
        assert call.kwargs["theme"] is theme
        assert sum(len(mock.call_args_list) for mock in graphics.values()) == 1

    @pytest.mark.parametrize("theme", ["sepia", "Dark", ""], ids=["unknown", "case", "empty"])
    async def test_unknown_theme_is_rejected(
        self, client, graphics, path, params, renderer, theme
    ):
        response = await client.get(
            f"{BASE}/graphics/{path}", params=params | {"theme": theme}
        )

        assert response.status_code == 422
        assert response.json()["detail"].startswith("query.theme: ")
        assert [mock.call_count for mock in graphics.values()] == [0] * 8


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












