import asyncio
import datetime as dt
import html
from collections.abc import AsyncGenerator, Collection, Iterable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, Final, NamedTuple
from uuid import UUID

import sqlalchemy.sql as sa
from fastapi.encoders import jsonable_encoder
from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
lazy import networkx as nx
lazy from pyvis.network import Network

from tracker.common import database, pagination, sort_keys
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.common.theme import Theme
from tracker.models import enums, models
from tracker.notes import text


class Note(CustomBaseModel):
    note_id: UUID
    link_id: UUID | None = None
    material_id: UUID
    title: str | None = None
    content: str
    added_at: dt.datetime
    chapter: str
    page: int
    tags: list[str]
    is_deleted: bool
    note_number: int
    sort_key: str
    links_count: int

    @property
    def info(self) -> str:
        return (
            f"ID: {self.note_id}\n"
            f"Number: {self.note_number}\n"
            f"Material ID: {self.material_id}\n\n"
            f"{self.content}"
        )

    @property
    def chapter_int(self) -> int:
        return sort_keys.chapter_int(self.chapter)


# Any constant: it only has to differ from the other advisory locks of the database.
_SEARCH_RECONCILE_LOCK_ID: Final[int] = 7_306_001
# The two-key form: a key space apart from the single-key reconcile lock.
_SEARCH_SYNC_LOCK_CLASS: Final[int] = 7_306
_NODE_LABEL_LENGTH: Final[int] = 50


def _to_note(row: Row) -> Note:
    return Note.model_validate(row, from_attributes=True)


async def get_material_types() -> dict[UUID, enums.MaterialTypesEnum]:
    logger.debug("Getting material types")

    stmt = sa.select(models.Materials.c.material_id, models.Materials.c.material_type)

    async with database.session() as ses:
        types = {
            row.material_id: row.material_type for row in (await ses.execute(stmt)).all()
        }

    logger.debug("Material types got")
    return types


async def get_material_titles() -> dict[UUID, str]:
    logger.debug("Getting material titles")

    stmt = sa.select(models.Materials.c.material_id, models.Materials.c.title)

    async with database.session() as ses:
        titles = {row.material_id: row.title for row in (await ses.execute(stmt)).all()}

    logger.debug("Titles got")
    return titles


def _get_note_stmt(
    *,
    note_id: UUID | str | None = None,
    material_id: UUID | str | None = None,
    link_id: UUID | str | None = None,
) -> sa.Select:
    notes_model = models.Notes.alias("n")
    stmt = (
        sa.select(notes_model)
        .where(~notes_model.c.is_deleted)
        .order_by(notes_model.c.note_number)
    )

    if note_id:
        stmt = stmt.where(notes_model.c.note_id == str(note_id))
    if material_id:
        stmt = stmt.where(notes_model.c.material_id == str(material_id))
    if link_id:
        stmt = stmt.where(notes_model.c.link_id == str(link_id))

    return stmt


async def get_notes(*, material_id: UUID | str | None = None) -> list[Note]:
    logger.debug("Getting notes material_id=%s", material_id)

    stmt = _get_note_stmt(material_id=material_id)

    async with database.session() as ses:
        notes = [
            Note.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]
    logger.debug("%s notes got", len(notes))
    return notes


async def get_note(*, note_id: UUID) -> Note:
    logger.debug("Getting note_id='%s'", note_id)

    stmt = _get_note_stmt(note_id=note_id)

    async with database.session() as ses:
        if note := (await ses.execute(stmt)).one_or_none():
            logger.debug("Note got")
            return Note.model_validate(note, from_attributes=True)

    raise database.NotFoundException(f"Note_id='{note_id}' not found")


async def get_note_or_deleted(*, note_id: UUID) -> Note:
    logger.debug("Getting note_id='%s', deleted or not", note_id)

    stmt = sa.select(models.Notes).where(models.Notes.c.note_id == note_id)

    async with database.session() as ses:
        if row := (await ses.execute(stmt)).one_or_none():
            logger.debug("Note got")
            return _to_note(row)

    raise database.NotFoundException(f"Note_id='{note_id}' not found")


async def get_all_notes_count() -> dict[UUID, int]:
    """Get notes count for the materials."""
    logger.debug("Getting notes count for all materials")

    stmt = (
        sa.select(
            models.Notes.c.material_id.label("material_id"),
            sa.func.count(1).label("count"),  # type: ignore[arg-type]
        )
        .select_from(models.Notes)
        .where(~models.Notes.c.is_deleted)
        .group_by(models.Notes.c.material_id)
    )

    async with database.session() as ses:
        return dict((await ses.execute(stmt)).all())  # type: ignore[arg-type]


