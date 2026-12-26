r"""Write the upper and lower indexes of the known notes as formulas.

The page shows `<sup>`, `<sub>`, `x^2` and `\inf` as text from now on. A fragment is
replaced only in its own note, as `2<sup>15</sup>` is a part of `12<sup>15</sup>` too.
A note that is missing or holds another number of the fragments stays as it is, and its id
is logged. On a repeated upgrade and in a new database that is every note of the table.

The ids of the notes and the cards where the old indexes are left are logged too.

The downgrade changes nothing: the older version shows the formulas as their source.

The search index is not touched: the tracker reconciles it on the start.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-26
"""

import re
from collections.abc import Sequence
from typing import Final, NamedTuple

import sqlalchemy as sa
from alembic import op

from tracker.common.logger import logger


revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class Row(NamedTuple):
    note_id: str
    old: str
    new: str
    expected_count: int


class RowNotUpdatedError(Exception):
    pass


ROWS: Final[tuple[Row, ...]] = (
    Row(
        "018e8511-1d34-7120-ac7a-810afc9984bb",
        "3.25 * 10<sup>-23</sup>",
        r"$3.25 \cdot 10^{-23}$",
        1,
    ),
    Row("018e8514-d154-7bc6-ac55-c1409583161d", "2<sup>-1022</sup>", "$2^{-1022}$", 1),
    Row("01941798-1589-7e5b-89b2-e899cc911007", "10<sup>25</sup>", "$10^{25}$", 1),
    Row("01966dd8-1cc0-7f26-84ee-ae67f4252e28", "2<sup>15</sup>", "$2^{15}$", 1),
    Row("01966dd9-4d29-7422-b93e-333e6c39a53e", "2<sup>15</sup>", "$2^{15}$", 2),
    Row(
        "201a9027-71bd-46fe-b3bf-b676785b9f28",
        "∃<sub>x</sub>: Q<sub>x</sub> & L<sub>x</sub>",
        r"$\exists_x: Q_x \mathbin{\&} L_x$",
        1,
    ),
    Row(
        "7cd12050-391c-4c5a-9624-e5bb9c01167e",
        "∃<sub>x</sub>: Q<sub>x</sub> & !E<sub>x</sub>",
        r"$\exists_x: Q_x \mathbin{\&} {!}E_x$",
        1,
    ),
    # These two indexes are Cyrillic letters that look like x and y.
    Row("3d84a271-6a08-4dd8-bd29-36a317f16ea3", "∃<sub>\u0445</sub>", r"$\exists_x$", 1),
    Row("3d84a271-6a08-4dd8-bd29-36a317f16ea3", "∀<sub>\u0443</sub>", r"$\forall_y$", 1),
    Row("b1814347-5aab-4f42-ad1d-fdb1302d78a1", "P<sub>x</sub>", "$P_x$", 1),
    Row("eca8e2e0-f2b0-4f63-a077-177c8a83ce20", "H<sub>2</sub>O", r"$\mathrm{H_2O}$", 1),
    Row(
        "2fead3a3-cc8e-4713-8185-352987668c96",
        "`a<sub>i</sub>b<sub>j</sub>`",
        "$a_i b_j$",
        1,
    ),
    Row("afa869db-7bed-4c21-969d-727832fd11a8", "`(n)<sub>k</sub>`", "$(n)_k$", 1),
    Row("fab9d213-e975-4f36-8331-334e7d3245d2", "`2<sup>n</sup>`", "$2^n$", 1),
    # Without the line break the old text would be a part of the new one.
    Row("e2bb5769-9046-41d0-bd7c-17051bdf4fe2", "\n2^n.", "\n$2^n$.", 1),
)

SELECT_NOTE = sa.text("SELECT content FROM notes WHERE note_id = :note_id")
UPDATE_NOTE = sa.text("UPDATE notes SET content = :content WHERE note_id = :note_id")

