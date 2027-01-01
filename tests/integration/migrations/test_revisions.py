import datetime
import uuid
from typing import Any

import orjson
import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from tests.integration.migrations import revisions
from tests.integration.migrations.helpers import moment_columns, naive_utc, next_note_number
from tests.integration.migrations.revisions import (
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
    REVISION_0021,
    REVISION_0022,
    REVISION_0023,
    REVISION_0024,
    REVISION_0025,
    REVISION_0026,
    in_rolled_back_migration,
)
from tests.link_cases import CANONICAL_LINK_CASES
from tracker.common import sort_keys
from tracker.models import enums, models


ADDED_AT = datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)
STARTED_AT = datetime.datetime(2024, 1, 4, tzinfo=datetime.UTC)
COMPLETED_AT = datetime.datetime(2024, 2, 5, tzinfo=datetime.UTC)

MATERIAL_STATUSES = sa.text(
    "SELECT material_id, started_at, completed_at FROM materials "
    "WHERE started_at IS NOT NULL ORDER BY material_id",
)
LEGACY_STATUSES = sa.text(
    "SELECT material_id, started_at, completed_at FROM statuses ORDER BY material_id",
)
MATVIEW_STATUSES = sa.text(
    "SELECT material_status, count(*) FROM mvw_repeat_notes "
    "GROUP BY material_status ORDER BY material_status",
)


def _rows(conn: Connection, query: sa.TextClause) -> list[tuple]:
    return [tuple(row) for row in conn.execute(query).all()]


def _as_naive(row: tuple) -> tuple:
    """The id, the start and the completion of a material before the revision 0024."""
    material_id, started_at, completed_at = row
    return material_id, naive_utc(started_at), naive_utc(completed_at)


def _insert_material(
    conn: Connection,
    *,
    started_at: datetime.datetime | None = None,
    completed_at: datetime.datetime | None = None,
    added_at: datetime.datetime = ADDED_AT,
    title: str | None = None,
    authors: str = "Author",
    link: str | None = None,
) -> uuid.UUID:
    material_id = uuid.uuid4()
    conn.execute(
        models.Materials.insert().values(
            material_id=material_id,
            title=title or f"Material {material_id}",
            authors=authors,
            link=link,
            pages=10,
            material_type=enums.MaterialTypesEnum.book,
            added_at=added_at,
            is_outlined=False,
            started_at=started_at,
            completed_at=completed_at,
            sort_key=sort_keys.material_sort_key(
                added_at=added_at,
                material_id=material_id,
            ),
        ),
    )
    return material_id


def _insert_note(
    conn: Connection,
    *,
    material_id: uuid.UUID,
    chapter: str = "1",
    **columns: Any,
) -> uuid.UUID:
    note_id = uuid.uuid4()
    if "note_number" not in columns:
        columns["note_number"] = next_note_number(conn)
    conn.execute(
        models.Notes.insert().values(
            note_id=note_id,
            material_id=material_id,
            content="Migration note.",
            chapter=chapter,
            page=1,
            tags=[],
            sort_key=sort_keys.note_sort_key(
                material_id=material_id,
                chapter=chapter,
                page=1,
                note_id=note_id,
            ),
            **columns,
        ),
    )
    return note_id


def _seed_materials(conn: Connection) -> dict[str, tuple]:
    """A queued, a reading and a completed material with one note each, keyed by state."""
    states = {
        "queued": (None, None),
        "reading": (STARTED_AT, None),
        "completed": (STARTED_AT, COMPLETED_AT),
    }
    seeded = {}
    for state, (started_at, completed_at) in states.items():
        material_id = _insert_material(
            conn,
            started_at=started_at,
            completed_at=completed_at,
        )
        _insert_note(conn, material_id=material_id)
        seeded[state] = (material_id, started_at, completed_at)
    return seeded


def _chapter_length(conn: Connection) -> int:
    return conn.scalar(
        sa.text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_name = 'notes' AND column_name = 'chapter'",
        ),
    )


def _has_matview(conn: Connection) -> bool:
    return conn.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM pg_matviews WHERE matviewname = 'mvw_repeat_notes')",
        ),
    )


def _columns(conn: Connection, table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(conn).get_columns(table)}


async def test_0003_downgrade_restores_the_old_chapter_length():
    def check(conn: Connection) -> tuple[int, bool]:
        revisions.downgrade_to(REVISION_0002)
        return _chapter_length(conn), _has_matview(conn)

    assert await in_rolled_back_migration(check) == (
        REVISION_0003.OLD_CHAPTER_LENGTH,
        True,
    )


async def test_0003_upgrade_refuses_a_chapter_over_the_limit():
    def check(conn: Connection) -> int:
        revisions.downgrade_to(REVISION_0002)
        material_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, "
                "is_deleted, sort_key) VALUES (gen_random_uuid(), :material_id, 'Note', "
                ":added_at, :chapter, 1, false, 'key')",
            ),
            {
                "material_id": material_id,
                "added_at": naive_utc(ADDED_AT),
                "chapter": "1" * (REVISION_0003.MAX_CHAPTER_LENGTH + 1),
            },
        )

        with pytest.raises(
            RuntimeError,
            match="1 notes have a chapter over 256 characters",
        ):
            REVISION_0003.upgrade()
        return _chapter_length(conn)

    assert await in_rolled_back_migration(check) == REVISION_0003.OLD_CHAPTER_LENGTH


async def test_0003_upgrade_keeps_a_chapter_exactly_at_the_limit():
    chapter = "я" * REVISION_0003.MAX_CHAPTER_LENGTH

    def check(conn: Connection) -> tuple[int, bool, str]:
        revisions.downgrade_to(REVISION_0002)
        conn.execute(
            sa.text(
                "INSERT INTO notes (note_id, material_id, content, added_at, chapter, page, "
                "is_deleted, sort_key) VALUES (gen_random_uuid(), gen_random_uuid(), 'Note', "
                ":added_at, :chapter, 1, false, 'key')",
            ),
            {"added_at": naive_utc(ADDED_AT), "chapter": chapter},
        )

        REVISION_0003.upgrade()
        return (
            _chapter_length(conn),
            _has_matview(conn),
            conn.scalar(sa.text("SELECT chapter FROM notes")),
        )

    assert await in_rolled_back_migration(check) == (
        REVISION_0003.MAX_CHAPTER_LENGTH,
        True,
        chapter,
    )


async def test_0003_upgrade_on_an_empty_table_leaves_a_populated_matview():
    def check(conn: Connection) -> tuple[int, bool]:
        revisions.downgrade_to(REVISION_0002)
        REVISION_0003.upgrade()
        populated = conn.scalar(
            sa.text(
                "SELECT ispopulated FROM pg_matviews WHERE matviewname = 'mvw_repeat_notes'",
            ),
        )
        return _chapter_length(conn), populated

    assert await in_rolled_back_migration(check) == (
        REVISION_0003.MAX_CHAPTER_LENGTH,
        True,
    )


def test_0003_limit_matches_the_model():
    assert REVISION_0003.MAX_CHAPTER_LENGTH == models.MAX_CHAPTER_LENGTH
    assert models.Notes.c.chapter.type.length == models.MAX_CHAPTER_LENGTH


