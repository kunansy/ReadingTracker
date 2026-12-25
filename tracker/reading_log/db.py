import asyncio
import datetime as dt
from collections import defaultdict
from collections.abc import AsyncGenerator, Sequence
from decimal import Decimal
from uuid import UUID

import sqlalchemy.sql as sa

from tracker.common import database, pagination, sort_keys
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.materials import db as materials_db
from tracker.models import enums, models


class LogRecord(CustomBaseModel):
    log_id: UUID | None = None
    date: dt.date
    count: int
    # None on an empty day when no material is being read
    material_id: UUID | None
    material_title: str | None = None
    # None in the first reading
    reread_id: UUID | None = None


def _safe_list_get[T](lst: list[T], index: int, default: T | None = None) -> T | None:
    try:
        return lst[index]
    except IndexError:
        return default


def _list_log_records_stmt(
    *,
    material_id: UUID | None = None,
    from_date: dt.date | None = None,
    to_date: dt.date | None = None,
) -> sa.Select:
    stmt = sa.select(models.ReadingLog).order_by(models.ReadingLog.c.date.desc())

    if material_id:
        stmt = stmt.where(models.ReadingLog.c.material_id == str(material_id))
    if from_date:
        stmt = stmt.where(from_date <= models.ReadingLog.c.date)
    if to_date:
        stmt = stmt.where(to_date >= models.ReadingLog.c.date)
    return stmt


async def _fetch_log_records(stmt: sa.Select) -> list[LogRecord]:
    async with database.session() as ses:
        return [
            LogRecord.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]


async def list_first_reading_records(
    *,
    material_id: UUID | None = None,
) -> list[LogRecord]:
    """List the records of the first reading: the ones of a reread are left out."""
    stmt = _list_log_records_stmt(material_id=material_id).where(
        models.LOG_IS_FIRST_READING,
    )
    return await _fetch_log_records(stmt)


async def list_reread_records(*, reread_id: UUID) -> list[LogRecord]:
    """List the records of the reread, the last day first."""
    stmt = _list_log_records_stmt().where(models.ReadingLog.c.reread_id == reread_id)
    return await _fetch_log_records(stmt)


async def has_record(*, material_id: UUID, date: dt.date) -> bool:
    """Whether the material has a record on the date, of any of its readings."""
    stmt = sa.select(
        sa.exists()
        .where(models.ReadingLog.c.material_id == material_id)
        .where(models.ReadingLog.c.date == date),
    )

    async with database.session() as ses:
        return await ses.scalar(stmt) or False


async def get_rereads_pages_read(*, reread_ids: Sequence[UUID]) -> dict[UUID, int]:
    """Pages read in each of the rereads; a reread without records is absent."""
    if not reread_ids:
        return {}

    stmt = (
        sa.select(
            models.ReadingLog.c.reread_id,
            sa.func.sum(models.ReadingLog.c.count).label("pages_read"),
        )
        .where(models.ReadingLog.c.reread_id.in_([str(id_) for id_ in reread_ids]))
        .group_by(models.ReadingLog.c.reread_id)
    )

    async with database.session() as ses:
        return {row.reread_id: row.pages_read for row in (await ses.execute(stmt)).all()}


async def get_last_open_reread_record() -> LogRecord | None:
    """Get the latest record of the rereads that are still open."""
    stmt = (
        sa.select(models.ReadingLog)
        .join(
            models.Rereads,
            models.Rereads.c.reread_id == models.ReadingLog.c.reread_id,
        )
        .where(models.REREAD_IS_OPEN)
        .order_by(models.ReadingLog.c.date.desc(), models.ReadingLog.c.sort_key.desc())
        .limit(1)
    )

    async with database.session() as ses:
        row = (await ses.execute(stmt)).first()

    if row is None:
        return None
    return LogRecord.model_validate(row, from_attributes=True)


async def list_log_records_page(
    *,
    material_id: UUID | None,
    from_date: dt.date | None = None,
    to_date: dt.date | None = None,
    params: pagination.PageParams,
) -> pagination.Page[LogRecord]:
    logger.debug("Getting log records page")
    request = pagination.page_request(
        params,
        default_order=pagination.Order.DESC,
        material_id=material_id,
        from_date=from_date,
        to_date=to_date,
    )

    return await pagination.fetch_page(
        _list_log_records_stmt(
            material_id=material_id,
            from_date=from_date,
            to_date=to_date,
        ),
        key=pagination.Keyset(
            (
                pagination.date_key(models.ReadingLog.c.date),
                pagination.text_key(models.ReadingLog.c.sort_key),
            ),
        ),
        request=request,
        to_item=lambda row: LogRecord.model_validate(row, from_attributes=True),
    )


