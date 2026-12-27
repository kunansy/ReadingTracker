from uuid import UUID

import pytest

from tests.unit.api import factories
from tracker.api.v1 import notes as notes_api
from tracker.cards import db as cards_db
from tracker.common import database, manticoresearch, pagination
from tracker.common.theme import Theme
from tracker.materials import db as materials_db
from tracker.models import enums
from tracker.notes import db as notes_db, listing, schemas, search as notes_search
from tracker.common.schemas import MAX_TAG_LENGTH
from tracker.notes.schemas import MAX_SEARCH_QUERY_LENGTH


BASE = "/api/v1/notes"
NOTE_URL = f"{BASE}/{factories.NOTE_ID}"
NOT_FOUND = database.NotFoundException("Note not found")
NOT_FOUND_BODY = {"detail": "NotFoundError: Note not found"}


def _patch(mocker, name: str, **kwargs):
    return mocker.patch.object(notes_db, name, mocker.AsyncMock(**kwargs))


@pytest.fixture(autouse=True)
def cards_counts(mocker):
    return mocker.patch.object(
        cards_db, "get_notes_cards_count", mocker.AsyncMock(return_value={})
    )


@pytest.fixture
def search_db(mocker):
    return {
        "search_notes_page": mocker.patch.object(
            listing,
            "search_notes_page",
            mocker.AsyncMock(return_value=factories.page()),
        ),
        "distinct_chapters": mocker.patch.object(
            manticoresearch, "distinct_chapters", mocker.AsyncMock(return_value={})
        ),
        "respelled": mocker.patch.object(
            manticoresearch, "respelled", mocker.AsyncMock(return_value=None)
        ),
    }


async def test_search_without_filters_returns_an_empty_page(client, search_db):
    response = await client.get(f"{BASE}/search")

    assert response.status_code == 200
    assert response.json() == {
        "notes": [],
        "total_count": 0,
        "chapters": {},
        "next_token": None,
        "corrected_query": None,
    }
    search_db["search_notes_page"].assert_awaited_once_with(
        filters=manticoresearch.NotesFilter(),
        params=schemas.SearchParams(),
    )
    search_db["distinct_chapters"].assert_not_awaited()


async def test_search_serializes_notes_and_chapters(client, search_db, cards_counts):
    cards_counts.return_value = {factories.NOTE_ID: 3}
    linked = factories.hit(
        title="Заголовок",
        link_id=factories.OTHER_NOTE_ID,
        links_count=2,
        tags=["tag", "тег"],
        chapter="1.2",
    )
    plain = factories.hit(
        note_id=factories.OTHER_NOTE_ID, content="plain", tags=[], chapter="", page=0
    )
    search_db["search_notes_page"].return_value = pagination.Page(
        items=[linked, plain], next_token="next", total_count=22
    )
    search_db["distinct_chapters"].return_value = {factories.MATERIAL_ID: ["", "1.2"]}

    response = await client.get(
        f"{BASE}/search",
        params={
            "material_id": str(factories.MATERIAL_ID),
            "tags_query": "тег tag",
            "page_size": 2,
        },
    )

    assert response.status_code == 200
    key = str(factories.MATERIAL_ID)
    assert response.json() == {
        "notes": [
            {
                "note_id": str(factories.NOTE_ID),
                "material_id": key,
                "title": "Заголовок",
                "content": "Content #tag",
                "matched_words": [],
                "tags": ["tag", "тег"],
                "link_id": str(factories.OTHER_NOTE_ID),
                "chapter": "1.2",
                "chapter_int": 12,
                "page": 10,
                "links_count": 2,
                "cards_count": 3,
            },
            {
                "note_id": str(factories.OTHER_NOTE_ID),
                "material_id": key,
                "title": None,
                "content": "plain",
                "matched_words": [],
                "tags": [],
                "link_id": None,
                "chapter": "",
                "chapter_int": 0,
                "page": 0,
                "links_count": 0,
                "cards_count": 0,
            },
        ],
        "total_count": 22,
        "chapters": {key: ["", "1.2"]},
        "next_token": "next",
        "corrected_query": None,
    }
    filters = manticoresearch.NotesFilter(
        material_id=factories.MATERIAL_ID, tags=frozenset({"tag", "тег"})
    )
    search_db["search_notes_page"].assert_awaited_once_with(
        filters=filters,
        params=schemas.SearchParams(
            material_id=factories.MATERIAL_ID, tags_query="tag тег", page_size=2
        ),
    )
    search_db["distinct_chapters"].assert_awaited_once_with(filters)
    cards_counts.assert_awaited_once_with(
        note_ids=[factories.NOTE_ID, factories.OTHER_NOTE_ID]
    )


async def test_search_tells_the_query_it_searched_instead(client, search_db, mocker):
    search_db["respelled"].return_value = "мир"
    mocker.patch.object(manticoresearch, "count", mocker.AsyncMock(return_value=1))
    corrected_page = mocker.patch.object(
        listing,
        "search_corrected_notes_page",
        mocker.AsyncMock(
            return_value=factories.page([factories.hit("мир", content="Война и `мир`")])
        ),
    )

    response = await client.get(f"{BASE}/search", params={"query": "мыр"})

    assert response.status_code == 200
    body = response.json()
    assert body["corrected_query"] == "мир"
    [note] = body["notes"]
    assert (note["content"], note["matched_words"]) == ("Война и `мир`", ["мир"])
    corrected_page.assert_awaited_once_with(
        asked=manticoresearch.NotesFilter(query="мыр"),
        corrected=manticoresearch.NotesFilter(query="мир"),
        params=schemas.SearchParams(query="мыр"),
    )


async def test_search_with_query_returns_the_stored_content_and_the_matched_words(client, search_db):
    search_db["search_notes_page"].return_value = factories.page(
        [factories.hit("мир", content="Война и `мир`")]
    )

    response = await client.get(f"{BASE}/search", params={"query": "мир"})

    assert response.status_code == 200
    body = response.json()
    [note] = body["notes"]
    assert (note["content"], note["matched_words"]) == ("Война и `мир`", ["мир"])
    filters = search_db["search_notes_page"].await_args.kwargs["filters"]
    assert filters.query == "мир"
    search_db["distinct_chapters"].assert_not_awaited()


