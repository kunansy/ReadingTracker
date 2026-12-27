from uuid import UUID

from hypothesis import given, strategies as st

from tests.unit.notes.conftest import build_note, by_id, note_id
from tracker.notes import db


MAX_NOTES = 12


@st.composite
def linked_notes(draw) -> tuple[set[UUID], dict[UUID, db.Note]]:
    """Notes with any links, to a missing note and in a cycle too, and some of their ids."""
    numbers = draw(st.sets(st.integers(1, MAX_NOTES)))
    links = st.none() | st.integers(1, MAX_NOTES)
    notes = by_id(*[build_note(number, link=draw(links)) for number in numbers])
    if not notes:
        return set(), notes
    return draw(st.sets(st.sampled_from(sorted(notes)))), notes


def _neighbours(notes: dict[UUID, db.Note], linked: set[UUID]) -> set[UUID]:
    targets = {notes[found].link_id for found in linked} & notes.keys()
    sources = {note.note_id for note in notes.values() if note.link_id in linked}
    return targets | sources


@given(linked_notes())
def test_found_notes_are_the_given_ones_and_all_linked_with_them(case):
    start, notes = case

    found = [note.note_id for note in db._find_linked(start, notes)]

    expected = start
    while not _neighbours(notes, expected) <= expected:
        expected = expected | _neighbours(notes, expected)
    assert found == [linked for linked in notes if linked in expected]


def test_a_link_to_a_missing_note_finds_nothing_more():
    notes = by_id(build_note(1, link=9), build_note(2, link=9))

    assert db._find_linked([note_id(1)], notes) == [notes[note_id(1)]]