async def get_log_record(*, log_id: UUID) -> LogRecord:
    logger.debug("Getting log record, id=%s", log_id)

    stmt = sa.select(models.ReadingLog).where(models.ReadingLog.c.log_id == str(log_id))

    async with database.session() as ses:
        if row := (await ses.execute(stmt)).one_or_none():
            logger.debug("Record got")
            return LogRecord.model_validate(row, from_attributes=True)

    msg = f"Log record id={log_id!r} not found"
    logger.info(msg)
    raise database.NotFoundException(msg)


async def get_completion_dates() -> dict[UUID | None, dt.datetime]:
    logger.debug("Getting completion dates")

    stmt = sa.select(
        models.Materials.c.material_id,
        models.Materials.c.completed_at,
    ).where(models.MATERIAL_IS_COMPLETED)

    async with database.session() as ses:
        dates = {  # noqa: C416
            material_id: completed_at
            for material_id, completed_at in (await ses.execute(stmt)).all()
        }

    logger.debug("%s completion dates got", len(dates))
    return dates


async def data(
    *,
    log_records: list[LogRecord] | None = None,
    completion_dates: dict[UUID | None, dt.datetime] | None = None,
) -> AsyncGenerator[tuple[dt.date, LogRecord]]:
    """Get pairs: (date, info) of all days of the first readings from start to stop.

    If the day is empty, material_id is supposed
    as the material_id of the last not empty day,
    or None when every earlier material is completed.
    A day with only a reread record is empty.
    """
    logger.debug("Getting logging data")

    if log_records is None:
        log_records = await list_first_reading_records()
    if not log_records:
        return
    completion_dates = (
        await get_completion_dates() if completion_dates is None else completion_dates
    )

    log_records_dict: defaultdict[dt.date, list[LogRecord]] = defaultdict(list)
    for log_record in log_records:
        log_records_dict[log_record.date].append(log_record)

    # stack for materials
    materials: list[UUID | None] = []

    step = dt.timedelta(days=1)
    iter_over_dates = min(log_records_dict.keys())

    while iter_over_dates <= database.utcnow().date():
        last_material_id = _safe_list_get(materials, -1, None)

        # several materials might be completed the one day
        completion_date = completion_dates.get(last_material_id)
        while completion_date and completion_date.date() < iter_over_dates:
            materials.pop()
            last_material_id = _safe_list_get(materials, -1, None)
            completion_date = completion_dates.get(last_material_id)

        if not (log_records_ := log_records_dict.get(iter_over_dates)):
            log_record = LogRecord(
                material_id=last_material_id,
                count=0,
                date=iter_over_dates,
            )

            yield iter_over_dates, log_record
            iter_over_dates += step
        else:
            for log_record in log_records_:
                material_id = log_record.material_id

                if not (materials and material_id in materials):
                    # new material started, the last one completed
                    materials.append(material_id)
                elif material_id != last_material_id:
                    # in this case several materials
                    # are being reading one by one
                    materials.remove(material_id)
                    materials.append(material_id)
                    # if several materials have read in one day
                    last_material_id = material_id

                yield iter_over_dates, log_record
            iter_over_dates += step


async def is_log_empty() -> bool:
    logger.debug("Checking the log is empty")
    stmt = sa.select(sa.func.count(1) == 0).select_from(models.ReadingLog)  # type: ignore[arg-type]

    async with database.session() as ses:
        is_empty = await ses.scalar(stmt)

    if is_empty is None:
        is_empty = True

    logger.debug("Log empty: %s", is_empty)
    return is_empty


def _pick_reading_now(
    *,
    first_reading_id: UUID | None,
    first_reading_date: dt.date | None,
    reread_record: LogRecord | None,
    last_started: materials_db.Material | None,
) -> UUID | None:
    """Choose between the last material of the first readings and the open reread.

    `first_reading_date` is the day of the last record of the first readings;
    the reread wins when its last record is later. Without a material of the first
    readings the reread gives way to `last_started`, the material started
    on the day of its last record or later.
    """
    if reread_record is None:
        return first_reading_id
    if first_reading_id is None:
        if last_started is None or last_started.started_at is None:
            return reread_record.material_id
        if last_started.started_at.date() >= reread_record.date:
            return last_started.material_id
        return reread_record.material_id
    if first_reading_date is None or reread_record.date > first_reading_date:
        return reread_record.material_id
    return first_reading_id


