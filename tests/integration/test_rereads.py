"""Rereads of a completed material against the real database."""

import datetime
from uuid import UUID

import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from tests.integration import factories, helpers, helpers_materials as h
from tracker.achievements import service as achievements
from tracker.api.v1 import materials as materials_api, reading_logs as logs_api
from tracker.common import database
from tracker.common.pagination import PageParams
from tracker.materials import db as materials_db, schemas as materials_schemas
from tracker.models import enums, models
from tracker.reading_log import db as logs_db, schemas as logs_schemas, statistics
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


async def test_open_reread_is_read_with_one_query_among_the_completed_ones(clock):
    material_id = await _completed(clock)
    other_id = await _completed(clock)
    for days in (-15, -13):
        closed = await materials_db.start_reread(material_id=material_id, started_at=day(days))
        await materials_db.complete_reread(reread_id=closed, completed_at=day(days + 1))
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    await materials_db.start_reread(material_id=other_id, started_at=day(-4))

    with helpers.captured_statements() as statements:
        reread = await materials_db.get_open_reread(material_id=material_id)

    assert reread == materials_db.Reread(
        reread_id=reread_id,
        material_id=material_id,
        started_at=day(-5),
        completed_at=None,
    )
    assert len(statements) == 1
    [(statement, parameters)] = statements
    assert "completed_at IS NULL" in statement
    await helpers.execute(sa.text("ANALYZE rereads"))
    plan = await helpers.explain(statement, parameters)
    assert "uix_rereads_open" in plan


async def test_material_with_only_completed_rereads_has_no_open_one(clock):
    material_id = await _completed(clock)
    closed = await materials_db.start_reread(material_id=material_id, started_at=day(-15))
    await materials_db.complete_reread(reread_id=closed, completed_at=day(-14))

    assert await materials_db.get_open_reread(material_id=material_id) is None


async def test_rereads_started_the_same_day_are_listed_by_the_sort_key(clock):
    material_id = await _completed(clock)
    reread_ids = []
    for _ in range(3):
        reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-9))
        await materials_db.complete_reread(reread_id=reread_id, completed_at=day(-9))
        reread_ids.append(reread_id)
    earlier = await materials_db.start_reread(material_id=material_id, started_at=day(-12))

    with helpers.captured_statements() as statements:
        rereads = await materials_db.list_rereads(material_id=material_id)

    assert [reread.reread_id for reread in rereads] == [earlier, *sorted(reread_ids, key=str)]
    [(statement, parameters)] = statements
    plan = await helpers.explain(statement, parameters)
    assert "ix_rereads_material_id_sort_key" in plan
    assert "Sort" not in plan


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


async def test_reread_with_a_record_is_not_deleted(clock):
    material_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    log_id = await _reread_record(reread_id, material_id, count=40, date=day(-4))

    with pytest.raises(database.ConflictException, match="is not open or has records"):
        await materials_db.delete_open_reread(reread_id=reread_id)

    assert (await factories.fetch_row(models.Rereads, reread_id))["completed_at"] is None
    assert (await factories.fetch_row(models.ReadingLog, log_id))["reread_id"] == reread_id


async def test_records_of_other_rereads_do_not_keep_an_empty_one(clock):
    material_id = await _completed(clock)
    other_id = await _completed(clock)
    reread_id = await materials_db.start_reread(material_id=material_id, started_at=day(-5))
    other = await materials_db.start_reread(material_id=other_id, started_at=day(-5))
    await _reread_record(other, other_id, count=40, date=day(-4))

    await materials_db.delete_open_reread(reread_id=reread_id)

    assert await materials_db.get_open_reread(material_id=material_id) is None
    assert (await materials_db.get_open_reread(material_id=other_id)).reread_id == other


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
    await _reread_record(
        reread_id, history.book, count=32, date=day(-3), reread_completed_at=day(-3)
    )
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
    # (30 + 50 + 22 + 70 + 32) pages in 5 days of books
    assert float(means[enums.MaterialTypesEnum.book]) == pytest.approx(40.8)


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


