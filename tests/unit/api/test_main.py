import asyncio
import logging
import os
import subprocess
import sys
from uuid import UUID

import orjson
import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.requests import Request

from tests.unit.api import factories
from tracker import main
from tracker.common import database, manticoresearch
from tracker.notes import db as notes_db
from tracker.notes import search as notes_search
from tracker.system import analytics


NOTE_PATH = f"/api/v1/notes/{factories.NOTE_ID}"
READ_ONLY_DETAIL = "The database is read-only for maintenance, try again in a minute"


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


EXISTING_ID = UUID("01900000-0000-7000-8000-000000000001")
# A duplicate of these answers 409 with the id of the stored record.
NAMING_THE_EXISTING_RECORD = {"POST /api/v1/materials/", "POST /api/v1/notes/add"}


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


@pytest.mark.parametrize("is_grouped", [False, True], ids=["plain", "in-a-group"])
async def test_already_exists_error_names_the_existing_record(client, mocker, is_grouped):
    exc = database.AlreadyExistsException("Note already exists", existing_id=EXISTING_ID)
    if is_grouped:
        exc = ExceptionGroup("failed", [exc])
    mocker.patch.object(notes_db, "count_links_to", mocker.AsyncMock(return_value=0))
    mocker.patch.object(notes_db, "delete_note", mocker.AsyncMock(side_effect=exc))

    response = await client.delete(NOTE_PATH)

    assert response.status_code == 409
    assert response.json() == {
        "detail": "AlreadyExistsError: Note already exists",
        "existing_id": str(EXISTING_ID),
    }


@pytest.mark.parametrize(
    "exc",
    [
        database.DatabaseException("connection lost"),
        analytics.TrendException("connection lost"),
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


@pytest.mark.parametrize(
    "exc",
    [
        database.ReadOnlyException(database.READ_ONLY_MSG),
        ExceptionGroup("failed", [database.ReadOnlyException(database.READ_ONLY_MSG)]),
    ],
    ids=["plain", "group"],
)
async def test_write_to_a_read_only_database_is_503_and_not_an_error(
    client, mocker, tracker_log, exc
):
    mocker.patch.object(notes_db, "count_links_to", mocker.AsyncMock(return_value=0))
    mocker.patch.object(notes_db, "delete_note", mocker.AsyncMock(side_effect=exc))

    response = await client.delete(NOTE_PATH)

    assert response.status_code == 503
    assert response.headers["retry-after"] == "60"
    assert response.json() == {"detail": READ_ONLY_DETAIL}
    [record] = tracker_log(logging.INFO)
    assert record.levelno == logging.INFO
    assert record.exc_info is None
    assert record.getMessage() == (
        f"The database is read-only, (http://test{NOTE_PATH})"
    )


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


async def test_invalid_search_query_is_400_and_not_an_error(client, mocker, tracker_log):
    mocker.patch.object(
        manticoresearch,
        "autocompletion",
        mocker.AsyncMock(
            side_effect=manticoresearch.InvalidQueryException("P08: syntax error")
        ),
    )

    response = await client.get("/api/v1/notes/autocompletion", params={"query": "a"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid search query"}
    assert tracker_log(logging.WARNING) == []


async def test_search_by_meaning_that_is_off_is_501_and_not_an_error(
    client, mocker, tracker_log
):
    mocker.patch.object(
        manticoresearch,
        "autocompletion",
        mocker.AsyncMock(
            side_effect=manticoresearch.SemanticSearchDisabledException("no model")
        ),
    )

    response = await client.get("/api/v1/notes/autocompletion", params={"query": "a"})

    assert response.status_code == 501
    assert response.json() == {"detail": "The search by meaning is off"}
    assert tracker_log(logging.WARNING) == []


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
        mocker.patch.object(notes_search, "reconcile", mocker.AsyncMock()),
        "reconcile",
    )

    await main.init()

    assert calls.mock_calls == [mocker.call.create_db(), mocker.call.reconcile()]


async def test_init_stops_when_the_database_cannot_be_created(mocker):
    mocker.patch.object(
        database, "create_db", mocker.AsyncMock(side_effect=OSError("down"))
    )
    reconcile = mocker.patch.object(notes_search, "reconcile", mocker.AsyncMock())

    with pytest.raises(OSError, match="down"):
        await main.init()

    reconcile.assert_not_awaited()


async def test_application_serves_while_the_search_is_reconciled(mocker):
    is_started = asyncio.Event()
    is_cancelled = False

    async def reconcile_for_minutes() -> None:
        nonlocal is_cancelled
        is_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            is_cancelled = True
            raise

    mocker.patch.object(notes_search, "reconcile_on_start", reconcile_for_minutes)

    async with main.app.router.lifespan_context(main.app):
        await asyncio.wait_for(is_started.wait(), timeout=1)
        assert is_cancelled is False

    assert is_cancelled is True


async def test_application_keeps_the_connections_to_the_search_while_it_runs(mocker):
    pools = []

    async def reconcile() -> None:
        pools.append(manticoresearch._pool)

    mocker.patch.object(notes_search, "reconcile_on_start", reconcile)

    async with main.app.router.lifespan_context(main.app):
        await asyncio.sleep(0)
        assert manticoresearch._pool is not None

    assert manticoresearch._pool is None
    [pool] = pools
    assert pool.closed is True


async def test_application_stops_cleanly_after_a_failed_reconciliation(mocker):
    mocker.patch.object(
        notes_search,
        "reconcile_on_start",
        mocker.AsyncMock(side_effect=RuntimeError("unexpected")),
    )
    log = mocker.patch.object(main.logger, "exception")

    async with main.app.router.lifespan_context(main.app):
        await asyncio.sleep(0)

    log.assert_called_once_with("The search is not reconciled")


async def test_application_stops_after_the_search_is_reconciled(mocker):
    reconcile = mocker.patch.object(
        notes_search, "reconcile_on_start", mocker.AsyncMock()
    )

    async with main.app.router.lifespan_context(main.app):
        await asyncio.sleep(0)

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

    undeclared = {
        name
        for name, operation in _api_operations()
        if operation["responses"]
        .get(status, {})
        .get("content", {})
        .get("application/json", {})
        .get("schema")
        != error_ref
    }

    expected = set()
    if status == "409":
        expected = NAMING_THE_EXISTING_RECORD
    assert undeclared == expected


def test_operations_naming_the_existing_record_declare_its_id():
    operations = dict(_api_operations())

    for name in NAMING_THE_EXISTING_RECORD:
        conflict = operations[name]["responses"]["409"]
        assert conflict["description"] == "Conflict with the stored state"
        assert conflict["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/AlreadyExistsResponse"
        }

    schema = main.app.openapi()["components"]["schemas"]["AlreadyExistsResponse"]
    assert schema["required"] == ["detail", "existing_id"]
    assert schema["properties"]["existing_id"]["format"] == "uuid"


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