async def _get_last_started_material() -> materials_db.Material | None:
    material_id = await materials_db.get_last_material_started()
    if material_id is None:
        return None
    return await materials_db.get_material(material_id=material_id)


async def get_material_reading_now() -> UUID | None:
    logger.debug("Getting material reading now")

    if await is_log_empty():
        logger.warning("Reading log is empty, no materials reading")
        return None

    first_reading_id = None
    first_reading_date = None
    async for date, info in data():
        first_reading_id = info.material_id
        if info.log_id is not None:
            first_reading_date = date

    reread_record = await get_last_open_reread_record()
    last_started = None
    if first_reading_id is None and reread_record is not None:
        last_started = await _get_last_started_material()

    reading_now = _pick_reading_now(
        first_reading_id=first_reading_id,
        first_reading_date=first_reading_date,
        reread_record=reread_record,
        last_started=last_started,
    )
    if reading_now is not None:
        logger.debug("Now %s is reading", reading_now)
        return reading_now

    logger.debug("Reading material not found")

    # means the new material started
    #  and there's no log records for it
    material_id = await materials_db.get_last_material_started()
    logger.debug("So, assume the last inserted material is reading: %s", material_id)

    return material_id


def _insert_log_record_stmt(
    *,
    log_id: str,
    material_id: str | UUID,
    count: int,
    date: dt.date,
    reread_id: UUID | None = None,
) -> sa.Insert:
    values = {
        "log_id": log_id,
        "sort_key": sort_keys.reading_log_sort_key(
            material_id=material_id,
            date=date,
            log_id=log_id,
        ),
        "material_id": str(material_id),
        "count": count,
        "date": date,
        "reread_id": reread_id,
    }
    return models.ReadingLog.insert().values(values)


async def insert_reread_record(
    *,
    reread_id: UUID,
    material_id: UUID,
    count: int,
    date: dt.date,
    reread_completed_at: dt.date | None,
) -> UUID:
    """Insert a record of the reread, which must be open.

    `reread_completed_at` is given when the record reads the material to the end:
    the reread is completed with it in the same transaction.
    """
    logger.debug(
        "Inserting reread log reread_id=%s, count=%s, date=%s",
        reread_id,
        count,
        date,
    )

    log_id = models.generate_id()
    insert_stmt = _insert_log_record_stmt(
        log_id=log_id,
        material_id=material_id,
        count=count,
        date=date,
        reread_id=reread_id,
    )
    # Runs for every record: it refuses one of a reread already completed or removed,
    # and writes NULL back when the reread stays open. The sum of the pages is not
    # checked again: two parallel records may exceed the size of the material.
    guard_stmt = materials_db.complete_reread_stmt(
        reread_id=reread_id,
        completed_at=reread_completed_at,
    )

    async with database.transaction() as ses:
        result = await ses.execute(guard_stmt)
        database.check_state_changed(result, msg=f"Reread id={reread_id!r} is not open")
        result = await ses.execute(insert_stmt)
        database.check_inserted_one(result, entity="Reading log")

    logger.debug("Reread log record inserted, id=%s", log_id)
    return UUID(log_id)