async def get_notes_count(*, material_id: UUID) -> int:
    logger.debug("Getting notes count for material=%s", material_id)

    stmt = (
        sa.select(sa.func.count(models.Notes.c.note_id))
        .where(models.Notes.c.material_id == material_id)
        .where(~models.Notes.c.is_deleted)
    )

    async with database.session() as ses:
        return (await ses.execute(stmt)).scalar_one()


async def insert_note(
    *,
    material_id: UUID,
    link_id: UUID | None,
    title: str | None,
    content: str,
    chapter: str,
    page: int,
    tags: list[str],
) -> UUID:
    logger.debug("Inserting note for material_id='%s'", material_id)

    note_id = models.generate_id()
    values = {
        "note_id": note_id,
        "sort_key": sort_keys.note_sort_key(
            material_id=material_id,
            chapter=chapter,
            page=page,
            note_id=note_id,
        ),
        "material_id": str(material_id),
        "title": title,
        "content": content,
        "chapter": chapter,
        "page": page,
        "tags": tags,
        "link_id": str(link_id) if link_id else None,
    }

    stmt = models.Notes.insert().values(values)

    async with _links_count_transaction() as ses:
        if link_id:
            await _shift_links_counts(ses, {link_id: 1}, required=link_id)
        result = await ses.execute(stmt)
        database.check_inserted_one(result, entity="Note")

    logger.debug("Note_id='%s' inserted", note_id)
    return UUID(note_id)


async def update_note(
    *,
    note_id: UUID,
    material_id: UUID,
    link_id: UUID | None,
    title: str | None,
    content: str,
    page: int,
    chapter: str,
    tags: list[str],
) -> None:
    logger.debug("Updating note_id='%s'", note_id)

    values = {
        "sort_key": sort_keys.note_sort_key(
            material_id=material_id,
            chapter=chapter,
            page=page,
            note_id=note_id,
        ),
        "material_id": str(material_id),
        "title": title,
        "content": content,
        "page": page,
        "chapter": chapter,
        "tags": tags,
        "link_id": str(link_id) if link_id else None,
    }

    stmt = models.Notes.update().values(values).where(models.Notes.c.note_id == note_id)

    async with _links_count_transaction() as ses:
        current = await _lock_note(ses, note_id)
        # a deleted note is not counted in the note it links to
        if current is not None and not current.is_deleted and current.link_id != link_id:
            deltas = {link_id: 1, current.link_id: -1}
            await _shift_links_counts(ses, deltas, required=link_id)
        result = await ses.execute(stmt)
        database.check_updated_one(result, entity="Note", entity_id=note_id)

    logger.debug("Note updated")


async def _lock_note(ses: AsyncSession, note_id: UUID) -> Row | None:
    stmt = (
        sa.select(models.Notes.c.link_id, models.Notes.c.is_deleted)
        .where(models.Notes.c.note_id == note_id)
        .with_for_update()
    )
    return (await ses.execute(stmt)).one_or_none()


def _links_count_transaction() -> AbstractAsyncContextManager[AsyncSession]:
    # Under REPEATABLE READ, adding to a count another transaction has just changed
    # fails; under READ COMMITTED the update waits for the row.
    return database.transaction(isolation_level=database.IsolationLevel.READ_COMMITTED)


async def _shift_links_counts(
    ses: AsyncSession,
    deltas: Mapping[UUID | None, int],
    *,
    required: UUID | None = None,
) -> None:
    """Add `deltas` to the counts of the targets, locked in one order.

    `required` was checked by the caller and must exist; a target of old data may not.
    """
    for target_id in sorted(target for target in deltas if target):
        stmt = (
            models.Notes.update()
            .values(links_count=models.Notes.c.links_count + deltas[target_id])
            .where(models.Notes.c.note_id == target_id)
        )
        result = await ses.execute(stmt)
        if database.affected_rows(result) == 1:
            continue
        if target_id == required:
            database.check_updated_one(result, entity="Note", entity_id=target_id)
        logger.info("Link target note_id='%s' is gone", target_id)


async def _del_or_restore(*, note_id: UUID, is_deleted: bool) -> Note:
    stmt = (
        models.Notes.update()
        .values(is_deleted=is_deleted)
        .where(models.Notes.c.note_id == note_id)
        .returning(models.Notes)
    )

    async with _links_count_transaction() as ses:
        current = await _lock_note(ses, note_id)
        if current is not None and current.is_deleted != is_deleted:
            await _shift_links_counts(ses, {current.link_id: -1 if is_deleted else 1})
        result = await ses.execute(stmt)
        database.check_updated_one(result, entity="Note", entity_id=note_id)
        row = result.one()

    return Note.model_validate(row, from_attributes=True)


