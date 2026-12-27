import datetime
import logging
from types import SimpleNamespace

import aiohttp
import pytest
from fastapi import HTTPException

from tests.unit.api import factories
from tracker.api.v1 import materials as materials_api
from tracker.common import database, pagination
from tracker.materials import db as materials_db, schemas
from tracker.models import enums
from tracker.reading_log import db as reading_log_db


BASE = "/api/v1/materials"
MATERIAL_URL = f"{BASE}/{factories.MATERIAL_ID}"
NOT_FOUND = database.NotFoundException("Material not found")
NOT_FOUND_BODY = {"detail": "NotFoundError: Material not found"}


def _patch(mocker, name: str, **kwargs):
    return mocker.patch.object(materials_db, name, mocker.AsyncMock(**kwargs))


NO_QUEUE_FILTERS = {
    "material_type": None,
    "tags": set(),
    "title_query": None,
    "author": None,
}
NO_COMPLETED_FILTERS = {**NO_QUEUE_FILTERS, "is_outlined": None}
NO_COMPLETED = materials_db.MaterialsPage(items=[], next_token=None, total_count=0)


@pytest.fixture
def queue_page(mocker):
    return _patch(
        mocker,
        "get_queue_page",
        return_value=materials_db.MaterialsPage(items=[], next_token=None, total_count=0),
    )


@pytest.fixture
def today(dependency_overrides):
    dependency_overrides[database.utc_today] = lambda: factories.TODAY
    return factories.TODAY


async def test_queue_is_listed_without_filters(client, queue_page, today):
    response = await client.get(f"{BASE}/queue")

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "next_token": None,
        "total_count": 0,
        "title_match": None,
    }
    queue_page.assert_awaited_once_with(
        **NO_QUEUE_FILTERS, today=today, params=schemas.MaterialSearchParams()
    )


async def test_queue_serializes_the_expectations(client, queue_page, today):
    expected = materials_db.QueueItem(
        **factories.material(link="https://example.com/book").model_dump(),
        expected_mean=2,
        expected_duration=22,
        expected_completion_date=datetime.date(2026, 4, 1),
    )
    unknown = materials_db.QueueItem(**factories.material().model_dump())
    queue_page.return_value = materials_db.MaterialsPage(
        items=[expected, unknown], next_token="next", total_count=9
    )

    response = await client.get(f"{BASE}/queue")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                **factories.material_json(link="https://example.com/book"),
                "expected_mean": 2,
                "expected_duration": 22,
                "expected_completion_date": "2026-04-01",
            },
            {
                **factories.material_json(),
                "expected_mean": None,
                "expected_duration": None,
                "expected_completion_date": None,
            },
        ],
        "next_token": "next",
        "total_count": 9,
        "title_match": None,
    }


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"material_type": "lecture"}, {"material_type": enums.MaterialTypesEnum.lecture}),
        ({"tags_query": "b a"}, {"tags": {"a", "b"}}),
        ({"title_query": " память "}, {"title_query": "память"}),
        ({"author": " Кандель "}, {"author": "Кандель"}),
    ],
    ids=["type", "tags", "title", "author"],
)
async def test_queue_passes_the_filters(client, queue_page, today, params, expected):
    response = await client.get(f"{BASE}/queue", params={**params, "page_size": 2})

    assert response.status_code == 200
    queue_page.assert_awaited_once_with(
        **{**NO_QUEUE_FILTERS, **expected},
        today=today,
        params=schemas.MaterialSearchParams(**params, page_size=2),
    )


@pytest.mark.parametrize("title_match", list(enums.TitleMatch))
@pytest.mark.parametrize(
    ("path", "db_function"),
    [("queue", "get_queue_page"), ("completed", "get_completed_page")],
)
async def test_search_reports_how_the_titles_match(
    client, mocker, path, db_function, title_match
):
    page = materials_db.MaterialsPage(
        items=[], next_token=None, total_count=0, title_match=title_match
    )
    _patch(mocker, db_function, return_value=page)

    response = await client.get(f"{BASE}/{path}", params={"title_query": "память"})

    assert response.status_code == 200
    assert response.json()["title_match"] == title_match.value


async def test_queue_takes_empty_form_values_for_no_filters(client, queue_page, today):
    response = await client.get(
        f"{BASE}/queue",
        params={"material_type": "", "tags_query": " ", "title_query": " ", "author": ""},
    )

    assert response.status_code == 200
    queue_page.assert_awaited_once_with(
        **NO_QUEUE_FILTERS, today=today, params=schemas.MaterialSearchParams()
    )


@pytest.mark.parametrize(
    "params",
    [
        {"page_size": 0},
        {"page_size": 101},
        {"next_token": "a" * (pagination.MAX_TOKEN_LENGTH + 1)},
        {"material_type": "podcast"},
        {"title_query": "a" * 101},
        {"author": "a\x00b"},
    ],
    ids=[
        "page-size-zero",
        "page-size-over-max",
        "token-too-long",
        "unknown-type",
        "title-too-long",
        "author-zero-byte",
    ],
)
async def test_queue_rejects_invalid_query(
    client, queue_page, today, params
):
    response = await client.get(f"{BASE}/queue", params=params)

    assert response.status_code == 422
    queue_page.assert_not_awaited()


async def test_queue_maps_invalid_token_to_400(
    lenient_client, queue_page, today
):
    queue_page.side_effect = database.InvalidNextTokenException("Invalid nextToken")

    response = await lenient_client.get(f"{BASE}/queue", params={"next_token": "garbage"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid nextToken"}


COMPLETED_DATES = {
    "started_at": datetime.datetime(2026, 1, 10, tzinfo=datetime.UTC),
    "completed_at": datetime.datetime(2026, 1, 30, tzinfo=datetime.UTC),
}
COMPLETED_DATES_JSON = {
    "started_at": "2026-01-10T00:00:00Z",
    "completed_at": "2026-01-30T00:00:00Z",
}


async def test_completed_serializes_the_page_without_statistics(client, mocker):
    _patch(
        mocker,
        "get_completed_page",
        return_value=materials_db.MaterialsPage(
            items=[factories.material(**COMPLETED_DATES)], next_token="next", total_count=2
        ),
    )

    response = await client.get(f"{BASE}/completed")

    assert response.status_code == 200
    assert response.json() == {
        "items": [factories.material_json(**COMPLETED_DATES_JSON)],
        "next_token": "next",
        "total_count": 2,
        "title_match": None,
    }


async def test_reading_serializes_the_page_without_statistics(client, mocker):
    started_at = datetime.datetime(2026, 1, 10, tzinfo=datetime.UTC)
    item = factories.material(started_at=started_at)
    _patch(
        mocker,
        "get_reading_page",
        return_value=pagination.Page(items=[item], next_token="next", total_count=2),
    )

    response = await client.get(f"{BASE}/reading")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            factories.material_json(started_at="2026-01-10T00:00:00Z")
        ],
        "next_token": "next",
        "total_count": 2,
    }


