"""Rereads of a completed material against the real database."""

import datetime
from uuid import UUID

import pytest

from tests.integration import factories, helpers, helpers_materials as h
from tracker.achievements import service as achievements
from tracker.common import database
from tracker.common.pagination import PageParams
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.reading_log import db as logs_db, statistics
from tracker.system import db as system_db


day = helpers.day


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> h.Clock:
    return h.freeze_clock(monkeypatch)


async def _completed(clock: h.Clock, *, pages: int = 100) -> UUID:
    material_id = await h.reading(clock, started=day(-20), pages=pages)
    await logs_db.insert_log_record(material_id=material_id, count=pages, date=day(-19))
    await materials_db.complete_material(material_id=material_id, completed_at=day(-18))
    return material_id


async def _reread_record(
    reread_id: UUID,
    material_id: UUID,
    *,
    count: int,
    date: datetime.date,
    reread_completed_at: datetime.date | None = None,
) -> UUID:
    return await logs_db.insert_reread_record(
        reread_id=reread_id,
        material_id=material_id,
        count=count,
        date=date,
        reread_completed_at=reread_completed_at,
    )


# start, complete, delete


async def test_started_reread_is_open(clock):
    material_id = await _completed(clock)

    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))

    reread = materials_db.Reread(
        reread_id=reread_id,
        material_id=material_id,
        started_at=day(-5),
        completed_at=None,
    )
    assert await materials_db.list_rereads(material_id=material_id) == [reread]
    assert await materials_db.get_open_reread(material_id=material_id) == reread
    row = await factories.fetch_row(models.Rereads, reread_id)
    assert row["sort_key"] == f"{day(-5).isoformat()}$${reread_id}"


async def test_material_has_one_open_reread_at_most(clock):
    material_id = await _completed(clock)
    other_id = await _completed(clock)
    await materials_db.start_reread(material_id=material_id, started_at=day(-5))

    with pytest.raises(database.AlreadyExistsException):
        await materials_db.start_reread(material_id=material_id, started_at=day(-4))

    await materials_db.start_reread(material_id=other_id, started_at=day(-5))
    assert await factories.count_rows(models.Rereads) == 2


async def test_material_is_reread_again_after_the_reread_is_completed(clock):
    material_id = await _completed(clock)
    first = await materials_db.start_reread(material_id=material_id, started_at=day(-9))
    await materials_db.complete_reread(reread_id=first, completed_at=day(-7))

    second = await materials_db.start_reread(material_id=material_id, started_at=day(-7))

    rereads = await materials_db.list_rereads(material_id=material_id)
    assert [reread.reread_id for reread in rereads] == [first, second]
    assert [reread.completed_at for reread in rereads] == [day(-7), None]
    assert materials_db.count_completed_rereads(rereads) == 1
    assert materials_db.get_last_reread_completion(rereads) == day(-7)
    assert (await materials_db.get_open_reread(material_id=material_id)).reread_id == second


async def test_material_without_rereads_has_no_open_one(clock):
    material_id = await _completed(clock)

    assert await materials_db.list_rereads(material_id=material_id) == []
    assert await materials_db.get_open_reread(material_id=material_id) is None


@pytest.mark.parametrize("state", ["completed", "missing"])
async def test_reread_that_is_not_open_is_not_completed(clock, state):
    reread_id = h.MISSING_ID
    if state == "completed":
        material_id = await _completed(clock)
        reread_id = await materials_db.start_reread(
            material_id=material_id, started_at=day(-5)
        )
        await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-4))

    with pytest.raises(database.ConflictException, match="is not open"):
        await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-1))

    if state == "completed":
        row = await factories.fetch_row(models.Rereads, reread_id)
        assert row["completed_at"] == day(-4)


async def test_open_reread_is_deleted(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))

    await materials_db.delete_open_reread(reread_id=reread_id)

    assert await factories.count_rows(models.Rereads) == 0


async def test_completed_reread_is_not_deleted(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-4))

    with pytest.raises(database.ConflictException, match="is not open"):
        await materials_db.delete_open_reread(reread_id=reread_id)

    assert await factories.count_rows(models.Rereads) == 1