async def is_link_cyclic(*, note_id: UUID, link_id: UUID) -> bool:
    """Whether linking `note_id` to `link_id` closes a cycle of links.

    Deleted notes are followed too: restoring one must not bring a cycle back.
    """
    logger.debug(
        "Checking link note_id='%s' -> link_id='%s' for a cycle",
        note_id,
        link_id,
    )

    stmt = sa.select(models.Notes.c.link_id).where(
        models.Notes.c.note_id == sa.bindparam("id"),
    )
    visited: set[UUID] = set()
    current: UUID | None = link_id

    async with database.session() as ses:
        while current is not None and current not in visited:
            if current == note_id:
                return True
            visited.add(current)
            current = await ses.scalar(stmt, {"id": current})

    return False


async def count_links_to(*, note_id: UUID) -> int:
    logger.debug("Counting notes linked to note_id='%s'", note_id)

    stmt = (
        sa.select(sa.func.count(1))  # type: ignore[arg-type]
        .select_from(models.Notes)
        .where(models.Notes.c.link_id == note_id)
        .where(~models.Notes.c.is_deleted)
    )

    async with database.session() as ses:
        return await ses.scalar(stmt) or 0


async def delete_note(*, note_id: UUID) -> Note:
    logger.debug("Deleting note_id='%s'", note_id)
    note = await _del_or_restore(note_id=note_id, is_deleted=True)
    logger.debug("Note deleted")
    return note


async def restore_note(*, note_id: UUID) -> Note:
    logger.debug("Restoring note_id='%s'", note_id)
    note = await _del_or_restore(note_id=note_id, is_deleted=False)
    logger.debug("Note restored")
    return note


@asynccontextmanager
async def search_reconcile_lock() -> AsyncGenerator[bool]:
    """Whether this worker is the one to reconcile the search index.

    The lock is held until the block ends; the other workers find it taken.
    A session lock on an autocommit connection: no transaction idles meanwhile.
    """
    lock = sa.select(sa.func.pg_try_advisory_lock(_SEARCH_RECONCILE_LOCK_ID))
    unlock = sa.select(sa.func.pg_advisory_unlock(_SEARCH_RECONCILE_LOCK_ID))

    async with database.autocommit_connection() as conn:
        is_locked = bool(await conn.scalar(lock))
        try:
            yield is_locked
        finally:
            if is_locked:
                await conn.execute(unlock)


@asynccontextmanager
async def locked_notes(note_ids: Collection[UUID]) -> AsyncGenerator[list[Note]]:
    """Read the not deleted notes of `note_ids`, for one writer of each note at a time.

    The notes are read after the locks are taken, on the connection that holds them.
    """
    stmt = _get_note_stmt()
    stmt = stmt.where(stmt.selected_columns.note_id.in_(note_ids))

    # Under REPEATABLE READ the snapshot is older than the wait for the lock.
    level = database.IsolationLevel.READ_COMMITTED
    async with database.connection(isolation_level=level) as conn, conn.begin():
        for note_id in sorted(note_ids):
            lock = sa.select(
                sa.func.pg_advisory_xact_lock(
                    _SEARCH_SYNC_LOCK_CLASS,
                    sa.func.hashtext(str(note_id)),
                ),
            )
            await conn.execute(lock)
        rows = (await conn.execute(stmt)).all()
        yield [_to_note(row) for row in rows]


def _note_tag() -> sa.ColumnElement[str]:
    tag = sa.func.jsonb_array_elements_text(models.Notes.c.tags)
    return sa.collate(tag, "C").label("tag")


async def _get_tags() -> list[str]:
    logger.debug("Getting tags")

    tag = _note_tag()
    stmt = sa.select(tag).distinct().order_by(tag)

    async with database.session() as ses:
        tags = list(await ses.scalars(stmt))

    logger.debug("Total %s unique tags got", len(tags))
    return tags


async def _get_material_tags(material_id: str | UUID) -> list[str]:
    logger.debug("Getting tags for material_id=%s", material_id)

    tag = _note_tag()
    stmt = (
        sa.select(tag)
        .where(models.Notes.c.material_id == str(material_id))
        .group_by(tag)
        .order_by(sa.func.count().desc(), tag)
    )

    async with database.session() as ses:
        tags = list(await ses.scalars(stmt))

    logger.debug("Total %s unique tags got", len(tags))
    return tags