async def test_reading_progress_serializes_every_material(client, mocker):
    known = materials_db.ReadingProgress(
        material_id=factories.MATERIAL_ID,
        percent_completed=46.43,
        remaining_pages=90,
        remaining_days=3,
    )
    unknown = known.model_copy(update={"remaining_days": None})
    _patch(mocker, "list_reading_progress", return_value=[known, unknown])

    response = await client.get(f"{BASE}/reading/progress")

    expected = {
        "material_id": str(factories.MATERIAL_ID),
        "percent_completed": 46.43,
        "remaining_pages": 90,
        "remaining_days": 3,
    }
    assert response.status_code == 200
    assert response.json() == {"items": [expected, expected | {"remaining_days": None}]}


@pytest.mark.parametrize(
    ("statistics", "expected"),
    [
        (
            {
                "remaining_pages": 90,
                "remaining_days": 3,
                "would_be_completed": datetime.date(2026, 2, 1),
            },
            {
                "remaining_pages": 90,
                "remaining_days": 3,
                "would_be_completed": "2026-02-01",
            },
        ),
        (
            {"completed_at": datetime.date(2026, 1, 30)},
            {"completed_at": "2026-01-30"},
        ),
    ],
    ids=["reading", "completed"],
)
async def test_analytics_serializes_the_statistics(
    client, mocker, today, statistics, expected
):
    get_statistics = _patch(
        mocker,
        "get_material_statistics",
        return_value=factories.material_statistics(**statistics),
    )

    response = await client.get(f"{BASE}/{factories.MATERIAL_ID}/analytics")

    assert response.status_code == 200
    assert response.json() == {
        "statistics": factories.material_statistics_json(**expected),
    }
    get_statistics.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        today=today,
    )


async def test_analytics_of_a_material_not_started_is_404(client, mocker):
    _patch(mocker, "get_material_statistics", side_effect=NOT_FOUND)

    response = await client.get(f"{BASE}/{factories.MATERIAL_ID}/analytics")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY


async def test_analytics_rejects_a_malformed_id(client, mocker):
    get_statistics = _patch(mocker, "get_material_statistics")

    response = await client.get(f"{BASE}/not-an-id/analytics")

    assert response.status_code == 422
    get_statistics.assert_not_awaited()


async def test_reading_passes_page_params(client, mocker):
    get_page = _patch(mocker, "get_reading_page", return_value=factories.page())

    response = await client.get(
        f"{BASE}/reading", params={"page_size": 1, "order": "desc"}
    )

    assert response.status_code == 200
    assert response.json() == {"items": [], "next_token": None, "total_count": 0}
    get_page.assert_awaited_once_with(
        params=pagination.PageParams(page_size=1, order=pagination.Order.DESC)
    )


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, {}),
        (
            {
                "material_type": "book",
                "is_outlined": "true",
                "tags_query": "a b",
                "title_query": " Война  и мир ",
                "author": " Толстой ",
            },
            {
                "material_type": enums.MaterialTypesEnum.book,
                "is_outlined": True,
                "tags": {"a", "b"},
                "title_query": "Война  и мир",
                "author": "Толстой",
            },
        ),
        (
            {
                "material_type": "",
                "is_outlined": "false",
                "tags_query": "  ",
                "title_query": "  ",
                "author": "",
            },
            {"is_outlined": False},
        ),
        ({"tags_query": " тег  tag\tтег "}, {"tags": {"тег", "tag"}}),
    ],
    ids=["no-filters", "all-filters", "empty-form-values", "duplicate-cyrillic-tags"],
)
async def test_completed_passes_filters(client, mocker, params, expected):
    get_page = _patch(mocker, "get_completed_page", return_value=NO_COMPLETED)

    response = await client.get(f"{BASE}/completed", params=params)

    assert response.status_code == 200
    get_page.assert_awaited_once_with(
        **{**NO_COMPLETED_FILTERS, **expected},
        params=schemas.SearchParams(**params),
    )


@pytest.mark.parametrize(
    "params",
    [
        {"is_outlined": "maybe"},
        {"material_type": "podcast"},
        {"page_size": 0},
        {"title_query": "a" * 101},
        {"title_query": "a\x00b"},
        {"author": "a" * 101},
        {"author": "a\x00b"},
    ],
    ids=[
        "bad-bool",
        "unknown-type",
        "page-size-zero",
        "title-too-long",
        "title-zero-byte",
        "author-too-long",
        "author-zero-byte",
    ],
)
async def test_completed_rejects_invalid_query(client, mocker, params):
    get_page = _patch(mocker, "get_completed_page", return_value=NO_COMPLETED)

    response = await client.get(f"{BASE}/completed", params=params)

    assert response.status_code == 422
    get_page.assert_not_awaited()