# records


async def test_record_of_a_reread_is_stored_with_the_reread(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))

    log_id = await _reread_record(reread_id, material_id, count=40, date=day(-4))

    row = await factories.fetch_row(models.ReadingLog, log_id)
    assert (row["reread_id"], row["count"], row["date"]) == (reread_id, 40, day(-4))
    assert row["sort_key"] == f"{material_id}$${day(-4).isoformat()}$${log_id}"
    assert (await materials_db.get_open_reread(material_id=material_id)) is not None


async def test_record_of_the_first_reading_has_no_reread(clock):
    material_id = await h.reading(clock, started=day(-5))

    log_id = await logs_db.insert_log_record(material_id=material_id, count=1, date=day(-4))

    assert (await factories.fetch_row(models.ReadingLog, log_id))["reread_id"] is None


async def test_last_record_completes_the_reread(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    await _reread_record(reread_id, material_id, count=40, date=day(-4))

    await _reread_record(
        reread_id,
        material_id,
        count=60,
        date=day(-2),
        reread_completed_at=day(-2),
    )

    row = await factories.fetch_row(models.Rereads, reread_id)
    assert row["completed_at"] == day(-2)
    assert await factories.count_rows(models.ReadingLog) == 3


async def test_record_completing_a_reread_that_is_not_open_is_not_stored(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-4))

    with pytest.raises(database.ConflictException, match="is not open"):
        await _reread_record(
            reread_id,
            material_id,
            count=60,
            date=day(-2),
            reread_completed_at=day(-2),
        )

    assert await factories.count_rows(models.ReadingLog) == 1
    row = await factories.fetch_row(models.Rereads, reread_id)
    assert row["completed_at"] == day(-4)


@pytest.mark.parametrize("state", ["completed", "deleted"])
async def test_record_of_a_reread_that_is_not_open_is_not_stored(clock, state):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    if state == "completed":
        await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-4))
    else:
        await materials_db.delete_open_reread(reread_id=reread_id)

    with pytest.raises(database.ConflictException, match="is not open"):
        await _reread_record(reread_id, material_id, count=1, date=day(-2))

    assert await factories.count_rows(models.ReadingLog) == 1


@pytest.mark.parametrize("taken_by", ["first reading", "reread"])
async def test_material_has_one_record_a_day_whatever_the_reading(clock, taken_by):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-19))
    date = day(-19)
    if taken_by == "reread":
        date = day(-4)
        await _reread_record(reread_id, material_id, count=1, date=date)

    with pytest.raises(database.AlreadyExistsException):
        await _reread_record(
            reread_id,
            material_id,
            count=99,
            date=date,
            reread_completed_at=date,
        )

    row = await factories.fetch_row(models.Rereads, reread_id)
    assert row["completed_at"] is None


@pytest.mark.parametrize("reading", ["first reading", "reread"])
async def test_day_with_a_record_of_any_reading_is_taken(clock, reading):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-19))
    if reading == "reread":
        await _reread_record(reread_id, material_id, count=10, date=day(-5))
    taken = {"first reading": day(-19), "reread": day(-5)}[reading]

    assert await logs_db.has_record(material_id=material_id, date=taken)
    assert not await logs_db.has_record(material_id=material_id, date=day(-4))
    assert not await logs_db.has_record(material_id=h.MISSING_ID, date=taken)


