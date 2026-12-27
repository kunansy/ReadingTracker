"""Index notes.added_at for the notes written in a range of days.

Both directions tolerate the schema being in the other state, as 0010 does.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op


revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "notes"
INDEX_NAME = "ix_notes_added_at"


def upgrade() -> None:
    op.create_index(INDEX_NAME, TABLE_NAME, ["added_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name=TABLE_NAME, if_exists=True)