@pytest.mark.parametrize(
    ("path", "db_function"),
    [
        ("reading", "get_reading_page"),
        ("completed", "get_completed_page"),
        ("repeat", "get_repeating_queue_page"),
    ],
)
async def test_listing_maps_invalid_token_to_400(client, mocker, path, db_function):
    _patch(
        mocker,
        db_function,
        side_effect=database.InvalidNextTokenException("Invalid nextToken"),
    )

    response = await client.get(f"{BASE}/{path}", params={"next_token": "garbage"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid nextToken"}


@pytest.mark.parametrize(
    ("params", "is_outlined"),
    [({}, False), ({"only_outlined": "true"}, True), ({"only_outlined": "0"}, False)],
    ids=["default", "true", "zero"],
)
async def test_repeat_passes_the_outlined_filter(client, mocker, params, is_outlined):
    get_page = _patch(mocker, "get_repeating_queue_page", return_value=factories.page())

    response = await client.get(f"{BASE}/repeat", params=params)

    assert response.status_code == 200
    assert response.json() == {
        "repeating_queue": [],
        "next_token": None,
        "total_count": 0,
    }
    get_page.assert_awaited_once_with(
        is_outlined=is_outlined,
        params=schemas.RepeatingQueueParams(only_outlined=is_outlined),
    )


async def test_repeat_serializes_the_page(client, mocker):
    item = materials_db.RepeatingQueue(
        material_id=factories.MATERIAL_ID,
        title="Война и мир",
        pages=1300,
        material_type=enums.MaterialTypesEnum.book,
        is_outlined=True,
        notes_count=4,
        cards_count=0,
        repeats_count=2,
        completed_at=datetime.datetime(2026, 1, 30, 10, 0),
        last_repeated_at=None,
        priority_days=-3,
        priority_months=1.5,
    )
    _patch(
        mocker,
        "get_repeating_queue_page",
        return_value=pagination.Page(items=[item], next_token=None, total_count=1),
    )

    response = await client.get(f"{BASE}/repeat")

    assert response.status_code == 200
    assert response.json() == {
        "repeating_queue": [
            {
                "material_id": str(factories.MATERIAL_ID),
                "title": "Война и мир",
                "pages": 1300,
                "material_type": "book",
                "is_outlined": True,
                "notes_count": 4,
                "cards_count": 0,
                "repeats_count": 2,
                "completed_at": "2026-01-30T10:00:00Z",
                "last_repeated_at": None,
                "priority_days": -3,
                "priority_months": 1.5,
            },
        ],
        "next_token": None,
        "total_count": 1,
    }


async def test_repeat_rejects_bad_bool(client, mocker):
    get_page = _patch(mocker, "get_repeating_queue_page", return_value=factories.page())

    response = await client.get(f"{BASE}/repeat", params={"only_outlined": "maybe"})

    assert response.status_code == 422
    get_page.assert_not_awaited()


@pytest.mark.parametrize(
    ("authors", "expected"),
    [([], []), (["Knuth", "Лев Толстой"], ["Knuth", "Лев Толстой"])],
    ids=["empty", "some"],
)
async def test_get_authors(client, mocker, authors, expected):
    get_authors = _patch(mocker, "get_authors", return_value=authors)

    response = await client.get(f"{BASE}/authors")

    assert response.status_code == 200
    assert response.json() == {"authors": expected}
    get_authors.assert_awaited_once_with()


@pytest.mark.parametrize(
    ("tags", "expected"),
    [(set(), []), ({"b", "a", "тег"}, ["a", "b", "тег"])],
    ids=["empty", "some"],
)
async def test_get_tags(client, mocker, tags, expected):
    _patch(mocker, "get_material_tags", return_value=tags)

    response = await client.get(f"{BASE}/tags")

    assert response.status_code == 200
    assert sorted(response.json()["tags"]) == expected


@pytest.mark.parametrize(
    ("path", "db_function"),
    [
        ("titles", "get_titles"),
        ("read-titles", "get_read_material_titles"),
        ("reading-titles", "get_reading_material_titles"),
        ("with-cards-titles", "list_material_titles_with_cards"),
    ],
)
@pytest.mark.parametrize(
    ("titles", "expected"),
    [
        ({}, {}),
        (
            {factories.MATERIAL_ID: "Война и мир", factories.OTHER_MATERIAL_ID: ""},
            {
                str(factories.MATERIAL_ID): "Война и мир",
                str(factories.OTHER_MATERIAL_ID): "",
            },
        ),
    ],
    ids=["empty", "some"],
)
async def test_titles_listing(client, mocker, path, db_function, titles, expected):
    get_titles = _patch(mocker, db_function, return_value=titles)

    response = await client.get(f"{BASE}/{path}")

    assert response.status_code == 200
    assert response.json() == {"items": expected}
    if db_function == "get_titles":
        get_titles.assert_awaited_once_with(material_ids=None)
    else:
        get_titles.assert_awaited_once_with()


async def test_titles_listing_of_the_given_materials(client, mocker):
    get_titles = _patch(mocker, "get_titles", return_value={factories.MATERIAL_ID: "A"})

    response = await client.get(
        f"{BASE}/titles",
        params={
            "material_ids": [
                str(factories.MATERIAL_ID),
                str(factories.OTHER_MATERIAL_ID),
            ],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"items": {str(factories.MATERIAL_ID): "A"}}
    get_titles.assert_awaited_once_with(
        material_ids=[factories.MATERIAL_ID, factories.OTHER_MATERIAL_ID],
    )


@pytest.mark.parametrize(
    "material_ids",
    [["bad"], [str(factories.MATERIAL_ID)] * 51],
    ids=["bad-uuid", "over-the-limit"],
)
async def test_titles_listing_rejects_invalid_material_ids(client, mocker, material_ids):
    get_titles = _patch(mocker, "get_titles", return_value={})

    response = await client.get(f"{BASE}/titles", params={"material_ids": material_ids})

    assert response.status_code == 422
    get_titles.assert_not_awaited()


async def test_titles_listing_takes_the_limit_of_material_ids(client, mocker):
    get_titles = _patch(mocker, "get_titles", return_value={})

    response = await client.get(
        f"{BASE}/titles",
        params={"material_ids": [str(factories.MATERIAL_ID)] * 50},
    )

    assert response.status_code == 200
    get_titles.assert_awaited_once()






@pytest.fixture
def habr(mocker):
    return SimpleNamespace(
        get_html=_patch(mocker, "get_html", return_value="<html>habr</html>"),
        parse=mocker.patch.object(
            materials_db,
            "parse_habr",
            mocker.Mock(
                return_value=materials_db.HabrArticle(title="Статья", authors="author")
            ),
        ),
    )


@pytest.mark.parametrize(
    ("link", "requested"),
    [
        ("https://habr.com/ru/articles/1/", "https://habr.com/ru/articles/1/"),
        ("http://habr.ru/post/1", "https://habr.com/post/1"),
        ("https://www.habr.com/ru/articles/1/", "https://habr.com/ru/articles/1/"),
        ("https://www.habr.ru/post/1", "https://habr.com/post/1"),
        ("https://user:pass@habr.com:22/post/1?a=b", "https://habr.com/post/1"),
        ("https://habr.com//evil.com/post", "https://habr.com//evil.com/post"),
        ("https://habr.com/@evil.com", "https://habr.com/@evil.com"),
    ],
    ids=["com", "ru", "www-com", "www-ru", "port-and-user", "double-slash", "at-sign"],
)
async def test_parse_habr(client, habr, link, requested):
    response = await client.post(f"{BASE}/parse/habr", json={"link": link})

    assert response.status_code == 200
    assert response.json() == {
        "authors": "author",
        "title": "Статья",
        "type": "article",
        "link": link,
        "duration": None,
    }
    habr.get_html.assert_awaited_once_with(requested)
    habr.parse.assert_called_once_with("<html>habr</html>")


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/post",
        "https://habr.org/post",
        "https://nothabr.com/post",
        "https://habrahabr.ru/post",
        "https://127.0.0.1/habr.com",
        "https://evil.com/?u=habr.com",
        "https://habr.evil.com/post",
        "https://m.habr.com/post",
    ],
    ids=[
        "other-site",
        "other-tld",
        "suffix-match",
        "old-domain",
        "ip",
        "habr-in-query",
        "lookalike",
        "unlisted-subdomain",
    ],
)
async def test_parse_habr_rejects_a_foreign_host(client, habr, link):
    response = await client.post(f"{BASE}/parse/habr", json={"link": link})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid habr url"}
    habr.get_html.assert_not_awaited()


async def test_parse_habr_rejects_a_lookalike_host(client, habr):
    response = await client.post(
        f"{BASE}/parse/habr", json={"link": "https://habr.evil.com/post"}
    )

    assert response.status_code == 400
    habr.get_html.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"link": "not a url"},
        {"link": "ftp://habr.com/x"},
        {"link": "https://habr.com", "x": 1},
    ],
    ids=["missing", "not-url", "ftp-scheme", "extra-field"],
)
@pytest.mark.parametrize("site", ["habr", "youtube"])
async def test_parse_rejects_invalid_body(client, site, body):
    response = await client.post(f"{BASE}/parse/{site}", json=body)

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("endpoint", "detail"),
    [
        (materials_api.parse_habr, "Invalid habr url"),
        (materials_api.parse_youtube, "Invalid YouTube url"),
    ],
)
async def test_parse_rejects_a_link_without_host(endpoint, detail):
    # HttpUrl always has a host, so the guard is reachable only by a direct call
    payload = SimpleNamespace(link=SimpleNamespace(host=None))

    with pytest.raises(HTTPException) as e:
        await endpoint(payload)

    assert e.value.status_code == 400
    assert e.value.detail == detail