@pytest.mark.parametrize(
    ("reread_on", "is_started_read"),
    [(-8, True), (-2, True), (-1, False)],
    ids=["abandoned-before-the-start", "on-the-day-of-the-start", "after-the-start"],
)
async def test_started_material_is_read_now_unless_reread_later(
    clock, reread_on, is_started_read
):
    reread_material = await _completed(clock)
    reread_id = await materials_db.start_reread(
        material_id=reread_material, started_at=day(-10)
    )
    finished = await h.reading(clock, started=day(-9), pages=10)
    await logs_db.insert_log_record(material_id=finished, count=10, date=day(-3))
    await materials_db.complete_material(material_id=finished, completed_at=day(-3))
    started = await h.reading(clock, started=day(-2))
    await _reread_record(reread_id, reread_material, count=1, date=day(reread_on))

    expected = reread_material
    if is_started_read:
        expected = started
    assert await logs_db.get_material_reading_now() == expected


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


# the second and the later rereads, through the controllers


async def _start(material_id: UUID, started_at: datetime.date) -> UUID:
    body = materials_schemas.StartRereadRequest(started_at=started_at)
    reply = await materials_api.start_reread(material_id, body, today=day(0))
    return reply.reread_id


async def _log(material_id: UUID, *, count: int, date: datetime.date) -> UUID:
    log = logs_schemas.CreateReadingLogsRequest(
        material_id=material_id, count=count, date=date
    )
    return (await logs_api.create_log_record(log, today=day(0))).log_id


async def _finish(
    material_id: UUID, completed_at: datetime.date | None = None
) -> materials_schemas.CompleteRereadResponse:
    body = materials_schemas.CompleteRereadRequest(completed_at=completed_at)
    return await materials_api.complete_reread(material_id, body, today=day(0))


async def _refusal(call) -> tuple[int, str]:
    with pytest.raises(HTTPException) as refusal:
        await call
    return refusal.value.status_code, refusal.value.detail


async def _analytics(material_id: UUID) -> tuple[int, float, int]:
    """The count of the completed rereads, the percent and the pages of the material."""
    stat = await materials_db.get_material_statistics(material_id=material_id, today=day(0))
    return stat.rereads_count, stat.percent_completed, stat.total


async def _rereading() -> list[tuple[UUID, int, float]]:
    page = await materials_api.list_rereading_materials(PageParams())
    return [(item.reread_id, item.pages_read, item.percent_read) for item in page.items]


async def _progress(material_id: UUID) -> tuple[int, int, UUID | None]:
    info = await materials_api.get_material_completion_info(material_id)
    return info.pages_read, info.read_days, info.reread_id


async def _reread_once(material_id: UUID, *, on: datetime.date, pages: int = 100) -> UUID:
    """A reread started and read to the end in one day."""
    reread_id = await _start(material_id, on)
    await _log(material_id, count=pages, date=on)
    return reread_id


async def test_material_is_reread_a_second_and_a_third_time(clock):
    material_id = await _completed(clock)
    total_before = (await statistics.get_tracker_statistics()).total_pages_read
    assert await _analytics(material_id) == (0, 100, 100)
    assert await _progress(material_id) == (100, 1, None)

    first = await _start(material_id, day(-15))
    await _log(material_id, count=60, date=day(-15))
    assert await _rereading() == [(first, 60, 60.0)]
    assert await _progress(material_id) == (60, 1, first)
    assert await _analytics(material_id) == (0, 100, 100)
    await _log(material_id, count=40, date=day(-14))
    assert await _rereading() == []
    assert await _analytics(material_id) == (1, 100, 100)
    assert await _progress(material_id) == (100, 1, None)

    second = await _start(material_id, day(-13))
    assert await _rereading() == [(second, 0, 0.0)]
    assert await _progress(material_id) == (0, 0, second)
    await _log(material_id, count=30, date=day(-13))
    await _log(material_id, count=20, date=day(-12))
    # the pages of the second reread, not with the 100 of the first one
    assert await _rereading() == [(second, 50, 50.0)]
    assert await _progress(material_id) == (50, 2, second)
    assert await _analytics(material_id) == (1, 100, 100)
    await _log(material_id, count=50, date=day(-11))
    assert await _rereading() == []
    assert await _analytics(material_id) == (2, 100, 100)

    third = await _start(material_id, day(-10))
    assert await _rereading() == [(third, 0, 0.0)]
    await _log(material_id, count=100, date=day(-9))
    assert await _rereading() == []
    assert await _analytics(material_id) == (3, 100, 100)
    assert await _progress(material_id) == (100, 1, None)

    rereads = await materials_db.list_rereads(material_id=material_id)
    assert [(reread.reread_id, reread.started_at, reread.completed_at) for reread in rereads] == [
        (first, day(-15), day(-14)),
        (second, day(-13), day(-11)),
        (third, day(-10), day(-9)),
    ]
    assert await materials_db.get_open_reread(material_id=material_id) is None
    after = await statistics.get_tracker_statistics()
    assert after.total_pages_read == total_before + 300
    pages = await system_db.get_pages_by_day()
    assert [pages[day(offset)] for offset in (-15, -14, -13, -12, -11, -9)] == [
        60,
        40,
        30,
        20,
        50,
        100,
    ]
    assert await logs_db.get_rereads_pages_read(reread_ids=[first, second, third]) == {
        first: 100,
        second: 100,
        third: 100,
    }