async def test_records_are_listed_by_reading(clock):
    material_id = await _completed(clock)
    first = await materials_db.start_reread(material_id=material_id, started_at=day(-9))
    await _reread_record(first, material_id, count=10, date=day(-9))
    await _reread_record(first, material_id, count=20, date=day(-8))
    await materials_db.complete_reread(reread_id=first, completed_at=day(-8))
    second = await materials_db.start_reread(material_id=material_id, started_at=day(-7))
    await _reread_record(second, material_id, count=5, date=day(-6))

    first_reading = await logs_db.list_first_reading_records(material_id=material_id)
    first_reread = await logs_db.list_reread_records(reread_id=first)
    second_reread = await logs_db.list_reread_records(reread_id=second)
    every_first_reading = await logs_db.list_first_reading_records()

    assert [(log.date, log.count) for log in first_reading] == [(day(-19), 100)]
    assert [(log.date, log.count) for log in first_reread] == [(day(-8), 20), (day(-9), 10)]
    assert [(log.date, log.count) for log in second_reread] == [(day(-6), 5)]
    assert every_first_reading == first_reading
    assert await logs_db.get_rereads_pages_read(
        reread_ids=[first, second, h.MISSING_ID],
    ) == {first: 30, second: 5}
    assert await logs_db.get_rereads_pages_read(reread_ids=[]) == {}


# the material analytics is of the first reading


async def test_reread_changes_nothing_in_the_analytics_of_the_materials(clock):
    history = await h.reading_history(clock)
    book_before = await materials_db.get_material_statistics(
        material_id=history.book, today=day(0)
    )
    article_before = await materials_db.get_material_statistics(
        material_id=history.article, today=day(0)
    )
    progress_before = await system_db.get_material_pages_by_day(material_id=history.book)
    density_before = await system_db.get_note_density(months=2, today=day(0))

    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    await _reread_record(reread_id, history.book, count=70, date=day(-5))
    await _reread_record(reread_id, history.book, count=30, date=day(-3))
    await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-2))
    means = await materials_db.get_means()

    book = await materials_db.get_material_statistics(material_id=history.book, today=day(0))
    article = await materials_db.get_material_statistics(
        material_id=history.article, today=day(0)
    )
    assert book.percent_completed == 100
    assert (book.total, book.duration, book.lost_time) == (
        book_before.total,
        book_before.duration,
        book_before.lost_time,
    )
    assert (book_before.rereads_count, book.rereads_count) == (0, 1)
    # the days of the reread stay lost for the article being read
    assert (article.total, article.duration, article.lost_time) == (
        article_before.total,
        article_before.duration,
        article_before.lost_time,
    )
    assert article.rereads_count == 0
    assert await system_db.get_material_pages_by_day(material_id=history.book) == (
        progress_before
    )
    assert await system_db.get_note_density(months=2, today=day(0)) == density_before
    # (30 + 50 + 22 + 70 + 30) pages in 5 days of books
    assert float(means[enums.MaterialTypesEnum.book]) == pytest.approx(40.4)


async def test_open_reread_is_not_counted_in_the_analytics(clock):
    history = await h.reading_history(clock)
    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    await _reread_record(reread_id, history.book, count=70, date=day(-5))

    book = await materials_db.get_material_statistics(material_id=history.book, today=day(0))

    assert book.rereads_count == 0
    assert book.percent_completed == 100


async def test_records_marked_as_a_reread_are_not_counted_for_the_completion(clock):
    material_id = await h.reading(clock, started=day(-5), pages=10)
    await logs_db.insert_log_record(material_id=material_id, count=10, date=day(-4))
    marked = await logs_db.insert_log_record(material_id=material_id, count=5, date=day(-3))
    await factories.set_columns(models.ReadingLog, marked, reread_id=h.MISSING_ID)

    assert (
        await materials_db.is_completion_request_valid(
            material_id=material_id, completed_at=day(-2)
        )
    ) is None


# the reread is a reading for the whole tracker


async def test_reread_is_counted_in_the_tracker_statistics_and_achievements(clock):
    history = await h.reading_history(clock)
    before = await statistics.get_tracker_statistics()
    pages_before = await system_db.get_pages_by_day()

    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    max_log_id = await _reread_record(reread_id, history.book, count=70, date=day(-5))
    await _reread_record(reread_id, history.book, count=30, date=day(-3))

    after = await statistics.get_tracker_statistics()
    pages = await system_db.get_pages_by_day()
    total_read = await system_db.get_total_read(start=day(-10), stop=day(0))
    assert after.total_pages_read == before.total_pages_read + 100
    assert after.active_days == before.active_days + 2
    assert after.finished_at == day(-3)
    assert after.max_log_record.log_id == max_log_id
    assert pages == pages_before | {day(-5): 70, day(-3): 30}
    assert total_read.series[enums.MaterialTypesEnum.book][-1] == h.BOOK_PAGES + 100
    activity = await achievements._read_activity(today=day(0))
    assert activity.pages == pages