async def test_0005_and_0004_downgrade_restore_statuses_from_materials():
    def check(conn: Connection) -> tuple:
        seeded = _seed_materials(conn)
        revisions.downgrade_to(REVISION_0003)
        status_ids = tuple(
            conn.execute(
                sa.text("SELECT count(*), count(DISTINCT status_id) FROM statuses"),
            ).one(),
        )
        return (
            seeded,
            _rows(conn, LEGACY_STATUSES),
            status_ids,
            _columns(conn, "materials"),
        )

    seeded, restored, status_ids, columns = await in_rolled_back_migration(check)

    assert restored == sorted([_as_naive(seeded["reading"]), _as_naive(seeded["completed"])])
    assert status_ids == (2, 2)
    assert {"started_at", "completed_at"}.isdisjoint(columns)


async def test_0004_and_0005_round_trip_keeps_statuses_and_the_matview():
    def check(conn: Connection) -> tuple:
        seeded = _seed_materials(conn)
        revisions.downgrade_to(REVISION_0014)
        conn.execute(sa.text("REFRESH MATERIALIZED VIEW mvw_repeat_notes"))
        matview_before = _rows(conn, MATVIEW_STATUSES)

        revisions.downgrade_to(REVISION_0003)
        legacy_matview = _rows(conn, MATVIEW_STATUSES)
        REVISION_0004.upgrade()
        REVISION_0005.upgrade()

        return (
            seeded,
            _rows(conn, MATERIAL_STATUSES),
            matview_before,
            legacy_matview,
            _rows(conn, MATVIEW_STATUSES),
            sa.inspect(conn).has_table("statuses"),
        )

    (
        seeded,
        statuses_after,
        matview_before,
        legacy_matview,
        matview_after,
        has_statuses,
    ) = await in_rolled_back_migration(check)

    expected_matview = [("completed", 1), ("queue", 1), ("reading", 1)]
    assert statuses_after == sorted(
        [_as_naive(seeded["reading"]), _as_naive(seeded["completed"])]
    )
    assert matview_before == legacy_matview == matview_after == expected_matview
    assert has_statuses is False


async def test_0004_upgrade_on_empty_tables_adds_the_columns():
    def check(conn: Connection) -> tuple[set[str], list[tuple]]:
        revisions.downgrade_to(REVISION_0003)
        REVISION_0004.upgrade()
        return _columns(conn, "materials"), _rows(conn, MATVIEW_STATUSES)

    columns, matview = await in_rolled_back_migration(check)

    assert {"started_at", "completed_at"} <= columns
    assert matview == []


async def test_0004_upgrade_aborts_on_a_status_without_a_material():
    def check(conn: Connection) -> set[str]:
        revisions.downgrade_to(REVISION_0003)
        conn.execute(
            sa.text(
                "INSERT INTO statuses (status_id, material_id, started_at) "
                "VALUES (gen_random_uuid(), gen_random_uuid(), :started_at)",
            ),
            {"started_at": naive_utc(STARTED_AT)},
        )

        with pytest.raises(RuntimeError, match="1 statuses reference missing materials"):
            REVISION_0004.upgrade()

        return _columns(conn, "materials")

    columns = await in_rolled_back_migration(check)

    assert {"started_at", "completed_at"}.isdisjoint(columns)


async def test_0005_downgrade_drops_a_completion_without_a_start_current_behaviour():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple]]:
        _insert_material(conn, started_at=None, completed_at=COMPLETED_AT)
        revisions.downgrade_to(REVISION_0003)
        REVISION_0004.upgrade()
        return _rows(conn, LEGACY_STATUSES), _rows(
            conn,
            sa.text("SELECT started_at, completed_at FROM materials"),
        )

    statuses, materials = await in_rolled_back_migration(check)

    # statuses.started_at is NOT NULL, so such a material cannot be carried over
    assert statuses == []
    assert materials == [(None, None)]


def _completed_at_index(conn: Connection) -> list[dict]:
    return [
        index
        for index in sa.inspect(conn).get_indexes("materials")
        if index["name"] == REVISION_0006.INDEX_NAME
    ]


async def test_0006_downgrade_drops_and_upgrade_restores_the_partial_index():
    def check(conn: Connection) -> tuple[list[dict], list[dict], str]:
        revisions.downgrade_to(REVISION_0005)
        dropped = _completed_at_index(conn)
        REVISION_0006.upgrade()
        definition = conn.scalar(
            sa.text("SELECT indexdef FROM pg_indexes WHERE indexname = :name"),
            {"name": REVISION_0006.INDEX_NAME},
        )
        return dropped, _completed_at_index(conn), definition

    dropped, restored, definition = await in_rolled_back_migration(check)

    assert dropped == []
    assert [index["column_names"] for index in restored] == [["completed_at"]]
    assert definition.endswith("WHERE (completed_at IS NOT NULL)")


def _next_index(conn: Connection) -> int:
    return conn.execute(sa.text("SELECT nextval('materials_index_seq')")).scalar_one()


async def test_0007_downgrade_numbers_materials_by_sort_key_and_upgrade_drops_the_column():
    def check(conn: Connection) -> tuple:
        ids = [
            _insert_material(conn, added_at=ADDED_AT + datetime.timedelta(days=offset))
            for offset in (2, 0, 1)
        ]
        REVISION_0007.downgrade()
        indexes = dict(_rows(conn, sa.text('SELECT material_id, "index" FROM materials')))
        constraints = {
            constraint["name"]
            for constraint in sa.inspect(conn).get_unique_constraints("materials")
        }
        [index_column] = [
            column
            for column in sa.inspect(conn).get_columns("materials")
            if column["name"] == REVISION_0007.COLUMN_NAME
        ]
        next_index = _next_index(conn)
        REVISION_0007.upgrade()
        sequences = conn.scalar(
            sa.text(
                "SELECT count(*) FROM pg_class "
                "WHERE relkind = 'S' AND relname = 'materials_index_seq'",
            ),
        )
        return (
            [indexes[material_id] for material_id in ids],
            constraints,
            index_column["nullable"],
            next_index,
            _columns(conn, "materials"),
            sequences,
        )

    (
        indexes,
        constraints,
        nullable,
        next_index,
        columns,
        sequences,
    ) = await in_rolled_back_migration(check)

    assert indexes == [3, 1, 2]
    assert REVISION_0007.CONSTRAINT_NAME in constraints
    assert nullable is False
    assert next_index == 4
    assert REVISION_0007.COLUMN_NAME not in columns
    assert sequences == 0


async def test_0007_downgrade_on_an_empty_table_starts_the_sequence_at_one():
    def check(conn: Connection) -> int:
        REVISION_0007.downgrade()
        return _next_index(conn)

    assert await in_rolled_back_migration(check) == 1


def _index_definitions(conn: Connection) -> dict[str, str]:
    rows = conn.execute(
        sa.text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE tablename IN ('materials', 'reading_log', 'notes') "
            "AND indexname LIKE 'ix\\_%'",
        ),
    )
    return {name: definition.split(" USING btree ", 1)[1] for name, definition in rows}