@pytest.mark.parametrize("chapter", ["1.2", ""], ids=["chapter", "no-chapter"])
async def test_search_passes_the_chapter(client, search_db, chapter):
    response = await client.get(
        f"{BASE}/search",
        params={"material_id": str(factories.MATERIAL_ID), "chapter": chapter},
    )

    assert response.status_code == 200
    search_db["search_notes_page"].assert_awaited_once_with(
        filters=manticoresearch.NotesFilter(
            material_id=factories.MATERIAL_ID, chapter=chapter
        ),
        params=schemas.SearchParams(material_id=factories.MATERIAL_ID, chapter=chapter),
    )


@pytest.mark.parametrize("chapter", ["1", ""], ids=["chapter", "no-chapter"])
async def test_search_by_chapter_needs_a_material(client, search_db, chapter):
    response = await client.get(f"{BASE}/search", params={"chapter": chapter})

    assert response.status_code == 400
    assert response.json()["detail"] == "The search by chapter needs a material"
    search_db["search_notes_page"].assert_not_awaited()


_TAGS_QUERY_OF_MAX_LENGTH = " ".join(
    f"{i}" + "a" * (MAX_TAG_LENGTH - 2) for i in range(4)
).ljust(MAX_SEARCH_QUERY_LENGTH)


@pytest.mark.parametrize("mode", ["semantic", "hybrid"])
async def test_search_by_relevance_passes_the_mode(client, mocker, search_db, mode):
    best = factories.hit(content="closest")
    build = mocker.patch.object(
        notes_api,
        "build_notes_search_result",
        mocker.AsyncMock(
            return_value=listing.NotesSearchResult(
                notes=[best], total_count=1, next_token=None, chapters={}
            ),
        ),
    )

    response = await client.get(
        f"{BASE}/search", params={"query": "по смыслу", "mode": mode, "page_size": 5}
    )

    assert response.status_code == 200
    body = response.json()
    assert [note["content"] for note in body["notes"]] == ["closest"]
    assert body["total_count"] == 1
    assert body["next_token"] is None
    build.assert_awaited_once_with(
        schemas.SearchParams(query="по смыслу", mode=mode, page_size=5)
    )


@pytest.mark.parametrize("mode", ["semantic", "hybrid"])
@pytest.mark.parametrize("params", [{}, {"query": ""}, {"query": "   "}])
async def test_search_by_relevance_needs_a_query(client, mocker, mode, params):
    build = mocker.patch.object(
        notes_api, "build_notes_search_result", mocker.AsyncMock()
    )

    response = await client.get(f"{BASE}/search", params={**params, "mode": mode})

    assert response.status_code == 400
    assert response.json() == {"detail": f"The {mode} search needs a query"}
    build.assert_not_awaited()


async def test_search_rejects_an_unknown_mode(client, search_db):
    response = await client.get(f"{BASE}/search", params={"mode": "fuzzy"})

    assert response.status_code == 422
    search_db["search_notes_page"].assert_not_awaited()


@pytest.mark.parametrize(
    ("param", "value"),
    [("query", "a" * MAX_SEARCH_QUERY_LENGTH), ("tags_query", _TAGS_QUERY_OF_MAX_LENGTH)],
    ids=["query", "tags_query"],
)
async def test_search_accepts_a_query_of_max_length(client, search_db, param, value):
    assert len(value) == MAX_SEARCH_QUERY_LENGTH

    response = await client.get(f"{BASE}/search", params={param: value})

    assert response.status_code == 200


