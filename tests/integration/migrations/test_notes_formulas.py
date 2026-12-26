"""Revision 0020: the indexes of the notes become formulas."""

import re
import uuid
from pathlib import Path

import orjson
import pytest
from sqlalchemy.engine import Connection

from tests.integration.migrations import helpers as migration_helpers
from tests.integration.migrations.revisions import REVISION_0020, in_rolled_back_migration
from tracker.notes.text import normalize_content, plain_text


FORMULAS = Path(__file__).resolve().parents[2] / "fixtures/migrated_formulas.json"
TWO_ROWS = uuid.UUID("3d84a271-6a08-4dd8-bd29-36a317f16ea3")
AFTER_LINE_BREAK = uuid.UUID("e2bb5769-9046-41d0-bd7c-17051bdf4fe2")
TWICE = uuid.UUID("01966dd9-4d29-7422-b93e-333e6c39a53e")
NOTE_IDS = list(dict.fromkeys(row.note_id for row in REVISION_0020.ROWS))
UPDATED = "%s notes got formulas: %s"
SKIPPED = "%s notes are left as they are, they are missing or have other text: %s"
LEFTOVERS = "The old indexes in %s %s are shown as text now, write them as formulas: %s"


def _content(note_id: uuid.UUID, *, is_new: bool = False) -> str:
    parts = ["Start\r\nText"]
    for row in REVISION_0020.ROWS:
        if str(note_id) != row.note_id:
            continue
        fragment = row.old
        if is_new:
            fragment = row.new
        parts.extend([fragment] * row.expected_count)
    parts.append("\r\nEnd")
    return " ".join(parts)


def _insert_all(conn: Connection) -> dict[uuid.UUID, str]:
    contents = {uuid.UUID(note_id): _content(uuid.UUID(note_id)) for note_id in NOTE_IDS}
    for note_id, content in contents.items():
        migration_helpers.insert_note(conn, content, note_id=note_id)
    return contents


def _logged(caplog: pytest.LogCaptureFixture, message: str) -> list[tuple[object, ...]]:
    return [record.args for record in caplog.records if record.msg == message]


def test_the_table_covers_the_known_notes():
    assert len(NOTE_IDS) == 14
    assert [row.note_id for row in REVISION_0020.ROWS if row.expected_count != 1] == [
        str(TWICE),
    ]


@pytest.mark.parametrize("row", REVISION_0020.ROWS)
def test_a_replaced_fragment_is_not_found_again(row):
    others = [other for other in REVISION_0020.ROWS if other.note_id == row.note_id]

    assert all(other.old not in row.new for other in others)
    assert not REVISION_0020.has_old_index(row.new)


def test_the_formulas_are_the_ones_the_page_is_tested_with():
    formulas = {re.search(r"\$.+\$", row.new)[0] for row in REVISION_0020.ROWS}

    assert formulas == set(orjson.loads(FORMULAS.read_bytes()))


@pytest.mark.parametrize("row", REVISION_0020.ROWS)
def test_the_tracker_keeps_the_formulas(row):
    text = f"A {row.new} b"

    assert normalize_content(text) == text
    assert plain_text(text) == text


async def test_0020_upgrade_writes_the_formulas_once(caplog):
    def check(conn: Connection) -> None:
        expected = {note_id: _content(note_id, is_new=True) for note_id in _insert_all(conn)}

        REVISION_0020.upgrade()

        assert migration_helpers.notes(conn) == expected
        assert _logged(caplog, UPDATED) == [(14, NOTE_IDS)]
        assert _logged(caplog, SKIPPED) == []
        assert _logged(caplog, LEFTOVERS) == []
        caplog.clear()

        REVISION_0020.upgrade()
        REVISION_0020.downgrade()

        assert migration_helpers.notes(conn) == expected
        assert _logged(caplog, UPDATED) == [(0, [])]
        assert _logged(caplog, SKIPPED) == [(14, NOTE_IDS)]

    with caplog.at_level("INFO", logger=REVISION_0020.logger.name):
        await in_rolled_back_migration(check)