LISTING_INDEXES_AT_0008 = {
    REVISION_0008.READING_LOG_INDEX_NAME: "(date, sort_key)",
    REVISION_0008.COMPLETED_INDEX_NAME: (
        "(completed_at, sort_key) WHERE (completed_at IS NOT NULL)"
    ),
    REVISION_0008.STARTED_INDEX_NAME: "(started_at, sort_key) WHERE (started_at IS NOT NULL)",
    REVISION_0008.LINKS_INDEX_NAME: "(link_id, note_number, sort_key)",
}


async def test_0008_replaces_the_completed_at_index_by_the_listing_indexes():
    def check(conn: Connection) -> tuple[dict[str, str], dict[str, str]]:
        revisions.downgrade_to(REVISION_0007)
        at_0007 = _index_definitions(conn)
        REVISION_0008.upgrade()
        return at_0007, _index_definitions(conn)

    at_0007, at_0008 = await in_rolled_back_migration(check)

    assert REVISION_0008.COMPLETED_AT_INDEX_NAME in at_0007
    assert not set(LISTING_INDEXES_AT_0008) & set(at_0007)
    assert REVISION_0008.COMPLETED_AT_INDEX_NAME not in at_0008
    assert {
        name: at_0008[name] for name in LISTING_INDEXES_AT_0008
    } == LISTING_INDEXES_AT_0008
    assert set(at_0008) - set(LISTING_INDEXES_AT_0008) == set(at_0007) - {
        REVISION_0008.COMPLETED_AT_INDEX_NAME,
    }


def _tags(conn: Connection, table: str, key: str, ids: list[uuid.UUID]) -> list:
    tags = dict(_rows(conn, sa.text(f"SELECT {key}, tags FROM {table}")))
    return [tags[row_id] for row_id in ids]


def _tags_column(conn: Connection, table: str) -> tuple[str, str, str | None]:
    row = conn.execute(
        sa.text(
            "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = :table AND column_name = 'tags'",
        ),
        {"table": table},
    ).one()
    return tuple(row)


def _set_tags(
    conn: Connection, table: str, key: str, row_id: uuid.UUID, tags: str | None
) -> None:
    conn.execute(
        sa.text(
            f"UPDATE {table} SET tags = CAST(:tags AS {_TAGS_CAST[table]}) WHERE {key} = :id"
        ),
        {"tags": tags, "id": row_id},
    )


_TAGS_CAST = {"materials": "varchar", "notes": "jsonb"}


async def test_0009_upgrade_splits_and_normalizes_the_material_tags():
    stored = [
        "Код, Практика",
        " b ,a,, A ",
        "c++, machine learning, data-science",
        "++, -a-, A_",
        "ab, a_b",
        "  ,  ",
        "",
        None,
    ]

    def check(conn: Connection) -> tuple[list, tuple]:
        REVISION_0009.downgrade()
        ids = [_insert_material(conn) for _ in stored]
        for material_id, tags in zip(ids, stored, strict=True):
            _set_tags(conn, "materials", "material_id", material_id, tags)
        REVISION_0009.upgrade()
        return _tags(conn, "materials", "material_id", ids), _tags_column(
            conn, "materials"
        )

    tags, column = await in_rolled_back_migration(check)

    assert column == ("jsonb", "NO", "'[]'::jsonb")
    assert tags == [
        ["код", "практика"],
        ["a", "b"],
        ["c", "data_science", "machine_learning"],
        ["a"],
        ["a_b", "ab"],
        [],
        [],
        [],
    ]


async def test_0009_upgrade_keeps_the_first_32_material_tags():
    stored = ", ".join(f"t{i:02}" for i in range(33))

    def check(conn: Connection) -> list:
        REVISION_0009.downgrade()
        material_id = _insert_material(conn)
        _set_tags(conn, "materials", "material_id", material_id, stored)
        REVISION_0009.upgrade()
        return _tags(conn, "materials", "material_id", [material_id])

    [tags] = await in_rolled_back_migration(check)

    assert tags == [f"t{i:02}" for i in range(32)]


async def test_0009_upgrade_normalizes_the_note_tags():
    stored = [
        '["a", "b"]',
        '["B", "a", "a", "", " c "]',
        "[]",
        "null",
        None,
        '"x"',
        '{"a": 1}',
        '["sci-fi", "a b", "#x", "X", "++"]',
        orjson.dumps(["b" * 127 + "-x", "a" * 130]).decode(),
        orjson.dumps([f"t{i:02}" for i in range(33)]).decode(),
    ]

    def check(conn: Connection) -> tuple[list, tuple]:
        REVISION_0009.downgrade()
        material_id = _insert_material(conn)
        ids = [_insert_note(conn, material_id=material_id) for _ in stored]
        for note_id, tags in zip(ids, stored, strict=True):
            _set_tags(conn, "notes", "note_id", note_id, tags)
        REVISION_0009.upgrade()
        return _tags(conn, "notes", "note_id", ids), _tags_column(conn, "notes")

    tags, column = await in_rolled_back_migration(check)

    assert column == ("jsonb", "NO", "'[]'::jsonb")
    assert tags == [
        ["a", "b"],
        ["a", "b", "c"],
        [],
        [],
        [],
        [],
        [],
        ["a_b", "sci_fi", "x"],
        ["a" * 128, "b" * 127],
        [f"t{i:02}" for i in range(32)],
    ]


async def test_0009_downgrade_joins_the_material_tags_back_into_a_string():
    stored = [["b", "a"], []]

    def check(conn: Connection) -> tuple[list, tuple, tuple]:
        ids = [_insert_material(conn) for _ in stored]
        for material_id, tags in zip(ids, stored, strict=True):
            conn.execute(
                models.Materials.update()
                .values(tags=tags)
                .where(models.Materials.c.material_id == material_id),
            )
        REVISION_0009.downgrade()
        return (
            _tags(conn, "materials", "material_id", ids),
            _tags_column(conn, "materials"),
            _tags_column(conn, "notes"),
        )

    tags, materials_column, notes_column = await in_rolled_back_migration(check)

    assert materials_column == ("character varying", "YES", None)
    assert notes_column == ("jsonb", "YES", None)
    assert tags == ["a, b", None]


async def test_0009_upgrade_trims_whitespace_around_material_strings():
    def check(conn: Connection) -> tuple:
        REVISION_0009.downgrade()
        material_id = _insert_material(conn)
        conn.execute(
            sa.text(
                "UPDATE materials SET title = :title, authors = :authors, link = :link "
                "WHERE material_id = :material_id",
            ),
            {
                "title": "  Padded title\n",
                "authors": "\tAuthor ",
                "link": " https://example.com ",
                "material_id": material_id,
            },
        )
        REVISION_0009.upgrade()
        return tuple(
            conn.execute(
                sa.text(
                    "SELECT title, authors, link FROM materials "
                    "WHERE material_id = :material_id",
                ),
                {"material_id": material_id},
            ).one(),
        )

    assert await in_rolled_back_migration(check) == (
        "Padded title",
        "Author",
        "https://example.com",
    )


