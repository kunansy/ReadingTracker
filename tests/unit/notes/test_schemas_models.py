import datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from tracker.models.models import MAX_CHAPTER_LENGTH
from tracker.notes import schemas


MATERIAL_ID = UUID(int=1)
LINK_ID = UUID(int=2)


def _add(**fields) -> schemas.AddNoteRequest:
    return schemas.AddNoteRequest(
        **({"material_id": MATERIAL_ID, "content": "Content"} | fields),
    )


def _update(**fields) -> schemas.UpdateNoteRequest:
    values = {
        "material_id": MATERIAL_ID,
        "link_id": None,
        "title": None,
        "content": "Content",
    }
    return schemas.UpdateNoteRequest(**(values | fields))


class TestAddNoteRequest:
    def test_defaults(self):
        assert _add().model_dump() == {
            "material_id": MATERIAL_ID,
            "title": None,
            "content": "Content",
            "tags": [],
            "link_id": None,
            "chapter": "",
            "page": 0,
        }

    @pytest.mark.parametrize(
        ("tags", "expected"),
        [
            ([], []),
            (["b", "a"], ["a", "b"]),
            (["B", "a"], ["a", "b"]),
            ([" b ", "a"], ["a", "b"]),
            (["тег", "Арбуз"], ["арбуз", "тег"]),
            (["a_1", "10", "2"], ["10", "2", "a_1"]),
        ],
        ids=["empty", "sorted", "lowercased", "stripped", "cyrillic", "lexicographic"],
    )
    def test_tags_are_lowercased_stripped_and_sorted(self, tags, expected):
        assert _add(tags=tags).tags == expected

    def test_duplicate_tags_are_removed(self):
        assert _add(tags=["a", "A"]).tags == ["a"]

    @pytest.mark.parametrize(
        "tags",
        [["a b"], ["a-b"], ["a#b"], [""], ["ok", "not ok"], "a", [1]],
        ids=["space", "hyphen", "inner-hash", "empty", "second-invalid", "not-a-list", "int"],
    )
    def test_invalid_tags_are_rejected(self, tags):
        with pytest.raises(ValidationError, match="tags"):
            _add(tags=tags)

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ('note "quoted"', 'Note "quoted"'),
            ('an odd " quote', 'An odd " quote'),
            ("a -- b", "A -- b"),
            ("a -> b <- c <-> d", "A -> b <- c <-> d"),
            ("x^2 y", "X^2 y"),
            ("to \\inf and", "To \\inf and"),
            ("a  b   c", "A b c"),
            ("  padded  ", "Padded"),
            ("line\n\nbreak", "Line\n\nbreak"),
            ("привет", "Привет"),
            ("  ```\n  a  b  \n```\n", "```\n  a  b  \n```"),
            ("", ""),
        ],
        ids=[
            "quotes",
            "odd-quote",
            "dash",
            "arrows",
            "up-index",
            "infinity",
            "double-spaces",
            "stripped",
            "new-lines-kept",
            "cyrillic",
            "code",
            "empty",
        ],
    )
    def test_content_is_normalized(self, content, expected):
        assert _add(content=content).content == expected

    @pytest.mark.parametrize("page", [-1, "x", 1.5])
    def test_invalid_page_is_rejected(self, page):
        with pytest.raises(ValidationError, match="page"):
            _add(page=page)

    @pytest.mark.parametrize("field", ["material_id", "link_id"])
    def test_invalid_uuid_is_rejected(self, field):
        with pytest.raises(ValidationError, match=field):
            _add(**{field: "not-a-uuid"})

    def test_chapter_at_the_limit_is_accepted(self):
        chapter = "a" * MAX_CHAPTER_LENGTH

        assert _add(chapter=chapter).chapter == chapter

    @pytest.mark.parametrize(
        "chapter",
        ["9999999999", "00000000001", "9.999.999.999 and no more"],
        ids=["exactly-width", "leading-zeros", "dotted"],
    )
    def test_chapter_with_ten_digits_is_accepted(self, chapter):
        assert _add(chapter=chapter).chapter == chapter

    @pytest.mark.parametrize(
        "chapter",
        ["10000000000", "1.0.0.0.0.0.0.0.0.0.0", "1" * MAX_CHAPTER_LENGTH],
        ids=["eleven-digits", "dotted", "max-length"],
    )
    def test_chapter_with_more_than_ten_digits_is_rejected(self, chapter):
        with pytest.raises(ValidationError, match="chapter"):
            _add(chapter=chapter)

    def test_page_at_the_limit_of_the_column_is_accepted(self):
        assert _add(page=2_147_483_647).page == 2_147_483_647

    def test_page_over_the_limit_of_the_column_is_rejected(self):
        with pytest.raises(ValidationError, match="page"):
            _add(page=2_147_483_648)

    def test_chapter_over_the_limit_is_rejected(self):
        with pytest.raises(ValidationError, match="chapter"):
            _add(chapter="1" * (MAX_CHAPTER_LENGTH + 1))


