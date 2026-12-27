"""The application against a server that `default_transaction_read_only` closes for writes."""

import asyncio
import datetime
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, NamedTuple

import asyncpg
import httpx
import pytest
import sqlalchemy.sql as sa
from fastapi.routing import APIRoute, iter_route_contexts

from tests.integration import factories, helpers
from tracker.auth import db as auth_db, passwords
from tracker.common import database, manticoresearch
from tracker.main import app
from tracker.materials import db as materials_db
from tracker.models import models
from tracker.notes import db as notes_db, search as notes_search


READ_ONLY_DETAIL = "The database is read-only for maintenance, try again in a minute"
SHOW_SETTING = "SHOW default_transaction_read_only"
RELOAD_TIMEOUT_SECONDS = 10
RELOAD_POLL_SECONDS = 0.05

USERNAME = "reader"
PASSWORD = "correct horse battery staple"
SEARCHED = "Dogs"

# The login only reads, the parsers fetch a page, the rest is the work of the backup service.
NOT_WRITES = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/materials/parse/habr"),
    ("POST", "/api/v1/materials/parse/youtube"),
    ("POST", "/api/v1/system/backup"),
    ("POST", "/api/v1/system/restore"),
}


async def _wait_for_setting(
    fetch_value: Callable[[Any], Awaitable[Any]], expected: str, query: Any = SHOW_SETTING
) -> None:
    deadline = time.monotonic() + RELOAD_TIMEOUT_SECONDS
    while await fetch_value(query) != expected:
        assert time.monotonic() < deadline, "The setting is not reloaded"
        await asyncio.sleep(RELOAD_POLL_SECONDS)


async def _set_read_only(postgres_uri: str, *, is_on: bool) -> None:
    dsn = postgres_uri.replace("+asyncpg", "")
    statement = "ALTER SYSTEM RESET default_transaction_read_only"
    expected = "off"
    if is_on:
        statement = "ALTER SYSTEM SET default_transaction_read_only = on"
        expected = "on"

    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(statement)
        await conn.execute("SELECT pg_reload_conf()")
        await _wait_for_setting(conn.fetchval, expected)
    finally:
        await conn.close()
    # The other connections reload the setting a moment later: open them anew.
    await database.engine.dispose()


@pytest.fixture
def read_only_server(postgres_uri):
    """The server is shared by the session, so the setting is reset whatever happens."""

    @asynccontextmanager
    async def _read_only() -> AsyncIterator[None]:
        try:
            await _set_read_only(postgres_uri, is_on=True)
            yield
        finally:
            await _set_read_only(postgres_uri, is_on=False)

    return _read_only


@pytest.fixture(scope="module")
def password_hash() -> str:
    return passwords.Argon2Hasher().hash(PASSWORD)


@pytest.fixture
async def client(password_hash) -> AsyncGenerator[httpx.AsyncClient]:
    await auth_db.add_user(
        username=USERNAME,
        password_hash=password_hash,
        is_read_only=False,
        created_at=datetime.datetime(2026, 1, 2, 3, 4, 5),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _login(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD}
    )
    assert response.status_code == 200


class Seed(NamedTuple):
    queued: uuid.UUID
    reading: uuid.UUID
    read_through: uuid.UUID
    completed: uuid.UUID
    rereading: uuid.UUID
    note: uuid.UUID
    linked_note: uuid.UUID
    deleted_note: uuid.UUID


@pytest.fixture
async def seed(manticore) -> Seed:
    reading = await factories.start_material(title="Reading")
    read_through = await factories.start_material(title="Read through", pages=10)
    completed = await factories.complete_material(title="Completed")
    rereading = await factories.complete_material(title="Rereading")
    await factories.insert_log(material_id=reading)
    await factories.insert_log(
        material_id=read_through, count=10, date=factories.days_ago(2)
    )
    await materials_db.start_reread(
        material_id=rereading, started_at=database.utc_today()
    )

    linked_note = await factories.insert_note(material_id=reading, tags=["animals"])
    note = await factories.insert_note(
        material_id=reading,
        content=f"{SEARCHED} run in the forest.",
        link_id=linked_note,
        tags=["animals"],
    )
    deleted_note = await factories.insert_note(material_id=reading)
    await notes_db.delete_note(note_id=deleted_note)
    await factories.insert_card(material_id=reading, note_id=note)
    await notes_search.reconcile()

    return Seed(
        queued=await factories.insert_material(title="Queued"),
        reading=reading,
        read_through=read_through,
        completed=completed,
        rereading=rereading,
        note=note,
        linked_note=linked_note,
        deleted_note=deleted_note,
    )