USERS_COLUMNS = sa.text(
    "SELECT column_name, data_type, character_maximum_length, is_nullable "
    "FROM information_schema.columns WHERE table_name = 'users' ORDER BY ordinal_position",
)
USERS_CONSTRAINTS = sa.text(
    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
    "WHERE conrelid = 'users'::regclass AND contype IN ('p', 'u') ORDER BY conname",
)
USERS_EXIST = sa.text("SELECT to_regclass('users') IS NOT NULL")


def _insert_user(conn: Connection, username: str = "reader") -> None:
    conn.execute(
        models.Users.insert().values(
            username=username, password_hash="hash", created_at=ADDED_AT
        ),
    )


async def test_0010_downgrade_drops_and_upgrade_creates_the_users_table():
    def check(conn: Connection) -> tuple[bool, list[tuple], list[tuple]]:
        REVISION_0010.downgrade()
        exists_at_0009 = conn.execute(USERS_EXIST).scalar_one()
        REVISION_0010.upgrade()
        return exists_at_0009, _rows(conn, USERS_COLUMNS), _rows(conn, USERS_CONSTRAINTS)

    exists_at_0009, columns, constraints = await in_rolled_back_migration(check)

    assert exists_at_0009 is False
    assert columns == [
        ("user_id", "uuid", None, "NO"),
        ("username", "character varying", 64, "NO"),
        ("password_hash", "character varying", 256, "NO"),
        ("created_at", "timestamp without time zone", None, "NO"),
    ]
    assert constraints == [
        ("uix_users_username", "UNIQUE (username)"),
        ("users_pkey", "PRIMARY KEY (user_id)"),
    ]


async def test_0010_upgrade_over_an_existing_table_keeps_the_users():
    def check(conn: Connection) -> list[tuple]:
        _insert_user(conn)
        REVISION_0010.upgrade()
        return _rows(conn, sa.text("SELECT username, password_hash FROM users"))

    assert await in_rolled_back_migration(check) == [("reader", "hash")]


async def test_0010_downgrade_without_the_table_is_a_no_op():
    def check(conn: Connection) -> bool:
        REVISION_0010.downgrade()
        REVISION_0010.downgrade()
        return conn.execute(USERS_EXIST).scalar_one()

    assert await in_rolled_back_migration(check) is False


async def test_0010_rejects_a_duplicate_username():
    def check(conn: Connection) -> None:
        _insert_user(conn)
        _insert_user(conn)

    with pytest.raises(sa.exc.IntegrityError, match="uix_users_username"):
        await in_rolled_back_migration(check)


SESSION_VERSION_COLUMN = sa.text(
    "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
    "WHERE table_name = 'users' AND column_name = 'session_version'",
)
SESSION_VERSIONS = sa.text("SELECT username, session_version FROM users")


async def test_0011_downgrade_drops_and_upgrade_adds_the_session_version():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple], list[tuple]]:
        _insert_user(conn)
        REVISION_0011.downgrade()
        column_at_0010 = _rows(conn, SESSION_VERSION_COLUMN)
        REVISION_0011.upgrade()
        return (
            column_at_0010,
            _rows(conn, SESSION_VERSION_COLUMN),
            _rows(conn, SESSION_VERSIONS),
        )

    column_at_0010, column, users = await in_rolled_back_migration(check)

    assert column_at_0010 == []
    assert column == [("integer", "NO", "0")]
    assert users == [("reader", 0)]


async def test_0011_upgrade_over_an_existing_column_keeps_the_versions():
    def check(conn: Connection) -> list[tuple]:
        _insert_user(conn)
        conn.execute(sa.text("UPDATE users SET session_version = 5"))
        REVISION_0011.upgrade()
        return _rows(conn, SESSION_VERSIONS)

    assert await in_rolled_back_migration(check) == [("reader", 5)]


async def test_0011_downgrade_without_the_column_is_a_no_op():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0011.downgrade()
        REVISION_0011.downgrade()
        return _rows(conn, SESSION_VERSION_COLUMN)

    assert await in_rolled_back_migration(check) == []


LINKS_COUNT_COLUMN = sa.text(
    "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
    "WHERE table_name = 'notes' AND column_name = 'links_count'",
)


def _link(conn: Connection, note_id: uuid.UUID, link_id: uuid.UUID, **values) -> None:
    conn.execute(
        models.Notes.update()
        .values(link_id=link_id, **values)
        .where(models.Notes.c.note_id == note_id),
    )


def _links_counts(conn: Connection) -> dict[uuid.UUID, int]:
    return dict(_rows(conn, sa.text("SELECT note_id, links_count FROM notes")))


async def test_0012_downgrade_drops_and_upgrade_adds_the_links_count():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple]]:
        REVISION_0012.downgrade()
        column_at_0011 = _rows(conn, LINKS_COUNT_COLUMN)
        REVISION_0012.upgrade()
        return column_at_0011, _rows(conn, LINKS_COUNT_COLUMN)

    column_at_0011, column = await in_rolled_back_migration(check)

    assert column_at_0011 == []
    assert column == [("integer", "NO", "0")]


async def test_0012_upgrade_counts_the_live_links_of_the_existing_notes():
    def check(conn: Connection) -> tuple[dict[str, uuid.UUID], dict[uuid.UUID, int]]:
        material_id = _insert_material(conn)
        names = ("target", "other", "lonely", "live", "second", "deleted", "to_other")
        ids = {name: _insert_note(conn, material_id=material_id) for name in names}
        _link(conn, ids["live"], ids["target"])
        _link(conn, ids["second"], ids["target"])
        _link(conn, ids["deleted"], ids["target"], is_deleted=True)
        _link(conn, ids["to_other"], ids["other"])
        # the state a database of 0011 is in: no count is kept yet
        REVISION_0012.downgrade()
        REVISION_0012.upgrade()
        return ids, _links_counts(conn)

    ids, counts = await in_rolled_back_migration(check)

    assert {name: counts[note_id] for name, note_id in ids.items()} == {
        "target": 2,
        "other": 1,
        "lonely": 0,
        "live": 0,
        "second": 0,
        "deleted": 0,
        "to_other": 0,
    }


async def test_0012_upgrade_counts_the_links_to_a_deleted_note():
    def check(conn: Connection) -> tuple[uuid.UUID, dict[uuid.UUID, int]]:
        material_id = _insert_material(conn)
        target = _insert_note(conn, material_id=material_id)
        _link(conn, _insert_note(conn, material_id=material_id), target)
        conn.execute(sa.text("UPDATE notes SET is_deleted = true WHERE link_id IS NULL"))
        REVISION_0012.downgrade()
        REVISION_0012.upgrade()
        return target, _links_counts(conn)

    target, counts = await in_rolled_back_migration(check)

    assert counts[target] == 1


async def test_0012_upgrade_of_an_empty_table_adds_the_column():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0012.downgrade()
        REVISION_0012.upgrade()
        return _rows(conn, sa.text("SELECT count(*) FROM notes"))

    assert await in_rolled_back_migration(check) == [(0,)]


