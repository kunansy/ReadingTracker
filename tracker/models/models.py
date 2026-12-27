import datetime as dt
import uuid
from typing import Any, Final

import sqlalchemy
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from tracker.models import enums


MAX_CHAPTER_LENGTH: Final[int] = 256
MAX_MATERIAL_TITLE_LENGTH: Final[int] = 256
MAX_MATERIAL_AUTHORS_LENGTH: Final[int] = 256
MAX_MATERIAL_LINK_LENGTH: Final[int] = 2048
MAX_NOTE_TITLE_LENGTH: Final[int] = 4096
MAX_NOTE_CONTENT_LENGTH: Final[int] = 65_536
# The card columns are unbounded; the API bounds them like a note.
MAX_CARD_TEXT_LENGTH: Final[int] = 65_536


def Column(*args: Any, **kwargs: Any) -> sqlalchemy.Column[Any]:
    """Make columns not nullable by default."""
    kwargs["nullable"] = kwargs.get("nullable", False)
    return sqlalchemy.Column(*args, **kwargs)


def PrimaryKey(*args: Any, **kwargs: Any) -> sqlalchemy.Column[uuid.UUID]:
    if len(args) == 1:
        args = *args, UUID

    kwargs["default"] = kwargs.get("default", generate_id)
    kwargs["primary_key"] = True

    return Column(*args, **kwargs)


def generate_id() -> uuid.UUID:
    return uuid.uuid7()


def SortKey() -> sqlalchemy.Column[str]:
    return Column("sort_key", Unicode(512, collation="C"), nullable=False, unique=True)


EMPTY_TAGS: Final = sqlalchemy.text("'[]'::jsonb")


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_N_label)s",
        "uq": "uix_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s",
        "pk": "pk_%(table_name)s",
    },
)

# A material conflicts through one of these at most: the second one covers only
# the materials without a link.
UIX_MATERIALS_LINK: Final = Index("uix_materials_link", "link", unique=True)
UIX_MATERIALS_TYPE_AUTHORS_TITLE: Final = Index(
    "uix_materials_type_authors_title",
    "material_type",
    "authors",
    "title",
    unique=True,
    postgresql_where=sqlalchemy.text("link IS NULL"),
)

Materials = Table(
    "materials",
    metadata,
    PrimaryKey("material_id"),
    Column("title", Unicode(MAX_MATERIAL_TITLE_LENGTH)),
    Column("authors", Unicode(MAX_MATERIAL_AUTHORS_LENGTH)),
    Column("pages", Integer),
    Column(
        "material_type",
        Unicode(50),
        default=enums.MaterialTypesEnum.book,
    ),
    Column("tags", JSONB, nullable=False, server_default=EMPTY_TAGS),
    Column("link", Unicode(MAX_MATERIAL_LINK_LENGTH), nullable=True),
    Column("added_at", DateTime(timezone=True), default=_utc_now),
    Column("is_outlined", Boolean, default=False),
    Column("started_at", DateTime(timezone=True), nullable=True),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    SortKey(),
    UIX_MATERIALS_LINK,
    UIX_MATERIALS_TYPE_AUTHORS_TITLE,
    Index(
        "ix_materials_completed_at_sort_key",
        "completed_at",
        "sort_key",
        postgresql_where=sqlalchemy.text("completed_at IS NOT NULL"),
    ),
    Index(
        "ix_materials_started_at_sort_key",
        "started_at",
        "sort_key",
        postgresql_where=sqlalchemy.text("started_at IS NOT NULL"),
    ),
)

MATERIAL_IS_QUEUED: Final = Materials.c.started_at.is_(None)
MATERIAL_IS_STARTED: Final = Materials.c.started_at.is_not(None)
MATERIAL_IS_COMPLETED: Final = Materials.c.completed_at.is_not(None)
MATERIAL_IS_READING: Final = sqlalchemy.and_(
    MATERIAL_IS_STARTED,
    sqlalchemy.not_(MATERIAL_IS_COMPLETED),
)

