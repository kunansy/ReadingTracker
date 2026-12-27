import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from tests.unit.notes.conftest import MATERIAL_ID, build_note, note_id
from tracker.notes import db


class TestTags:
    def test_tags_are_kept_in_the_stored_order(self):
        assert build_note(1, tags=["b", "a"]).tags == ["b", "a"]

    @pytest.mark.parametrize("tags", [None, '["a"]'], ids=["null", "json-text"])
    def test_non_list_tags_are_rejected(self, tags):
        with pytest.raises(ValidationError, match="tags"):
            build_note(1, tags=tags)


class TestSerialization:
    def test_json_dump_keeps_native_types(self):
        note = build_note(1, link=2, tags={"b", "a"}, title="Title", links_count=4)

        dumped = note.model_dump(mode="json")

        assert sorted(dumped.pop("tags")) == ["a", "b"]
        assert dumped == {
            "note_id": str(note_id(1)),
            "link_id": str(note_id(2)),
            "material_id": str(MATERIAL_ID),
            "title": "Title",
            "content": "note 1",
            "added_at": "2024-01-02T03:04:05Z",
            "chapter": "1",
            "page": 1,
            "is_deleted": False,
            "note_number": 1,
            "sort_key": "sort-key",
            "links_count": 4,
        }

    def test_link_and_title_default_to_none(self):
        note = db.Note(
            note_id=note_id(1),
            material_id=MATERIAL_ID,
            content="c",
            added_at=datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC),
            chapter="",
            page=0,
            tags=[],
            is_deleted=True,
            note_number=1,
            sort_key="key",
            links_count=0,
        )

        assert (note.link_id, note.title) == (None, None)

    def test_to_note_reads_row_attributes(self, mocker):
        row = mocker.Mock(
            spec_set=list(db.Note.model_fields),
            note_id=note_id(5),
            link_id=None,
            material_id=MATERIAL_ID,
            title=None,
            content="from row",
            added_at=datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC),
            chapter="2",
            page=3,
            tags=["x"],
            is_deleted=False,
            note_number=9,
            sort_key="sort-key",
            links_count=0,
        )

        note = db._to_note(row)

        assert note == build_note(
            5,
            content="from row",
            added_at=datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC),
            chapter="2",
            page=3,
            tags=["x"],
            note_number=9,
            links_count=0,
        )


class TestContent:
    def test_info_holds_the_stored_content(self):
        note = build_note(7, content="**a** &gt; b")

        assert note.info == (
            f"ID: {note_id(7)}\nNumber: 7\nMaterial ID: {MATERIAL_ID}\n\n**a** &gt; b"
        )

    @pytest.mark.parametrize(
        ("chapter", "expected"),
        [("12", 12), ("Chapter 3", 3), ("", 0), ("intro", 0)],
    )
    def test_chapter_int(self, chapter, expected):
        assert build_note(1, chapter=chapter).chapter_int == expected


def test_note_rejects_unknown_field():
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        build_note(1, unknown=1)


def test_note_ids_are_uuids():
    assert isinstance(build_note(1).note_id, UUID)
