import logging
import os
import subprocess
import sys
from contextlib import asynccontextmanager

import orjson
import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.requests import Request

from tests.unit.api import factories
from tests.unit.helpers import compile_sql
from tracker import main
from tracker.common import database, manticoresearch
from tracker.notes import db as notes_db
from tracker.system import trends


NOTE_PATH = f"/api/v1/notes/{factories.NOTE_ID}"


def _request(path: str = "/api/v1/cards/") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "scheme": "http",
            "server": ("test", 80),
            "path": path,
            "query_string": b"",
            "headers": [],
        },
    )


def _body(response) -> dict:
    return orjson.loads(response.body)


@pytest.mark.parametrize(
    ("exc", "status_code", "detail"),
    [
        (
            database.InvalidNextTokenException("Invalid nextToken"),
            400,
            "Invalid nextToken",
        ),
        (
            database.AlreadyExistsException("Card exists"),
            409,
            "AlreadyExistsError: Card exists",
        ),
        (
            database.NotFoundException("Note not found"),
            404,
            "NotFoundError: Note not found",
        ),
        (
            database.ConflictException("Material is not in the queue"),
            409,
            "ConflictError: Material is not in the queue",
        ),
        (database.NotFoundException(""), 404, "NotFoundError: "),
        (
            database.NotFoundException("Заметка не найдена"),
            404,
            "NotFoundError: Заметка не найдена",
        ),
    ],
    ids=[
        "invalid-token",
        "already-exists",
        "not-found",
        "conflict",
        "empty-message",
        "cyrillic",
    ],
)
async def test_client_database_error_is_mapped_to_its_status(
    client, mocker, tracker_log, exc, status_code, detail
):
    mocker.patch.object(notes_db, "count_links_to", mocker.AsyncMock(return_value=0))
    mocker.patch.object(notes_db, "delete_note", mocker.AsyncMock(side_effect=exc))

    response = await client.delete(NOTE_PATH)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    assert tracker_log(logging.WARNING) == []


@pytest.mark.parametrize(
    "exc",
    [
        database.DatabaseException("connection lost"),
        trends.TrendException("connection lost"),
    ],
    ids=["base", "unmapped-subclass"],
)
async def test_other_database_error_is_500_and_logged_as_error(
    client, mocker, tracker_log, exc
):
    mocker.patch.object(notes_db, "count_links_to", mocker.AsyncMock(return_value=0))
    mocker.patch.object(notes_db, "delete_note", mocker.AsyncMock(side_effect=exc))

    response = await client.delete(NOTE_PATH)

    assert response.status_code == 500
    assert response.json() == {"detail": "Database error"}
    errors = tracker_log(logging.ERROR)
    assert len(errors) == 1
    assert errors[0].getMessage() == (
        f"Database exception occurred, (http://test{NOTE_PATH}), connection lost"
    )


async def test_database_handler_called_directly_maps_conflict_to_409():
    response = await main.database_exception_handler(
        _request("/api/v1/materials/start"),
        database.ConflictException("Material is not in the queue"),
    )

    assert response.status_code == 409
    assert _body(response) == {"detail": "ConflictError: Material is not in the queue"}


async def test_exception_group_is_answered_by_the_handler_of_a_nested_leaf():
    group = ExceptionGroup(
        "outer",
        [ExceptionGroup("inner", [database.NotFoundException("Note not found")])],
    )

    response = await main.exception_group_handler(_request(NOTE_PATH), group)

    assert response.status_code == 404
    assert _body(response) == {"detail": "NotFoundError: Note not found"}


async def test_exception_group_is_answered_by_its_first_error():
    group = ExceptionGroup(
        "two failed",
        [
            database.InvalidNextTokenException("Invalid nextToken"),
            database.NotFoundException("Note not found"),
        ],
    )

    response = await main.exception_group_handler(_request(), group)

    assert response.status_code == 400
    assert _body(response) == {"detail": "Invalid nextToken"}


async def test_exception_group_is_answered_by_a_sync_handler(monkeypatch):
    class SyncHandled(Exception):
        pass

    answer = JSONResponse(status_code=418, content={"detail": "teapot"})
    monkeypatch.setitem(main.app.exception_handlers, SyncHandled, lambda _r, _e: answer)

    response = await main.exception_group_handler(
        _request(), ExceptionGroup("failed", [SyncHandled()])
    )

    assert response is answer


async def test_exception_group_with_an_unexpected_error_is_a_json_500():
    group = ExceptionGroup("failed", [RuntimeError("boom")])

    response = await main.exception_group_handler(_request(), group)

    assert response.status_code == 500
    assert _body(response) == {"detail": "Internal server error"}


async def test_unexpected_error_is_500(lenient_client, mocker):
    mocker.patch.object(
        notes_db, "delete_note", mocker.AsyncMock(side_effect=RuntimeError("boom"))
    )

    response = await lenient_client.delete(NOTE_PATH)

    assert response.status_code == 500
    assert "boom" not in response.text