async def test_parse_habr_maps_an_unparsable_page_to_400(lenient_client, habr):
    habr.parse.side_effect = ValueError("Title or authors not found")

    response = await lenient_client.post(
        f"{BASE}/parse/habr", json={"link": "https://habr.com/ru/articles/1/"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Title or authors not found"}


async def test_parse_habr_download_failure_is_500_current_behaviour(lenient_client, habr):
    habr.get_html.side_effect = aiohttp.ClientConnectionError("unreachable")

    response = await lenient_client.post(
        f"{BASE}/parse/habr", json={"link": "https://habr.com/ru/articles/1/"}
    )

    assert response.status_code == 500
    habr.parse.assert_not_called()


@pytest.fixture
def youtube(mocker):
    return _patch(
        mocker,
        "parse_youtube",
        return_value=materials_db.YoutubeVideo(
            title="Лекция", authors="Channel", duration=0
        ),
    )


@pytest.mark.parametrize(
    ("link", "video_id"),
    [
        ("https://youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?t=10", "dQw4w9WgXcQ"),
        ("https://www.youtu.be/dQw4w9WgXcQ/", "dQw4w9WgXcQ"),
        ("http://youtube.com/watch?v=a-b_c", "a-b_c"),
    ],
    ids=[
        "watch",
        "www-watch-extra-param",
        "short",
        "short-with-query",
        "www-short",
        "http",
    ],
)
async def test_parse_youtube(client, youtube, link, video_id):
    response = await client.post(f"{BASE}/parse/youtube", json={"link": link})

    assert response.status_code == 200
    assert response.json() == {
        "authors": "Channel",
        "title": "Лекция",
        "type": "lecture",
        "link": f"https://youtube.com/watch?v={video_id}",
        "duration": 0,
    }
    youtube.assert_awaited_once_with(video_id)


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/watch?v=X",
        "https://youtube.ru/watch?v=X",
        "https://notyoutube.com/watch?v=X",
        "https://youtube.com.evil.com/watch?v=X",
        "https://vimeo.com/youtu.be",
    ],
    ids=["other-site", "other-tld", "suffix-match", "prefix-match", "youtube-in-path"],
)
async def test_parse_youtube_rejects_a_foreign_host(client, youtube, link):
    response = await client.post(f"{BASE}/parse/youtube", json={"link": link})

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid YouTube url"}
    youtube.assert_not_awaited()


async def test_parse_youtube_rejects_a_host_with_www_inside(client, youtube):
    response = await client.post(
        f"{BASE}/parse/youtube", json={"link": "https://youwww.tube.com/watch?v=X"}
    )

    assert response.status_code == 400
    youtube.assert_not_awaited()


async def test_parse_youtube_accepts_the_mobile_host(client, youtube):
    response = await client.post(
        f"{BASE}/parse/youtube", json={"link": "https://m.youtube.com/watch?v=X"}
    )

    assert response.status_code == 200
    youtube.assert_awaited_once_with("X")


@pytest.mark.parametrize(
    "link",
    [
        "https://www.youtube.com/watch?t=10&v=dQw4w9WgXcQ",
        "https://youtube.com/watch?list=PL1&v=dQw4w9WgXcQ",
    ],
    ids=["time-first", "playlist-first"],
)
async def test_parse_youtube_takes_the_v_parameter(client, youtube, link):
    response = await client.post(f"{BASE}/parse/youtube", json={"link": link})

    assert response.status_code == 200
    youtube.assert_awaited_once_with("dQw4w9WgXcQ")
    assert response.json()["link"] == "https://youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "link",
    [
        "https://youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/",
        "https://youtube.com/watch",
    ],
    ids=["shorts", "root", "watch-without-query"],
)
async def test_parse_youtube_link_without_query_is_a_client_error(
    lenient_client, youtube, link
):
    response = await lenient_client.post(f"{BASE}/parse/youtube", json={"link": link})

    assert response.status_code == 400


async def test_parse_youtube_short_link_without_id_looks_up_an_empty_id_current_behaviour(
    client, youtube
):
    response = await client.post(
        f"{BASE}/parse/youtube", json={"link": "https://youtu.be"}
    )

    assert response.status_code == 200
    youtube.assert_awaited_once_with("")