async def get_possible_links(
    note_tags: set[str],
    *,
    exclude_ids: Collection[UUID],
    limit: int,
) -> list[Note]:
    """Get the notes sharing the tags, the most shared tags first."""
    logger.debug("Getting possible links for tags=%s, without=%s", note_tags, exclude_ids)
    if not note_tags:
        return []

    tag = (
        sa.func.jsonb_array_elements_text(models.Notes.c.tags)
        .table_valued("value")
        .lateral("tag")
    )
    stmt = (
        sa.select(models.Notes)
        .select_from(models.Notes.join(tag, sa.true()))
        .where(~models.Notes.c.is_deleted)
        .where(models.Notes.c.note_id.not_in(exclude_ids))
        .where(
            tag.c.value
            == sa.any_(sa.bindparam("tags", sorted(note_tags), type_=ARRAY(Text))),
        )
        .group_by(models.Notes.c.note_id)
        .order_by(sa.func.count().desc(), models.Notes.c.note_number)
        .limit(limit)
    )

    async with database.session() as ses:
        links = [
            Note.model_validate(link, from_attributes=True)
            for link in (await ses.execute(stmt)).all()
        ]

    logger.debug("%s possible links got", len(links))
    return links


def _get_links_from(*, note_id: UUID, notes: Iterable[Note]) -> list[Note]:
    """Get all notes linked with the given one."""
    return [note for note in notes if note.link_id == note_id]


def _get_note_link(note: Note, **attrs: str) -> tuple[str, dict[str, Any]]:
    content = text.plain_text(note.content)
    return (
        str(note.note_id),
        jsonable_encoder(
            {
                **attrs,
                "title": content,
                "material_id": note.material_id,
                "note_number": note.note_number,
                "label": f"{content[:_NODE_LABEL_LENGTH]}...",
            },
        ),
    )


def _add_links_to(
    graph: nx.DiGraph,
    notes: dict[UUID, Note],
    note_id: UUID,
    even_added_notes: set[UUID],
) -> None:
    link_id = notes[note_id].link_id
    if not link_id or link_id in even_added_notes or link_id not in notes:
        return

    # to resolve circular recursion
    even_added_notes.add(link_id)

    graph.add_nodes_from([_get_note_link(notes[link_id])])
    graph.add_edge(str(note_id), str(link_id))

    _add_links_to(graph, notes, link_id, even_added_notes)


def _link_cohesive_notes(
    graph: nx.DiGraph,
    notes: dict[UUID, Note],
    note_id: UUID,
    *,
    visited: set[UUID],
) -> None:
    """Iterate over graph and find all note links."""
    if note_id in visited:
        return
    # before following the link, so a cycle already in the data terminates
    visited.add(note_id)

    link_id = notes[note_id].link_id
    links_from = _get_links_from(note_id=note_id, notes=notes.values())

    # a deleted note is missing from `notes`
    if link_id and link_id in notes:
        graph.add_nodes_from([_get_note_link(notes[link_id])])
        graph.add_edge(str(note_id), str(link_id))

        _link_cohesive_notes(graph, notes, link_id, visited=visited)

    for link in links_from:
        graph.add_nodes_from([_get_note_link(notes[link.note_id])])
        graph.add_edge(str(link.note_id), str(note_id))

        _link_cohesive_notes(graph, notes, link.note_id, visited=visited)


def link_notes(
    *,
    note_id: UUID,
    notes: dict[UUID, Note],
    color: str | None,
) -> nx.DiGraph:
    logger.debug("Linking %s notes from the %s", len(notes), note_id)

    graph = nx.DiGraph()
    graph.add_nodes_from([_get_note_link(notes[note_id])])
    if color is not None:
        graph.nodes[str(note_id)]["color"] = color

    # link together all cohesive notes, which bounds with the given one
    _link_cohesive_notes(graph, notes, note_id, visited=set())

    logger.debug("Notes linked, %s nodes, %s edges", len(graph.nodes), len(graph.edges))

    return graph


def link_all_notes(notes: list[Note]) -> nx.DiGraph:
    if not notes:
        return nx.DiGraph()

    logger.debug("Linking all %s notes started", len(notes))

    note_ids = {note.note_id for note in notes}
    nodes, edges = [], []

    for note in notes:
        nodes.append(_get_note_link(note))
        if note.link_id and note.link_id in note_ids:
            edges.append((str(note.note_id), str(note.link_id)))

    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    graph.add_edges_from(edges)

    logger.debug("%s notes linked", len(notes))
    return graph


