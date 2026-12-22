"""Enable pg_trgm: materials are searched by the similarity of the title.

The downgrade drops the extension even when it was installed before this revision.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op


revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
