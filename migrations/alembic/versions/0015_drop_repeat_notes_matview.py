"""Drop the materialized view of the notes to repeat.

Only the Telegram bot read it. The history of the repeats, note_repeats_history, stays.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

from migrations.alembic.sql import REPEAT_NOTES_MATVIEW_V2


revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mvw_repeat_notes")


def downgrade() -> None:
    op.execute(REPEAT_NOTES_MATVIEW_V2)
    op.execute("REFRESH MATERIALIZED VIEW mvw_repeat_notes")