async def test_0012_upgrade_over_an_existing_column_repairs_the_counts():
    def check(conn: Connection) -> tuple[uuid.UUID, uuid.UUID, dict[uuid.UUID, int]]:
        material_id = _insert_material(conn)
        target = _insert_note(conn, material_id=material_id)
        unlinked = _insert_note(conn, material_id=material_id)
        _link(conn, _insert_note(conn, material_id=material_id), target)
        conn.execute(sa.text("UPDATE notes SET links_count = 9"))
        REVISION_0012.upgrade()
        return target, unlinked, _links_counts(conn)

    target, unlinked, counts = await in_rolled_back_migration(check)

    assert (counts[target], counts[unlinked]) == (1, 0)


async def test_0012_downgrade_without_the_column_is_a_no_op():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0012.downgrade()
        REVISION_0012.downgrade()
        return _rows(conn, LINKS_COUNT_COLUMN)

    assert await in_rolled_back_migration(check) == []


IS_READ_ONLY_COLUMN = sa.text(
    "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
    "WHERE table_name = 'users' AND column_name = 'is_read_only'",
)
READ_ONLY_FLAGS = sa.text("SELECT username, is_read_only FROM users")


async def test_0013_downgrade_drops_and_upgrade_adds_the_read_only_flag():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple], list[tuple]]:
        _insert_user(conn)
        REVISION_0013.downgrade()
        column_at_0012 = _rows(conn, IS_READ_ONLY_COLUMN)
        REVISION_0013.upgrade()
        return (
            column_at_0012,
            _rows(conn, IS_READ_ONLY_COLUMN),
            _rows(conn, READ_ONLY_FLAGS),
        )

    column_at_0012, column, users = await in_rolled_back_migration(check)

    assert column_at_0012 == []
    assert column == [("boolean", "NO", "false")]
    assert users == [("reader", False)]


async def test_0013_upgrade_over_an_existing_column_keeps_the_flags():
    def check(conn: Connection) -> list[tuple]:
        _insert_user(conn)
        conn.execute(sa.text("UPDATE users SET is_read_only = true"))
        REVISION_0013.upgrade()
        return _rows(conn, READ_ONLY_FLAGS)

    assert await in_rolled_back_migration(check) == [("reader", True)]


async def test_0013_downgrade_without_the_column_is_a_no_op():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0013.downgrade()
        REVISION_0013.downgrade()
        return _rows(conn, IS_READ_ONLY_COLUMN)

    assert await in_rolled_back_migration(check) == []


UNIQUE_INDEXES = {
    "uix_materials_link": "(link)",
    "uix_materials_type_authors_title": "(material_type, authors, title) WHERE (link IS NULL)",
}


def _uniqueness(conn: Connection) -> tuple[bool, dict[str, str]]:
    """Whether the old constraint exists, and the definitions of the new unique indexes."""
    constraints = conn.execute(
        sa.text("SELECT conname FROM pg_constraint WHERE conrelid = 'materials'::regclass"),
    ).scalars()
    indexes = conn.execute(
        sa.text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE tablename = 'materials' AND indexname LIKE 'uix\\_materials\\_%' "
            "AND indexname <> 'uix_materials_sort_key' "
            "AND indexdef LIKE 'CREATE UNIQUE INDEX %'",
        ),
    )
    return (
        "uix_material" in set(constraints),
        {name: definition.split(" USING btree ", 1)[1] for name, definition in indexes},
    )


def _links(conn: Connection) -> dict[uuid.UUID, str | None]:
    return dict(_rows(conn, sa.text("SELECT material_id, link FROM materials")))


async def test_0014_upgrade_rewrites_the_links_to_the_canonical_form():
    def check(conn: Connection) -> None:
        for link, expected in CANONICAL_LINK_CASES:
            REVISION_0014.downgrade()
            material_id = _insert_material(conn, link=link)
            REVISION_0014.upgrade()
            assert _links(conn) == {material_id: expected}
            conn.execute(models.Materials.delete())

    await in_rolled_back_migration(check)


async def test_0014_upgrade_keeps_a_material_without_a_link():
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        material_id = _insert_material(conn)
        REVISION_0014.upgrade()
        assert _links(conn) == {material_id: None}

    await in_rolled_back_migration(check)


async def test_0014_replaces_the_constraint_by_the_two_indexes_and_back():
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        assert _uniqueness(conn) == (True, {})
        REVISION_0014.upgrade()
        assert _uniqueness(conn) == (False, UNIQUE_INDEXES)

    await in_rolled_back_migration(check)


async def test_0014_upgrade_over_the_new_schema_is_a_no_op():
    def check(conn: Connection) -> None:
        REVISION_0014.upgrade()
        assert _uniqueness(conn) == (False, UNIQUE_INDEXES)

    await in_rolled_back_migration(check)


async def test_0014_downgrade_over_the_old_schema_is_a_no_op():
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        REVISION_0014.downgrade()
        assert _uniqueness(conn) == (True, {})

    await in_rolled_back_migration(check)


@pytest.mark.parametrize(
    "links",
    [
        ("https://habr.com/ru/articles/1/", "https://habr.com/ru/articles/1/"),
        ("https://youtu.be/X", "https://www.youtube.com/watch?v=X"),
        ("https://habr.com/ru/post/1/", "https://habr.com/ru/companies/X/articles/1/"),
    ],
    ids=["one-link", "one-video-under-two-spellings", "one-article-under-two-spellings"],
)
async def test_0014_upgrade_fails_on_two_materials_with_one_link(links):
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        ids = [_insert_material(conn, link=link) for link in links]

        with pytest.raises(REVISION_0014.DuplicateMaterialsError) as raised:
            REVISION_0014.upgrade()
        assert all(str(material_id) in str(raised.value) for material_id in ids)

    await in_rolled_back_migration(check)


async def test_0014_upgrade_fails_on_the_same_triple_without_links():
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        # the constraint of 0013 allows no such rows
        conn.execute(sa.text("ALTER TABLE materials DROP CONSTRAINT uix_material"))
        ids = [_insert_material(conn, title="Same title") for _ in range(2)]

        with pytest.raises(REVISION_0014.DuplicateMaterialsError) as raised:
            REVISION_0014.upgrade()
        assert all(str(material_id) in str(raised.value) for material_id in ids)

    await in_rolled_back_migration(check)


async def test_0014_downgrade_restores_the_old_rule():
    def check(conn: Connection) -> None:
        REVISION_0014.downgrade()
        _insert_material(conn, title="Same title", authors="First")

        with pytest.raises(sa.exc.IntegrityError, match="uix_material"):
            _insert_material(conn, title="Same title", authors="Second")

    await in_rolled_back_migration(check)


async def test_0014_downgrade_fails_when_two_materials_share_a_title_and_a_type():
    def check(conn: Connection) -> None:
        _insert_material(conn, title="Same title", authors="First")
        _insert_material(conn, title="Same title", authors="Second")

        with pytest.raises(sa.exc.IntegrityError, match="uix_material"):
            REVISION_0014.downgrade()

    await in_rolled_back_migration(check)