async def test_search_rejects_a_tags_query_with_a_tag_over_the_limit(client, search_db):
    response = await client.get(
        f"{BASE}/search", params={"tags_query": "a" * (MAX_TAG_LENGTH + 1)}
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("params", "location"),
    [
        ({"query": "a" * (MAX_SEARCH_QUERY_LENGTH + 1)}, "query.query"),
        ({"tags_query": "a" * (MAX_SEARCH_QUERY_LENGTH + 1)}, "query.tags_query"),
        ({"material_id": "not-a-uuid"}, "query.material_id"),
        ({"material_id": ""}, "query.material_id"),
        ({"page_size": 0}, "query.page_size"),
        ({"page_size": 101}, "query.page_size"),
        ({"next_token": "a" * (pagination.MAX_TOKEN_LENGTH + 1)}, "query.next_token"),
    ],
    ids=[
        "query-too-long",
        "tags-query-too-long",
        "bad-uuid",
        "empty-uuid",
        "page-size-zero",
        "page-size-over-max",
        "token-too-long",
    ],
)
async def test_search_rejects_invalid_query(client, search_db, params, location):
    response = await client.get(f"{BASE}/search", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith(f"{location}: ")
    search_db["search_notes_page"].assert_not_awaited()


async def test_search_maps_invalid_token_to_400(lenient_client, search_db):
    search_db["search_notes_page"].side_effect = database.InvalidNextTokenException("Invalid nextToken")

    response = await lenient_client.get(
        f"{BASE}/search", params={"next_token": "garbage"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid nextToken"}


async def test_search_maps_a_search_engine_failure_to_500(client, search_db):
    search_db["search_notes_page"].side_effect = manticoresearch.ManticoreException(
        "down"
    )

    response = await client.get(f"{BASE}/search", params={"query": "a"})

    assert response.status_code == 500
    assert response.json() == {"detail": "Search error"}


OTHER_MATERIAL_NOTE_ID = UUID("99999999-9999-4999-8999-999999999999")


@pytest.fixture
def graph_db(mocker):
    root = factories.note(content="root")
    child = factories.note(
        note_id=factories.OTHER_NOTE_ID, link_id=root.note_id, content="child"
    )
    foreign = factories.note(
        note_id=OTHER_MATERIAL_NOTE_ID,
        material_id=factories.OTHER_MATERIAL_ID,
        link_id=root.note_id,
        content="foreign",
    )
    all_notes = [root, child, foreign]

    async def get_notes(*, material_id=None):
        return [n for n in all_notes if material_id in (None, n.material_id)]

    return {
        "get_notes": _patch(mocker, "get_notes", side_effect=get_notes),
        "get_material_titles": _patch(
            mocker,
            "get_material_titles",
            return_value={factories.MATERIAL_ID: "Война и мир"},
        ),
        "create_graphic": mocker.patch.object(
            notes_db, "create_graphic", mocker.Mock(return_value="<html>graph</html>")
        ),
    }


def _drawn_graph(graph_db):
    (graph,), kwargs = graph_db["create_graphic"].call_args
    return graph, kwargs


async def test_graph_of_all_notes(client, graph_db):
    response = await client.get(f"{BASE}/graph")

    assert response.status_code == 200
    assert response.json() == {
        "iframe_srcdoc": "<html>graph</html>",
        "titles": {str(factories.MATERIAL_ID): "Война и мир"},
        "material_id": None,
    }
    graph_db["get_notes"].assert_awaited_once_with()
    graph, kwargs = _drawn_graph(graph_db)
    assert kwargs == {"theme": Theme.light, "height": "80vh"}
    assert set(graph.nodes) == {
        str(factories.NOTE_ID),
        str(factories.OTHER_NOTE_ID),
        str(OTHER_MATERIAL_NOTE_ID),
    }
    assert set(graph.edges) == {
        (str(factories.OTHER_NOTE_ID), str(factories.NOTE_ID)),
        (str(OTHER_MATERIAL_NOTE_ID), str(factories.NOTE_ID)),
    }


async def test_graph_without_notes_is_empty(client, graph_db):
    graph_db["get_notes"].side_effect = None
    graph_db["get_notes"].return_value = []
    graph_db["get_material_titles"].return_value = {}

    response = await client.get(f"{BASE}/graph")

    assert response.status_code == 200
    assert response.json() == {
        "iframe_srcdoc": "<html>graph</html>",
        "titles": {},
        "material_id": None,
    }
    graph, _ = _drawn_graph(graph_db)
    assert len(graph.nodes) == 0


async def test_graph_of_one_material_marks_foreign_notes(client, graph_db, mocker):
    response = await client.get(
        f"{BASE}/graph", params={"material_id": str(factories.MATERIAL_ID)}
    )

    assert response.status_code == 200
    assert response.json() == {
        "iframe_srcdoc": "<html>graph</html>",
        "titles": {str(factories.MATERIAL_ID): "Война и мир"},
        "material_id": str(factories.MATERIAL_ID),
    }
    assert graph_db["get_notes"].await_args_list == [
        mocker.call(),
        mocker.call(material_id=factories.MATERIAL_ID),
    ]
    graph, kwargs = _drawn_graph(graph_db)
    assert kwargs == {"theme": Theme.light, "height": "80vh"}
    assert len(graph.nodes) == 3
    assert graph.nodes[str(OTHER_MATERIAL_NOTE_ID)]["color"] == "black"
    assert graph.nodes[str(factories.NOTE_ID)].get("color") is None


@pytest.mark.parametrize(
    ("query", "theme", "highlight"),
    [
        ({}, Theme.light, "black"),
        ({"theme": "light"}, Theme.light, "black"),
        ({"theme": "dark"}, Theme.dark, "#e6e6e6"),
    ],
    ids=["omitted", "light", "dark"],
)
async def test_graph_of_one_material_is_drawn_in_the_theme(
    client, graph_db, query, theme, highlight
):
    response = await client.get(
        f"{BASE}/graph", params={"material_id": str(factories.MATERIAL_ID)} | query
    )

    assert response.status_code == 200
    graph, kwargs = _drawn_graph(graph_db)
    assert kwargs == {"theme": theme, "height": "80vh"}
    assert graph.nodes[str(OTHER_MATERIAL_NOTE_ID)]["color"] == highlight


async def test_dark_graph_of_all_notes_is_drawn_in_the_theme(client, graph_db):
    response = await client.get(f"{BASE}/graph", params={"theme": "dark"})

    assert response.status_code == 200
    _, kwargs = _drawn_graph(graph_db)
    assert kwargs == {"theme": Theme.dark, "height": "80vh"}


@pytest.mark.parametrize("theme", ["sepia", "Dark", ""], ids=["unknown", "case", "empty"])
async def test_graph_rejects_an_unknown_theme(client, graph_db, theme):
    response = await client.get(f"{BASE}/graph", params={"theme": theme})

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.theme: ")
    graph_db["get_notes"].assert_not_awaited()
    graph_db["create_graphic"].assert_not_called()


async def test_graph_of_a_material_without_notes_is_empty(lenient_client, graph_db):
    response = await lenient_client.get(
        f"{BASE}/graph", params={"material_id": str(UUID(int=1))}
    )

    assert response.status_code == 200
    assert response.json()["material_id"] == str(UUID(int=1))


async def test_graph_rejects_bad_uuid(client, graph_db):
    response = await client.get(f"{BASE}/graph", params={"material_id": "x"})

    assert response.status_code == 422
    graph_db["get_notes"].assert_not_awaited()


@pytest.mark.parametrize("path", ["graph", "meta"])
async def test_task_group_listing_reports_a_database_failure_as_json(
    lenient_client, graph_db, mocker, path
):
    _patch(mocker, "get_sorted_tags", return_value=[])
    graph_db["get_material_titles"].side_effect = database.DatabaseException(
        "connection lost"
    )

    response = await lenient_client.get(f"{BASE}/{path}")

    assert response.status_code == 500
    assert response.text == '{"detail":"Database error"}'


@pytest.mark.parametrize(
    ("params", "material_id"),
    [({}, None), ({"material_id": str(factories.MATERIAL_ID)}, factories.MATERIAL_ID)],
    ids=["all", "one-material"],
)
async def test_meta(client, mocker, params, material_id):
    get_titles = _patch(
        mocker, "get_material_titles", return_value={factories.MATERIAL_ID: "Война и мир"}
    )
    get_tags = _patch(mocker, "get_sorted_tags", return_value=["b", "a"])
    get_types = _patch(
        mocker,
        "get_material_types",
        return_value={factories.MATERIAL_ID: enums.MaterialTypesEnum.book},
    )
    get_counts = _patch(
        mocker, "get_all_notes_count", return_value={factories.MATERIAL_ID: 22}
    )

    response = await client.get(f"{BASE}/meta", params=params)

    assert response.status_code == 200
    key = str(factories.MATERIAL_ID)
    assert response.json() == {
        "titles": {key: "Война и мир"},
        "tags": ["b", "a"],
        "material_types": {key: "book"},
        "material_notes": {key: 22},
    }
    get_titles.assert_awaited_once_with()
    get_types.assert_awaited_once_with()
    get_counts.assert_awaited_once_with()
    get_tags.assert_awaited_once_with(material_id=material_id)


@pytest.fixture
def write_db(mocker):
    return {
        "get_material": mocker.patch.object(
            materials_db,
            "get_material",
            mocker.AsyncMock(return_value=factories.material()),
        ),
        "get_link": _patch(
            mocker,
            "get_note",
            return_value=factories.note(note_id=factories.OTHER_NOTE_ID),
        ),
        "is_link_cyclic": _patch(mocker, "is_link_cyclic", return_value=False),
        "insert_note": _patch(mocker, "insert_note", return_value=factories.NOTE_ID),
        "update_note": _patch(mocker, "update_note", return_value=None),
        "index_sync": mocker.patch.object(
            notes_search, "sync_notes", mocker.AsyncMock()
        ),
    }


async def test_add_note_with_required_fields_only(client, write_db):
    response = await client.post(
        f"{BASE}/add",
        json={"material_id": str(factories.MATERIAL_ID), "content": "Заметка."},
    )

    assert response.status_code == 201
    assert response.json() == {"note_id": str(factories.NOTE_ID)}
    write_db["insert_note"].assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        link_id=None,
        title=None,
        content="Заметка.",
        chapter="",
        page=0,
        tags=[],
    )
    write_db["index_sync"].assert_awaited_once_with(factories.NOTE_ID, None)


async def test_add_note_normalizes_content_and_tags(client, write_db):
    response = await client.post(
        f"{BASE}/add",
        json={
            "material_id": str(factories.MATERIAL_ID),
            "content": 'он сказал  "да" -- и x^2 `a  b"`',
            "title": " Title ",
            "tags": ["Beta", "alpha"],
            "link_id": str(factories.OTHER_NOTE_ID),
            "chapter": "1.2",
            "page": 15,
        },
    )

    assert response.status_code == 201
    content = 'Он сказал "да" -- и x^2 `a  b"`'
    write_db["insert_note"].assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        link_id=factories.OTHER_NOTE_ID,
        title="Title",
        content=content,
        chapter="1.2",
        page=15,
        tags=["alpha", "beta"],
    )
    # the note it links to has one more link
    write_db["index_sync"].assert_awaited_once_with(
        factories.NOTE_ID, factories.OTHER_NOTE_ID
    )


@pytest.mark.parametrize(
    ("patch", "detail"),
    [
        ({"content": None}, "body.content: "),
        ({"page": -1}, "body.page: Input should be greater than or equal to 0"),
        ({"tags": ["two words"]}, "body.tags.0: String should match pattern"),
        ({"tags": "tag"}, "body.tags: Input should be a valid list"),
        ({"tags": ["a" * 129]}, "body.tags.0: String should have at most 128 characters"),
        ({"tags": [f"t{i}" for i in range(33)]}, "body.tags: Value error, at most 32 tags"),
        ({"link_id": "x"}, "body.link_id: Input should be a valid UUID"),
        ({"chapter": "c" * 300}, "body.chapter: String should have at most"),
        (
            {"note_id": str(factories.NOTE_ID)},
            "body.note_id: Extra inputs are not permitted",
        ),
    ],
    ids=[
        "null-content",
        "negative-page",
        "bad-tag",
        "tags-not-list",
        "long-tag",
        "too-many-tags",
        "bad-link",
        "long-chapter",
        "extra",
    ],
)
async def test_add_note_rejects_invalid_body(client, write_db, patch, detail):
    body = {"material_id": str(factories.MATERIAL_ID), "content": "c", **patch}

    response = await client.post(f"{BASE}/add", json=body)

    assert response.status_code == 422
    assert response.json()["detail"].startswith(detail)
    write_db["insert_note"].assert_not_awaited()


async def test_add_note_names_the_note_that_has_the_title(client, write_db):
    write_db["insert_note"].side_effect = database.AlreadyExistsException(
        "Note already exists",
        existing_id=factories.OTHER_NOTE_ID,
    )

    response = await client.post(
        f"{BASE}/add", json={"material_id": str(factories.MATERIAL_ID), "content": "c"}
    )

    assert response.status_code == 409
    assert response.json()["existing_id"] == str(factories.OTHER_NOTE_ID)
    write_db["index_sync"].assert_not_awaited()


async def test_add_note_does_not_index_a_note_that_was_not_inserted(client, write_db):
    write_db["insert_note"].side_effect = database.NotFoundException("Material not found")

    response = await client.post(
        f"{BASE}/add", json={"material_id": str(factories.MATERIAL_ID), "content": "c"}
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "NotFoundError: Material not found"}
    write_db["index_sync"].assert_not_awaited()


async def test_update_note_syncs_the_notes_it_links_and_linked_to(client, write_db):
    previous_link_id = UUID(int=77)
    write_db["get_link"].side_effect = lambda *, note_id: factories.note(
        note_id=note_id,
        link_id=previous_link_id if note_id == factories.NOTE_ID else None,
    )

    response = await client.patch(
        NOTE_URL, json=_update_body(link_id=str(factories.OTHER_NOTE_ID))
    )

    assert response.status_code == 204
    write_db["index_sync"].assert_awaited_once_with(
        factories.NOTE_ID, factories.OTHER_NOTE_ID, previous_link_id
    )


async def test_update_note_that_cannot_be_read_is_404_and_writes_nothing(
    client, write_db
):
    # a deleted note is not read either
    write_db["get_link"].side_effect = NOT_FOUND

    response = await client.patch(NOTE_URL, json=_update_body())

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    for writer in ("update_note", "index_sync"):
        write_db[writer].assert_not_awaited()


def _update_body(**patch) -> dict:
    return {
        "material_id": str(factories.MATERIAL_ID),
        "link_id": None,
        "title": None,
        "content": "Новый текст",
        **patch,
    }


async def test_update_note_with_defaults(client, write_db):
    response = await client.patch(NOTE_URL, json=_update_body())

    assert response.status_code == 204
    assert response.content == b""
    write_db["update_note"].assert_awaited_once_with(
        note_id=factories.NOTE_ID,
        material_id=factories.MATERIAL_ID,
        link_id=None,
        title=None,
        content="Новый текст",
        chapter="",
        page=0,
        tags=[],
    )
    write_db["get_link"].assert_awaited_once_with(note_id=factories.NOTE_ID)
    write_db["index_sync"].assert_awaited_once_with(factories.NOTE_ID, None, None)


async def test_update_note_with_every_field(client, write_db):
    response = await client.patch(
        NOTE_URL,
        json=_update_body(
            link_id=str(factories.OTHER_NOTE_ID),
            title="T",
            tags=["TAG"],
            chapter="",
            page=3,
        ),
    )

    assert response.status_code == 204
    write_db["update_note"].assert_awaited_once_with(
        note_id=factories.NOTE_ID,
        material_id=factories.MATERIAL_ID,
        link_id=factories.OTHER_NOTE_ID,
        title="T",
        content="Новый текст",
        chapter="",
        page=3,
        tags=["tag"],
    )


@pytest.mark.parametrize(
    "body",
    [
        {"material_id": str(factories.MATERIAL_ID), "content": "c"},
        _update_body(page=-1),
        _update_body(extra=1),
        _update_body(material_id=None),
    ],
    ids=["nullable-fields-omitted", "negative-page", "extra", "null-material"],
)
async def test_update_note_rejects_invalid_body(client, write_db, body):
    response = await client.patch(NOTE_URL, json=body)

    assert response.status_code == 422
    write_db["update_note"].assert_not_awaited()


async def test_update_note_that_is_missing_is_404_and_not_indexed(client, write_db):
    write_db["update_note"].side_effect = NOT_FOUND

    response = await client.patch(NOTE_URL, json=_update_body())

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    write_db["index_sync"].assert_not_awaited()


async def test_update_note_rejects_bad_uuid(client, write_db):
    response = await client.patch(f"{BASE}/not-a-uuid", json=_update_body())

    assert response.status_code == 422
    write_db["update_note"].assert_not_awaited()


async def test_update_note_normalizes_content_like_a_new_note(client, write_db):
    response = await client.patch(
        NOTE_URL,
        json=_update_body(content='он сказал  "да" -- и x^2 `a  b"`', tags=["B", "a"]),
    )

    assert response.status_code == 204
    content = 'Он сказал "да" -- и x^2 `a  b"`'
    assert write_db["update_note"].await_args.kwargs["content"] == content
    assert write_db["update_note"].await_args.kwargs["tags"] == ["a", "b"]


async def test_add_note_checks_the_material_and_the_linked_note(client, write_db):
    response = await client.post(
        f"{BASE}/add",
        json={
            "material_id": str(factories.MATERIAL_ID),
            "content": "c",
            "link_id": str(factories.OTHER_NOTE_ID),
        },
    )

    assert response.status_code == 201
    write_db["get_material"].assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    write_db["get_link"].assert_awaited_once_with(note_id=factories.OTHER_NOTE_ID)


async def test_add_note_without_a_link_does_not_look_one_up(client, write_db):
    response = await client.post(
        f"{BASE}/add", json={"material_id": str(factories.MATERIAL_ID), "content": "c"}
    )

    assert response.status_code == 201
    write_db["get_link"].assert_not_awaited()


@pytest.mark.parametrize("missing", ["get_material", "get_link"])
@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        (
            "POST",
            f"{BASE}/add",
            {
                "material_id": str(factories.MATERIAL_ID),
                "content": "c",
                "link_id": str(factories.OTHER_NOTE_ID),
            },
        ),
        ("PATCH", NOTE_URL, _update_body(link_id=str(factories.OTHER_NOTE_ID))),
    ],
    ids=["add", "update"],
)
async def test_write_with_a_missing_reference_is_404_and_writes_nothing(
    client, write_db, missing, method, url, body
):
    write_db[missing].side_effect = NOT_FOUND

    response = await client.request(method, url, json=body)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    for writer in ("insert_note", "update_note", "index_sync"):
        write_db[writer].assert_not_awaited()