async def insert_log_record(
    *,
    material_id: str | UUID,
    count: int,
    date: dt.date,
) -> UUID:
    logger.debug(
        "Inserting log material_id=%s, count=%s, date=%s",
        material_id,
        count,
        date,
    )

    log_id = models.generate_id()
    stmt = _insert_log_record_stmt(
        log_id=log_id,
        material_id=material_id,
        count=count,
        date=date,
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_inserted_one(result, entity="Reading log")

    logger.debug("Log record inserted, id=%s", log_id)
    return UUID(log_id)


async def check_record_correct(
    *,
    material_id: UUID,
    date: dt.date,
    count: int,
    today: dt.date,
) -> None:
    if date > today:
        raise ValueError("Date could not be in the future")
    if count <= 0:
        raise ValueError("Count must be greater than 0")

    async with asyncio.TaskGroup() as tg:
        reading_materials_task = tg.create_task(materials_db.get_reading_materials())
        log_records_task = tg.create_task(
            list_first_reading_records(material_id=material_id),
        )

    materials = [
        material
        for material in reading_materials_task.result()
        if material.material_id == material_id
    ]
    if not materials:
        raise ValueError(f"No reading material id={material_id} found")
    material = materials[0]

    if (started_at := material.started_at) is None:
        raise ValueError(f"Material id={material_id} is not started")
    if date < started_at.date():
        raise ValueError(f"Date {date} is before the material start {started_at}")

    total_pages_read = sum(record.count for record in log_records_task.result())
    if total_pages_read + count > material.pages:
        raise ValueError(
            "There are more pages than the material remains: "
            f"total pages read {total_pages_read}, "
            f"material pages {material.pages}",
        )


async def records_sum(
    *,
    from_date: dt.date | None = None,
    to_date: dt.date | None = None,
) -> int:
    stmt = sa.select(sa.func.sum(models.ReadingLog.c.count))

    if from_date:
        stmt = stmt.where(from_date <= models.ReadingLog.c.date)
    if to_date:
        stmt = stmt.where(to_date >= models.ReadingLog.c.date)

    async with database.session() as ses:
        return await ses.scalar(stmt) or 0


class LogTotals(CustomBaseModel):
    started_at: dt.date
    finished_at: dt.date
    # days with something read
    active_days: int
    # of the records, the empty ones included
    median: float


class TypeTotals(CustomBaseModel):
    pages: int
    mean_per_day: Decimal


def _amounts_by_day_and_type() -> sa.expression.CTE:
    return (
        sa.select(
            models.Materials.c.material_type,
            models.ReadingLog.c.date,
            sa.func.sum(models.ReadingLog.c.count).label("sum"),
        )
        .join(
            models.ReadingLog,
            models.ReadingLog.c.material_id == models.Materials.c.material_id,
        )
        .group_by(models.ReadingLog.c.date, models.Materials.c.material_type)
    ).cte("by_date")


async def contains(*, material_id: UUID) -> bool:
    stmt = (
        sa.select(sa.func.count(1) >= 1)  # type: ignore[arg-type]
        .select_from(models.ReadingLog)
        .where(models.ReadingLog.c.material_id == material_id)
    )

    async with database.session() as ses:
        return await ses.scalar(stmt) or False


class MaxRecord(CustomBaseModel):
    log_id: UUID
    material_id: UUID
    material_title: str
    count: int
    date: dt.date


async def get_max_record(*, material_id: UUID | None = None) -> MaxRecord | None:
    stmt = (
        sa.select(models.ReadingLog, models.Materials.c.title.label("material_title"))
        .join(
            models.Materials,
            models.ReadingLog.c.material_id == models.Materials.c.material_id,
        )
        .order_by(models.ReadingLog.c.count.desc())
        .limit(1)
    )
    if material_id:
        stmt = stmt.where(models.ReadingLog.c.material_id == material_id)

    async with database.session() as ses:
        row = (await ses.execute(stmt)).first()

    if not row:
        return None
    return MaxRecord.model_validate(row, from_attributes=True)


async def get_log_totals() -> LogTotals | None:
    """Borders, active days and the median record of the log, None while it is empty."""
    stmt = sa.select(
        sa.func.min(models.ReadingLog.c.date).label("started_at"),
        sa.func.max(models.ReadingLog.c.date).label("finished_at"),
        sa.func.count(sa.distinct(models.ReadingLog.c.date))
        .filter(models.ReadingLog.c.count != 0)
        .label("active_days"),
        sa.func.percentile_cont(0.5)
        .within_group(models.ReadingLog.c.count)
        .label("median"),
    )

    async with database.session() as ses:
        row = (await ses.execute(stmt)).one()

    if row.started_at is None:
        return None
    return LogTotals.model_validate(row, from_attributes=True)


async def get_type_totals() -> dict[enums.MaterialTypesEnum, TypeTotals]:
    """Everything read and the mean of a day with reading, by material type."""
    by_date = _amounts_by_day_and_type()
    stmt = sa.select(
        by_date.c.material_type,
        sa.func.sum(by_date.c.sum).label("pages"),
        sa.func.avg(by_date.c.sum).label("mean_per_day"),
    ).group_by(by_date.c.material_type)

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    totals = {}
    for row in rows:
        mean_per_day = round(row.mean_per_day, 2)
        totals[row.material_type] = TypeTotals(pages=row.pages, mean_per_day=mean_per_day)
    return totals


async def get_completed_counts() -> dict[enums.MaterialTypesEnum, int]:
    stmt = (
        sa.select(models.Materials.c.material_type, sa.func.count(1).label("cnt"))
        .where(models.MATERIAL_IS_COMPLETED)
        .group_by(models.Materials.c.material_type)
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    return {row.material_type: row.cnt for row in rows}