async def test_record_of_the_whole_material_fits_the_second_reread(clock):
    material_id = await _completed(clock)
    await _reread_once(material_id, on=day(-15))
    second = await _start(material_id, day(-13))

    assert await _refusal(_log(material_id, count=101, date=day(-13))) == (
        400,
        "There are more pages than the reread remains: "
        "total pages reread 0, material pages 100",
    )
    log_id = await _log(material_id, count=100, date=day(-13))

    row = await factories.fetch_row(models.ReadingLog, log_id)
    assert (row["reread_id"], row["count"]) == (second, 100)
    assert (await factories.fetch_row(models.Rereads, second))["completed_at"] == day(-13)
    assert (await _analytics(material_id))[0] == 2


async def test_limit_of_the_second_reread_counts_only_its_own_pages(clock):
    material_id = await _completed(clock)
    await _reread_once(material_id, on=day(-15))
    await _start(material_id, day(-13))
    await _log(material_id, count=70, date=day(-13))

    assert await _refusal(_log(material_id, count=31, date=day(-12))) == (
        400,
        "There are more pages than the reread remains: "
        "total pages reread 70, material pages 100",
    )
    await _log(material_id, count=30, date=day(-12))

    assert (await _analytics(material_id))[0] == 2


async def test_second_reread_starts_no_earlier_than_the_first_one_ended(clock):
    material_id = await _completed(clock)
    first = await _start(material_id, day(-15))
    await _log(material_id, count=100, date=day(-14))

    assert await _refusal(_start(material_id, day(-15))) == (
        400,
        "Start date must not be before the end of the last reread",
    )
    assert await factories.count_rows(models.Rereads) == 1

    second = await _start(material_id, day(-14))

    rereads = await materials_db.list_rereads(material_id=material_id)
    assert [(reread.reread_id, reread.started_at) for reread in rereads] == [
        (first, day(-15)),
        (second, day(-14)),
    ]


async def test_second_reread_is_not_started_while_the_first_one_is_open(clock):
    material_id = await _completed(clock)
    await _start(material_id, day(-15))
    await _log(material_id, count=99, date=day(-14))

    assert await _refusal(_start(material_id, day(-13))) == (
        400,
        "Material already has an open reread",
    )


async def test_day_taken_by_the_first_reread_is_refused_to_the_second(clock):
    material_id = await _completed(clock)
    await _start(material_id, day(-15))
    await _log(material_id, count=100, date=day(-14))
    second = await _start(material_id, day(-14))

    assert await _refusal(_log(material_id, count=10, date=day(-14))) == (
        400,
        f"Material already has a record on {day(-14)}",
    )
    assert await _refusal(_log(material_id, count=10, date=day(-15))) == (
        400,
        f"Date {day(-15)} is before the reread start {day(-14)}",
    )
    await _log(material_id, count=10, date=day(-13))

    assert await _rereading() == [(second, 10, 10.0)]


