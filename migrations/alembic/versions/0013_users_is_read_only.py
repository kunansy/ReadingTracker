"""Add the flag that keeps a user from changing anything.

The session check reads it on every request, so it takes effect without a new login.
The existing users stay able to write.

Both directions tolerate the column being in the other state, as 0010 and 0011 do.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "users"
COLUMN_NAME = "is_read_only"


def upgrade() -> None:
    op.add_column(
        TABLE_NAME,
        sa.Column(COLUMN_NAME, sa.Boolean(), nullable=False, server_default=sa.false()),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_column(TABLE_NAME, COLUMN_NAME, if_exists=True)
