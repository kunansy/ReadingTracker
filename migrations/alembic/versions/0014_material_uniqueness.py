"""Make a material unique by its link, or by type, authors and title when it has no link.

The links to a YouTube video or a Habr article are rewritten to one spelling first, so
one video or article is one link.
The upgrade changes no other data: it names the materials that break the rule and fails.

The downgrade keeps the rewritten links. It fails when two materials share a title and
a type, which the new rule allows.

Both directions tolerate the schema being in the other state, as 0010, 0011 and 0013 do.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_NAME = "materials"
OLD_CONSTRAINT_NAME = "uix_material"
LINK_INDEX_NAME = "uix_materials_link"
TRIPLE_INDEX_NAME = "uix_materials_type_authors_title"
TRIPLE_WHERE = "link IS NULL"

_VIDEO_LINK = r"https://youtube.com/watch?v=\1"
_HABR_HOST = r"^https?://(?:www\.)?habr\.(?:com|ru)"
_HABR_ARTICLE = (
    r"/(?:articles|post|amp/publications|compan(?:y|ies)/[^/?#]+/(?:articles|blog))"
    r"/([0-9]+)(?:[/?#].*)?$"
)
# (pattern of the whole link, its canonical form)
CANONICAL_LINKS = (
    (
        r"^https?://(?:www\.|m\.)?youtube\.com/watch\?(?:[^#]*&)?v=([^&#]+).*$",
        _VIDEO_LINK,
    ),
    (r"^https?://(?:www\.)?youtu\.be/([^/?#]+).*$", _VIDEO_LINK),
    (rf"{_HABR_HOST}/(ru|en){_HABR_ARTICLE}", r"https://habr.com/\1/articles/\2/"),
    (rf"{_HABR_HOST}{_HABR_ARTICLE}", r"https://habr.com/ru/articles/\1/"),
)

CANONICALIZE_LINKS = sa.text(
    "UPDATE materials SET link = regexp_replace(link, :pattern, :canonical) "
    "WHERE link ~ :pattern",
)
DUPLICATE_LINKS = sa.text(
    "SELECT array_agg(material_id::text ORDER BY material_id) FROM materials "
    "WHERE link IS NOT NULL GROUP BY link HAVING count(*) > 1",
)
DUPLICATE_TRIPLES = sa.text(
    "SELECT array_agg(material_id::text ORDER BY material_id) FROM materials "
    "WHERE link IS NULL GROUP BY material_type, authors, title HAVING count(*) > 1",
)


class DuplicateMaterialsError(Exception):
    pass


def upgrade() -> None:
    bind = op.get_bind()
    for pattern, canonical in CANONICAL_LINKS:
        bind.execute(CANONICALIZE_LINKS, {"pattern": pattern, "canonical": canonical})

    same_link = bind.execute(DUPLICATE_LINKS).scalars().all()
    same_triple = bind.execute(DUPLICATE_TRIPLES).scalars().all()
    if same_link or same_triple:
        raise DuplicateMaterialsError(
            "Materials break the uniqueness rule, fix them first: "
            f"same link {same_link}, same type, authors and title {same_triple}",
        )

    op.drop_constraint(OLD_CONSTRAINT_NAME, TABLE_NAME, type_="unique", if_exists=True)
    op.create_index(
        LINK_INDEX_NAME,
        TABLE_NAME,
        ["link"],
        unique=True,
        if_not_exists=True,
    )
    op.create_index(
        TRIPLE_INDEX_NAME,
        TABLE_NAME,
        ["material_type", "authors", "title"],
        unique=True,
        postgresql_where=sa.text(TRIPLE_WHERE),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index(TRIPLE_INDEX_NAME, table_name=TABLE_NAME, if_exists=True)
    op.drop_index(LINK_INDEX_NAME, table_name=TABLE_NAME, if_exists=True)
    op.drop_constraint(OLD_CONSTRAINT_NAME, TABLE_NAME, type_="unique", if_exists=True)
    op.create_unique_constraint(
        OLD_CONSTRAINT_NAME,
        TABLE_NAME,
        ["title", "material_type"],
    )