async def test_update_note_checks_the_new_link_for_a_cycle(client, write_db):
    response = await client.patch(
        NOTE_URL, json=_update_body(link_id=str(factories.OTHER_NOTE_ID))
    )

    assert response.status_code == 204
    write_db["is_link_cyclic"].assert_awaited_once_with(
        note_id=factories.NOTE_ID, link_id=factories.OTHER_NOTE_ID
    )


async def test_update_note_without_a_link_does_not_check_for_a_cycle(client, write_db):
    response = await client.patch(NOTE_URL, json=_update_body())

    assert response.status_code == 204
    # the note itself is read, the note it links to is not
    write_db["get_link"].assert_awaited_once_with(note_id=factories.NOTE_ID)
    write_db["is_link_cyclic"].assert_not_awaited()


async def test_update_note_creating_a_cycle_is_400(client, write_db):
    write_db["is_link_cyclic"].return_value = True

    response = await client.patch(
        NOTE_URL, json=_update_body(link_id=str(factories.OTHER_NOTE_ID))
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Link would create a cycle"}
    write_db["update_note"].assert_not_awaited()
    write_db["index_sync"].assert_not_awaited()


@pytest.fixture
def autocompletion(mocker):
    return mocker.patch.object(
        manticoresearch, "autocompletion", mocker.AsyncMock(return_value=[])
    )


@pytest.mark.parametrize(
    ("params", "limit"),
    [({"query": "вой"}, 10), ({"query": "вой", "limit": 3}, 3)],
    ids=["default-limit", "explicit-limit"],
)
async def test_autocompletion_passes_query_and_limit(
    client, autocompletion, params, limit
):
    response = await client.get(f"{BASE}/autocompletion", params=params)

    assert response.status_code == 200
    assert response.json() == {"autocompletions": []}
    autocompletion.assert_awaited_once_with(query="вой", limit=limit)


@pytest.mark.parametrize("limit", [0, -1, 51, 1_000_000])
async def test_autocompletion_rejects_a_limit_out_of_bounds(client, autocompletion, limit):
    response = await client.get(
        f"{BASE}/autocompletion", params={"query": "вой", "limit": limit}
    )

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.limit: ")
    autocompletion.assert_not_awaited()


async def test_autocompletion_keeps_the_lines(client, autocompletion):
    autocompletion.return_value = ["- война\n- и мир", "plain"]

    response = await client.get(f"{BASE}/autocompletion", params={"query": "a"})

    assert response.json() == {"autocompletions": ["- война\n- и мир", "plain"]}


@pytest.mark.parametrize(
    "params", [{}, {"query": "a", "limit": "many"}], ids=["no-query", "bad-limit"]
)
async def test_autocompletion_rejects_invalid_query(client, autocompletion, params):
    response = await client.get(f"{BASE}/autocompletion", params=params)

    assert response.status_code == 422
    autocompletion.assert_not_awaited()


@pytest.mark.parametrize(
    ("params", "material_id"),
    [({}, None), ({"material_id": str(factories.MATERIAL_ID)}, factories.MATERIAL_ID)],
    ids=["all", "one-material"],
)
async def test_note_tags(client, mocker, params, material_id):
    get_tags = _patch(mocker, "get_sorted_tags", return_value=["тег", "a"])

    response = await client.get(f"{BASE}/tags", params=params)

    assert response.status_code == 200
    assert response.json() == {"tags": ["тег", "a"]}
    get_tags.assert_awaited_once_with(material_id=material_id)


@pytest.fixture
def get_note(mocker):
    return _patch(mocker, "get_note", return_value=factories.note())


async def test_possible_links_uses_the_tags_of_the_note(client, mocker, get_note):
    get_note.return_value = factories.note(tags={"a", "b"})
    candidate = factories.note(
        note_id=factories.OTHER_NOTE_ID, title="T", content="candidate", tags={"a"}
    )
    get_links = _patch(mocker, "get_possible_links", return_value=[candidate])

    response = await client.get(
        f"{BASE}/possible-links", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "note_id": str(factories.OTHER_NOTE_ID),
                "material_id": str(factories.MATERIAL_ID),
                "title": "T",
                "content": "candidate",
                "tags": ["a"],
            },
        ],
    }
    get_note.assert_awaited_once_with(note_id=factories.NOTE_ID)
    get_links.assert_awaited_once_with(
        note_tags={"a", "b"}, exclude_ids={factories.NOTE_ID}, limit=20
    )


