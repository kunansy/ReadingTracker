import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.unit.helpers import uid
from tracker.materials import db, schemas
from tracker.models import enums, models


def _create_payload(**overrides):
    return {
        "title": "Война и мир",
        "authors": "Толстой",
        "pages": 1300,
        "material_type": "book",
    } | overrides


def _item_payload(**overrides):
    return {
        "material_id": str(uid(1)),
        "title": "Title",
        "authors": "Author",
        "pages": 10,
        "material_type": "book",
        "tags": [],
        "added_at": "2024-03-10T12:00:00",
        "is_outlined": False,
        "started_at": None,
        "completed_at": None,
        "sort_key": "key",
    } | overrides


def _statistics_payload(**overrides):
    return {
        "material": _item_payload(),
        "started_at": "2024-03-01",
        "duration": 2,
        "lost_time": 0,
        "total": 5,
        "mean": 3,
        "notes_count": 0,
        "percent_completed": 50.0,
        "rereads_count": 0,
    } | overrides


def test_create_material_request_defaults():
    request = schemas.CreateMaterialRequest(**_create_payload())

    assert request.material_type is enums.MaterialTypesEnum.book
    assert request.tags == []
    assert request.link is None


def test_create_material_request_strips_strings():
    request = schemas.CreateMaterialRequest(
        **_create_payload(title="  Война и мир ", authors="\tТолстой\n", tags=[" B", "a", "b "]),
    )

    assert (request.title, request.authors, request.tags) == ("Война и мир", "Толстой", ["a", "b"])


@pytest.mark.parametrize(
    "tags",
    [["a-b"], ["a b"], [""], "a, b"],
    ids=["hyphen", "space", "empty", "comma-string"],
)
def test_create_material_request_rejects_invalid_tags(tags):
    with pytest.raises(ValidationError, match="tags"):
        schemas.CreateMaterialRequest(**_create_payload(tags=tags))


@pytest.mark.parametrize("pages", [1, 2**31 - 1], ids=["minimum", "large"])
def test_create_material_request_accepts_positive_pages(pages):
    assert schemas.CreateMaterialRequest(**_create_payload(pages=pages)).pages == pages


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pages", 0),
        ("pages", -1),
        ("pages", 1.5),
        ("pages", "many"),
        ("pages", None),
        ("material_type", "podcast"),
        ("material_type", ""),
        ("material_type", None),
        ("title", None),
        ("authors", None),
        ("link", "not a url"),
        ("link", "ftp://example.com/file"),
        ("link", ""),
        ("unknown_field", 1),
    ],
    ids=lambda value: f"{value!r}",
)
def test_create_material_request_rejects_invalid_field(field, value):
    with pytest.raises(ValidationError) as exc_info:
        schemas.CreateMaterialRequest(**_create_payload(**{field: value}))

    assert exc_info.value.errors()[0]["loc"] == (field,)


@pytest.mark.parametrize("field", ["title", "authors", "pages", "material_type"])
def test_create_material_request_requires_field(field):
    payload = _create_payload()
    del payload[field]

    with pytest.raises(ValidationError) as exc_info:
        schemas.CreateMaterialRequest(**payload)

    assert [(e["loc"], e["type"]) for e in exc_info.value.errors()] == [((field,), "missing")]


def test_update_material_request_requires_material_id():
    model = schemas.UpdateMaterialRequest
    with pytest.raises(ValidationError) as exc_info:
        model(**_create_payload())

    assert exc_info.value.errors()[0]["loc"] == ("material_id",)

    with pytest.raises(ValidationError):
        model(**_create_payload(material_id="not-a-uuid"))

    assert model(**_create_payload(material_id=str(uid(3)))).material_id == uid(3)


def test_update_material_request_inherits_create_limits():
    with pytest.raises(ValidationError):
        schemas.UpdateMaterialRequest(**_create_payload(material_id=str(uid(3)), pages=0))


