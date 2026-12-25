"""Rules of a reread: a reading of a completed material once more."""

import datetime as dt


def check_start(
    *,
    material_completed_at: dt.date | None,
    has_open_reread: bool,
    last_reread_completed_at: dt.date | None,
    started_at: dt.date,
    today: dt.date,
) -> None:
    if material_completed_at is None:
        raise ValueError("Material is not completed")
    if has_open_reread:
        raise ValueError("Material already has an open reread")
    if started_at > today:
        raise ValueError("Start date must not be in the future")
    if started_at < material_completed_at:
        raise ValueError("Start date must not be before the material completion")
    if last_reread_completed_at is not None and started_at < last_reread_completed_at:
        raise ValueError("Start date must not be before the end of the last reread")


def check_record(
    *,
    reread_started_at: dt.date,
    has_record_on_date: bool,
    pages: int,
    pages_read: int,
    date: dt.date,
    count: int,
    today: dt.date,
) -> None:
    if date > today:
        raise ValueError("Date could not be in the future")
    if date < reread_started_at:
        raise ValueError(f"Date {date} is before the reread start {reread_started_at}")
    if has_record_on_date:
        raise ValueError(f"Material already has a record on {date}")
    if pages_read + count > pages:
        raise ValueError(
            "There are more pages than the reread remains: "
            f"total pages reread {pages_read}, "
            f"material pages {pages}",
        )


def check_completion(
    *,
    last_record_date: dt.date | None,
    pages: int,
    pages_read: int,
    completed_at: dt.date,
    today: dt.date,
) -> None:
    """Refuse to complete a reread that is not read exactly to the end.

    `last_record_date` is None when the reread has no records: the pages are not
    checked then, the caller deletes such a reread. A partly read reread stays open
    until its last page is logged, and one that read more pages than the material
    has now is not completed at all, as a material in the same state.
    """
    if completed_at > today:
        raise ValueError("Completion date must not be in the future")
    if last_record_date is None:
        return
    if completed_at < last_record_date:
        raise ValueError("Completion date must not be before the last record")
    if pages_read != pages:
        raise ValueError(
            "Reread is not read to the end: "
            f"pages reread {pages_read}, "
            f"material pages {pages}",
        )


def is_read_to_the_end(*, pages: int, pages_read: int) -> bool:
    return pages_read >= pages
