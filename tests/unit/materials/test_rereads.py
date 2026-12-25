import datetime

import pytest

from tracker.materials import rereads


TODAY = datetime.date(2026, 3, 10)
LAST_RECORD_DATE = datetime.date(2026, 3, 5)


def _check_completion(**fields) -> None:
    defaults = {
        "last_record_date": LAST_RECORD_DATE,
        "pages": 100,
        "pages_read": 100,
        "completed_at": TODAY,
        "today": TODAY,
    }
    rereads.check_completion(**{**defaults, **fields})


@pytest.mark.parametrize(
    "completed_at",
    [TODAY, LAST_RECORD_DATE],
    ids=["today", "on-the-last-record-day"],
)
def test_reread_read_to_the_end_is_completed(completed_at):
    assert _check_completion(completed_at=completed_at) is None


@pytest.mark.parametrize("pages_read", [99, 101, 1], ids=["one-less", "one-more", "one"])
def test_reread_not_read_to_the_end_is_not_completed(pages_read):
    with pytest.raises(
        ValueError,
        match=rf"^Reread is not read to the end: pages reread {pages_read}, "
        r"material pages 100$",
    ):
        _check_completion(pages_read=pages_read)


def test_reread_without_records_passes_the_pages_rule():
    """The caller deletes it instead of completing."""
    assert _check_completion(last_record_date=None, pages_read=0) is None


@pytest.mark.parametrize("last_record_date", [LAST_RECORD_DATE, None])
def test_completion_in_the_future_is_refused(last_record_date):
    with pytest.raises(ValueError, match=r"^Completion date must not be in the future$"):
        _check_completion(
            last_record_date=last_record_date,
            completed_at=TODAY + datetime.timedelta(days=1),
        )


def test_completion_before_the_last_record_is_refused():
    with pytest.raises(
        ValueError, match=r"^Completion date must not be before the last record$"
    ):
        _check_completion(completed_at=LAST_RECORD_DATE - datetime.timedelta(days=1))


def test_date_is_checked_before_the_pages():
    with pytest.raises(ValueError, match="in the future"):
        _check_completion(pages_read=1, completed_at=TODAY + datetime.timedelta(days=1))