@pytest.mark.parametrize(
    ("tags_query", "expected"),
    [
        (None, set()),
        ("", set()),
        ("   ", set()),
        ("python", {"python"}),
        ("python sql", {"python", "sql"}),
        ("  python \t sql\npython ", {"python", "sql"}),
        ("Python python", {"python"}),
        ("ЯДРО Linux", {"ядро", "linux"}),
        ("#a #B", {"a", "b"}),
    ],
    ids=[
        "none",
        "empty",
        "blank",
        "single",
        "two",
        "any-whitespace-and-duplicates",
        "lowered-and-deduplicated",
        "cyrillic",
        "hash-is-dropped",
    ],
)
def test_requested_tags(tags_query, expected):
    assert schemas.SearchParams(tags_query=tags_query).requested_tags() == expected


@pytest.mark.parametrize("tags_query", ["a,b", "a-b"], ids=["comma", "hyphen"])
def test_tags_query_with_a_non_word_tag_is_rejected(tags_query):
    with pytest.raises(ValidationError, match="Invalid tags"):
        schemas.SearchParams(tags_query=tags_query)


@pytest.mark.parametrize(
    ("material_type", "expected"),
    [
        (enums.MaterialTypesEnum.lecture, enums.MaterialTypesEnum.lecture),
        ("audiobook", enums.MaterialTypesEnum.audiobook),
        ("", None),
        (None, None),
    ],
    ids=["enum", "enum-value", "empty-string", "none"],
)
def test_an_empty_material_type_is_no_filter(material_type, expected):
    params = schemas.SearchParams(material_type=material_type)

    assert params.material_type is expected


@pytest.mark.parametrize("field", ["title_query", "author"])
@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), ("", None), ("   ", None), (" a  b ", "a  b"), ("a" * 100, "a" * 100)],
    ids=["none", "empty", "blank", "trimmed", "longest"],
)
def test_a_blank_search_text_is_no_filter(field, value, expected):
    params = schemas.SearchParams(**{field: value})

    assert getattr(params, field) == expected


def test_search_params_defaults():
    params = schemas.SearchParams()

    assert (params.material_type, params.is_outlined, params.tags_query) == (None, None, None)
    assert (params.title_query, params.author) == (None, None)
    assert params.requested_tags() == set()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("material_type", "podcast"),
        ("material_type", " "),
        ("material_type", "BOOK"),
        ("is_outlined", "maybe"),
        ("tags_query", 5),
        ("extra", "x"),
    ],
    ids=lambda value: f"{value!r}",
)
def test_search_params_reject_invalid_field(field, value):
    with pytest.raises(ValidationError):
        schemas.SearchParams(**{field: value})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("false", False), (True, True), (None, None)],
    ids=["true-string", "false-string", "bool", "none"],
)
def test_search_params_parse_is_outlined(value, expected):
    assert schemas.SearchParams(is_outlined=value).is_outlined is expected



def test_complete_request_is_not_outlined_by_default():
    assert schemas.CompleteMaterialRequest().is_outlined is False


def test_complete_request_takes_the_outlined_flag():
    assert schemas.CompleteMaterialRequest(is_outlined=True).is_outlined is True


@pytest.mark.parametrize("invalid", ["maybe", None, 2])
def test_complete_request_rejects_an_invalid_outlined_flag(invalid):
    with pytest.raises(ValidationError):
        schemas.CompleteMaterialRequest(is_outlined=invalid)

@pytest.mark.parametrize(
    ("model", "field"),
    [
        (schemas.StartMaterialRequest, "started_at"),
        (schemas.CompleteMaterialRequest, "completed_at"),
    ],
    ids=["start", "complete"],
)
def test_start_and_complete_requests_take_optional_date(model, field):
    assert getattr(model(), field) is None
    assert getattr(model(**{field: "2024-02-29"}), field) == datetime.date(2024, 2, 29)

    for invalid in ("2023-02-29", "29.02.2024", "2024-02-29T10:00:00", ""):
        with pytest.raises(ValidationError):
            model(**{field: invalid})

    with pytest.raises(ValidationError):
        model(**{field: "2024-02-29", "extra": 1})