def _insert_note_repeat(conn: Connection) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO note_repeats_history (repeat_id, note_id, user_id, repeated_at) "
            "VALUES (gen_random_uuid(), gen_random_uuid(), 1, :repeated_at)",
        ),
        {"repeated_at": ADDED_AT},
    )


async def test_0015_upgrade_drops_the_matview_and_keeps_the_repeat_history():
    def check(conn: Connection) -> None:
        REVISION_0015.downgrade()
        _insert_note_repeat(conn)
        assert _has_matview(conn) is True

        REVISION_0015.upgrade()

        assert _has_matview(conn) is False
        assert conn.scalar(sa.text("SELECT count(*) FROM note_repeats_history")) == 1

    await in_rolled_back_migration(check)


async def test_0015_downgrade_restores_a_filled_matview():
    def check(conn: Connection) -> None:
        _seed_materials(conn)

        REVISION_0015.downgrade()

        assert _rows(conn, MATVIEW_STATUSES) == [
            ("completed", 1),
            ("queue", 1),
            ("reading", 1),
        ]

    await in_rolled_back_migration(check)


async def test_0015_upgrade_without_the_matview_is_a_no_op():
    def check(conn: Connection) -> None:
        REVISION_0015.upgrade()
        assert _has_matview(conn) is False

    await in_rolled_back_migration(check)


ACHIEVEMENTS_COLUMNS = sa.text(
    "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
    "WHERE table_name = 'achievements' ORDER BY ordinal_position",
)
INSERT_ACHIEVEMENT = sa.text(
    "INSERT INTO achievements (achievement_id, kind, threshold, period, earned_at) "
    "VALUES (gen_random_uuid(), 'notes_total', 1, :period, '2024-03-15')",
)


async def test_0016_downgrade_drops_and_upgrade_creates_the_achievements():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple]]:
        REVISION_0016.downgrade()
        columns_at_0015 = _rows(conn, ACHIEVEMENTS_COLUMNS)
        REVISION_0016.upgrade()
        return columns_at_0015, _rows(conn, ACHIEVEMENTS_COLUMNS)

    columns_at_0015, columns = await in_rolled_back_migration(check)

    assert columns_at_0015 == []
    assert columns == [
        ("achievement_id", "uuid", "NO"),
        ("kind", "character varying", "NO"),
        ("threshold", "integer", "NO"),
        ("period", "date", "YES"),
        ("earned_at", "date", "NO"),
        ("seen_at", "timestamp without time zone", "YES"),
    ]


@pytest.mark.parametrize(
    "period", [None, datetime.date(2024, 3, 11)], ids=["total", "week"]
)
async def test_0016_an_achievement_is_stored_once(period):
    def check(conn: Connection) -> None:
        REVISION_0016.downgrade()
        REVISION_0016.upgrade()
        conn.execute(INSERT_ACHIEVEMENT, {"period": period})
        conn.execute(INSERT_ACHIEVEMENT, {"period": period})

    with pytest.raises(IntegrityError, match="uix_achievements_kind_threshold_period"):
        await in_rolled_back_migration(check)


async def test_0016_upgrade_makes_the_id_the_primary_key():
    def check(conn: Connection) -> list[str]:
        REVISION_0016.downgrade()
        REVISION_0016.upgrade()
        return sa.inspect(conn).get_pk_constraint("achievements")["constrained_columns"]

    assert await in_rolled_back_migration(check) == ["achievement_id"]


async def test_0016_upgrade_over_an_existing_table_keeps_its_rows():
    def check(conn: Connection) -> int:
        conn.execute(INSERT_ACHIEVEMENT, {"period": None})
        REVISION_0016.upgrade()
        return conn.execute(sa.text("SELECT count(*) FROM achievements")).scalar_one()

    assert await in_rolled_back_migration(check) == 1


async def test_0016_downgrade_without_the_table_is_a_no_op():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0016.downgrade()
        REVISION_0016.downgrade()
        return _rows(conn, ACHIEVEMENTS_COLUMNS)

    assert await in_rolled_back_migration(check) == []


def _has_pg_trgm(conn: Connection) -> bool:
    return conn.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm')"),
    )


async def test_0017_downgrade_drops_and_upgrade_creates_pg_trgm():
    def check(conn: Connection) -> tuple[bool, bool, float]:
        REVISION_0017.downgrade()
        dropped = _has_pg_trgm(conn)
        REVISION_0017.upgrade()
        similarity = conn.scalar(sa.text("SELECT word_similarity('памяти', 'В поисках памяти')"))
        return dropped, _has_pg_trgm(conn), similarity

    dropped, created, similarity = await in_rolled_back_migration(check)

    assert dropped is False
    assert created is True
    assert similarity == pytest.approx(1.0)


async def test_0017_upgrade_over_an_existing_extension_is_a_no_op():
    def check(conn: Connection) -> bool:
        REVISION_0017.upgrade()
        return _has_pg_trgm(conn)

    assert await in_rolled_back_migration(check) is True


INSERT_LOG_RECORD = sa.text(
    "INSERT INTO reading_log (log_id, material_id, count, date, reread_id, sort_key) "
    "VALUES (gen_random_uuid(), :material_id, :count, :date, :reread_id, :sort_key)",
)
LOG_COUNTS = sa.text("SELECT count FROM reading_log ORDER BY count")
REREADS_SCHEMA = sa.text(
    "SELECT table_name, column_name FROM information_schema.columns "
    "WHERE (table_name = 'rereads' OR column_name = 'reread_id') "
    "AND table_schema = current_schema() ORDER BY table_name, ordinal_position",
)


async def test_0018_downgrade_deletes_the_records_of_the_rereads():
    """Without the mark they would count as pages of the first reading."""
    material_id = uuid.uuid4()

    def check(conn: Connection) -> tuple[list[tuple], list[tuple], list[tuple]]:
        records = [
            {"count": 100, "date": datetime.date(2024, 3, 1), "reread_id": None},
            {"count": 40, "date": datetime.date(2024, 3, 5), "reread_id": uuid.uuid4()},
        ]
        for record in records:
            conn.execute(
                INSERT_LOG_RECORD,
                record | {"material_id": material_id, "sort_key": str(record["count"])},
            )
        REVISION_0018.downgrade()
        schema_at_0017 = _rows(conn, REREADS_SCHEMA)
        counts = _rows(conn, LOG_COUNTS)
        REVISION_0018.upgrade()
        return schema_at_0017, counts, _rows(conn, REREADS_SCHEMA)

    schema_at_0017, counts, schema = await in_rolled_back_migration(check)

    assert schema_at_0017 == []
    assert counts == [(100,)]
    assert schema == [
        ("reading_log", "reread_id"),
        ("rereads", "reread_id"),
        ("rereads", "material_id"),
        ("rereads", "started_at"),
        ("rereads", "completed_at"),
        ("rereads", "sort_key"),
    ]


REREADS_INDEXES = sa.text(
    "SELECT indexname, indexdef FROM pg_indexes "
    "WHERE tablename = 'rereads' AND schemaname = current_schema() ORDER BY indexname",
)


