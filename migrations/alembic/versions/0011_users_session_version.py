"""Add the counter that closes the sessions of a user.

A session cookie carries the value it was signed at; a logout and a password change
raise it, and a cookie signed at an older value is refused.

Both directions tolerate the column being in the other state: restoring a backup taken
before 0010 puts alembic_version back to 0009 while leaving the users table as it is.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "users"
COLUMN_NAME = "session_version"


def upgrade() -> None:
    op.add_column(
        TABLE_NAME,
        sa.Column(COLUMN_NAME, sa.Integer(), nullable=False, server_default="0"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_column(TABLE_NAME, COLUMN_NAME, if_exists=True)
