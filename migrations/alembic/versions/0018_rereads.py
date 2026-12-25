"""Add the rereads of completed materials and mark their records in the reading log.

The downgrade deletes the records of the rereads: without the mark they would count
as pages of the first reading.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "rereads"
LOG_TABLE_NAME = "reading_log"
LOG_COLUMN_NAME = "reread_id"
LOG_INDEX_NAME = "ix_reading_log_reread_id"
# A repeated downgrade finds no column: the statement inside is planned only when run.
DELETE_REREAD_RECORDS = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'reading_log' AND column_name = 'reread_id'
    ) THEN
        DELETE FROM reading_log WHERE reread_id IS NOT NULL;
    END IF;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        TABLE_NAME,
        sa.Column("reread_id", UUID(), primary_key=True),
        sa.Column("material_id", UUID(), nullable=False),
        sa.Column("started_at", sa.Date(), nullable=False),
        sa.Column("completed_at", sa.Date(), nullable=True),
        sa.Column(
            "sort_key",
            sa.Unicode(512, collation="C"),
            nullable=False,
            unique=True,
        ),
        if_not_exists=True,
    )
    op.create_index(
        "ix_rereads_material_id_sort_key",
        TABLE_NAME,
        ["material_id", "sort_key"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_rereads_open_sort_key",
        TABLE_NAME,
        ["sort_key"],
        postgresql_where=sa.text("completed_at IS NULL"),
        if_not_exists=True,
    )
    op.create_index(
        "uix_rereads_open",
        TABLE_NAME,
        ["material_id"],
        unique=True,
        postgresql_where=sa.text("completed_at IS NULL"),
        if_not_exists=True,
    )
    op.add_column(
        LOG_TABLE_NAME,
        sa.Column(
            LOG_COLUMN_NAME,
            UUID(),
            nullable=True,
            comment="Null in the first reading",
        ),
        if_not_exists=True,
    )
    op.create_index(
        LOG_INDEX_NAME,
        LOG_TABLE_NAME,
        [LOG_COLUMN_NAME],
        postgresql_where=sa.text("reread_id IS NOT NULL"),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.execute(DELETE_REREAD_RECORDS)
    op.drop_index(LOG_INDEX_NAME, table_name=LOG_TABLE_NAME, if_exists=True)
    op.drop_column(LOG_TABLE_NAME, LOG_COLUMN_NAME, if_exists=True)
    op.drop_table(TABLE_NAME, if_exists=True)