async def _stored_rows() -> dict[str, list[str]]:
    rows = {}
    for table in models.metadata.sorted_tables:
        found = await helpers.fetch_all(
            f"SELECT t::text FROM {table.name} t ORDER BY 1",
        )
        rows[table.name] = [row[0] for row in found]
    sequence = await helpers.fetch_all("SELECT last_value FROM notes_note_number_seq")
    rows["notes_note_number_seq"] = [str(row[0]) for row in sequence]
    return rows


async def _indexed_rows() -> list[Any]:
    async with manticoresearch._cursor() as cur:
        await cur.execute(
            f"SELECT {manticoresearch._COLUMNS_SQL} FROM notes LIMIT 1000",
        )
        return sorted(map(str, await cur.fetchall()))


def _api_routes() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
        if route.path.startswith("/api/v1/")
        for method in route.methods
    }


class Call(NamedTuple):
    method: str
    route: str
    path_id: uuid.UUID | None = None
    json: dict[str, Any] | None = None

    @property
    def url(self) -> str:
        return self.route.replace("{material_id}", str(self.path_id)).replace(
            "{note_id}", str(self.path_id)
        )


def _writes(seed: Seed) -> list[Call]:
    today = database.utc_today().isoformat()
    material = {
        "title": "Written",
        "authors": "Author",
        "pages": 10,
        "material_type": "book",
    }
    note = {
        "material_id": str(seed.reading),
        "title": "Written",
        "content": "Written.",
        "link_id": None,
    }
    materials = "/api/v1/materials"
    log = {"count": 1, "date": today}
    return [
        Call("POST", f"{materials}/", json=material),
        Call(
            "PATCH",
            f"{materials}/{{material_id}}",
            seed.queued,
            {**material, "material_id": str(seed.queued)},
        ),
        Call("POST", f"{materials}/{{material_id}}/start", seed.queued, {}),
        Call("POST", f"{materials}/{{material_id}}/complete", seed.read_through, {}),
        Call("POST", f"{materials}/{{material_id}}/outline", seed.completed),
        Call("POST", f"{materials}/{{material_id}}/repeat", seed.completed),
        Call("POST", f"{materials}/{{material_id}}/rereads", seed.completed, {}),
        Call("POST", f"{materials}/{{material_id}}/rereads/complete", seed.rereading, {}),
        Call("POST", "/api/v1/notes/add", json=note),
        Call(
            "POST", "/api/v1/notes/add", json={**note, "link_id": str(seed.linked_note)}
        ),
        Call("PATCH", "/api/v1/notes/{note_id}", seed.note, note),
        Call("DELETE", "/api/v1/notes/{note_id}", seed.note),
        Call("POST", "/api/v1/notes/{note_id}/restore", seed.deleted_note),
        Call(
            "POST",
            "/api/v1/cards/",
            json={
                "material_id": str(seed.reading),
                "note_id": str(seed.note),
                "question": "Written?",
            },
        ),
        Call(
            "POST",
            "/api/v1/reading_logs/",
            json={**log, "material_id": str(seed.reading)},
        ),
        Call(
            "POST",
            "/api/v1/reading_logs/",
            json={**log, "material_id": str(seed.rereading)},
        ),
        Call("POST", "/api/v1/system/achievements/award"),
        Call(
            "POST",
            "/api/v1/system/achievements/seen",
            json={"achievement_ids": [str(uuid.uuid4())]},
        ),
        # The last one: it would close the session of the calls above.
        Call("POST", "/api/v1/auth/logout"),
    ]


