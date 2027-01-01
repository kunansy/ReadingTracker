"""Revision modules and a rolled-back migration context for the migration tests."""

import importlib.util
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy.engine import Connection

from tracker.common import database


VERSIONS = Path(__file__).resolve().parents[3] / "migrations/alembic/versions"


def load(filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        filename.removesuffix(".py"),
        VERSIONS / filename,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REVISION_0001 = load("0001_baseline.py")
REVISION_0002 = load("0002_sort_key.py")
REVISION_0003 = load("0003_chapter_length.py")
REVISION_0004 = load("0004_material_status_columns.py")
REVISION_0005 = load("0005_drop_statuses.py")
REVISION_0006 = load("0006_materials_completed_at_index.py")
REVISION_0007 = load("0007_drop_materials_index.py")
REVISION_0008 = load("0008_listing_indexes.py")
REVISION_0009 = load("0009_materials_tags_jsonb.py")
REVISION_0010 = load("0010_users.py")
REVISION_0011 = load("0011_users_session_version.py")
REVISION_0012 = load("0012_notes_links_count.py")
REVISION_0013 = load("0013_users_is_read_only.py")
REVISION_0014 = load("0014_material_uniqueness.py")
REVISION_0015 = load("0015_drop_repeat_notes_matview.py")
REVISION_0016 = load("0016_achievements.py")
REVISION_0017 = load("0017_pg_trgm.py")
REVISION_0018 = load("0018_rereads.py")
REVISION_0019 = load("0019_notes_markdown.py")
REVISION_0020 = load("0020_notes_formulas.py")
REVISION_0021 = load("0021_notes_number_identity.py")
REVISION_0022 = load("0022_notes_added_at_index.py")
REVISION_0023 = load("0023_constraint_names.py")
REVISION_0024 = load("0024_timestamptz.py")
REVISION_0025 = load("0025_repeats_repeated_at_index.py")
REVISION_0026 = load("0026_notes_number_gapless.py")
ALL_REVISIONS = (
    REVISION_0001,
    REVISION_0002,
    REVISION_0003,
    REVISION_0004,
    REVISION_0005,
    REVISION_0006,
    REVISION_0007,
    REVISION_0008,
    REVISION_0009,
    REVISION_0010,
    REVISION_0011,
    REVISION_0012,
    REVISION_0013,
    REVISION_0014,
    REVISION_0015,
    REVISION_0016,
    REVISION_0017,
    REVISION_0018,
    REVISION_0019,
    REVISION_0020,
    REVISION_0021,
    REVISION_0022,
    REVISION_0023,
    REVISION_0024,
    REVISION_0025,
    REVISION_0026,
)


def downgrade_to(revision: ModuleType) -> None:
    """Run the downgrades from head down to `revision`, inside the current context."""
    for later in reversed(ALL_REVISIONS):
        if later is revision:
            return
        later.downgrade()


async def in_rolled_back_migration[T](check: Callable[[Connection], T]) -> T:
    """Run migration operations in a transaction that is always rolled back.

    PostgreSQL DDL is transactional, so the database stays at head even if `check` fails.
    """
    async with database.engine.connect() as conn:
        trans = await conn.begin()
        try:

            def run(sync_conn: Connection) -> T:
                with Operations.context(MigrationContext.configure(sync_conn)):
                    return check(sync_conn)

            return await conn.run_sync(run)
        finally:
            await trans.rollback()