async def test_parse_youtube_maps_an_unknown_video_to_400(client, youtube, tracker_log):
    youtube.side_effect = ValueError("No items found")

    response = await client.post(
        f"{BASE}/parse/youtube", json={"link": "https://youtu.be/missing"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "No items found"}
    errors = tracker_log(logging.ERROR)
    assert len(errors) == 1
    assert errors[0].getMessage() == (
        "Failed to parse YouTube, link=https://youtu.be/missing, "
        "e=ValueError('No items found')"
    )


async def test_parse_youtube_api_failure_is_500_current_behaviour(
    lenient_client, youtube
):
    youtube.side_effect = aiohttp.ClientConnectionError("unreachable")

    response = await lenient_client.post(
        f"{BASE}/parse/youtube", json={"link": "https://youtu.be/X"}
    )

    assert response.status_code == 500


def _material_body(**patch) -> dict:
    return {
        "title": "Война и мир",
        "authors": "Лев Толстой",
        "pages": 1300,
        "material_type": "book",
        **patch,
    }


@pytest.fixture
def insert_material(mocker):
    return _patch(mocker, "insert_material", return_value=factories.MATERIAL_ID)


async def test_create_material_with_required_fields_only(client, insert_material):
    response = await client.post(f"{BASE}/", json=_material_body())

    assert response.status_code == 201
    assert response.json() == {"material_id": str(factories.MATERIAL_ID)}
    insert_material.assert_awaited_once_with(
        title="Война и мир",
        authors="Лев Толстой",
        pages=1300,
        material_type=enums.MaterialTypesEnum.book,
        tags=[],
        link=None,
    )


async def test_create_material_with_every_field(client, insert_material):
    response = await client.post(
        f"{BASE}/",
        json=_material_body(
            title="  Padded  ",
            pages=1,
            material_type="audiobook",
            tags=["B", "a", "b"],
            link="https://example.com/book?x=1",
        ),
    )

    assert response.status_code == 201
    insert_material.assert_awaited_once_with(
        title="Padded",
        authors="Лев Толстой",
        pages=1,
        material_type=enums.MaterialTypesEnum.audiobook,
        tags=["a", "b"],
        link="https://example.com/book?x=1",
    )


@pytest.mark.parametrize(
    ("patch", "detail"),
    [
        ({"pages": 0}, "body.pages: Input should be greater than 0"),
        ({"pages": -1}, "body.pages: Input should be greater than 0"),
        ({"material_type": "podcast"}, "body.material_type: Input should be"),
        ({"link": "not a url"}, "body.link: Input should be a valid URL"),
        ({"link": ""}, "body.link: Input should be a valid URL"),
        ({"material_id": str(factories.MATERIAL_ID)}, "body.material_id: Extra inputs"),
        ({"title": None}, "body.title: Input should be a valid string"),
        ({"tags": ["sci-fi"]}, "body.tags.0: String should match pattern"),
        ({"tags": ["a" * 129]}, "body.tags.0: String should have at most 128 characters"),
        ({"tags": [f"t{i}" for i in range(33)]}, "body.tags: Value error, at most 32 tags"),
    ],
    ids=[
        "zero-pages",
        "negative-pages",
        "unknown-type",
        "bad-link",
        "empty-link",
        "extra",
        "null-title",
        "non-word-tag",
        "long-tag",
        "too-many-tags",
    ],
)
async def test_create_material_rejects_invalid_body(
    client, insert_material, patch, detail
):
    response = await client.post(f"{BASE}/", json=_material_body(**patch))

    assert response.status_code == 422
    assert response.json()["detail"].startswith(detail)
    insert_material.assert_not_awaited()


async def test_create_material_stores_the_canonical_link(client, insert_material):
    response = await client.post(
        f"{BASE}/", json=_material_body(link="https://youtu.be/dQw4w9WgXcQ?t=10")
    )

    assert response.status_code == 201
    link = insert_material.await_args.kwargs["link"]
    assert link == "https://youtube.com/watch?v=dQw4w9WgXcQ"


async def test_create_material_maps_a_duplicate_to_409(client, insert_material):
    insert_material.side_effect = database.AlreadyExistsException("Material exists")

    response = await client.post(f"{BASE}/", json=_material_body())

    assert response.status_code == 409
    assert response.json() == {"detail": "AlreadyExistsError: Material exists"}


@pytest.fixture
def get_material(mocker):
    return _patch(mocker, "get_material", return_value=factories.material())


async def test_get_material(client, get_material):
    get_material.return_value = factories.material(
        link="https://example.com/book",
        started_at=datetime.datetime(2026, 1, 10),
        completed_at=datetime.datetime(2026, 1, 30),
    )

    response = await client.get(MATERIAL_URL)

    assert response.status_code == 200
    assert response.json() == {
        "material": factories.material_json(
            link="https://example.com/book",
            started_at="2026-01-10T00:00:00Z",
            completed_at="2026-01-30T00:00:00Z",
        ),
    }
    get_material.assert_awaited_once_with(material_id=factories.MATERIAL_ID)


async def test_get_material_that_is_missing_is_404(client, get_material):
    get_material.side_effect = NOT_FOUND

    response = await client.get(MATERIAL_URL)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY


async def test_get_material_rejects_bad_uuid(client, get_material):
    response = await client.get(f"{BASE}/not-a-uuid")

    assert response.status_code == 422
    get_material.assert_not_awaited()


@pytest.fixture
def update_material(mocker):
    return _patch(mocker, "update_material", return_value=None)


async def test_update_material(client, update_material):
    response = await client.patch(
        MATERIAL_URL,
        json=_material_body(
            material_id=str(factories.MATERIAL_ID),
            tags=["a"],
            link="https://example.com/book",
        ),
    )

    assert response.status_code == 204
    assert response.content == b""
    update_material.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        title="Война и мир",
        authors="Лев Толстой",
        pages=1300,
        material_type=enums.MaterialTypesEnum.book,
        tags=["a"],
        link="https://example.com/book",
    )


async def test_update_material_stores_the_canonical_link(client, update_material):
    response = await client.patch(
        MATERIAL_URL,
        json=_material_body(
            material_id=str(factories.MATERIAL_ID),
            link="https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
        ),
    )

    assert response.status_code == 204
    link = update_material.await_args.kwargs["link"]
    assert link == "https://youtube.com/watch?v=dQw4w9WgXcQ"


async def test_update_material_clears_optional_fields_when_omitted(
    client, update_material
):
    response = await client.patch(
        MATERIAL_URL, json=_material_body(material_id=str(factories.MATERIAL_ID))
    )

    assert response.status_code == 204
    kwargs = update_material.await_args.kwargs
    assert kwargs["tags"] == []
    assert kwargs["link"] is None


async def test_update_material_rejects_a_body_for_another_material(
    client, update_material
):
    response = await client.patch(
        MATERIAL_URL, json=_material_body(material_id=str(factories.OTHER_MATERIAL_ID))
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "material_id mismatch"}
    update_material.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        _material_body(),
        _material_body(material_id=str(factories.MATERIAL_ID), pages=0),
        _material_body(material_id=str(factories.MATERIAL_ID), extra=1),
    ],
    ids=["no-material-id", "zero-pages", "extra"],
)
async def test_update_material_rejects_invalid_body(client, update_material, body):
    response = await client.patch(MATERIAL_URL, json=body)

    assert response.status_code == 422
    update_material.assert_not_awaited()


async def test_update_material_that_is_missing_is_404(client, update_material):
    update_material.side_effect = NOT_FOUND

    response = await client.patch(
        MATERIAL_URL, json=_material_body(material_id=str(factories.MATERIAL_ID))
    )

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY


@pytest.fixture
def start(mocker, get_material, today):
    return _patch(mocker, "start_material", return_value=None)