class TestUpdateNoteRequest:
    def test_defaults(self):
        assert _update().model_dump() == {
            "material_id": MATERIAL_ID,
            "link_id": None,
            "title": None,
            "content": "Content",
            "tags": [],
            "chapter": "",
            "page": 0,
        }

    @pytest.mark.parametrize("field", ["material_id", "link_id", "title", "content"])
    def test_field_without_default_is_required(self, field):
        values = {
            "material_id": MATERIAL_ID,
            "link_id": None,
            "title": None,
            "content": "Content",
        }
        del values[field]

        with pytest.raises(ValidationError, match=field):
            schemas.UpdateNoteRequest(**values)

    def test_content_is_normalized_like_a_new_note(self):
        content = 'he   said "x^2 -> \\inf" -- ok'

        assert _update(content=content).content == _add(content=content).content
        assert _update(content=content).content == 'He said "x^2 -> \\inf" -- ok'

    def test_tags_are_lowercased_and_sorted(self):
        assert _update(tags=["b", " A "]).tags == ["a", "b"]

    def test_invalid_tag_is_rejected(self):
        with pytest.raises(ValidationError, match="tags"):
            _update(tags=["a b"])

    def test_negative_page_is_rejected(self):
        with pytest.raises(ValidationError, match="page"):
            _update(page=-1)

    def test_chapter_at_the_limit_is_accepted(self):
        chapter = "a" * MAX_CHAPTER_LENGTH

        assert _update(chapter=chapter).chapter == chapter

    @pytest.mark.parametrize(
        "chapter",
        ["9999999999", "00000000001", "9.999.999.999 and no more"],
        ids=["exactly-width", "leading-zeros", "dotted"],
    )
    def test_chapter_with_ten_digits_is_accepted(self, chapter):
        assert _update(chapter=chapter).chapter == chapter

    @pytest.mark.parametrize(
        "chapter",
        ["10000000000", "1.0.0.0.0.0.0.0.0.0.0", "1" * MAX_CHAPTER_LENGTH],
        ids=["eleven-digits", "dotted", "max-length"],
    )
    def test_chapter_with_more_than_ten_digits_is_rejected(self, chapter):
        with pytest.raises(ValidationError, match="chapter"):
            _update(chapter=chapter)

    def test_page_at_the_limit_of_the_column_is_accepted(self):
        assert _update(page=2_147_483_647).page == 2_147_483_647

    def test_page_over_the_limit_of_the_column_is_rejected(self):
        with pytest.raises(ValidationError, match="page"):
            _update(page=2_147_483_648)

    def test_chapter_over_the_limit_is_rejected(self):
        with pytest.raises(ValidationError, match="chapter"):
            _update(chapter="1" * (MAX_CHAPTER_LENGTH + 1))