@pytest.mark.parametrize(
    "link",
    ["https://habr.com/ru/articles/1/", "https://youtu.be/Y-wNpXtU_vg"],
)
def test_parse_link_request_accepts_http_urls(link):
    assert str(schemas.ParseLinkRequest(link=link).link) == link


@pytest.mark.parametrize("link", [None, "", "habr.com/ru", "javascript:alert(1)", "file:///etc"])
def test_parse_link_request_rejects_non_http_urls(link):
    with pytest.raises(ValidationError):
        schemas.ParseLinkRequest(link=link)


def test_parse_link_request_requires_link():
    with pytest.raises(ValidationError):
        schemas.ParseLinkRequest()


def test_parsed_material_response_duration_is_optional():
    response = schemas.ParsedMaterialResponse(
        authors="a",
        title="t",
        type="article",
        link="https://habr.com/",
    )

    assert response.duration is None
    with pytest.raises(ValidationError):
        schemas.ParsedMaterialResponse(authors="a", title="t", type="article", link="x")


def test_get_material_item_optional_fields():
    item = schemas.GetMaterialItem(**_item_payload())

    assert item.material_id == uid(1)
    assert item.tags == []
    assert item.link is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pages", -1),
        ("material_id", "1"),
        ("material_type", "x"),
        ("link", "nope"),
        ("added_at", "yesterday"),
        ("is_outlined", None),
        ("started_at", "yesterday"),
        ("completed_at", "yesterday"),
        ("sort_key", None),
    ],
    ids=lambda value: f"{value!r}",
)
def test_get_material_item_rejects_invalid_field(field, value):
    with pytest.raises(ValidationError) as exc_info:
        schemas.GetMaterialItem(**_item_payload(**{field: value}))

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_get_material_item_accepts_zero_pages():
    assert schemas.GetMaterialItem(**_item_payload(pages=0)).pages == 0


STARTED_AT = "2024-03-01T00:00:00Z"
COMPLETED_AT = "2024-03-10T00:00:00Z"
NOT_STARTED = {"started_at": None, "completed_at": None}
STARTED = {"started_at": STARTED_AT, "completed_at": None}
COMPLETED = {"started_at": STARTED_AT, "completed_at": COMPLETED_AT}
NEVER_STARTED = {"started_at": None, "completed_at": COMPLETED_AT}
DATES = [NOT_STARTED, STARTED, COMPLETED, NEVER_STARTED]
DATES_OF_ITEMS = [
    (schemas.QueueItem, NOT_STARTED),
    (schemas.ReadingItem, STARTED),
    (schemas.CompletedItem, COMPLETED),
]


@pytest.mark.parametrize("dates", DATES, ids=["queued", "reading", "completed", "broken"])
@pytest.mark.parametrize(("schema", "accepted"), DATES_OF_ITEMS)
def test_item_accepts_only_the_dates_of_its_state(schema, accepted, dates):
    payload = _item_payload(**dates)

    if dates == accepted:
        item = schema(**payload).model_dump(mode="json")
        assert {name: item[name] for name in dates} == dates
        return
    with pytest.raises(ValidationError):
        schema(**payload)


@pytest.mark.parametrize("field", ["started_at", "completed_at"])
@pytest.mark.parametrize(("schema", "accepted"), DATES_OF_ITEMS)
def test_item_does_not_go_without_a_date(schema, accepted, field):
    payload = _item_payload(**accepted)
    del payload[field]

    with pytest.raises(ValidationError) as exc_info:
        schema(**payload)

    assert [error["loc"] for error in exc_info.value.errors()] == [(field,)]