async def test_0020_the_formula_after_a_line_break_keeps_the_break():
    def check(conn: Connection) -> None:
        migration_helpers.insert_note(
            conn, "A 2^n. b\r\n2^n.\r\nc", note_id=AFTER_LINE_BREAK
        )

        REVISION_0020.upgrade()

        assert migration_helpers.notes(conn) == {
            AFTER_LINE_BREAK: "A 2^n. b\r\n$2^n$.\r\nc",
        }

    await in_rolled_back_migration(check)


async def test_0020_the_fragment_in_another_note_is_only_reported(caplog):
    def check(conn: Connection) -> None:
        content = "12<sup>15</sup>"
        note_id = migration_helpers.insert_note(conn, content)

        REVISION_0020.upgrade()

        assert migration_helpers.notes(conn) == {note_id: content}
        assert _logged(caplog, SKIPPED) == [(14, NOTE_IDS)]
        assert _logged(caplog, LEFTOVERS) == [(1, "notes", [str(note_id)])]

    with caplog.at_level("INFO", logger=REVISION_0020.logger.name):
        await in_rolled_back_migration(check)


@pytest.mark.parametrize(
    ("note_id", "content"),
    [
        pytest.param(TWICE, "2<sup>15</sup>", id="fewer"),
        pytest.param(TWICE, "2<sup>15</sup> " * 3, id="more"),
        # One of the two fragments of this note is edited: the other one stays too.
        pytest.param(TWO_ROWS, "∃<sub>\u0445</sub> ∀<sub>y</sub>", id="second-row"),
        pytest.param(TWO_ROWS, "∃<sub>x</sub> ∀<sub>\u0443</sub>", id="first-row"),
    ],
)
async def test_0020_a_note_with_other_fragments_is_left_as_it_is(caplog, note_id, content):
    def check(conn: Connection) -> None:
        migration_helpers.insert_note(conn, content, note_id=note_id)

        REVISION_0020.upgrade()

        assert migration_helpers.notes(conn) == {note_id: content}
        [(_, skipped)] = _logged(caplog, SKIPPED)
        assert str(note_id) in skipped
        assert _logged(caplog, LEFTOVERS) == [(1, "notes", [str(note_id)])]

    with caplog.at_level("INFO", logger=REVISION_0020.logger.name):
        await in_rolled_back_migration(check)


async def test_0020_upgrade_reports_the_old_indexes_of_the_cards(caplog):
    def check(conn: Connection) -> None:
        question = migration_helpers.insert_card(conn, "x^2?", None)
        answer = migration_helpers.insert_card(conn, "Q?", "H<sub>2</sub>O")
        migration_helpers.insert_card(conn, "`x^2`", "$x^2$")
        migration_helpers.insert_card(conn, "Q?", None)
        cards = migration_helpers.cards(conn)

        REVISION_0020.upgrade()

        assert migration_helpers.cards(conn) == cards
        [(count, kind, card_ids)] = _logged(caplog, LEFTOVERS)
        assert (count, kind) == (2, "cards")
        assert set(card_ids) == {str(question), str(answer)}

    with caplog.at_level("INFO", logger=REVISION_0020.logger.name):
        await in_rolled_back_migration(check)


async def test_0020_an_update_of_no_row_is_an_error():
    def check(conn: Connection) -> None:
        with pytest.raises(REVISION_0020.RowNotUpdatedError, match="Updated 0 rows"):
            REVISION_0020._update_note(conn, str(uuid.uuid4()), "a")

    await in_rolled_back_migration(check)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("x<sup>2</sup>", True),
        ("a</sub>", True),
        ("x^2", True),
        ("O(n^2).", True),
        (r"from \inf to 1", True),
        ("`a` x^2 `b`", True),
        ("costs $5 and x^2 is $6", True),
        ("```\na\n```\nx^2", True),
        (r"\`x^2\`", True),
        ("a ^ b, ^2 and 2^ c", False),
        (r"\infty", False),
        (r"\<sup>", False),
        ("`x<sup>2</sup>` and ``a ` x^2``", False),
        ("> ```py\n> x^2\n> ```", False),
        ("- ~~~\r\n  x^2\r\n  ~~~\r\n", False),
        ("```\nx^2", False),
        (r"$x^2 + \inf$ and $$x^2$$", False),
        ("$$\r\nx^2\r\n$$", False),
    ],
)
def test_the_old_indexes_are_found_outside_code_and_formulas(content, expected):
    assert REVISION_0020.has_old_index(content) is expected
