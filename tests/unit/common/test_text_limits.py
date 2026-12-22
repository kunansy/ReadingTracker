from uuid import UUID

import pytest
from pydantic import ValidationError

from tracker.cards import schemas as cards_schemas
from tracker.materials import schemas as materials_schemas
from tracker.models import models
from tracker.notes import schemas as notes_schemas


MATERIAL_ID = UUID(int=1)
NOTE_ID = UUID(int=2)


def _material(**overrides) -> dict:
    return {
        "title": "Title",
        "authors": "Author",
        "pages": 10,
        "material_type": "book",
    } | overrides


def _note(**overrides) -> dict:
    return {"material_id": MATERIAL_ID, "content": "Content"} | overrides


def _updated_note(**overrides) -> dict:
    return _note(link_id=None, title=None) | overrides


def _card(**overrides) -> dict:
    return {
        "material_id": MATERIAL_ID,
        "note_id": NOTE_ID,
        "question": "Question",
    } | overrides


CASES = [
    (materials_schemas.CreateMaterialRequest, _material, "title", 256),
    (materials_schemas.CreateMaterialRequest, _material, "authors", 256),
    (notes_schemas.AddNoteRequest, _note, "title", 4096),
    (notes_schemas.AddNoteRequest, _note, "content", 65_536),
    (notes_schemas.UpdateNoteRequest, _updated_note, "title", 4096),
    (notes_schemas.UpdateNoteRequest, _updated_note, "content", 65_536),
    (cards_schemas.CreateCardRequest, _card, "question", 65_536),
    (cards_schemas.CreateCardRequest, _card, "answer", 65_536),
]
IDS = [f"{model.__name__}.{field}" for model, _, field, _ in CASES]


@pytest.mark.parametrize(("model", "payload", "field", "limit"), CASES, ids=IDS)
def test_text_of_the_maximum_length_is_accepted(model, payload, field, limit):
    request = model(**payload(**{field: "A" * limit}))

    assert len(getattr(request, field)) == limit


@pytest.mark.parametrize(("model", "payload", "field", "limit"), CASES, ids=IDS)
def test_text_past_the_maximum_length_is_refused(model, payload, field, limit):
    with pytest.raises(ValidationError) as raised:
        model(**payload(**{field: "A" * (limit + 1)}))

    assert [error["loc"] for error in raised.value.errors()] == [(field,)]
    assert raised.value.errors()[0]["type"] == "string_too_long"


@pytest.mark.parametrize(
    ("model", "payload", "field"),
    [
        (materials_schemas.CreateMaterialRequest, _material, "title"),
        (materials_schemas.CreateMaterialRequest, _material, "authors"),
        (cards_schemas.CreateCardRequest, _card, "question"),
    ],
    ids=["material.title", "material.authors", "card.question"],
)
@pytest.mark.parametrize("value", ["", "   "], ids=["empty", "blank"])
def test_required_text_cannot_be_empty(model, payload, field, value):
    with pytest.raises(ValidationError) as raised:
        model(**payload(**{field: value}))

    assert raised.value.errors()[0]["type"] == "string_too_short"


def test_material_link_fits_its_column():
    link = "https://example.com/" + "a" * (2048 - len("https://example.com/"))

    request = materials_schemas.CreateMaterialRequest(**_material(link=link))

    assert str(request.link) == link
    with pytest.raises(ValidationError):
        materials_schemas.CreateMaterialRequest(**_material(link=link + "a"))


def test_api_limits_are_the_column_sizes():
    assert models.Materials.c.title.type.length == 256
    assert models.Materials.c.authors.type.length == 256
    assert models.Materials.c.link.type.length == 2048
    assert models.Notes.c.title.type.length == 4096
    assert models.Notes.c.content.type.length == 65_536


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (notes_schemas.AddNoteRequest, _note),
        (notes_schemas.UpdateNoteRequest, _updated_note),
    ],
    ids=["add", "update"],
)
def test_note_content_that_formatting_makes_too_long_is_refused(model, payload):
    content = "a^b " * (65_536 // 4)
    assert len(content) == 65_536

    with pytest.raises(ValidationError) as raised:
        model(**payload(content=content))

    assert [error["loc"] for error in raised.value.errors()] == [("content",)]
