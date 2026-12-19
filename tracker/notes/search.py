"""Keeps the notes of the search index equal to the notes of the database."""

from uuid import UUID

from tracker.common import database, manticoresearch
from tracker.common.logger import logger
from tracker.notes import db


def _to_document(note: db.Note) -> manticoresearch.Note:
    return manticoresearch.Note.model_validate(note, from_attributes=True)


async def sync_notes(*note_ids: UUID | None) -> None:
    """Make the Manticore documents of note_ids match the database.

    Live notes are upserted and the rest are deleted.
    A failure is left to the reconciliation.
    """
    ids = {note_id for note_id in note_ids if note_id}
    try:
        async with db.notes_sync_lock(ids):
            notes = await db.get_notes_by_ids(ids)
            missing = ids.difference(note.note_id for note in notes)
            await manticoresearch.upsert(*(_to_document(note) for note in notes))
            await manticoresearch.delete(*missing)
    except manticoresearch.ManticoreException, database.DatabaseException:
        logger.error("Notes=%s are not synced to the search", sorted(map(str, ids)))


async def reconcile() -> manticoresearch.ReconcileReport:
    notes = await db.get_notes()
    return await manticoresearch.reconcile([_to_document(note) for note in notes])


async def reconcile_on_start() -> None:
    """Reconcile the index in one worker: the others find the lock taken."""
    try:
        async with db.search_reconcile_lock() as is_locked:
            if not is_locked:
                logger.info("Another worker reconciles the search")
                return
            await reconcile()
    except database.DatabaseException, manticoresearch.ManticoreException:
        logger.exception("The search is not reconciled")