@pytest.mark.parametrize(
    ("body", "started_at"),
    [
        ({}, None),
        ({"started_at": None}, None),
        ({"started_at": "2026-03-10"}, factories.TODAY),
        ({"started_at": "2026-03-09"}, datetime.date(2026, 3, 9)),
        ({"started_at": "1970-01-01"}, datetime.date(1970, 1, 1)),
    ],
    ids=["omitted", "null", "today", "yesterday", "long-ago"],
)
async def test_start_material(client, start, get_material, body, started_at):
    response = await client.post(f"{MATERIAL_URL}/start", json=body)

    assert response.status_code == 204
    get_material.assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    start.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID, started_at=started_at
    )


@pytest.mark.parametrize(
    "started_at", ["2026-03-11", "2100-01-01"], ids=["tomorrow", "far"]
)
async def test_start_material_rejects_a_future_date(client, start, started_at):
    response = await client.post(f"{MATERIAL_URL}/start", json={"started_at": started_at})

    assert response.status_code == 400
    assert response.json() == {"detail": "Start date must not be in the future"}
    start.assert_not_awaited()


@pytest.mark.parametrize(
    "body", [{}, {"started_at": "2100-01-01"}], ids=["no-date", "future"]
)
async def test_start_material_rejects_a_started_material(
    client, start, get_material, body
):
    get_material.return_value = factories.material(
        started_at=datetime.datetime(2026, 1, 10)
    )

    response = await client.post(f"{MATERIAL_URL}/start", json=body)

    assert response.status_code == 400
    assert response.json() == {"detail": "Material is already started"}
    start.assert_not_awaited()


async def test_start_material_that_is_missing_is_404(client, start, get_material):
    get_material.side_effect = NOT_FOUND

    response = await client.post(f"{MATERIAL_URL}/start", json={})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    start.assert_not_awaited()


async def test_start_material_maps_a_lost_race_to_409(client, start):
    start.side_effect = database.ConflictException("Material is not in the queue")

    response = await client.post(f"{MATERIAL_URL}/start", json={})

    assert response.status_code == 409
    assert response.json() == {"detail": "ConflictError: Material is not in the queue"}


@pytest.mark.parametrize(
    "request_kwargs",
    [{}, {"json": {"started_at": "soon"}}, {"json": {"started_at": None, "x": 1}}],
    ids=["no-body", "bad-date", "extra"],
)
async def test_start_material_rejects_invalid_body(client, start, request_kwargs):
    response = await client.post(f"{MATERIAL_URL}/start", **request_kwargs)

    assert response.status_code == 422
    start.assert_not_awaited()


@pytest.fixture
def complete(mocker):
    return SimpleNamespace(
        check=_patch(mocker, "is_completion_request_valid", return_value=None),
        complete=_patch(mocker, "complete_material", return_value=None),
    )


@pytest.mark.parametrize(
    ("body", "completed_at", "is_outlined"),
    [
        ({}, None, False),
        ({"completed_at": "2026-03-10"}, factories.TODAY, False),
        ({"is_outlined": True}, None, True),
        ({"completed_at": "2026-03-10", "is_outlined": False}, factories.TODAY, False),
    ],
    ids=["omitted", "explicit", "outlined", "explicit-not-outlined"],
)
async def test_complete_material_checks_then_completes(
    client, complete, body, completed_at, is_outlined
):
    response = await client.post(f"{MATERIAL_URL}/complete", json=body)

    assert response.status_code == 204
    expected = {"material_id": factories.MATERIAL_ID, "completed_at": completed_at}
    complete.check.assert_awaited_once_with(**expected)
    complete.complete.assert_awaited_once_with(**expected, is_outlined=is_outlined)


@pytest.mark.parametrize(
    "detail",
    [
        "Completion date must not be before the start date",
        "Completion date must not be in the future",
        "Reading logs not found",
        "Invalid pages count, something is unread",
        "",
    ],
)
async def test_complete_material_maps_an_invalid_request_to_400(client, complete, detail):
    complete.check.side_effect = ValueError(detail)

    response = await client.post(f"{MATERIAL_URL}/complete", json={})

    assert response.status_code == 400
    assert response.json() == {"detail": detail}
    complete.complete.assert_not_awaited()


async def test_complete_material_that_is_missing_is_404(client, complete):
    complete.check.side_effect = NOT_FOUND

    response = await client.post(f"{MATERIAL_URL}/complete", json={})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    complete.complete.assert_not_awaited()


async def test_complete_material_maps_a_lost_race_to_409(client, complete):
    complete.complete.side_effect = database.ConflictException(
        "Material is not being read"
    )

    response = await client.post(f"{MATERIAL_URL}/complete", json={})

    assert response.status_code == 409
    assert response.json() == {"detail": "ConflictError: Material is not being read"}


@pytest.mark.parametrize(
    "request_kwargs",
    [
        {},
        {"json": {"completed_at": "31.12.2026"}},
        {"json": {"started_at": "2026-01-01"}},
    ],
    ids=["no-body", "bad-date", "extra"],
)
async def test_complete_material_rejects_invalid_body(client, complete, request_kwargs):
    response = await client.post(f"{MATERIAL_URL}/complete", **request_kwargs)

    assert response.status_code == 422
    complete.check.assert_not_awaited()


@pytest.mark.parametrize(
    ("action", "db_function"),
    [("outline", "outline_material"), ("repeat", "repeat_material")],
)
class TestMaterialAction:
    @pytest.fixture(autouse=True)
    def _material_exists(self, get_material):
        return get_material

    async def test_runs_the_action(self, client, mocker, action, db_function):
        run = _patch(mocker, db_function, return_value=None)

        response = await client.post(f"{MATERIAL_URL}/{action}")

        assert response.status_code == 204
        assert response.content == b""
        run.assert_awaited_once_with(material_id=factories.MATERIAL_ID)

    @pytest.mark.parametrize(
        ("exc", "status_code", "detail"),
        [
            (NOT_FOUND, 404, "NotFoundError: Material not found"),
            (
                database.ConflictException("Material is not completed"),
                409,
                "ConflictError: Material is not completed",
            ),
        ],
        ids=["missing", "wrong-state"],
    )
    async def test_maps_database_errors(
        self, client, mocker, action, db_function, exc, status_code, detail
    ):
        _patch(mocker, db_function, side_effect=exc)

        response = await client.post(f"{MATERIAL_URL}/{action}")

        assert response.status_code == status_code
        assert response.json() == {"detail": detail}

    async def test_rejects_bad_uuid(self, client, mocker, action, db_function):
        run = _patch(mocker, db_function, return_value=None)

        response = await client.post(f"{BASE}/1/{action}")

        assert response.status_code == 422
        run.assert_not_awaited()


