import datetime

import pytest

from tests.unit.api import factories
from tracker.common import database, pagination
from tracker.materials import db as materials_db
from tracker.reading_log import db as reading_log_db, schemas


URL = "/api/v1/reading_logs/"


@pytest.fixture
def list_page(mocker):
    return mocker.patch.object(
        reading_log_db,
        "list_log_records_page",
        mocker.AsyncMock(return_value=factories.page()),
    )


async def test_list_logs_returns_an_empty_page(client, list_page):
    response = await client.get(URL)

    assert response.status_code == 200
    assert response.json() == {"items": [], "next_token": None, "total_count": 0}
    list_page.assert_awaited_once_with(
        material_id=None,
        from_date=None,
        to_date=None,
        params=schemas.ListReadingLogsParams(),
    )


async def test_list_logs_serializes_the_page(client, list_page):
    list_page.return_value = pagination.Page(
        items=[factories.log_record()], next_token="next", total_count=2
    )

    response = await client.get(URL)

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "log_id": str(factories.LOG_ID),
                "material_id": str(factories.MATERIAL_ID),
                "count": 90,
                "date": "2026-01-15",
                "reread_id": None,
            },
        ],
        "next_token": "next",
        "total_count": 2,
    }


async def test_list_logs_marks_a_record_of_a_reread(client, list_page):
    record = factories.log_record(reread_id=factories.REREAD_ID)
    list_page.return_value = pagination.Page(items=[record], next_token=None, total_count=1)

    response = await client.get(URL)

    assert response.json()["items"][0]["reread_id"] == str(factories.REREAD_ID)


async def test_list_logs_passes_filter_and_page_params(client, list_page):
    response = await client.get(
        URL,
        params={
            "material_id": str(factories.MATERIAL_ID),
            "from_date": "2026-01-10",
            "to_date": "2026-01-15",
            "page_size": 100,
            "order": "desc",
            "next_token": "t",
        },
    )

    assert response.status_code == 200
    list_page.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        from_date=datetime.date(2026, 1, 10),
        to_date=datetime.date(2026, 1, 15),
        params=schemas.ListReadingLogsParams(
            material_id=factories.MATERIAL_ID,
            from_date=datetime.date(2026, 1, 10),
            to_date=datetime.date(2026, 1, 15),
            page_size=100,
            order=pagination.Order.DESC,
            next_token="t",
        ),
    )


@pytest.mark.parametrize(
    "params",
    [
        {"page_size": 0},
        {"page_size": 101},
        {"next_token": "a" * (pagination.MAX_TOKEN_LENGTH + 1)},
        {"material_id": "bad"},
        {"from_date": "2026-13-01"},
        {"to_date": "yesterday"},
    ],
    ids=[
        "page-size-zero",
        "page-size-over-max",
        "token-too-long",
        "bad-uuid",
        "bad-from-date",
        "bad-to-date",
    ],
)
async def test_list_logs_rejects_invalid_query(client, list_page, params):
    response = await client.get(URL, params=params)

    assert response.status_code == 422
    list_page.assert_not_awaited()


async def test_list_logs_accepts_a_one_day_range(client, list_page):
    response = await client.get(
        URL, params={"from_date": "2026-01-15", "to_date": "2026-01-15"}
    )

    assert response.status_code == 200
    list_page.assert_awaited_once()