def create_material_graph(
    *,
    material_id: UUID,
    material_notes: set[UUID],
    notes: dict[UUID, Note],
    highlight_color: str,
) -> nx.DiGraph:
    graph = nx.DiGraph()
    while material_notes:
        note_id = material_notes.pop()
        note_graph = link_notes(note_id=note_id, notes=notes, color=None)

        for node in note_graph.nodes:
            material_notes.discard(UUID(node))

        graph = nx.compose(graph, note_graph)

    _highlight_other_material_notes(
        graph=graph,
        notes=notes,
        material_id=material_id,
        color=highlight_color,
    )

    return graph


def _highlight_other_material_notes(
    *,
    graph: nx.DiGraph,
    material_id: UUID,
    notes: dict[UUID, Note],
    color: str,
) -> None:
    notes_from_other_material = {
        note_id: {"color": color}
        for note_id in graph.nodes
        if notes[UUID(note_id)].material_id != material_id
    }

    nx.set_node_attributes(graph, notes_from_other_material)


class GraphPalette(NamedTuple):
    background: str
    text: str
    border: str
    # The colour of the note a graph is built from, or of a note of another material.
    highlight: str


# The dark values mirror the tokens of frontend/src/styles/tokens.css.
GRAPH_PALETTES: frozendict[Theme, GraphPalette] = frozendict(
    {
        Theme.light: GraphPalette(
            background="#ffffff",
            text="#343434",
            border="lightgray",
            highlight="black",
        ),
        Theme.dark: GraphPalette(
            background="#121416",
            text="#e6e6e6",
            border="#3a4047",
            highlight="#e6e6e6",
        ),
    },
)


def _escape_titles(graph: nx.DiGraph) -> nx.DiGraph:
    """Escape the tooltips when pyvis is to show them through `innerHTML`.

    It does so for the whole network once any title has "href" in it, otherwise the titles
    are shown as text.
    """
    titles = {node: title for node, title in graph.nodes(data="title") if title}
    if not any("href" in title for title in titles.values()):
        return graph

    escaped = graph.copy()
    escaped_titles = {node: html.escape(title) for node, title in titles.items()}
    nx.set_node_attributes(escaped, escaped_titles, "title")
    return escaped


def _paint_page(page: str, palette: GraphPalette) -> str:
    """Colour the page around the canvas: pyvis themes the canvas only."""
    style = (
        "<style>"
        f"html, body, .card {{ background-color: {palette.background}; }} "
        f".card, #mynetwork {{ border-color: {palette.border}; }} "
        "div.popup { white-space: pre-wrap; }"
        "</style>"
    )
    return page.replace("</head>", f"{style}</head>", 1)


def create_graphic(graph: nx.DiGraph, *, theme: Theme, **kwargs) -> str:
    logger.debug(
        "Creating graphic for graph with %s nodes, %s edges",
        len(graph.nodes),
        len(graph.edges),
    )

    palette = GRAPH_PALETTES[theme]
    net = Network(
        cdn_resources="remote",
        directed=True,
        neighborhood_highlight=True,
        bgcolor=palette.background,
        font_color=palette.text,
        **kwargs,
    )
    net.options = {"interaction": {"hover": True}}
    net.from_nx(_escape_titles(graph))

    resp = _paint_page(net.generate_html(), palette)

    logger.debug("Graphic created")
    return resp


async def get_sorted_tags(*, material_id: str | UUID | None) -> list[str]:
    """Get tags especially for the material.

    Means there should be tags from the notes
    for the material in the beginning of the result list.
    """
    logger.debug("Getting sorted tags for material_id=%s", material_id)

    if not material_id:
        return await _get_tags()

    async with asyncio.TaskGroup() as tg:
        get_tags_task = tg.create_task(_get_tags())
        get_materials_tags = tg.create_task(_get_material_tags(material_id))

    materials_tags = get_materials_tags.result()
    material_set = set(materials_tags)

    other_tags = [tag for tag in get_tags_task.result() if tag not in material_set]

    result = materials_tags + other_tags
    logger.debug("%s sorted tags got", len(result))

    return result


async def get_links_from_page(
    *,
    note_id: UUID | str,
    params: pagination.PageParams,
) -> pagination.Page[Note]:
    stmt = _get_note_stmt(link_id=note_id)
    notes_model = stmt.selected_columns
    return await pagination.fetch_page(
        stmt,
        key=pagination.Keyset(
            (
                pagination.int_key(notes_model.note_number),
                pagination.text_key(notes_model.sort_key),
            ),
        ),
        request=pagination.page_request(
            params,
            default_order=pagination.Order.ASC,
            note_id=note_id,
        ),
        to_item=_to_note,
    )