async def test_possible_links_leave_out_the_note_it_links_to(client, mocker, get_note):
    get_note.return_value = factories.note(tags={"a"}, link_id=factories.OTHER_NOTE_ID)
    get_links = _patch(mocker, "get_possible_links", return_value=[])

    await client.get(f"{BASE}/possible-links", params={"note_id": str(factories.NOTE_ID)})

    assert get_links.await_args.kwargs["exclude_ids"] == {
        factories.NOTE_ID,
        factories.OTHER_NOTE_ID,
    }


async def test_possible_links_pass_the_limit(client, mocker, get_note):
    get_links = _patch(mocker, "get_possible_links", return_value=[])

    response = await client.get(
        f"{BASE}/possible-links", params={"note_id": str(factories.NOTE_ID), "limit": 5}
    )

    assert response.status_code == 200
    assert get_links.await_args.kwargs["limit"] == 5


@pytest.mark.parametrize("limit", [0, 51])
async def test_possible_links_refuse_a_limit_out_of_range(client, mocker, get_note, limit):
    get_links = _patch(mocker, "get_possible_links", return_value=[])

    response = await client.get(
        f"{BASE}/possible-links",
        params={"note_id": str(factories.NOTE_ID), "limit": limit},
    )

    assert response.status_code == 422
    get_links.assert_not_awaited()