async def test_0018_indexes_the_rereads_of_a_material_and_the_open_ones():
    def check(conn: Connection) -> dict[str, str]:
        REVISION_0018.downgrade()
        REVISION_0018.upgrade()
        return dict(_rows(conn, REREADS_INDEXES))

    indexes = await in_rolled_back_migration(check)

    assert sorted(indexes) == [
        "ix_rereads_material_id_sort_key",
        "ix_rereads_open_sort_key",
        "rereads_pkey",
        "rereads_sort_key_key",
        "uix_rereads_open",
    ]
    assert indexes["ix_rereads_material_id_sort_key"].endswith(
        "USING btree (material_id, sort_key)"
    )
    assert indexes["ix_rereads_open_sort_key"].endswith(
        "USING btree (sort_key) WHERE (completed_at IS NULL)"
    )
    assert indexes["uix_rereads_open"].endswith(
        "USING btree (material_id) WHERE (completed_at IS NULL)"
    )


async def test_0018_downgrade_is_repeatable():
    def check(conn: Connection) -> list[tuple]:
        REVISION_0018.downgrade()
        REVISION_0018.downgrade()
        return _rows(conn, REREADS_SCHEMA)

    assert await in_rolled_back_migration(check) == []


async def test_0018_a_material_has_one_open_reread():
    material_id = uuid.uuid4()
    insert = sa.text(
        "INSERT INTO rereads (reread_id, material_id, started_at, completed_at, sort_key) "
        "VALUES (gen_random_uuid(), :material_id, '2024-03-01', :completed_at, :sort_key)",
    )

    def check(conn: Connection) -> None:
        REVISION_0018.downgrade()
        REVISION_0018.upgrade()
        closed = {"completed_at": datetime.date(2024, 3, 2)}
        conn.execute(insert, closed | {"material_id": material_id, "sort_key": "1"})
        conn.execute(insert, closed | {"material_id": material_id, "sort_key": "2"})
        conn.execute(
            insert, {"completed_at": None, "material_id": material_id, "sort_key": "3"}
        )
        conn.execute(
            insert, {"completed_at": None, "material_id": material_id, "sort_key": "4"}
        )

    with pytest.raises(IntegrityError, match="uix_rereads_open"):
        await in_rolled_back_migration(check)


NOTE_NUMBER_COLUMN = sa.text(
    "SELECT is_identity, column_default FROM information_schema.columns "
    "WHERE table_schema = current_schema() "
    "AND table_name = 'notes' AND column_name = 'note_number'",
)
NOTE_NUMBERS = sa.text("SELECT note_number FROM notes ORDER BY note_number")
IDENTITY = [("YES", None)]
SERIAL = [("NO", "nextval('notes_note_number_seq'::regclass)")]


# the number the database gives to a note that comes without one
DATABASE_NUMBER = sa.text("DEFAULT")


@pytest.mark.parametrize("extra_calls", [0, 3], ids=["last-number", "ahead-of-the-rows"])
async def test_0021_keeps_the_numbers_and_goes_on_with_them(extra_calls):
    def check(conn: Connection) -> tuple[list[tuple], ...]:
        material_id = uuid.uuid4()
        revisions.downgrade_to(REVISION_0021)
        for _ in range(2):
            _insert_note(conn, material_id=material_id, note_number=DATABASE_NUMBER)
        for _ in range(extra_calls):
            conn.execute(sa.text("SELECT nextval('notes_note_number_seq')"))
        REVISION_0021.downgrade()
        serial = _rows(conn, NOTE_NUMBER_COLUMN)
        _insert_note(conn, material_id=material_id, note_number=DATABASE_NUMBER)
        REVISION_0021.upgrade()
        identity = _rows(conn, NOTE_NUMBER_COLUMN)
        _insert_note(conn, material_id=material_id, note_number=DATABASE_NUMBER)
        return serial, identity, _rows(conn, NOTE_NUMBERS)

    serial, identity, numbers = await in_rolled_back_migration(check)

    assert serial == SERIAL
    assert identity == IDENTITY
    first = numbers[0][0]
    assert [number - first for (number,) in numbers] == [
        0,
        1,
        2 + extra_calls,
        3 + extra_calls,
    ]


async def test_0021_numbers_after_a_note_with_a_higher_number_than_the_sequence():
    def check(conn: Connection) -> list[tuple]:
        revisions.downgrade_to(REVISION_0021)
        _insert_note(conn, material_id=uuid.uuid4(), note_number=1000)
        REVISION_0021.upgrade()
        _insert_note(conn, material_id=uuid.uuid4(), note_number=DATABASE_NUMBER)
        return _rows(conn, NOTE_NUMBERS)

    assert await in_rolled_back_migration(check) == [(1000,), (1001,)]


async def test_0021_starts_an_empty_table_at_one():
    def check(conn: Connection) -> list[tuple]:
        revisions.downgrade_to(REVISION_0021)
        conn.execute(sa.text("ALTER SEQUENCE notes_note_number_seq RESTART"))
        REVISION_0021.downgrade()
        REVISION_0021.upgrade()
        _insert_note(conn, material_id=uuid.uuid4(), note_number=DATABASE_NUMBER)
        return _rows(conn, NOTE_NUMBERS)

    assert await in_rolled_back_migration(check) == [(1,)]


async def test_0021_numbers_the_notes_of_a_column_without_a_sequence():
    def check(conn: Connection) -> list[tuple]:
        _insert_note(conn, material_id=uuid.uuid4(), note_number=7)
        REVISION_0021.upgrade()
        _insert_note(conn, material_id=uuid.uuid4(), note_number=DATABASE_NUMBER)
        return _rows(conn, NOTE_NUMBERS)

    assert await in_rolled_back_migration(check) == [(7,), (8,)]


async def test_0021_is_repeatable_in_both_directions():
    def check(conn: Connection) -> tuple[list[tuple], list[tuple]]:
        revisions.downgrade_to(REVISION_0021)
        REVISION_0021.downgrade()
        REVISION_0021.downgrade()
        serial = _rows(conn, NOTE_NUMBER_COLUMN)
        REVISION_0021.upgrade()
        REVISION_0021.upgrade()
        return serial, _rows(conn, NOTE_NUMBER_COLUMN)

    assert await in_rolled_back_migration(check) == (SERIAL, IDENTITY)


PLAIN_NUMBER = [("NO", None)]
NOTE_NUMBER_SEQUENCE = sa.text("SELECT to_regclass('notes_note_number_seq')::text")


async def test_0026_closes_the_gaps_and_keeps_the_order_of_the_notes():
    def check(conn: Connection) -> tuple[list[uuid.UUID], list[tuple]]:
        revisions.downgrade_to(REVISION_0025)
        material_id = uuid.uuid4()
        ids = {
            number: _insert_note(
                conn,
                material_id=material_id,
                note_number=number,
                is_deleted=number == 40,
            )
            # neither the order of the insertion nor of the ids is the one to keep
            for number in (95, 3, 40, 4, 41)
        }
        REVISION_0026.upgrade()
        rows = _rows(conn, sa.text("SELECT note_id, note_number FROM notes ORDER BY 2"))
        return [ids[number] for number in sorted(ids)], rows

    ordered_ids, rows = await in_rolled_back_migration(check)

    assert rows == [(note_id, number) for number, note_id in enumerate(ordered_ids, 1)]