@pytest.mark.parametrize(("schema", "accepted"), DATES_OF_ITEMS)
def test_item_promises_its_dates_in_the_json_schema(schema, accepted):
    json_schema = schema.model_json_schema(mode="serialization")

    assert set(accepted) <= set(json_schema["required"])
    for field, value in accepted.items():
        expected = {"type": "null"}
        if value is not None:
            expected = {"type": "string", "format": "date-time"}
        assert json_schema["properties"][field].items() >= expected.items()


@pytest.mark.parametrize(
    "expectation",
    [{"expected_duration": 0}, {"expected_duration": -1}, {"expected_mean": 0}, {"expected_mean": 1.5}],
    ids=["zero-duration", "negative-duration", "zero-mean", "fractional-mean"],
)
def test_queue_item_rejects_impossible_expectations(expectation):
    with pytest.raises(ValidationError):
        schemas.QueueItem(**_item_payload(**NOT_STARTED, **expectation))


def test_queue_item_accepts_one_day():
    item = schemas.QueueItem(
        **_item_payload(**NOT_STARTED),
        expected_mean=20,
        expected_duration=1,
        expected_completion_date="2024-03-10",
    )

    assert item.expected_duration == 1


@pytest.mark.parametrize(
    ("schema", "source"),
    [
        (schemas.GetMaterialItem, db.Material),
        (schemas.QueueItem, db.QueueItem),
        (schemas.ReadingItem, db.Material),
        (schemas.CompletedItem, db.Material),
        (schemas.ReadingProgressItem, db.ReadingProgress),
        (schemas.RereadingItem, db.RereadingMaterial),
    ],
    ids=["material", "queue", "reading", "completed", "reading-progress", "rereading"],
)
def test_item_has_the_fields_of_its_source(schema, source):
    assert set(schema.model_fields) == set(source.model_fields)


def test_material_has_every_column_of_its_table():
    assert set(db.Material.model_fields) == set(models.Materials.c.keys())


@pytest.mark.parametrize(
    ("model", "optional"),
    [(db.Material, set()), (schemas.GetMaterialItem, {"link"})],
    ids=["storage", "api"],
)
def test_material_requires_every_column_and_no_others(model, optional):
    payload = _item_payload(link=None)

    for column in payload.keys() - optional:
        with pytest.raises(ValidationError) as exc_info:
            model(**{name: value for name, value in payload.items() if name != column})
        assert exc_info.value.errors()[0]["loc"] == (column,)
    with pytest.raises(ValidationError):
        model(**payload, cursor=None)


def test_material_statistics_accepts_boundary_zeroes():
    stat = schemas.MaterialStatistics(
        **_statistics_payload(
            lost_time=0,
            mean=0,
            notes_count=0,
            remaining_pages=0,
            remaining_days=0,
        ),
    )

    assert (stat.remaining_pages, stat.remaining_days) == (0, 0)
    assert stat.completed_at is None
    assert stat.would_be_completed is None


@pytest.mark.parametrize(
    "field",
    [
        "lost_time",
        "mean",
        "notes_count",
        "remaining_pages",
        "remaining_days",
        "rereads_count",
    ],
)
def test_material_statistics_rejects_negative_counter(field):
    with pytest.raises(ValidationError) as exc_info:
        schemas.MaterialStatistics(**_statistics_payload(**{field: -1}))

    assert exc_info.value.errors()[0]["loc"] == (field,)


def test_material_statistics_requires_percent_completed():
    payload = _statistics_payload()
    del payload["percent_completed"]

    with pytest.raises(ValidationError):
        schemas.MaterialStatistics(**payload)


def _queue_item_payload(**overrides):
    return {
        "material_id": str(uid(1)),
        "title": "t",
        "pages": 1,
        "material_type": "book",
        "is_outlined": True,
        "notes_count": 0,
        "cards_count": 0,
        "repeats_count": 0,
        "completed_at": None,
        "last_repeated_at": None,
        "priority_days": -3,
        "priority_months": 1.5,
    } | overrides