class TestSearchParams:
    def test_defaults(self):
        params = schemas.SearchParams()

        assert params.model_dump() == {
            "material_id": None,
            "chapter": None,
            "query": None,
            "tags_query": None,
            "mode": schemas.SearchMode.FULLTEXT,
            "next_token": None,
            "page_size": 20,
            "order": None,
        }
        assert params.requested_tags() == set()

    @pytest.mark.parametrize(
        ("tags_query", "expected"),
        [
            (None, set()),
            ("", set()),
            ("   ", set()),
            ("a", {"a"}),
            ("a b", {"a", "b"}),
            ("a  b \n c\t", {"a", "b", "c"}),
            ("a a", {"a"}),
            ("#a B", {"a", "b"}),
            ("тег", {"тег"}),
        ],
        ids=[
            "none",
            "empty",
            "blank",
            "single",
            "two",
            "any-whitespace",
            "duplicates",
            "hash-and-case-normalized",
            "cyrillic",
        ],
    )
    def test_requested_tags(self, tags_query, expected):
        params = schemas.SearchParams(tags_query=tags_query)

        assert params.requested_tags() == expected

    def test_query_at_the_limit_is_accepted(self):
        value = "a" * schemas.MAX_SEARCH_QUERY_LENGTH

        assert schemas.SearchParams(query=value).query == value

    def test_tags_query_at_the_limit_is_accepted(self):
        value = " ".join(["a" * 128, "b" * 128, "c" * 128, "d" * 125])
        assert len(value) == schemas.MAX_SEARCH_QUERY_LENGTH

        assert schemas.SearchParams(tags_query=value).tags_query == value

    @pytest.mark.parametrize("field", ["query", "tags_query"])
    def test_query_over_the_limit_is_rejected(self, field):
        with pytest.raises(ValidationError, match="at most 512 characters"):
            schemas.SearchParams(**{field: "a" * 513})

    def test_invalid_tags_query_is_rejected(self):
        with pytest.raises(ValidationError, match="Invalid tags"):
            schemas.SearchParams(tags_query="a-b")

    def test_tags_query_is_normalized(self):
        assert schemas.SearchParams(tags_query=" #B a b").tags_query == "a b"

    def test_limit_is_512(self):
        assert schemas.MAX_SEARCH_QUERY_LENGTH == 512

    def test_invalid_material_id_is_rejected(self):
        with pytest.raises(ValidationError, match="material_id"):
            schemas.SearchParams(material_id="x")


class TestNoteJson:
    def _note(self, **fields) -> schemas.NoteJson:
        values = {
            "note_id": UUID(int=3),
            "link_id": None,
            "material_id": MATERIAL_ID,
            "title": None,
            "content": "Content",
            "added_at": datetime.datetime(2024, 1, 2, 3, 4, 5, 678, tzinfo=datetime.UTC),
            "chapter": "1",
            "page": 2,
            "tags": {"b", "a"},
            "is_deleted": False,
            "note_number": 7,
            "links_count": 0,
            "cards_count": 0,
        }
        return schemas.NoteJson(**(values | fields))

    def test_links_count_is_required(self):
        with pytest.raises(ValidationError, match="links_count"):
            self._note(links_count=None)

    def test_added_at_is_serialized_as_utc(self):
        dumped = self._note().model_dump(mode="json")

        assert dumped["added_at"] == "2024-01-02T03:04:05.000678Z"

    def test_json_dump_keeps_native_types(self):
        dumped = self._note(links_count=3, link_id=LINK_ID).model_dump(mode="json")

        assert sorted(dumped.pop("tags")) == ["a", "b"]
        assert dumped == {
            "note_id": str(UUID(int=3)),
            "link_id": str(LINK_ID),
            "material_id": str(MATERIAL_ID),
            "title": None,
            "content": "Content",
            "added_at": "2024-01-02T03:04:05.000678Z",
            "chapter": "1",
            "page": 2,
            "is_deleted": False,
            "note_number": 7,
            "links_count": 3,
            "cards_count": 0,
        }

    def test_get_note_response_wraps_note(self):
        note = self._note()

        assert schemas.GetNoteResponse(note=note).note == note


def test_get_note_links_item_info_defaults_to_empty_string():
    assert schemas.GetNoteLinksItem(note_id=UUID(int=1)).info == ""