async def test_0026_is_repeatable_in_both_directions():
    def state(conn: Connection) -> tuple[list[tuple], str | None]:
        return _rows(conn, NOTE_NUMBER_COLUMN), conn.scalar(NOTE_NUMBER_SEQUENCE)

    def check(conn: Connection) -> tuple:
        REVISION_0026.downgrade()
        REVISION_0026.downgrade()
        downgraded = state(conn)
        REVISION_0026.upgrade()
        REVISION_0026.upgrade()
        return downgraded, state(conn)

    downgraded, upgraded = await in_rolled_back_migration(check)

    assert downgraded == (IDENTITY, "notes_note_number_seq")
    assert upgraded == (PLAIN_NUMBER, None)


@pytest.mark.parametrize("count", [0, 2], ids=["empty-table", "after-the-last-number"])
async def test_0026_downgrade_lets_the_database_number_the_notes_again(count):
    def check(conn: Connection) -> list[tuple]:
        material_id = uuid.uuid4()
        for _ in range(count):
            _insert_note(conn, material_id=material_id)
        REVISION_0026.downgrade()
        _insert_note(conn, material_id=material_id, note_number=DATABASE_NUMBER)
        return _rows(conn, NOTE_NUMBERS)

    numbers = await in_rolled_back_migration(check)

    assert numbers == [(number,) for number in range(1, count + 2)]


async def test_0022_downgrade_drops_and_upgrade_creates_the_index():
    index = sa.text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_notes_added_at'")

    def check(conn: Connection) -> tuple[list[tuple], list[tuple]]:
        _insert_note(conn, material_id=uuid.uuid4())
        REVISION_0022.downgrade()
        REVISION_0022.downgrade()
        without_index = _rows(conn, index)
        REVISION_0022.upgrade()
        REVISION_0022.upgrade()
        return without_index, _rows(conn, index)

    without_index, [(definition,)] = await in_rolled_back_migration(check)

    assert without_index == []
    assert definition.endswith("USING btree (added_at)")


CONSTRAINT_NAMES = sa.text(
    "SELECT conname FROM pg_constraint WHERE contype IN ('p', 'u') "
    "AND connamespace = current_schema()::regnamespace ORDER BY conname",
)


async def test_0023_renames_the_constraints_and_back():
    def check(conn: Connection) -> tuple[set[str], set[str], set[str]]:
        _insert_material(conn)
        at_head = set(conn.scalars(CONSTRAINT_NAMES))
        REVISION_0023.downgrade()
        REVISION_0023.downgrade()
        before = set(conn.scalars(CONSTRAINT_NAMES))
        REVISION_0023.upgrade()
        REVISION_0023.upgrade()
        return at_head, before, set(conn.scalars(CONSTRAINT_NAMES))

    at_head, before, after = await in_rolled_back_migration(check)

    renamed = {(name, new_name) for _, name, new_name in REVISION_0023.CONSTRAINTS}
    assert after == at_head
    assert before - at_head == {name for name, _ in renamed}
    assert at_head - before == {new_name for _, new_name in renamed}
    assert {"notes_title_key", "materials_pkey", "rereads_sort_key_key"} < before
    assert {"uix_notes_title", "pk_materials", "uix_rereads_sort_key"} < after


async def test_0023_renames_nothing_but_the_default_names():
    def check(conn: Connection) -> set[str]:
        conn.execute(sa.text("ALTER TABLE notes RENAME CONSTRAINT uix_notes_title TO own"))
        REVISION_0023.upgrade()
        return set(conn.scalars(CONSTRAINT_NAMES))

    names = await in_rolled_back_migration(check)

    assert "own" in names
    assert "uix_notes_title" not in names


MOMENT_TYPES = sa.text(
    "SELECT data_type, count(*) FROM information_schema.columns "
    "WHERE table_schema = current_schema() AND data_type LIKE 'timestamp%' GROUP BY 1",
)


async def test_0025_downgrade_drops_and_upgrade_creates_the_index():
    index = sa.text(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_repeats_repeated_at'",
    )
    repeat = sa.text(
        "INSERT INTO repeats (repeat_id, material_id, repeated_at) "
        "VALUES (:repeat_id, :material_id, :repeated_at)",
    )
    repeats = sa.text("SELECT repeat_id FROM repeats")
    repeat_id = uuid.uuid4()

    def check(conn: Connection) -> tuple[list[tuple], list[tuple], list[tuple]]:
        conn.execute(
            repeat,
            {
                "repeat_id": repeat_id,
                "material_id": uuid.uuid4(),
                "repeated_at": datetime.datetime(2024, 1, 1, 10, 20, tzinfo=datetime.UTC),
            },
        )
        REVISION_0025.downgrade()
        REVISION_0025.downgrade()
        without_index = _rows(conn, index)
        REVISION_0025.upgrade()
        REVISION_0025.upgrade()
        return without_index, _rows(conn, index), _rows(conn, repeats)

    without_index, [(definition,)], kept = await in_rolled_back_migration(check)

    assert without_index == []
    assert definition.endswith("USING btree (repeated_at)")
    assert kept == [(repeat_id,)]


def test_0024_changes_every_column_of_a_moment():
    columns = {table: list(names) for table, names in REVISION_0024.COLUMNS}

    assert columns == moment_columns()


async def test_0024_is_repeatable_in_both_directions_in_a_session_of_another_time_zone():
    def check(conn: Connection) -> tuple:
        conn.execute(sa.text("SET LOCAL TIME ZONE 'America/New_York'"))
        _insert_material(conn)
        REVISION_0024.downgrade()
        REVISION_0024.downgrade()
        naive = _rows(conn, MOMENT_TYPES), conn.scalar(sa.text("SELECT added_at FROM materials"))
        REVISION_0024.upgrade()
        REVISION_0024.upgrade()
        # another text: the plan of the first one is prepared for the old type
        aware = conn.scalar(sa.text("SELECT added_at AS aware FROM materials"))
        return naive, (_rows(conn, MOMENT_TYPES), aware)

    naive, aware = await in_rolled_back_migration(check)

    assert naive == ([("timestamp without time zone", 9)], naive_utc(ADDED_AT))
    assert aware == ([("timestamp with time zone", 9)], ADDED_AT)


async def test_0024_leaves_the_planner_the_statistics_of_the_changed_columns():
    analyzed = sa.text(
        "SELECT attname FROM pg_stats WHERE schemaname = current_schema() "
        "AND tablename = 'materials' AND attname = 'added_at'",
    )

    def check(conn: Connection) -> tuple:
        _insert_material(conn)
        REVISION_0024.downgrade()
        downgraded = _rows(conn, analyzed)
        REVISION_0024.upgrade()
        return downgraded, _rows(conn, analyzed)

    downgraded, upgraded = await in_rolled_back_migration(check)

    assert downgraded == [("added_at",)]
    assert upgraded == [("added_at",)]
