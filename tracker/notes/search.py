"""Keeps the notes of the search index equal to the notes of the database."""

import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from itertools import batched
from typing import Final
from uuid import UUID

from pydantic import ValidationError

from tracker.common import database, manticoresearch
from tracker.common.logger import logger
from tracker.notes import db


# The notes of a batch stay locked while Manticore embeds them: about 0.1 s a note.
_RECONCILE_BATCH_SIZE: Final[int] = 100


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    upserted: int
    deleted: int


def _to_document(note: db.Note) -> manticoresearch.Note:
    return manticoresearch.Note.model_validate(note, from_attributes=True)


async def _copy_notes(note_ids: Collection[UUID]) -> ReconcileReport:
    """Upsert the documents of the live notes of `note_ids`, delete those of the rest."""
    async with db.locked_notes(note_ids) as notes:
        documents = [_to_document(note) for note in notes]
        missing = set(note_ids).difference(note.note_id for note in notes)
        await manticoresearch.upsert(*documents)
        await manticoresearch.delete(*missing)

    return ReconcileReport(upserted=len(documents), deleted=len(missing))


async def sync_notes(*note_ids: UUID | None) -> None:
    """Make the Manticore documents of note_ids match the database.

    A failure is left to the reconciliation: the database is already written.
    """
    ids = {note_id for note_id in note_ids if note_id}
    try:
        await _copy_notes(ids)
    except manticoresearch.ManticoreException, database.DatabaseException:
        logger.error("Notes=%s are not synced to the search", sorted(map(str, ids)))
    except ValidationError:
        logger.exception(
            "Notes=%s are not synced to the search",
            sorted(map(str, ids)),
        )


async def reconcile(*, clock: Callable[[], float] = time.monotonic) -> ReconcileReport:
    """Bring the index to the database, without emptying it.

    The notes that differ are copied as a write copies them: read again under
    their locks, so a write made meanwhile is not replaced by an older note.
    """
    logger.info("Reconciling the search")
    started = clock()

    notes = await db.get_notes()
    differing = await manticoresearch.find_differing(
        [_to_document(note) for note in notes],
    )
    batches = list(batched(sorted(differing), _RECONCILE_BATCH_SIZE, strict=False))
    logger.info(
        "%s notes differ from the database, copying them in %s batches",
        len(differing),
        len(batches),
    )

    copied: list[ReconcileReport] = []
    for number, batch in enumerate(batches, start=1):
        copied.append(await _copy_notes(batch))
        logger.info("Copied batch %s of %s", number, len(batches))

    upserted = sum(batch.upserted for batch in copied)
    deleted = sum(batch.deleted for batch in copied)
    report = ReconcileReport(upserted=upserted, deleted=deleted)
    logger.info(
        "The search is reconciled: %s notes upserted, %s deleted in %.1f s",
        report.upserted,
        report.deleted,
        clock() - started,
    )
    return report


async def reconcile_on_start() -> None:
    """Reconcile the index in one worker: the others find the lock taken."""
    try:
        async with db.search_reconcile_lock() as is_locked:
            if not is_locked:
                logger.info("Another worker reconciles the search")
                return
            await reconcile()
    except (
        database.DatabaseException,
        manticoresearch.ManticoreException,
        ValidationError,
    ):
        logger.exception("The search is not reconciled")