async def test_empty_second_reread_is_deleted_and_the_next_one_opens(clock):
    material_id = await _completed(clock)
    first = await _reread_once(material_id, on=day(-15))
    second = await _start(material_id, day(-13))

    assert await _finish(material_id) == materials_schemas.CompleteRereadResponse(
        is_deleted=True, completed_at=None
    )

    assert (await _analytics(material_id))[0] == 1
    assert [
        reread.reread_id for reread in await materials_db.list_rereads(material_id=material_id)
    ] == [first]
    assert await _rereading() == []
    assert await _refusal(_finish(material_id)) == (409, "Material has no open reread")

    # a deleted reread sets no bound for the next one
    third = await _reread_once(material_id, on=day(-15 + 1))

    assert third != second
    assert await _analytics(material_id) == (2, 100, 100)


async def test_empty_reread_is_not_deleted_with_a_date_in_the_future(clock):
    material_id = await _completed(clock)
    reread_id = await _start(material_id, day(-5))

    assert await _refusal(_finish(material_id, day(1))) == (
        400,
        "Completion date must not be in the future",
    )
    assert (await materials_db.get_open_reread(material_id=material_id)).reread_id == reread_id


async def test_reread_is_not_deleted_when_a_record_appears_after_the_check(clock, monkeypatch):
    material_id = await _completed(clock)
    reread_id = await _start(material_id, day(-5))
    list_reread_records = logs_db.list_reread_records
    log_ids = []

    async def _list_then_log(*, reread_id: UUID) -> list[logs_db.LogRecord]:
        records = await list_reread_records(reread_id=reread_id)
        log_ids.append(await _reread_record(reread_id, material_id, count=40, date=day(-4)))
        return records

    monkeypatch.setattr(logs_db, "list_reread_records", _list_then_log)

    with pytest.raises(database.ConflictException, match="is not open or has records"):
        await _finish(material_id)

    [log_id] = log_ids
    assert (await materials_db.get_open_reread(material_id=material_id)).reread_id == reread_id
    assert (await factories.fetch_row(models.ReadingLog, log_id))["reread_id"] == reread_id


@pytest.mark.parametrize("reread_number", [1, 2], ids=["first", "second"])
async def test_reread_not_read_to_the_end_is_not_completed_by_hand(clock, reread_number):
    material_id = await _completed(clock)
    if reread_number == 2:
        await _reread_once(material_id, on=day(-15))
    reread_id = await _start(material_id, day(-13))
    await _log(material_id, count=99, date=day(-12))

    assert await _refusal(_finish(material_id)) == (
        400,
        "Reread is not read to the end: pages reread 99, material pages 100",
    )

    assert (await factories.fetch_row(models.Rereads, reread_id))["completed_at"] is None
    assert (await _analytics(material_id))[0] == reread_number - 1
    assert await _rereading() == [(reread_id, 99, 99.0)]
    # it stays open until the last page is logged
    await _log(material_id, count=1, date=day(-10))
    assert (await factories.fetch_row(models.Rereads, reread_id))["completed_at"] == day(-10)
    assert (await _analytics(material_id))[0] == reread_number


async def test_reread_over_the_shortened_material_is_not_completed_by_hand(clock):
    material_id = await _completed(clock)
    reread_id = await _start(material_id, day(-13))
    await _log(material_id, count=50, date=day(-12))
    await factories.set_columns(models.Materials, material_id, pages=40)

    assert await _refusal(_finish(material_id)) == (
        400,
        "Reread is not read to the end: pages reread 50, material pages 40",
    )
    assert await _rereading() == [(reread_id, 50, 125.0)]


async def test_open_reread_that_matches_the_material_is_completed_by_hand(clock):
    """The material was shortened to the pages the reread has already read."""
    material_id = await _completed(clock)
    reread_id = await _start(material_id, day(-13))
    await _log(material_id, count=50, date=day(-12))
    await factories.set_columns(models.Materials, material_id, pages=50)

    assert await _refusal(_finish(material_id, day(-13))) == (
        400,
        "Completion date must not be before the last record",
    )
    assert await _finish(material_id, day(-11)) == materials_schemas.CompleteRereadResponse(
        is_deleted=False, completed_at=day(-11)
    )

    assert (await factories.fetch_row(models.Rereads, reread_id))["completed_at"] == day(-11)
    assert (await _analytics(material_id))[0] == 1
    assert await _rereading() == []