async def test_repeat_of_a_missing_material_is_404(client, mocker, get_material):
    get_material.side_effect = NOT_FOUND
    repeat = _patch(mocker, "repeat_material", return_value=None)

    response = await client.post(f"{MATERIAL_URL}/repeat")

    assert response.status_code == 404
    assert response.json() == {"detail": "NotFoundError: Material not found"}
    get_material.assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    repeat.assert_not_awaited()


@pytest.fixture
def first_reading_records(mocker):
    return mocker.patch.object(
        reading_log_db, "list_first_reading_records", mocker.AsyncMock(return_value=[])
    )


@pytest.fixture
def reread_records(mocker):
    return mocker.patch.object(
        reading_log_db, "list_reread_records", mocker.AsyncMock(return_value=[])
    )


@pytest.fixture
def open_reread(mocker):
    return _patch(mocker, "get_open_reread", return_value=None)


@pytest.mark.parametrize(
    ("counts", "pages_read"),
    [([], 0), ([90], 90), ([1, 0, 1299], 1300), ([700, 700], 1400)],
    ids=["no-logs", "one-day", "with-zero-day", "more-than-material-pages"],
)
async def test_completion_info_sums_the_logs_of_the_first_reading(
    client, get_material, open_reread, first_reading_records, reread_records, counts, pages_read
):
    first_reading_records.return_value = [
        factories.log_record(count=count, date=datetime.date(2026, 1, day))
        for day, count in enumerate(counts, 1)
    ]

    response = await client.get(f"{MATERIAL_URL}/completion-info")

    assert response.status_code == 200
    assert response.json() == {
        "material_pages": 1300,
        "material_type": "book",
        "pages_read": pages_read,
        "read_days": len(counts),
        "reread_id": None,
    }
    get_material.assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    first_reading_records.assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    reread_records.assert_not_awaited()


async def test_completion_info_of_an_open_reread_sums_its_logs(
    client, get_material, open_reread, first_reading_records, reread_records
):
    open_reread.return_value = factories.reread()
    reread_records.return_value = [
        factories.log_record(count=100, date=datetime.date(2026, 2, 2)),
        factories.log_record(count=50, date=datetime.date(2026, 2, 3)),
    ]

    response = await client.get(f"{MATERIAL_URL}/completion-info")

    assert response.status_code == 200
    assert response.json() == {
        "material_pages": 1300,
        "material_type": "book",
        "pages_read": 150,
        "read_days": 2,
        "reread_id": str(factories.REREAD_ID),
    }
    reread_records.assert_awaited_once_with(reread_id=factories.REREAD_ID)
    first_reading_records.assert_not_awaited()


async def test_completion_info_of_a_missing_material_is_404(
    client, get_material, open_reread, first_reading_records
):
    get_material.side_effect = NOT_FOUND

    response = await client.get(f"{MATERIAL_URL}/completion-info")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    first_reading_records.assert_not_awaited()


COMPLETED_AT = datetime.datetime(2026, 1, 30, 12, 0)


@pytest.fixture
def completed_material(get_material):
    get_material.return_value = factories.material(
        started_at=datetime.datetime(2026, 1, 10),
        completed_at=COMPLETED_AT,
    )
    return get_material


@pytest.fixture
def list_rereads(mocker):
    return _patch(mocker, "list_rereads", return_value=[])


@pytest.fixture
def start_reread(mocker):
    return _patch(mocker, "start_reread", return_value=factories.REREAD_ID)


@pytest.mark.parametrize(
    ("body", "started_at"),
    [
        ({}, factories.TODAY),
        ({"started_at": "2026-01-30"}, datetime.date(2026, 1, 30)),
        ({"started_at": "2026-03-10"}, factories.TODAY),
    ],
    ids=["today-by-default", "on-the-completion-day", "today"],
)
async def test_reread_of_a_completed_material_is_started(
    client, today, completed_material, list_rereads, start_reread, body, started_at
):
    response = await client.post(f"{MATERIAL_URL}/rereads", json=body)

    assert response.status_code == 201
    assert response.json() == {"reread_id": str(factories.REREAD_ID)}
    start_reread.assert_awaited_once_with(
        material_id=factories.MATERIAL_ID,
        started_at=started_at,
    )


async def test_reread_may_start_the_day_the_last_one_was_completed(
    client, today, completed_material, list_rereads, start_reread
):
    list_rereads.return_value = [
        factories.reread(completed_at=datetime.date(2026, 2, 10)),
        factories.reread(completed_at=datetime.date(2026, 2, 20)),
    ]

    response = await client.post(
        f"{MATERIAL_URL}/rereads", json={"started_at": "2026-02-20"}
    )

    assert response.status_code == 201


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"started_at": "2026-03-11"}, "Start date must not be in the future"),
        (
            {"started_at": "2026-01-29"},
            "Start date must not be before the material completion",
        ),
        (
            {"started_at": "2026-02-19"},
            "Start date must not be before the end of the last reread",
        ),
    ],
    ids=["future", "before-the-completion", "before-the-last-reread"],
)
async def test_reread_with_an_invalid_start_date_is_rejected(
    client, today, completed_material, list_rereads, start_reread, body, detail
):
    list_rereads.return_value = [
        factories.reread(completed_at=datetime.date(2026, 2, 20)),
    ]

    response = await client.post(f"{MATERIAL_URL}/rereads", json=body)

    assert response.status_code == 400
    assert response.json() == {"detail": detail}
    start_reread.assert_not_awaited()


@pytest.mark.parametrize(
    "material",
    [
        factories.material(),
        factories.material(started_at=datetime.datetime(2026, 1, 10)),
    ],
    ids=["queued", "reading"],
)
async def test_reread_of_a_material_that_is_not_completed_is_rejected(
    client, today, get_material, list_rereads, start_reread, material
):
    get_material.return_value = material

    response = await client.post(f"{MATERIAL_URL}/rereads", json={})

    assert response.status_code == 400
    assert response.json() == {"detail": "Material is not completed"}
    start_reread.assert_not_awaited()


async def test_reread_of_a_missing_material_is_404(
    client, today, get_material, list_rereads, start_reread
):
    get_material.side_effect = NOT_FOUND

    response = await client.post(f"{MATERIAL_URL}/rereads", json={})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    start_reread.assert_not_awaited()


async def test_reread_of_a_material_with_an_open_one_is_rejected(
    client, today, completed_material, list_rereads, start_reread
):
    list_rereads.return_value = [
        factories.reread(completed_at=datetime.date(2026, 2, 10)),
        factories.reread(started_at=datetime.date(2026, 2, 15)),
    ]

    response = await client.post(f"{MATERIAL_URL}/rereads", json={})

    assert response.status_code == 400
    assert response.json() == {"detail": "Material already has an open reread"}
    start_reread.assert_not_awaited()


