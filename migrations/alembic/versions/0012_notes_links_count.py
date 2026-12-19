"""Keep the number of notes linking to a note in the note itself.

The count was a subquery of every read of a note, and a query of its own in the search
index. The existing notes get their count here once; from then on only tracker/notes/db.py
changes it, together with the link or the deletion that moves it.

Both directions tolerate the column being in the other state, as 0010 and 0011 do: the
count is computed for every note, so an upgrade over an existing column also repairs it.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "notes"
COLUMN_NAME = "links_count"

BACKFILL = """
UPDATE notes
SET links_count = (
    SELECT count(1)
    FROM notes AS links
    WHERE links.link_id = notes.note_id AND NOT links.is_deleted
)
"""


def upgrade() -> None:
    op.add_column(
        TABLE_NAME,
        sa.Column(
            COLUMN_NAME,
            sa.Integer(),
            nullable=False,
            server_default="0",
            comment="Not deleted notes linking to the note",
        ),
        if_not_exists=True,
    )
    op.execute(BACKFILL)


def downgrade() -> None:
    op.drop_column(TABLE_NAME, COLUMN_NAME, if_exists=True)
