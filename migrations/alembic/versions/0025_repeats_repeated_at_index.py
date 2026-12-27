"""Index repeats.repeated_at for the materials repeated in a range of days.

Both directions tolerate the schema being in the other state, as 0010 does.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op


revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "repeats"
INDEX_NAME = "ix_repeats_repeated_at"


def upgrade() -> None:
    op.create_index(INDEX_NAME, TABLE_NAME, ["repeated_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name=TABLE_NAME, if_exists=True)