# Whatever may hold an old index; the code and the formulas are told apart below.
CANDIDATE_PATTERN: Final[str] = r"</?su[bp]>|\^|\\inf"
SELECT_NOTES = sa.text(
    "SELECT note_id, content FROM notes WHERE content ~ :pattern ORDER BY note_id",
)
SELECT_CARDS = sa.text(
    "SELECT card_id, question, answer FROM cards "
    "WHERE question ~ :pattern OR answer ~ :pattern ORDER BY card_id",
)
_OLD_INDEX: Final = re.compile(r"</?su[bp]>|\S\^\S|\\inf(?![^\W\d_])")
# A short copy of the rules in tracker/notes/text.py at this revision, only for the log.
_CODE_OR_FORMULA: Final = re.compile(
    r"""
    ^(?:[ \t>]|(?:[-+*]|[0-9]{1,9}[.)])[ \t])*+(?P<fence>`{3,}(?=[^`\n]*$)|~{3,})
     .*?(?:^[ \t>]*(?P=fence)[`~]*[ \t\r]*$|\Z)
    |\\[!-/:-@\[-`{-~]
    |(?<!`)(?P<ticks>`++)(?:(?!\n[ \t\r]*\n).)+?(?<!`)(?P=ticks)(?!`)
    |\$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\$]|\\.|\$(?!\$))++\$\$
    |\$(?=[^\s$])(?:[^\\`$\n]|\\[^\n])++(?<!\s)\$(?![0-9])
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)


def has_old_index(content: str) -> bool:
    return _OLD_INDEX.search(_CODE_OR_FORMULA.sub("", content)) is not None


def _write_formulas(content: str, rows: list[Row]) -> str | None:
    """Replace the fragments, or return None when any of them is not as expected."""
    if any(content.count(row.old) != row.expected_count for row in rows):
        return None
    for row in rows:
        content = content.replace(row.old, row.new)
    return content


def _update_note(bind: sa.Connection, note_id: str, content: str) -> None:
    values = {"note_id": note_id, "content": content}
    updated = bind.execute(UPDATE_NOTE, values).rowcount
    if updated != 1:
        raise RowNotUpdatedError(f"Updated {updated} rows instead of 1, note {note_id}")


def _upgrade_notes(bind: sa.Connection) -> None:
    updated = []
    skipped = []
    for note_id in dict.fromkeys(row.note_id for row in ROWS):
        rows = [row for row in ROWS if row.note_id == note_id]
        content = bind.execute(SELECT_NOTE, {"note_id": note_id}).scalar()
        converted = _write_formulas(content or "", rows)
        if converted is None:
            skipped.append(note_id)
            continue
        _update_note(bind, note_id, converted)
        updated.append(note_id)
    logger.info("%s notes got formulas: %s", len(updated), updated)
    if skipped:
        logger.warning(
            "%s notes are left as they are, they are missing or have other text: %s",
            len(skipped),
            skipped,
        )


def _report_old_indexes(kind: str, row_ids: list[str]) -> None:
    if row_ids:
        logger.warning(
            "The old indexes in %s %s are shown as text now, write them as formulas: %s",
            len(row_ids),
            kind,
            row_ids,
        )


def _check_leftovers(bind: sa.Connection) -> None:
    pattern = {"pattern": CANDIDATE_PATTERN}
    notes = bind.execute(SELECT_NOTES, pattern).all()
    _report_old_indexes(
        "notes",
        [str(note_id) for note_id, content in notes if has_old_index(content)],
    )
    cards = bind.execute(SELECT_CARDS, pattern).all()
    _report_old_indexes(
        "cards",
        [
            str(card_id)
            for card_id, question, answer in cards
            if has_old_index(question) or has_old_index(answer or "")
        ],
    )


def upgrade() -> None:
    bind = op.get_bind()
    _upgrade_notes(bind)
    _check_leftovers(bind)


def downgrade() -> None:
    pass
