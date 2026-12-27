"""A query parameter nobody declares is refused: a misspelled one is not ignored."""

import pytest

from tests.unit.api import factories


API = "/api/v1"
MATERIAL = {"material_id": str(factories.MATERIAL_ID)}
NOTE = {"note_id": str(factories.NOTE_ID)}
SPAN = {"last_days": 7}

# The routes that take a model of query parameters, with the required ones.
QUERY_MODEL_ROUTES = {
    f"{API}/cards/": {},
    f"{API}/materials/completed": {},
    f"{API}/materials/queue": {},
    f"{API}/materials/reading": {},
    f"{API}/materials/repeat": {},
    f"{API}/materials/rereading": {},
    f"{API}/notes/links": NOTE,
    f"{API}/notes/search": {},
    f"{API}/reading_logs/": {},
    f"{API}/system/analytics/knowledge-growth": SPAN,
    f"{API}/system/analytics/note-density": {},
    f"{API}/system/analytics/reading-progress": {**MATERIAL, **SPAN},
    f"{API}/system/analytics/total-read": SPAN,
    f"{API}/system/analytics/trend": {"kind": "reading", **SPAN},
}


@pytest.mark.parametrize(("path", "required"), QUERY_MODEL_ROUTES.items())
async def test_an_unknown_query_parameter_is_refused(client, path, required):
    response = await client.get(path, params={**required, "page_sise": 5})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "query.page_sise: Extra inputs are not permitted"
    }