async def test_list_logs_rejects_a_reversed_date_range(client, list_page):
    response = await client.get(
        URL, params={"from_date": "2026-01-16", "to_date": "2026-01-15"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "from_date is after to_date"}
    list_page.assert_not_awaited()


async def test_list_logs_maps_invalid_token_to_400(client, list_page):
    list_page.side_effect = database.InvalidNextTokenException("Invalid nextToken")

    response = await client.get(URL, params={"next_token": "garbage"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid nextToken"}


@pytest.fixture(autouse=True)
def today(dependency_overrides):
    dependency_overrides[database.utc_today] = lambda: factories.TODAY
    return factories.TODAY


@pytest.fixture
def log_db(mocker):
    return {
        "open_reread": mocker.patch.object(
            materials_db, "get_open_reread", mocker.AsyncMock(return_value=None)
        ),
        "insert_reread": mocker.patch.object(
            reading_log_db,
            "insert_reread_record",
            mocker.AsyncMock(return_value=factories.LOG_ID),
        ),
        "check": mocker.patch.object(
            reading_log_db, "check_record_correct", mocker.AsyncMock()
        ),
        "insert": mocker.patch.object(
            reading_log_db,
            "insert_log_record",
            mocker.AsyncMock(return_value=factories.LOG_ID),
        ),
    }


def _body(**patch) -> dict:
    return {
        "material_id": str(factories.MATERIAL_ID),
        "count": 1,
        "date": "2026-03-10",
        **patch,
    }


async def test_create_log_record_checks_then_inserts(client, log_db):
    response = await client.post(URL, json=_body())

    assert response.status_code == 201
    assert response.json() == {"log_id": str(factories.LOG_ID)}
    expected = {
        "material_id": factories.MATERIAL_ID,
        "date": datetime.date(2026, 3, 10),
        "count": 1,
    }
    log_db["check"].assert_awaited_once_with(**expected, today=factories.TODAY)
    log_db["insert"].assert_awaited_once_with(**expected)
    log_db["open_reread"].assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    log_db["insert_reread"].assert_not_awaited()


async def test_create_log_record_maps_a_failed_check_to_400(client, log_db):
    log_db["check"].side_effect = ValueError("The date even exists")

    response = await client.post(URL, json=_body())

    assert response.status_code == 400
    assert response.json() == {"detail": "The date even exists"}
    log_db["insert"].assert_not_awaited()


async def test_create_log_record_maps_a_missing_material_to_404(client, log_db):
    log_db["check"].side_effect = database.NotFoundException("Material not found")

    response = await client.post(URL, json=_body())

    assert response.status_code == 404
    assert response.json() == {"detail": "NotFoundError: Material not found"}
    log_db["insert"].assert_not_awaited()


async def test_create_log_record_maps_a_duplicate_to_409(client, log_db):
    log_db["insert"].side_effect = database.AlreadyExistsException("Record exists")

    response = await client.post(URL, json=_body())

    assert response.status_code == 409
    assert response.json() == {"detail": "AlreadyExistsError: Record exists"}


REREAD_STARTED_AT = datetime.date(2026, 3, 1)


@pytest.fixture
def reread_db(mocker, log_db):
    """A completed material of 1300 pages with an open reread of 1000 pages read."""
    log_db["open_reread"].return_value = factories.reread(started_at=REREAD_STARTED_AT)
    # the last day first, as `list_reread_records` returns them
    records = [
        factories.log_record(count=400, date=datetime.date(2026, 3, 5)),
        factories.log_record(count=600, date=datetime.date(2026, 3, 2)),
    ]
    return log_db | {
        "get_material": mocker.patch.object(
            materials_db,
            "get_material",
            mocker.AsyncMock(return_value=factories.material()),
        ),
        "records": mocker.patch.object(
            reading_log_db,
            "list_reread_records",
            mocker.AsyncMock(return_value=records),
        ),
        "has_record": mocker.patch.object(
            reading_log_db,
            "has_record",
            mocker.AsyncMock(return_value=False),
        ),
    }


async def test_record_of_an_open_reread_is_inserted_with_the_reread(client, reread_db):
    response = await client.post(URL, json=_body(count=299))

    assert response.status_code == 201
    assert response.json() == {"log_id": str(factories.LOG_ID)}
    reread_db["insert_reread"].assert_awaited_once_with(
        reread_id=factories.REREAD_ID,
        material_id=factories.MATERIAL_ID,
        date=datetime.date(2026, 3, 10),
        count=299,
        reread_completed_at=None,
    )
    reread_db["records"].assert_awaited_once_with(reread_id=factories.REREAD_ID)
    reread_db["check"].assert_not_awaited()
    reread_db["insert"].assert_not_awaited()


@pytest.mark.parametrize(
    ("date", "completed_at"),
    [
        ("2026-03-10", datetime.date(2026, 3, 10)),
        ("2026-03-03", datetime.date(2026, 3, 5)),
    ],
    ids=["the-last-day", "a-backdated-day"],
)
async def test_record_reading_the_reread_to_the_end_completes_it_on_the_last_day(
    client, reread_db, date, completed_at
):
    response = await client.post(URL, json=_body(count=300, date=date))

    assert response.status_code == 201
    insert = reread_db["insert_reread"].await_args.kwargs
    assert insert["reread_completed_at"] == completed_at


async def test_first_record_reading_the_whole_material_completes_the_reread(
    client, reread_db
):
    reread_db["records"].return_value = []

    response = await client.post(URL, json=_body(count=1300, date="2026-03-04"))

    assert response.status_code == 201
    insert = reread_db["insert_reread"].await_args.kwargs
    assert insert["reread_completed_at"] == datetime.date(2026, 3, 4)


async def test_record_on_the_reread_start_day_is_accepted(client, reread_db):
    response = await client.post(URL, json=_body(date=REREAD_STARTED_AT.isoformat()))

    assert response.status_code == 201
    reread_db["insert_reread"].assert_awaited_once()


@pytest.mark.parametrize(
    ("patch", "detail"),
    [
        ({"date": "2026-03-11"}, "Date could not be in the future"),
        (
            {"date": "2026-02-28"},
            "Date 2026-02-28 is before the reread start 2026-03-01",
        ),
        (
            {"count": 301},
            "There are more pages than the reread remains: "
            "total pages reread 1000, material pages 1300",
        ),
    ],
    ids=["future", "before-the-reread", "over-the-material"],
)
async def test_invalid_record_of_a_reread_is_rejected(client, reread_db, patch, detail):
    response = await client.post(URL, json=_body(**patch))

    assert response.status_code == 400
    assert response.json() == {"detail": detail}
    reread_db["insert_reread"].assert_not_awaited()


async def test_record_of_a_reread_on_a_day_the_material_is_logged_is_rejected(
    client, reread_db
):
    reread_db["has_record"].return_value = True

    response = await client.post(URL, json=_body())

    assert response.status_code == 400
    assert response.json() == {"detail": "Material already has a record on 2026-03-10"}
    reread_db["has_record"].assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        date=datetime.date(2026, 3, 10),
    )
    reread_db["insert_reread"].assert_not_awaited()


async def test_record_of_a_reread_logged_concurrently_on_the_day_is_409(client, reread_db):
    reread_db["insert_reread"].side_effect = database.AlreadyExistsException("Record exists")

    response = await client.post(URL, json=_body())

    assert response.status_code == 409
    assert response.json() == {"detail": "Material already has a record on 2026-03-10"}


@pytest.mark.parametrize(
    ("patch", "detail"),
    [
        ({"count": 0}, "body.count: Input should be greater than 0"),
        ({"count": -5}, "body.count: Input should be greater than 0"),
        ({"count": 1.5}, "body.count: Input should be a valid integer"),
        ({"date": "10.03.2026"}, "body.date: Input should be a valid date"),
        ({"date": "2026-02-30"}, "body.date: Input should be a valid date"),
        ({"material_id": "x"}, "body.material_id: Input should be a valid UUID"),
        ({"extra": 1}, "body.extra: Extra inputs are not permitted"),
    ],
    ids=[
        "zero",
        "negative",
        "fractional",
        "bad-format",
        "no-such-day",
        "bad-uuid",
        "extra",
    ],
)
async def test_create_log_record_rejects_invalid_body(client, log_db, patch, detail):
    response = await client.post(URL, json=_body(**patch))

    assert response.status_code == 422
    assert response.json()["detail"].startswith(detail)
    log_db["check"].assert_not_awaited()
    log_db["insert"].assert_not_awaited()


async def test_create_log_record_requires_every_field(client, log_db):
    response = await client.post(URL, json={})

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "body.material_id: Field required; "
            "body.count: Field required; "
            "body.date: Field required"
        ),
    }


@pytest.mark.parametrize(
    ("material_id", "expected"),
    [(None, None), (factories.MATERIAL_ID, str(factories.MATERIAL_ID))],
    ids=["nothing-is-read", "reading"],
)
async def test_material_reading_now(client, mocker, material_id, expected):
    mocker.patch.object(
        reading_log_db,
        "get_material_reading_now",
        mocker.AsyncMock(return_value=material_id),
    )

    response = await client.get("/api/v1/reading_logs/material-reading-now")

    assert response.status_code == 200
    assert response.json() == {"material_id": expected}