async def test_manticore_error_is_500_with_the_message(client, mocker, tracker_log):
    mocker.patch.object(
        manticoresearch,
        "autocompletion",
        mocker.AsyncMock(side_effect=manticoresearch.ManticoreException("no table")),
    )

    response = await client.get("/api/v1/notes/autocompletion", params={"query": "a"})

    assert response.status_code == 500
    assert response.json() == {"detail": "Search error"}
    assert len(tracker_log(logging.ERROR)) == 1


async def test_validation_error_is_flattened_to_one_string(client, tracker_log):
    response = await client.post("/api/v1/cards/", json={})

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "body.material_id: Field required; "
            "body.note_id: Field required; "
            "body.question: Field required"
        ),
    }
    assert tracker_log(logging.WARNING) == []


async def test_validation_error_names_the_path_parameter(client):
    response = await client.delete("/api/v1/notes/not-a-uuid")

    assert response.status_code == 422
    assert response.json()["detail"].startswith(
        "path.note_id: Input should be a valid UUID"
    )


@pytest.mark.parametrize(
    ("errors", "expected"),
    [
        ([{"loc": ("query", "page_size"), "msg": "too big"}], "query.page_size: too big"),
        ([{"loc": ("body", "items", 0), "msg": "bad"}], "body.items.0: bad"),
        ([{}], ": "),
        ([{"loc": (), "msg": "a"}, {"loc": ("b",), "msg": ""}], ": a; b: "),
    ],
    ids=["one", "int-in-loc", "no-loc-no-msg", "two"],
)
def test_validation_detail_joins_location_and_message(errors, expected):
    assert main._validation_detail(RequestValidationError(errors)) == expected


def test_validation_detail_of_no_errors_is_the_repr():
    exc = RequestValidationError([])

    assert main._validation_detail(exc) == repr(exc)


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("Not found", "Not found"),
        ("", ""),
        ({"reason": "x"}, "{'reason': 'x'}"),
        (["a", 1], "['a', 1]"),
        (None, "Not Found"),
    ],
    ids=["str", "empty-str", "dict", "list", "default-phrase"],
)
def test_http_detail_is_always_a_string(detail, expected):
    assert main._http_detail(HTTPException(status_code=404, detail=detail)) == expected


@pytest.mark.parametrize("status_code", [400, 404, 499])
async def test_http_error_below_500_is_logged_as_info(tracker_log, status_code):
    response = await main.http_exception_handler(
        _request(), HTTPException(status_code=status_code, detail="nope")
    )

    assert response.status_code == status_code
    assert _body(response) == {"detail": "nope"}
    assert [r.levelno for r in tracker_log(logging.INFO)] == [logging.INFO]


@pytest.mark.parametrize("status_code", [500, 503])
async def test_http_error_from_500_is_logged_as_error(tracker_log, status_code):
    response = await main.http_exception_handler(
        _request(), HTTPException(status_code=status_code, detail={"why": "down"})
    )

    assert response.status_code == status_code
    assert _body(response) == {"detail": "{'why': 'down'}"}
    assert [r.levelno for r in tracker_log(logging.INFO)] == [logging.ERROR]


async def test_http_4xx_raised_by_a_route_is_not_logged_as_error(client, tracker_log):
    response = await client.post(
        "/api/v1/materials/parse/habr", json={"link": "https://example.com/post"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid habr url"}
    assert tracker_log(logging.ERROR) == []


async def test_starlette_405_bypasses_the_http_handler_current_behaviour(
    client, tracker_log
):
    response = await client.delete("/liveness")

    assert response.status_code == 405
    assert response.json() == {"detail": "Method Not Allowed"}
    assert [r for r in tracker_log() if "HTTP exception occurred" in r.getMessage()] == []


async def test_liveness(client):
    response = await client.get("/liveness")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("is_db_ready", "is_manticore_ready", "status_code"),
    [(True, True, 200), (True, False, 500), (False, True, 500), (False, False, 500)],
)
async def test_readiness_needs_both_probes(
    client, mocker, is_db_ready, is_manticore_ready, status_code
):
    mocker.patch.object(database, "readiness", mocker.AsyncMock(return_value=is_db_ready))
    mocker.patch.object(
        manticoresearch, "readiness", mocker.AsyncMock(return_value=is_manticore_ready)
    )

    response = await client.get("/readiness")

    assert response.status_code == status_code
    assert response.json() == {
        "is_db_ready": is_db_ready,
        "is_manticore_ready": is_manticore_ready,
    }


async def test_readiness_probe_that_raises_is_500_current_behaviour(
    lenient_client, mocker
):
    mocker.patch.object(
        database, "readiness", mocker.AsyncMock(side_effect=OSError("down"))
    )
    mocker.patch.object(manticoresearch, "readiness", mocker.AsyncMock(return_value=True))

    response = await lenient_client.get("/readiness")

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}


async def test_init_creates_the_database_before_the_search_index(mocker):
    calls = mocker.Mock()
    calls.attach_mock(
        mocker.patch.object(database, "create_db", mocker.AsyncMock()), "create_db"
    )
    calls.attach_mock(
        mocker.patch.object(manticoresearch, "reconcile", mocker.AsyncMock()),
        "reconcile",
    )

    await main.init()

    assert calls.mock_calls == [mocker.call.create_db(), mocker.call.reconcile()]