async def test_possible_links_of_a_note_without_candidates(client, mocker, get_note):
    _patch(mocker, "get_possible_links", return_value=[])

    response = await client.get(
        f"{BASE}/possible-links", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.json() == {"items": []}


@pytest.fixture
def similar(mocker):
    return mocker.patch.object(
        manticoresearch, "similar", mocker.AsyncMock(return_value=[])
    )


async def test_similar_notes_are_the_closest_ones_of_the_index(client, get_note, similar):
    closest = factories.note(
        note_id=factories.OTHER_NOTE_ID,
        title="T",
        content="closest",
        tags=["a"],
        chapter="2",
        page=5,
    )
    similar.return_value = [
        manticoresearch.Note.model_validate(closest, from_attributes=True),
    ]

    response = await client.get(
        f"{BASE}/similar", params={"note_id": str(factories.NOTE_ID), "limit": 3}
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "note_id": str(factories.OTHER_NOTE_ID),
                "material_id": str(factories.MATERIAL_ID),
                "title": "T",
                "content": "closest",
                "tags": ["a"],
                "chapter": "2",
                "page": 5,
            },
        ],
    }
    get_note.assert_awaited_once_with(note_id=factories.NOTE_ID)
    similar.assert_awaited_once_with(factories.NOTE_ID, limit=3, skip_ids=[])


async def test_similar_notes_leave_out_the_note_it_links_to(client, get_note, similar):
    get_note.return_value = factories.note(link_id=factories.OTHER_NOTE_ID)

    await client.get(f"{BASE}/similar", params={"note_id": str(factories.NOTE_ID)})

    similar.assert_awaited_once_with(
        factories.NOTE_ID, limit=10, skip_ids=[factories.OTHER_NOTE_ID]
    )


