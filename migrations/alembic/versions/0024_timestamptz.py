"""Keep the moments as timestamptz: the columns held UTC without saying so.

Each table is rewritten once, with its indexes, under an ACCESS EXCLUSIVE lock.
The zone of the values is named, so the time zone of the session changes nothing.
Both directions tolerate the schema being in the other state, as 0010 does.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    ("achievements", ("seen_at",)),
    ("cards", ("added_at",)),
    ("materials", ("added_at", "started_at", "completed_at")),
    ("note_repeats_history", ("repeated_at",)),
    ("notes", ("added_at",)),
    ("repeats", ("repeated_at",)),
    ("users", ("created_at",)),
)
NAIVE = "timestamp without time zone"
AWARE = "timestamp with time zone"
COLUMNS_OF_TYPE = sa.text(
    "SELECT table_name, column_name FROM information_schema.columns "
    "WHERE table_schema = current_schema() AND data_type = :data_type",
)


def _change_type(*, old: str, new: str) -> None:
    # AT TIME ZONE goes both ways: run on a column of the new type, it would shift the
    # values by the offset of the session.
    rows = op.get_bind().execute(COLUMNS_OF_TYPE, {"data_type": old})
    of_old_type = {(row.table_name, row.column_name) for row in rows}
    for table, columns in COLUMNS:
        changes = [
            f"ALTER COLUMN {column} TYPE {new} USING {column} AT TIME ZONE 'UTC'"
            for column in columns
            if (table, column) in of_old_type
        ]
        if changes:
            op.execute(f"ALTER TABLE {table} {', '.join(changes)}")
            # A change of type drops the statistics of the column.
            op.execute(f"ANALYZE {table}")


def upgrade() -> None:
    _change_type(old=NAIVE, new=AWARE)


def downgrade() -> None:
    _change_type(old=AWARE, new=NAIVE)