async def test_init_stops_when_the_database_cannot_be_created(mocker):
    mocker.patch.object(
        database, "create_db", mocker.AsyncMock(side_effect=OSError("down"))
    )
    reconcile = mocker.patch.object(manticoresearch, "reconcile", mocker.AsyncMock())

    with pytest.raises(OSError, match="down"):
        await main.init()

    reconcile.assert_not_awaited()


@pytest.fixture
def reconcile_lock(mocker):
    """The session `reconcile_search` takes the advisory lock in."""
    session = mocker.Mock()
    session.scalar = mocker.AsyncMock(return_value=True)

    @asynccontextmanager
    async def _session(**_kwargs):
        yield session

    mocker.patch.object(database, "session", _session)
    return session


async def test_reconcile_search_runs_under_the_advisory_lock(mocker, reconcile_lock):
    reconcile = mocker.patch.object(manticoresearch, "reconcile", mocker.AsyncMock())

    await main.reconcile_search()

    reconcile.assert_awaited_once_with()
    [lock] = reconcile_lock.scalar.await_args.args
    assert compile_sql(lock) == (
        f"SELECT pg_try_advisory_xact_lock({main._SEARCH_RECONCILE_LOCK_ID}) AS "
        "pg_try_advisory_xact_lock_1"
    )


async def test_reconcile_search_is_left_to_the_worker_that_holds_the_lock(
    mocker, reconcile_lock, tracker_log
):
    reconcile_lock.scalar.return_value = False
    reconcile = mocker.patch.object(manticoresearch, "reconcile", mocker.AsyncMock())

    await main.reconcile_search()

    reconcile.assert_not_awaited()
    assert tracker_log(logging.ERROR) == []


@pytest.mark.parametrize(
    "error",
    [
        manticoresearch.ManticoreException("down"),
        database.DatabaseException("down"),
    ],
    ids=["search", "database"],
)
async def test_reconcile_search_failure_is_logged_and_does_not_stop_the_start(
    mocker, reconcile_lock, tracker_log, error
):
    mocker.patch.object(
        manticoresearch, "reconcile", mocker.AsyncMock(side_effect=error)
    )

    await main.reconcile_search()

    [record] = tracker_log(logging.ERROR)
    assert record.getMessage() == "The search is not reconciled"


async def test_application_reconciles_the_search_before_serving(mocker):
    reconcile = mocker.patch.object(main, "reconcile_search", mocker.AsyncMock())

    async with main.app.router.lifespan_context(main.app):
        reconcile.assert_awaited_once_with()


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/cards/",
        "/api/v1/materials/queue",
        "/api/v1/notes/search",
        "/api/v1/reading_logs/",
        "/api/v1/system/summary",
    ],
)
def test_every_router_is_mounted_under_api_v1(path):
    assert path in main.app.openapi()["paths"]


def test_service_routes_are_hidden_from_the_schema():
    paths = main.app.openapi()["paths"]

    assert not {"/liveness", "/readiness", "/{path}"} & paths.keys()


async def test_unexpected_error_is_a_json_500_that_hides_the_cause(
    lenient_client, mocker, tracker_log
):
    mocker.patch.object(
        notes_db, "count_links_to", mocker.AsyncMock(side_effect=RuntimeError("secret"))
    )

    response = await lenient_client.delete(NOTE_PATH)

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": "Internal server error"}
    assert len(tracker_log(logging.ERROR)) == 1


def _api_operations() -> list[tuple[str, dict]]:
    return [
        (f"{method.upper()} {path}", operation)
        for path, operations in main.app.openapi()["paths"].items()
        for method, operation in operations.items()
    ]


@pytest.mark.parametrize(
    "status", ["400", "401", "403", "404", "409", "422", "429", "500", "503"]
)
def test_every_operation_declares_the_error_body(status):
    error_ref = {"$ref": "#/components/schemas/ErrorResponse"}

    undeclared = [
        name
        for name, operation in _api_operations()
        if operation["responses"]
        .get(status, {})
        .get("content", {})
        .get("application/json", {})
        .get("schema")
        != error_ref
    ]

    assert undeclared == []


def test_error_body_is_a_single_message():
    schema = main.app.openapi()["components"]["schemas"]["ErrorResponse"]

    assert schema["required"] == ["detail"]
    assert schema["properties"]["detail"]["type"] == "string"
    assert "HTTPValidationError" not in main.app.openapi()["components"]["schemas"]


@pytest.mark.parametrize(
    "module",
    ["matplotlib", "numpy", "networkx", "pyvis", "grpc", "bs4", "aiohttp", "alembic"],
)
def test_importing_the_app_does_not_load_a_library_only_some_routes_use(module):
    # tests.conftest pins the configuration and the secrets of the new interpreter
    script = (
        "import sys, tests.conftest, tracker.main; "
        f"sys.exit({module!r} in sys.modules)"
    )

    result = subprocess.run(
        [sys.executable, "-c", script],
        env={"PATH": os.environ["PATH"]},
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr.decode()