def test_repeating_queue_item_accepts_zero_counters_and_negative_priority():
    item = schemas.RepeatingQueueItem(**_queue_item_payload())

    assert item.priority_days == -3
    assert item.priority_months == 1.5


@pytest.mark.parametrize("field", ["pages", "notes_count", "cards_count", "repeats_count"])
def test_repeating_queue_item_rejects_negative_counter(field):
    with pytest.raises(ValidationError):
        schemas.RepeatingQueueItem(**_queue_item_payload(**{field: -1}))


@pytest.mark.parametrize(
    ("model", "field"),
    [
        (schemas.ListReadingMaterialsResponse, "items"),
        (schemas.ListCompletedMaterialsResponse, "items"),
        (schemas.ListMaterialsQueueResponse, "items"),
        (schemas.ListRepeatingQueueResponse, "repeating_queue"),
    ],
)
def test_page_responses_require_pagination_fields(model, field):
    assert getattr(model(next_token="t", total_count=3, **{field: []}), field) == []

    with pytest.raises(ValidationError):
        model(**{field: []})


def test_single_item_responses_wrap_models():
    statistics = schemas.GetMaterialAnalyticsResponse(statistics=_statistics_payload())
    material = schemas.GetMaterialResponse(material=_item_payload())

    assert statistics.statistics.total == 5
    assert material.material.title == "Title"


def test_simple_responses():
    assert schemas.CreateMaterialResponse(material_id=str(uid(2))).material_id == uid(2)
    assert schemas.GetMaterialTagsResponse(tags=["a", "b"]).tags == ["a", "b"]
    assert list(schemas.GetAuthorsResponse(authors=("x", "y")).authors) == ["x", "y"]
    assert schemas.ListMaterialTitlesResponse(items={str(uid(1)): "t"}).items == {
        UUID(int=1): "t",
    }

    with pytest.raises(ValidationError):
        schemas.CreateMaterialResponse(material_id="x")
    with pytest.raises(ValidationError):
        schemas.ListMaterialTitlesResponse(items={"not-uuid": "t"})


def test_completion_info_accepts_zeroes():
    info = schemas.GetMaterialCompletionInfoResponse(
        material_pages=0,
        material_type="course",
        pages_read=0,
        read_days=0,
        reread_id=None,
    )

    assert info.material_type is enums.MaterialTypesEnum.course
    assert info.reread_id is None


def test_completion_info_names_the_open_reread_or_null():
    payload = {"material_pages": 1, "material_type": "book", "pages_read": 1, "read_days": 1}

    info = schemas.GetMaterialCompletionInfoResponse(**payload, reread_id=str(uid(3)))

    assert info.reread_id == uid(3)
    with pytest.raises(ValidationError) as exc_info:
        schemas.GetMaterialCompletionInfoResponse(**payload)
    assert exc_info.value.errors()[0]["loc"] == ("reread_id",)


def test_complete_reread_response_holds_the_outcome():
    deleted = schemas.CompleteRereadResponse(is_deleted=True, completed_at=None)
    completed = schemas.CompleteRereadResponse(is_deleted=False, completed_at="2026-03-10")

    assert deleted.model_dump(mode="json") == {"is_deleted": True, "completed_at": None}
    assert completed.model_dump(mode="json") == {
        "is_deleted": False,
        "completed_at": "2026-03-10",
    }


@pytest.mark.parametrize("field", ["material_pages", "pages_read", "read_days"])
def test_completion_info_rejects_negative_counter(field):
    payload = {
        "material_pages": 1,
        "material_type": "book",
        "pages_read": 1,
        "read_days": 1,
        "reread_id": None,
    }

    with pytest.raises(ValidationError) as exc_info:
        schemas.GetMaterialCompletionInfoResponse(**(payload | {field: -1}))

    assert exc_info.value.errors()[0]["loc"] == (field,)
