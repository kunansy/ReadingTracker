"""Sort keys for keyset pagination.

Every key is a string that sorts (with the "C" collation) in listing order
and ends with the row id, so keys are unique. The SQL backfill in
migrations/alembic/versions/0002_sort_key.py must produce identical values.
"""

import datetime as dt
import string
from typing import Final
from uuid import UUID


SEPARATOR: Final[str] = "$$"
DATETIME_FORMAT: Final[str] = "%Y-%m-%dT%H:%M:%S.%f"
DATE_FORMAT: Final[str] = "%Y-%m-%d"
INT_WIDTH: Final[int] = 10
# The page column is int4.
MAX_PAGE: Final[int] = 2**31 - 1


def join(*parts: str) -> str:
    return SEPARATOR.join(parts)


def pad_int(value: int | str) -> str:
    # zfill never truncates; the 0002 backfill guards the truncating lpad the same way.
    return str(value).zfill(INT_WIDTH)


def chapter_digits(chapter: str | None) -> str:
    digits = "".join(symb for symb in chapter or "" if symb in string.digits)
    return digits.lstrip("0") or "0"


def chapter_int(chapter: str | None) -> int:
    return int(chapter_digits(chapter))


def is_chapter_within_width(chapter: str | None) -> bool:
    """Whether the number of the chapter fits the padding, so that its key sorts by it."""
    return len(chapter_digits(chapter)) <= INT_WIDTH


def _moment(value: dt.datetime) -> str:
    # astimezone() would read a naive value in the time zone of the process.
    if value.tzinfo is None:
        raise ValueError("A sort key needs a time with a time zone")
    return value.astimezone(dt.UTC).strftime(DATETIME_FORMAT)


def material_sort_key(*, added_at: dt.datetime, material_id: UUID | str) -> str:
    return join(_moment(added_at), str(material_id))


def reading_log_sort_key(
    *,
    material_id: UUID | str,
    date: dt.date,
    log_id: UUID | str,
) -> str:
    return join(str(material_id), date.strftime(DATE_FORMAT), str(log_id))


def reread_sort_key(*, started_at: dt.date, reread_id: UUID | str) -> str:
    return join(started_at.strftime(DATE_FORMAT), str(reread_id))


def card_sort_key(*, added_at: dt.datetime, card_id: UUID | str) -> str:
    return join(_moment(added_at), str(card_id))


def note_sort_key(
    *,
    material_id: UUID | str,
    chapter: str | None,
    page: int,
    note_id: UUID | str,
) -> str:
    # A wider number is not padded and sorts before the narrower ones.
    if not is_chapter_within_width(chapter):
        raise ValueError(f"A chapter holds at most {INT_WIDTH} digits")
    if page > MAX_PAGE:
        raise ValueError(f"A page is at most {MAX_PAGE}")
    return join(
        str(material_id),
        pad_int(chapter_digits(chapter)),
        pad_int(page),
        str(note_id),
    )
