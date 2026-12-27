"""Name the constraints by the naming convention of the metadata.

Only a constraint that has the other name is renamed: on a new database the earlier
revisions have already named some of them by the convention, which Alembic applies.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UNIQUE_COLUMNS = (
    ("cards", "sort_key"),
    ("materials", "sort_key"),
    ("notes", "sort_key"),
    ("notes", "title"),
    ("reading_log", "sort_key"),
    ("rereads", "sort_key"),
)
TABLES = (
    "achievements",
    "cards",
    "materials",
    "note_repeats_history",
    "notes",
    "reading_log",
    "repeats",
    "rereads",
    "users",
)
# (table, the name given by PostgreSQL, the name by the convention)
CONSTRAINTS = (
    *((table, f"{table}_pkey", f"pk_{table}") for table in TABLES),
    *(
        (table, f"{table}_{column}_key", f"uix_{table}_{column}")
        for table, column in UNIQUE_COLUMNS
    ),
)
CONSTRAINT_NAMES = sa.text(
    "SELECT conname FROM pg_constraint "
    "WHERE connamespace = current_schema()::regnamespace",
)


def _rename(table: str, *, name: str, new_name: str, existing: set[str]) -> None:
    if name in existing:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {name} TO {new_name}")


def upgrade() -> None:
    existing = set(op.get_bind().scalars(CONSTRAINT_NAMES))
    for table, default_name, name in CONSTRAINTS:
        _rename(table, name=default_name, new_name=name, existing=existing)


def downgrade() -> None:
    existing = set(op.get_bind().scalars(CONSTRAINT_NAMES))
    for table, default_name, name in CONSTRAINTS:
        _rename(table, name=name, new_name=default_name, existing=existing)
