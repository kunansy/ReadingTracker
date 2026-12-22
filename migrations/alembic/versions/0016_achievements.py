"""Add the table of the earned achievements.

It starts empty: the first award stores every achievement the history has earned.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "achievements"


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("achievement_id", UUID(), primary_key=True),
        sa.Column("kind", sa.Unicode(64), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column(
            "period",
            sa.Date(),
            nullable=True,
            comment="Week or month of a periodic one",
        ),
        sa.Column("earned_at", sa.Date(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "kind",
            "threshold",
            "period",
            name="uix_achievements_kind_threshold_period",
            postgresql_nulls_not_distinct=True,
        ),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table(TABLE_NAME, if_exists=True)