async def test_similar_notes_default_to_ten(client, get_note, similar):
    response = await client.get(
        f"{BASE}/similar", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.json() == {"items": []}
    similar.assert_awaited_once_with(factories.NOTE_ID, limit=10, skip_ids=[])


@pytest.mark.parametrize("limit", [0, 51, "x"])
async def test_similar_notes_reject_a_limit_out_of_range(client, get_note, similar, limit):
    response = await client.get(
        f"{BASE}/similar", params={"note_id": str(factories.NOTE_ID), "limit": limit}
    )

    assert response.status_code == 422
    similar.assert_not_awaited()


async def test_similar_notes_of_a_missing_note_are_404(client, get_note, similar):
    get_note.side_effect = NOT_FOUND

    response = await client.get(
        f"{BASE}/similar", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    similar.assert_not_awaited()


async def test_links_network_draws_the_linked_notes(client, mocker):
    get_note = _patch(mocker, "get_note", return_value=factories.note())
    root = factories.note()
    child = factories.note(note_id=factories.OTHER_NOTE_ID, link_id=root.note_id)
    unrelated = factories.note(note_id=OTHER_MATERIAL_NOTE_ID)
    get_notes = _patch(mocker, "get_notes", return_value=[root, child, unrelated])
    create_graphic = mocker.patch.object(
        notes_db, "create_graphic", mocker.Mock(return_value="<html>network</html>")
    )

    response = await client.get(
        f"{BASE}/links-network", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == "<html>network</html>"
    get_note.assert_awaited_once_with(note_id=factories.NOTE_ID)
    get_notes.assert_awaited_once_with()
    (graph,), kwargs = create_graphic.call_args
    assert kwargs == {"theme": Theme.light}
    assert graph.nodes[str(factories.NOTE_ID)]["color"] == "black"
    assert set(graph.nodes) == {str(factories.NOTE_ID), str(factories.OTHER_NOTE_ID)}
    assert set(graph.edges) == {(str(factories.OTHER_NOTE_ID), str(factories.NOTE_ID))}


@pytest.mark.parametrize(
    ("query", "theme", "highlight"),
    [
        ({}, Theme.light, "black"),
        ({"theme": "light"}, Theme.light, "black"),
        ({"theme": "dark"}, Theme.dark, "#e6e6e6"),
    ],
    ids=["omitted", "light", "dark"],
)
async def test_links_network_is_drawn_in_the_theme(client, mocker, query, theme, highlight):
    root = factories.note()
    child = factories.note(note_id=factories.OTHER_NOTE_ID, link_id=root.note_id)
    _patch(mocker, "get_note", return_value=root)
    _patch(mocker, "get_notes", return_value=[root, child])
    create_graphic = mocker.patch.object(
        notes_db, "create_graphic", mocker.Mock(return_value="<html>network</html>")
    )

    response = await client.get(
        f"{BASE}/links-network", params={"note_id": str(factories.NOTE_ID)} | query
    )

    assert response.status_code == 200
    (graph,), kwargs = create_graphic.call_args
    assert kwargs == {"theme": theme}
    assert graph.nodes[str(factories.NOTE_ID)]["color"] == highlight
    assert graph.nodes[str(factories.OTHER_NOTE_ID)].get("color") is None


@pytest.mark.parametrize("theme", ["sepia", "Dark", ""], ids=["unknown", "case", "empty"])
async def test_links_network_rejects_an_unknown_theme(client, mocker, theme):
    get_note = _patch(mocker, "get_note", return_value=factories.note())
    create_graphic = mocker.patch.object(notes_db, "create_graphic", mocker.Mock())

    response = await client.get(
        f"{BASE}/links-network",
        params={"note_id": str(factories.NOTE_ID), "theme": theme},
    )

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.theme: ")
    get_note.assert_not_awaited()
    create_graphic.assert_not_called()


async def test_links_network_of_a_missing_note_is_404(lenient_client, mocker):
    _patch(mocker, "get_note", side_effect=NOT_FOUND)
    get_notes = _patch(mocker, "get_notes", return_value=[factories.note()])

    response = await lenient_client.get(
        f"{BASE}/links-network", params={"note_id": str(factories.OTHER_NOTE_ID)}
    )

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    get_notes.assert_not_awaited()


def _info(note_id: UUID) -> str:
    return (
        f"ID: {note_id}\nNumber: 7\nMaterial ID: {factories.MATERIAL_ID}\n\nContent #tag"
    )


@pytest.fixture
def links_from_page(mocker):
    return _patch(mocker, "get_links_from_page", return_value=factories.page())


async def test_links_of_a_note_without_any(client, get_note, links_from_page):
    response = await client.get(
        f"{BASE}/links", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.status_code == 200
    assert response.json() == {
        "link_to": None,
        "links_from": [],
        "next_token": None,
        "total_count": 0,
    }
    get_note.assert_awaited_once_with(note_id=factories.NOTE_ID)
    links_from_page.assert_awaited_once_with(
        note_id=factories.NOTE_ID,
        params=schemas.GetNoteLinksParams(note_id=factories.NOTE_ID),
    )


async def test_links_of_a_linked_note(client, mocker, get_note, links_from_page):
    target = factories.note(note_id=factories.OTHER_NOTE_ID)
    source = factories.note(note_id=OTHER_MATERIAL_NOTE_ID, link_id=factories.NOTE_ID)
    notes = {
        factories.NOTE_ID: factories.note(link_id=target.note_id),
        target.note_id: target,
    }
    get_note.side_effect = lambda *, note_id: notes[note_id]
    links_from_page.return_value = pagination.Page(
        items=[source], next_token="next", total_count=4
    )

    response = await client.get(
        f"{BASE}/links",
        params={"note_id": str(factories.NOTE_ID), "page_size": 1, "order": "desc"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "link_to": {
            "note_id": str(factories.OTHER_NOTE_ID),
            "info": _info(factories.OTHER_NOTE_ID),
        },
        "links_from": [
            {
                "note_id": str(OTHER_MATERIAL_NOTE_ID),
                "info": _info(OTHER_MATERIAL_NOTE_ID),
            },
        ],
        "next_token": "next",
        "total_count": 4,
    }
    assert get_note.await_args_list == [
        mocker.call(note_id=factories.NOTE_ID),
        mocker.call(note_id=factories.OTHER_NOTE_ID),
    ]
    links_from_page.assert_awaited_once_with(
        note_id=factories.NOTE_ID,
        params=schemas.GetNoteLinksParams(
            note_id=factories.NOTE_ID, page_size=1, order=pagination.Order.DESC
        ),
    )


async def test_links_of_a_note_linked_to_a_missing_note_is_404(
    lenient_client, get_note, links_from_page
):
    def find(*, note_id):
        if note_id == factories.NOTE_ID:
            return factories.note(link_id=factories.OTHER_NOTE_ID)
        raise NOT_FOUND

    get_note.side_effect = find

    response = await lenient_client.get(
        f"{BASE}/links", params={"note_id": str(factories.NOTE_ID)}
    )

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY


async def test_links_maps_invalid_token_to_400(lenient_client, get_note, links_from_page):
    links_from_page.side_effect = database.InvalidNextTokenException("Invalid nextToken")

    response = await lenient_client.get(
        f"{BASE}/links",
        params={"note_id": str(factories.NOTE_ID), "next_token": "garbage"},
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    "path",
    [
        f"{BASE}/links?note_id={factories.NOTE_ID}",
        f"{BASE}/possible-links?note_id={factories.NOTE_ID}",
    ],
    ids=["links", "possible-links"],
)
async def test_reads_of_a_missing_note_are_404(
    client, mocker, get_note, links_from_page, path
):
    get_note.side_effect = NOT_FOUND
    get_links = _patch(mocker, "get_possible_links", return_value=[])

    response = await client.get(path)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    links_from_page.assert_not_awaited()
    get_links.assert_not_awaited()


@pytest.mark.parametrize("path", ["links", "possible-links", "links-network", "similar"])
@pytest.mark.parametrize("params", [{}, {"note_id": "x"}], ids=["missing", "bad-uuid"])
async def test_link_reads_require_a_valid_note_id(client, get_note, path, params):
    response = await client.get(f"{BASE}/{path}", params=params)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("query.note_id: ")
    get_note.assert_not_awaited()


@pytest.fixture
def cards_count(mocker):
    return mocker.patch.object(
        cards_db, "get_cards_count", mocker.AsyncMock(return_value=0)
    )


@pytest.mark.parametrize("is_deleted", [False, True], ids=["live", "deleted"])
async def test_get_note(client, mocker, cards_count, is_deleted):
    get_note = _patch(
        mocker,
        "get_note_or_deleted",
        return_value=factories.note(
            title="Заголовок", link_id=factories.OTHER_NOTE_ID, is_deleted=is_deleted
        ),
    )
    cards_count.return_value = 2

    response = await client.get(NOTE_URL)

    assert response.status_code == 200
    assert response.json() == {
        "note": factories.note_json(
            title="Заголовок",
            link_id=str(factories.OTHER_NOTE_ID),
            is_deleted=is_deleted,
            cards_count=2,
        ),
    }
    get_note.assert_awaited_once_with(note_id=factories.NOTE_ID)
    cards_count.assert_awaited_once_with(note_id=factories.NOTE_ID)


async def test_get_note_that_does_not_exist_is_404(client, mocker, cards_count):
    _patch(mocker, "get_note_or_deleted", side_effect=NOT_FOUND)

    response = await client.get(NOTE_URL)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY


async def test_get_note_rejects_bad_uuid(client, mocker):
    get_note = _patch(mocker, "get_note_or_deleted")

    response = await client.get(f"{BASE}/not-a-uuid")

    assert response.status_code == 422
    get_note.assert_not_awaited()


@pytest.mark.parametrize(
    ("method", "suffix", "db_function"),
    [("DELETE", "", "delete_note"), ("POST", "/restore", "restore_note")],
    ids=["delete", "restore"],
)
class TestDeleteAndRestore:
    @pytest.fixture(autouse=True)
    def _not_linked(self, mocker):
        return _patch(mocker, "count_links_to", return_value=0)

    @pytest.fixture(autouse=True)
    def index_sync(self, mocker):
        return mocker.patch.object(notes_search, "sync_notes", mocker.AsyncMock())

    async def test_runs_the_action_and_syncs_the_index(
        self, client, mocker, index_sync, method, suffix, db_function
    ):
        run = _patch(mocker, db_function, return_value=factories.note())

        response = await client.request(method, f"{NOTE_URL}{suffix}")

        assert response.status_code == 204
        assert response.content == b""
        run.assert_awaited_once_with(note_id=factories.NOTE_ID)
        index_sync.assert_awaited_once_with(factories.NOTE_ID, None)

    async def test_syncs_the_note_it_links_to(
        self, client, mocker, index_sync, method, suffix, db_function
    ):
        changed = factories.note(link_id=factories.OTHER_NOTE_ID)
        _patch(mocker, db_function, return_value=changed)

        response = await client.request(method, f"{NOTE_URL}{suffix}")

        assert response.status_code == 204
        index_sync.assert_awaited_once_with(factories.NOTE_ID, factories.OTHER_NOTE_ID)

    async def test_missing_note_is_404_and_not_indexed(
        self, client, mocker, index_sync, method, suffix, db_function
    ):
        _patch(mocker, db_function, side_effect=NOT_FOUND)

        response = await client.request(method, f"{NOTE_URL}{suffix}")

        assert response.status_code == 404
        assert response.json() == NOT_FOUND_BODY
        index_sync.assert_not_awaited()

    async def test_rejects_bad_uuid(self, client, mocker, method, suffix, db_function):
        run = _patch(mocker, db_function, return_value=None)

        response = await client.request(method, f"{BASE}/1{suffix}")

        assert response.status_code == 422
        run.assert_not_awaited()


async def test_delete_of_a_linked_note_is_409(client, mocker):
    count_links_to = _patch(mocker, "count_links_to", return_value=2)
    delete = _patch(mocker, "delete_note", return_value=None)
    index_sync = mocker.patch.object(notes_search, "sync_notes", mocker.AsyncMock())

    response = await client.delete(NOTE_URL)

    assert response.status_code == 409
    assert response.json() == {"detail": "Note is linked from 2 notes"}
    count_links_to.assert_awaited_once_with(note_id=factories.NOTE_ID)
    delete.assert_not_awaited()
    index_sync.assert_not_awaited()


async def test_deleted_note_is_readable_and_can_be_restored(client, mocker, cards_count):
    state = {"is_deleted": False}

    async def get(*, note_id):
        return factories.note(note_id=note_id, **state)

    async def set_deleted(*, note_id, is_deleted):
        state["is_deleted"] = is_deleted
        return factories.note(note_id=note_id, is_deleted=is_deleted)

    mocker.patch.object(notes_db, "get_note_or_deleted", get)
    mocker.patch.object(notes_db, "_del_or_restore", set_deleted)
    mocker.patch.object(notes_search, "sync_notes", mocker.AsyncMock())
    _patch(mocker, "count_links_to", return_value=0)

    async def is_deleted() -> bool:
        response = await client.get(NOTE_URL)
        assert response.status_code == 200
        return response.json()["note"]["is_deleted"]

    assert not await is_deleted()
    assert (await client.delete(NOTE_URL)).status_code == 204
    assert await is_deleted()
    assert (await client.post(f"{NOTE_URL}/restore")).status_code == 204
    assert not await is_deleted()