async def test_reread_opened_concurrently_is_409(
    client, today, completed_material, list_rereads, start_reread
):
    start_reread.side_effect = database.AlreadyExistsException("The record already exists")

    response = await client.post(f"{MATERIAL_URL}/rereads", json={})

    assert response.status_code == 409
    assert response.json() == {"detail": "Material already has an open reread"}


@pytest.fixture
def reread_closing(mocker, get_material, open_reread, reread_records):
    """An open reread of a material of 1300 pages, read to the end."""
    open_reread.return_value = factories.reread()
    # the last day first, as `list_reread_records` returns them
    reread_records.return_value = [
        factories.log_record(count=300, date=datetime.date(2026, 2, 5)),
        factories.log_record(count=1000, date=datetime.date(2026, 2, 2)),
    ]
    return {
        "get_material": get_material,
        "open_reread": open_reread,
        "records": reread_records,
        "complete": _patch(mocker, "complete_reread", return_value=None),
        "delete": _patch(mocker, "delete_open_reread", return_value=None),
    }


@pytest.mark.parametrize(
    ("body", "completed_at"),
    [
        ({}, factories.TODAY),
        ({"completed_at": "2026-02-05"}, datetime.date(2026, 2, 5)),
    ],
    ids=["today-by-default", "on-the-last-record-day"],
)
async def test_open_reread_read_to_the_end_is_completed(
    client, today, reread_closing, body, completed_at
):
    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json=body)

    assert response.status_code == 200
    assert response.json() == {
        "is_deleted": False,
        "completed_at": completed_at.isoformat(),
    }
    reread_closing["complete"].assert_awaited_once_with(
        reread_id=factories.REREAD_ID,
        completed_at=completed_at,
    )
    reread_closing["delete"].assert_not_awaited()
    reread_closing["get_material"].assert_awaited_once_with(material_id=factories.MATERIAL_ID)
    reread_closing["records"].assert_awaited_once_with(reread_id=factories.REREAD_ID)


@pytest.mark.parametrize("last_count", [299, 301], ids=["one-page-left", "one-page-over"])
async def test_open_reread_not_read_to_the_end_is_not_completed(
    client, today, reread_closing, last_count
):
    reread_closing["records"].return_value = [
        factories.log_record(count=last_count, date=datetime.date(2026, 2, 5)),
        factories.log_record(count=1000, date=datetime.date(2026, 2, 2)),
    ]

    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json={})

    assert response.status_code == 400
    assert response.json() == {
        "detail": (
            f"Reread is not read to the end: pages reread {1000 + last_count}, "
            "material pages 1300"
        ),
    }
    reread_closing["complete"].assert_not_awaited()
    reread_closing["delete"].assert_not_awaited()


async def test_open_reread_without_records_is_deleted(client, today, reread_closing):
    reread_closing["records"].return_value = []

    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json={})

    assert response.status_code == 200
    assert response.json() == {"is_deleted": True, "completed_at": None}
    reread_closing["delete"].assert_awaited_once_with(reread_id=factories.REREAD_ID)
    reread_closing["complete"].assert_not_awaited()


async def test_reread_closed_concurrently_is_409(client, today, reread_closing):
    reread_closing["complete"].side_effect = database.ConflictException("is not open")

    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json={})

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        (
            {"completed_at": "2026-03-11"},
            "Completion date must not be in the future",
        ),
        (
            {"completed_at": "2026-02-04"},
            "Completion date must not be before the last record",
        ),
    ],
    ids=["future", "before-the-last-record"],
)
async def test_reread_with_an_invalid_completion_date_is_rejected(
    client, today, reread_closing, body, detail
):
    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json=body)

    assert response.status_code == 400
    assert response.json() == {"detail": detail}
    reread_closing["complete"].assert_not_awaited()


async def test_future_completion_date_of_a_reread_without_records_is_rejected(
    client, today, reread_closing
):
    reread_closing["records"].return_value = []

    response = await client.post(
        f"{MATERIAL_URL}/rereads/complete", json={"completed_at": "2026-03-11"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Completion date must not be in the future"}
    reread_closing["delete"].assert_not_awaited()


async def test_completion_without_an_open_reread_is_409(client, today, reread_closing):
    reread_closing["open_reread"].return_value = None

    response = await client.post(f"{MATERIAL_URL}/rereads/complete", json={})

    assert response.status_code == 409
    assert response.json() == {"detail": "Material has no open reread"}
    reread_closing["records"].assert_not_awaited()
    reread_closing["get_material"].assert_not_awaited()


async def test_rereading_materials_are_listed(client, mocker):
    item = materials_db.RereadingMaterial(
        reread_id=factories.REREAD_ID,
        material_id=factories.MATERIAL_ID,
        title="Война и мир",
        authors="Лев Толстой",
        material_type=enums.MaterialTypesEnum.book,
        pages=1300,
        started_at=datetime.date(2026, 2, 1),
        pages_read=650,
        percent_read=50.0,
    )
    get_page = _patch(
        mocker,
        "get_rereading_page",
        return_value=pagination.Page(items=[item], next_token="next", total_count=2),
    )

    response = await client.get(f"{BASE}/rereading", params={"page_size": 10})

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "reread_id": str(factories.REREAD_ID),
                "material_id": str(factories.MATERIAL_ID),
                "title": "Война и мир",
                "authors": "Лев Толстой",
                "material_type": "book",
                "pages": 1300,
                "started_at": "2026-02-01",
                "pages_read": 650,
                "percent_read": 50.0,
            },
        ],
        "next_token": "next",
        "total_count": 2,
    }
    get_page.assert_awaited_once_with(params=pagination.PageParams(page_size=10))


async def test_rereading_titles_are_listed(client, mocker):
    _patch(
        mocker,
        "get_rereading_material_titles",
        return_value={factories.MATERIAL_ID: "Война и мир"},
    )

    response = await client.get(f"{BASE}/rereading-titles")

    assert response.status_code == 200
    assert response.json() == {"items": {str(factories.MATERIAL_ID): "Война и мир"}}


def test_static_routes_are_declared_before_the_material_id_route():
    paths = [route.path for route in materials_api.router.routes]

    for static in (
        "queue",
        "reading",
        "completed",
        "repeat",
        "rereading",
        "rereading-titles",
        "authors",
        "tags",
        "titles",
    ):
        assert paths.index(f"/materials/{static}") < paths.index(
            "/materials/{material_id}"
        )


def test_requests_forbid_extra_fields():
    for model in (
        schemas.CreateMaterialRequest,
        schemas.UpdateMaterialRequest,
        schemas.StartMaterialRequest,
        schemas.CompleteMaterialRequest,
        schemas.StartRereadRequest,
        schemas.CompleteRereadRequest,
        schemas.ParseLinkRequest,
    ):
        assert model.model_config["extra"] == "forbid"