ReadingLog = Table(
    "reading_log",
    metadata,
    PrimaryKey("log_id"),
    Column("material_id", UUID, index=True),
    Column("count", Integer),
    Column("date", Date, default=_utc_now),
    Column("reread_id", UUID, nullable=True, comment="Null in the first reading"),
    SortKey(),
    UniqueConstraint("material_id", "date", name="uix_reading_log"),
    Index("ix_reading_log_date_sort_key", "date", "sort_key"),
    Index(
        "ix_reading_log_reread_id",
        "reread_id",
        postgresql_where=sqlalchemy.text("reread_id IS NOT NULL"),
    ),
)

Notes = Table(
    "notes",
    metadata,
    PrimaryKey("note_id"),
    Column("note_number", Integer, Identity()),
    Column("material_id", UUID, index=True),
    Column(
        "link_id",
        UUID,
        nullable=True,
        comment="By Zettelkasten method",
    ),
    Column("title", Unicode(MAX_NOTE_TITLE_LENGTH), nullable=True, unique=True),
    Column("content", Unicode(MAX_NOTE_CONTENT_LENGTH)),
    Column("added_at", DateTime(timezone=True), default=_utc_now, index=True),
    Column("chapter", Unicode(MAX_CHAPTER_LENGTH)),
    Column("page", Integer),
    Column("tags", JSONB, nullable=False, server_default=EMPTY_TAGS),
    Column("is_deleted", Boolean, default=False),
    Column(
        "links_count",
        Integer,
        nullable=False,
        server_default="0",
        comment="Not deleted notes linking to the note",
    ),
    SortKey(),
    UniqueConstraint("note_number", name="uix_notes_note_number", deferrable=True),
    Index("ix_notes_link_id_note_number_sort_key", "link_id", "note_number", "sort_key"),
)

Cards = Table(
    "cards",
    metadata,
    PrimaryKey("card_id"),
    Column("material_id", UUID, index=True),
    Column("note_id", UUID, index=True),
    Column("question", Unicode),
    Column("answer", Unicode, nullable=True),
    Column("added_at", DateTime(timezone=True), default=_utc_now),
    SortKey(),
)

Repeats = Table(
    "repeats",
    metadata,
    PrimaryKey("repeat_id"),
    Column("material_id", UUID, index=True),
    Column("repeated_at", DateTime(timezone=True), default=_utc_now, index=True),
)

Rereads = Table(
    "rereads",
    metadata,
    PrimaryKey("reread_id"),
    Column("material_id", UUID),
    Column("started_at", Date),
    Column("completed_at", Date, nullable=True),
    SortKey(),
    Index("ix_rereads_material_id_sort_key", "material_id", "sort_key"),
    Index(
        "ix_rereads_open_sort_key",
        "sort_key",
        postgresql_where=sqlalchemy.text("completed_at IS NULL"),
    ),
    Index(
        "uix_rereads_open",
        "material_id",
        unique=True,
        postgresql_where=sqlalchemy.text("completed_at IS NULL"),
    ),
)

REREAD_IS_OPEN: Final = Rereads.c.completed_at.is_(None)
LOG_IS_FIRST_READING: Final = ReadingLog.c.reread_id.is_(None)

NoteRepeatsHistory = Table(
    "note_repeats_history",
    metadata,
    PrimaryKey("repeat_id"),
    Column("note_id", UUID, index=True),
    Column("user_id", BigInteger, comment="Telegram user id"),
    Column("repeated_at", DateTime(timezone=True), default=_utc_now),
)

Achievements = Table(
    "achievements",
    metadata,
    PrimaryKey("achievement_id"),
    Column("kind", Unicode(64)),
    Column("threshold", Integer),
    Column("period", Date, nullable=True, comment="Week or month of a periodic one"),
    Column("earned_at", Date),
    Column("seen_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "kind",
        "threshold",
        "period",
        name="uix_achievements_kind_threshold_period",
        postgresql_nulls_not_distinct=True,
    ),
)

Users = Table(
    "users",
    metadata,
    PrimaryKey("user_id"),
    Column("username", Unicode(64)),
    Column("password_hash", Unicode(256)),
    Column("session_version", Integer, server_default="0"),
    Column("is_read_only", Boolean, server_default=sqlalchemy.false()),
    Column("created_at", DateTime(timezone=True), default=_utc_now),
    UniqueConstraint("username", name="uix_users_username"),
)
