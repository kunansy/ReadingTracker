"""The keys sort as the values they are made of, under the "C" collation of the column."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from hypothesis import example, given, strategies as st

from tracker.common import sort_keys


MAX_INT4 = 2**31 - 1
ANY_ID = UUID(int=1)

# A literal: the width of the key must not set what the test of it draws.
MAX_CHAPTER_DIGITS = 10

ids = st.uuids()
chapters = st.text() | st.text(alphabet="0123456789. ")
chapters_within_width = chapters.filter(
    lambda chapter: len(sort_keys.chapter_digits(chapter)) <= MAX_CHAPTER_DIGITS,
)
pages = st.integers(min_value=0, max_value=MAX_INT4)
# Any moment, and the moments of one second, which only the microseconds tell apart.
moments = st.datetimes(timezones=st.just(UTC)) | st.builds(
    datetime,
    *map(st.just, (2024, 1, 2, 3, 4, 5)),
    st.integers(min_value=0, max_value=999_999),
    st.just(UTC),
)


@st.composite
def pairs(draw, *parts: st.SearchStrategy) -> tuple[tuple, tuple]:
    """Two rows with the same first parts, so that any of the parts may decide the order."""
    first = draw(st.tuples(*parts))
    shared = draw(st.integers(min_value=0, max_value=len(parts)))
    second = first[:shared] + draw(st.tuples(*parts[shared:]))
    return first, second


def _assert_same_order(first: tuple, second: tuple, make_key) -> None:
    first_key, second_key = make_key(first).encode(), make_key(second).encode()

    assert (first_key < second_key) == (first < second)
    assert (first_key == second_key) == (first == second)


def _note_key(values: tuple) -> str:
    material_id, chapter, page, note_id = values
    return sort_keys.note_sort_key(
        material_id=material_id,
        chapter=str(chapter),
        page=page,
        note_id=note_id,
    )


@given(pairs(moments, ids))
def test_material_keys_sort_by_time_then_id(rows):
    _assert_same_order(
        *rows,
        lambda values: sort_keys.material_sort_key(
            added_at=values[0], material_id=values[1]
        ),
    )


@given(pairs(moments, ids))
def test_card_keys_sort_by_time_then_id(rows):
    _assert_same_order(
        *rows,
        lambda values: sort_keys.card_sort_key(added_at=values[0], card_id=values[1]),
    )


@given(pairs(ids, st.dates(), ids))
def test_reading_log_keys_sort_by_material_then_date_then_id(rows):
    _assert_same_order(
        *rows,
        lambda values: sort_keys.reading_log_sort_key(
            material_id=values[0], date=values[1], log_id=values[2]
        ),
    )


@given(pairs(st.dates(), ids))
def test_reread_keys_sort_by_date_then_id(rows):
    _assert_same_order(
        *rows,
        lambda values: sort_keys.reread_sort_key(
            started_at=values[0], reread_id=values[1]
        ),
    )


@given(pairs(ids, chapters_within_width.map(sort_keys.chapter_int), pages, ids))
@example(((ANY_ID, 0, 999_999_999, ANY_ID), (ANY_ID, 0, 1_000_000_000, ANY_ID)))
def test_note_keys_sort_by_material_then_chapter_then_page_then_id(rows):
    _assert_same_order(*rows, _note_key)


@given(chapters)
def test_the_key_of_a_note_reads_the_number_of_the_chapter_alone(chapter):
    number = sort_keys.chapter_int(chapter)

    assert _note_key((ANY_ID, chapter, 0, ANY_ID)) == _note_key(
        (ANY_ID, number, 0, ANY_ID)
    )


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="BUG: pad_int leaves a chapter of 11 digits wider than the padding",
)
@given(chapters, chapters)
@example("9999999999", "10000000000")
def test_note_keys_sort_by_any_chapter(first, second):
    _assert_same_order(
        (ANY_ID, sort_keys.chapter_int(first), 0, ANY_ID),
        (ANY_ID, sort_keys.chapter_int(second), 0, ANY_ID),
        _note_key,
    )


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="BUG: pad_int leaves a page of 11 digits wider than the padding",
)
@given(st.integers(min_value=0), st.integers(min_value=0))
@example(9_999_999_999, 10_000_000_000)
def test_note_keys_sort_by_a_page_the_column_can_not_hold(first, second):
    _assert_same_order(
        (ANY_ID, 0, first, ANY_ID), (ANY_ID, 0, second, ANY_ID), _note_key
    )