async def test_every_write_is_503_and_changes_neither_postgres_nor_manticore(
    client, seed, read_only_server
):
    writes = _writes(seed)
    assert {(call.method, call.route) for call in writes} == {
        (method, path)
        for method, path in _api_routes() - NOT_WRITES
        if method not in {"GET", "HEAD"}
    }
    await _login(client)
    stored = await _stored_rows()
    indexed = await _indexed_rows()

    async with read_only_server():
        for call in writes:
            response = await client.request(call.method, call.url, json=call.json)

            assert response.status_code == 503, (call, response.text)
            assert response.json() == {"detail": READ_ONLY_DETAIL}, call
            assert response.headers["retry-after"] == "60", call

    assert await _stored_rows() == stored
    assert await _indexed_rows() == indexed
    assert len(indexed) == 2


async def test_every_read_is_served_and_so_is_a_login(client, seed, read_only_server):
    params = {
        "/api/v1/notes/search": {"query": SEARCHED},
        "/api/v1/notes/autocompletion": {"query": SEARCHED},
        "/api/v1/notes/possible-links": {"note_id": str(seed.note)},
        "/api/v1/notes/similar": {"note_id": str(seed.note)},
        "/api/v1/notes/links-network": {"note_id": str(seed.note)},
        "/api/v1/notes/links": {"note_id": str(seed.note)},
        "/api/v1/system/analytics/trend": {"kind": "reading", "last_days": "7"},
        "/api/v1/system/analytics/reading-progress": {
            "material_id": str(seed.reading),
            "last_days": "30",
        },
        "/api/v1/system/analytics/knowledge-growth": {"last_days": "30"},
        "/api/v1/system/analytics/total-read": {"last_days": "7"},
    }
    paths = sorted(path for method, path in _api_routes() if method == "GET")
    # The index of this test keeps no vectors.
    expected = {path: 200 for path in paths} | {"/api/v1/notes/similar": 501}

    statuses = {}
    async with read_only_server():
        await _login(client)
        for path in paths:
            url = path.replace("{material_id}", str(seed.reading)).replace(
                "{note_id}", str(seed.note)
            )
            response = await client.get(url, params=params.get(path))
            statuses[path] = response.status_code
        is_ready = await database.readiness()
        found = await client.get("/api/v1/notes/search", params={"query": SEARCHED})

    assert statuses == expected
    assert is_ready is True
    assert [note["note_id"] for note in found.json()["notes"]] == [str(seed.note)]


async def test_worker_started_meanwhile_reconciles_the_search(
    seed, read_only_server, mocker
):
    note_id = await factories.insert_note(material_id=seed.reading)
    failure = mocker.spy(notes_search.logger, "exception")

    async with read_only_server():
        await notes_search.reconcile_on_start()

    failure.assert_not_called()
    assert any(str(note_id) in row for row in await _indexed_rows())


async def test_connection_opened_before_the_switch_refuses_a_write(
    seed, read_only_server
):
    insert = models.Repeats.insert().values(
        repeat_id=uuid.uuid4(),
        material_id=seed.completed,
        repeated_at=helpers.NOW,
    )

    async def write_after_the_switch():
        async with database.autocommit_connection() as conn:
            pid = await conn.scalar(sa.text("SELECT pg_backend_pid()"))
            try:
                async with read_only_server():
                    await _wait_for_setting(conn.scalar, "on", sa.text(SHOW_SETTING))
                    assert await conn.scalar(sa.text("SELECT pg_backend_pid()")) == pid
                    await conn.execute(insert)
            finally:
                # The switch disposed the pool of this connection: nothing else closes it.
                await conn.invalidate()

    with pytest.raises(database.ReadOnlyException):
        await write_after_the_switch()

    assert await factories.count_rows(models.Repeats) == 0


async def test_server_accepts_writes_again_after_a_failure(read_only_server):
    with pytest.raises(RuntimeError, match="boom"):
        async with read_only_server():
            raise RuntimeError("boom")

    await factories.insert_material()

    assert await factories.count_rows(models.Materials) == 1