# the material read now


async def test_material_reread_last_is_read_now(clock):
    history = await h.reading_history(clock)
    assert await logs_db.get_material_reading_now() == history.article

    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    await _reread_record(reread_id, history.book, count=70, date=day(-5))

    assert await logs_db.get_material_reading_now() == history.book


async def test_latest_record_of_the_open_rereads_is_read_now(clock):
    first = await _completed(clock)
    second = await _completed(clock)
    first_reread = await materials_db.start_reread(material_id=first, started_at=day(-9))
    second_reread = await materials_db.start_reread(material_id=second, started_at=day(-9))
    await _reread_record(first_reread, first, count=1, date=day(-8))
    await _reread_record(second_reread, second, count=1, date=day(-6))
    latest = await _reread_record(first_reread, first, count=1, date=day(-4))
    await _reread_record(second_reread, second, count=1, date=day(-5))

    record = await logs_db.get_last_open_reread_record()

    assert (record.log_id, record.material_id, record.reread_id) == (
        latest,
        first,
        first_reread,
    )
    assert await logs_db.get_material_reading_now() == first


async def test_material_of_a_completed_reread_is_not_read_now(clock):
    history = await h.reading_history(clock)
    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    await _reread_record(reread_id, history.book, count=70, date=day(-5))
    await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-5))

    assert await logs_db.get_material_reading_now() == history.article
    assert await logs_db.get_last_open_reread_record() is None


async def test_first_reading_logged_after_the_reread_is_read_now(clock):
    history = await h.reading_history(clock)
    reread_id = await materials_db.start_reread(material_id=history.book, started_at=day(-5))
    await _reread_record(reread_id, history.book, count=70, date=day(-5))
    await logs_db.insert_log_record(material_id=history.article, count=1, date=day(-4))

    assert await logs_db.get_material_reading_now() == history.article


# listing


async def test_rereading_page_lists_the_open_rereads_with_their_progress(clock):
    read = await _completed(clock, pages=200)
    untouched = await _completed(clock)
    done = await _completed(clock)
    await _completed(clock)
    read_reread = await materials_db.start_reread(material_id=read, started_at=day(-6))
    await _reread_record(read_reread, read, count=30, date=day(-6))
    await _reread_record(read_reread, read, count=20, date=day(-5))
    untouched_reread = await materials_db.start_reread(
        material_id=untouched, started_at=day(-3)
    )
    done_reread = await materials_db.start_reread(material_id=done, started_at=day(-9))
    await _reread_record(
        done_reread, done, count=100, date=day(-8), reread_completed_at=day(-8)
    )

    page = await materials_db.get_rereading_page(params=PageParams())

    assert page.total_count == 2
    assert page.next_token is None
    assert [
        (item.reread_id, item.material_id, item.started_at, item.pages_read, item.percent_read)
        for item in page.items
    ] == [
        (untouched_reread, untouched, day(-3), 0, 0.0),
        (read_reread, read, day(-6), 50, 25.0),
    ]
    material = await materials_db.get_material(material_id=read)
    assert (page.items[1].title, page.items[1].authors, page.items[1].pages) == (
        material.title,
        material.authors,
        200,
    )
    assert await materials_db.get_rereading_material_titles() == {
        read: material.title,
        untouched: (await materials_db.get_material(material_id=untouched)).title,
    }


async def test_rereading_page_is_empty_without_open_rereads(clock):
    await _completed(clock)

    page = await materials_db.get_rereading_page(params=PageParams())

    assert (page.items, page.next_token, page.total_count) == ([], None, 0)
    assert await materials_db.get_rereading_material_titles() == {}
