"""Add the users who may log in to the tracker.

Both directions tolerate the table being in the other state: restoring a backup taken
before this revision puts alembic_version back to 0009 while leaving the table in place,
and the next start upgrades again.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "users"


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("user_id", postgresql.UUID(), nullable=False),
        sa.Column("username", sa.Unicode(64), nullable=False),
        sa.Column("password_hash", sa.Unicode(256), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("username", name="uix_users_username"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table(TABLE_NAME, if_exists=True)
