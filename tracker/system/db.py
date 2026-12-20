import datetime as dt
from typing import NamedTuple
from uuid import UUID

import sqlalchemy.sql as sa
from pydantic import NonNegativeInt, computed_field
from sqlalchemy import Date
from sqlalchemy.engine import Row

from tracker.common import database
from tracker.common.schemas import CustomBaseModel, UtcDatetime
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.reading_log import (
    db as logs_db,
)


CALENDAR_DAYS = 53 * 7
OUTLINE_CANDIDATES_LIMIT = 10
ONE_DAY = dt.timedelta(days=1)


class ReadingData(NamedTuple):
    counts: list[int]
    dates: list[dt.date]


async def _get_graphic_data(*, material_id: UUID, last_days: int) -> ReadingData:
    dates, counts, total = [], [], 0

    async for date, info in logs_db.data():
        if info.material_id != material_id:
            continue
        total += info.count

        counts.append(total)
        dates.append(date)

    return ReadingData(counts[-last_days:], dates[-last_days:])


class ProgressDay(CustomBaseModel):
    date: dt.date
    total: NonNegativeInt


class ReadingProgress(CustomBaseModel):
    pages: NonNegativeInt
    days: list[ProgressDay]


class OutlineShare(CustomBaseModel):
    material_type: enums.MaterialTypesEnum
    outlined: NonNegativeInt
    total: NonNegativeInt


class ActivityDay(CustomBaseModel):
    date: dt.date
    pages: NonNegativeInt
    notes: NonNegativeInt


class ActivityCalendar(CustomBaseModel):
    start: dt.date
    stop: dt.date
    # Only the days with something read or written.
    days: list[ActivityDay]


class OutlineCandidate(CustomBaseModel):
    material_id: UUID
    title: str
    material_type: enums.MaterialTypesEnum
    notes_count: NonNegativeInt
    completed_at: UtcDatetime


class _Density(CustomBaseModel):
    notes: NonNegativeInt
    pages: NonNegativeInt

    @computed_field  # type: ignore[prop-decorator]
    @property
    def notes_per_100_pages(self) -> float:
        if not self.pages:
            return 0.0
        return round(self.notes / self.pages * 100, 2)


class MonthDensity(_Density):
    month: dt.date


class TypeDensity(_Density):
    material_type: enums.MaterialTypesEnum


class NoteDensity(CustomBaseModel):
    months: list[MonthDensity]
    by_type: list[TypeDensity]


class KnowledgeGrowth(CustomBaseModel):
    dates: list[dt.date]
    notes: list[NonNegativeInt]
    links: list[NonNegativeInt]
    cards: list[NonNegativeInt]


class MonthAmount(CustomBaseModel):
    month: dt.date
    amount: NonNegativeInt


class ActivityTotals(CustomBaseModel):
    total: NonNegativeInt
    active_days: NonNegativeInt
    first_day: dt.date | None


class TotalRead(CustomBaseModel):
    """Running totals of every material type that has something read by the span end."""

    dates: list[dt.date]
    series: dict[enums.MaterialTypesEnum, list[int]]


async def get_reading_progress(*, material_id: UUID, last_days: int) -> ReadingProgress:
    material = await materials_db.get_material(material_id=material_id)
    data = await _get_graphic_data(material_id=material_id, last_days=last_days)

    days = [
        ProgressDay(date=date, total=total)
        for date, total in zip(data.dates, data.counts, strict=True)
    ]

    return ReadingProgress(pages=material.pages, days=days)


async def _calculate_outline_percentage() -> dict[
    enums.MaterialTypesEnum,
    dict[bool, int],
]:
    stmt = (
        sa.select(
            models.Materials.c.material_type,
            models.Materials.c.is_outlined,
            sa.func.count(1),
        )
        .where(models.MATERIAL_IS_COMPLETED)
        .group_by(models.Materials.c.material_type, models.Materials.c.is_outlined)
    )

    outline_percentage: dict[enums.MaterialTypesEnum, dict[bool, int]] = {}
    async with database.session() as ses:
        for material_type, is_outlined, count in (await ses.execute(stmt)).all():
            outline_percentage.setdefault(material_type, {}).setdefault(
                is_outlined,
                count,
            )

    return outline_percentage


async def get_outline_share() -> list[OutlineShare]:
    """Outlined and all completed materials of every type that has completed ones."""
    stat = await _calculate_outline_percentage()

    shares = []
    for material_type in sorted(enums.MaterialTypesEnum):
        if not (counts := stat.get(material_type)):
            continue
        outlined = counts.get(True, 0)
        total = sum(counts.values())
        shares.append(
            OutlineShare(material_type=material_type, outlined=outlined, total=total),
        )
    return shares


def _note_day() -> sa.ColumnElement[dt.date]:
    return sa.func.date(models.Notes.c.added_at)


def _in_days(
    day: sa.ColumnElement[dt.date],
    *,
    from_date: dt.date | None,
    to_date: dt.date | None,
) -> list[sa.ColumnElement[bool]]:
    """Conditions of the inclusive range, an absent border is open."""
    conditions = []
    if from_date:
        conditions.append(day >= from_date)
    if to_date:
        conditions.append(day <= to_date)
    return conditions


async def _get_amounts_by_day(stmt: sa.Select) -> dict[dt.date, int]:
    """Run a statement of `date` and `cnt` columns."""
    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    return {row.date: row.cnt for row in rows}


async def get_pages_by_day(
    *,
    from_date: dt.date | None = None,
    to_date: dt.date | None = None,
) -> dict[dt.date, int]:
    """Pages read in every day something was read in."""
    day = models.ReadingLog.c.date
    stmt = (
        sa.select(day, sa.func.sum(models.ReadingLog.c.count).label("cnt"))
        .where(models.ReadingLog.c.count > 0)
        .where(*_in_days(day, from_date=from_date, to_date=to_date))
        .group_by(day)
    )

    return await _get_amounts_by_day(stmt)


async def get_notes_by_day(
    *,
    from_date: dt.date | None = None,
    to_date: dt.date | None = None,
) -> dict[dt.date, int]:
    """Live notes written in every day a note was written in."""
    stmt = (
        sa.select(_note_day().label("date"), sa.func.count(1).label("cnt"))
        .where(~models.Notes.c.is_deleted)
        .where(*_in_days(_note_day(), from_date=from_date, to_date=to_date))
        .group_by(_note_day())
    )

    return await _get_amounts_by_day(stmt)


async def get_completed_materials_by_day(
    *,
    from_date: dt.date,
    to_date: dt.date,
) -> dict[dt.date, int]:
    day = sa.func.date(models.Materials.c.completed_at)
    stmt = (
        sa.select(day.label("date"), sa.func.count(1).label("cnt"))
        .where(*_in_days(day, from_date=from_date, to_date=to_date))
        .group_by(day)
    )

    return await _get_amounts_by_day(stmt)


async def get_repeated_materials_by_day(
    *,
    from_date: dt.date,
    to_date: dt.date,
) -> dict[dt.date, int]:
    day = sa.func.date(models.Repeats.c.repeated_at)
    stmt = (
        sa.select(day.label("date"), sa.func.count(1).label("cnt"))
        .where(*_in_days(day, from_date=from_date, to_date=to_date))
        .group_by(day)
    )

    return await _get_amounts_by_day(stmt)


async def get_outlined_materials_by_day(
    *,
    from_date: dt.date,
    to_date: dt.date,
) -> dict[dt.date, int]:
    """Outlined materials by the day of the last note written to them in the range."""
    last_notes = (
        sa.select(
            sa.func.max(models.Notes.c.added_at).label("added_at"),
            models.Notes.c.material_id,
        )
        .where(~models.Notes.c.is_deleted)
        .where(*_in_days(_note_day(), from_date=from_date, to_date=to_date))
        .group_by(models.Notes.c.material_id)
    ).cte("last_notes")
    day = sa.func.date(last_notes.c.added_at)
    stmt = (
        sa.select(day.label("date"), sa.func.count(1).label("cnt"))
        .select_from(models.Materials)
        .join(last_notes, last_notes.c.material_id == models.Materials.c.material_id)
        .where(models.Materials.c.is_outlined)
        .group_by(day)
    )

    return await _get_amounts_by_day(stmt)


async def _get_activity_totals(stmt: sa.Select) -> ActivityTotals:
    async with database.session() as ses:
        row = (await ses.execute(stmt)).one()

    return ActivityTotals.model_validate(row, from_attributes=True)


async def get_pages_totals() -> ActivityTotals:
    """Count the pages read, the days with reading, and find the first of the days."""
    stmt = sa.select(
        sa.func.coalesce(sa.func.sum(models.ReadingLog.c.count), 0).label("total"),
        sa.func.count(sa.distinct(models.ReadingLog.c.date)).label("active_days"),
        sa.func.min(models.ReadingLog.c.date).label("first_day"),
    ).where(models.ReadingLog.c.count > 0)

    return await _get_activity_totals(stmt)


async def get_notes_totals() -> ActivityTotals:
    """Count the live notes, the days with a note, and find the first of the days."""
    stmt = sa.select(
        sa.func.count(1).label("total"),
        sa.func.count(sa.distinct(_note_day())).label("active_days"),
        sa.func.min(_note_day()).label("first_day"),
    ).where(~models.Notes.c.is_deleted)

    return await _get_activity_totals(stmt)


async def _list_days(stmt: sa.Select) -> list[dt.date]:
    async with database.session() as ses:
        return list((await ses.scalars(stmt)).all())


async def list_reading_days() -> list[dt.date]:
    """Every day something was read in."""
    stmt = sa.select(sa.distinct(models.ReadingLog.c.date)).where(
        models.ReadingLog.c.count > 0,
    )

    return await _list_days(stmt)


async def list_note_days() -> list[dt.date]:
    """Every day a live note was written in."""
    stmt = sa.select(sa.distinct(_note_day())).where(~models.Notes.c.is_deleted)

    return await _list_days(stmt)


async def get_best_notes_month() -> MonthAmount | None:
    """Find the month with most live notes, None when there are no notes."""
    month = sa.cast(
        sa.func.date_trunc(sa.literal_column("'month'"), _note_day()),
        Date,
    ).label("month")
    # The earliest of equal months, so the answer does not depend on the row order.
    stmt = (
        sa.select(month, sa.func.count(1).label("amount"))
        .where(~models.Notes.c.is_deleted)
        .group_by(sa.literal_column("month"))
        .order_by(sa.literal_column("amount").desc(), sa.literal_column("month"))
        .limit(1)
    )

    async with database.session() as ses:
        row = (await ses.execute(stmt)).first()

    if not row:
        return None
    return MonthAmount.model_validate(row, from_attributes=True)


async def get_activity_calendar() -> ActivityCalendar:
    stop = database.utc_today()
    start = stop - ONE_DAY * (CALENDAR_DAYS - 1)

    pages = await get_pages_by_day(from_date=start)
    notes = await get_notes_by_day(from_date=start)

    days = []
    for date in sorted(pages.keys() | notes.keys()):
        if date > stop:
            continue
        day_pages, day_notes = pages.get(date, 0), notes.get(date, 0)
        days.append(ActivityDay(date=date, pages=day_pages, notes=day_notes))

    return ActivityCalendar(start=start, stop=stop, days=days)


def _live_notes_count() -> sa.expression.CTE:
    return (
        sa.select(
            models.Notes.c.material_id,
            sa.func.count(1).label("cnt"),
        )
        .where(~models.Notes.c.is_deleted)
        .group_by(models.Notes.c.material_id)
    ).cte("live_notes")


MATERIAL_IS_NOT_OUTLINED = models.Materials.c.is_outlined.is_not(True)


async def list_outline_candidates() -> list[OutlineCandidate]:
    """Completed materials without an outline: the ones with most notes first.

    A ranking of a fixed size, not a walk over the materials, so it has no pages.
    """
    notes = _live_notes_count()
    notes_count = sa.func.coalesce(notes.c.cnt, 0)
    stmt = (
        sa.select(
            models.Materials.c.material_id,
            models.Materials.c.title,
            models.Materials.c.material_type,
            models.Materials.c.completed_at,
            notes_count.label("notes_count"),
        )
        .outerjoin(notes, notes.c.material_id == models.Materials.c.material_id)
        .where(models.MATERIAL_IS_COMPLETED)
        .where(MATERIAL_IS_NOT_OUTLINED)
        .order_by(
            notes_count.desc(),
            models.Materials.c.completed_at.desc(),
            models.Materials.c.sort_key,
        )
        .limit(OUTLINE_CANDIDATES_LIMIT)
    )

    async with database.session() as ses:
        return [
            OutlineCandidate.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]


async def count_outline_ready() -> int:
    """Count completed materials that have notes and are not marked as outlined yet."""
    notes = _live_notes_count()
    stmt = (
        sa.select(sa.func.count(1))
        .select_from(models.Materials)
        .join(notes, notes.c.material_id == models.Materials.c.material_id)
        .where(models.MATERIAL_IS_COMPLETED)
        .where(MATERIAL_IS_NOT_OUTLINED)
    )

    async with database.session() as ses:
        return await ses.scalar(stmt) or 0


async def get_total_read(*, start: dt.date, stop: dt.date) -> TotalRead:
    # Everything read before the span falls into the single NULL day of its type.
    day = sa.case(
        (models.ReadingLog.c.date >= start, models.ReadingLog.c.date),
        else_=None,
    ).label("day")
    stmt = (
        sa.select(
            models.Materials.c.material_type,
            day,
            sa.func.sum(models.ReadingLog.c.count).label("cnt"),
        )
        .join(
            models.Materials,
            models.Materials.c.material_id == models.ReadingLog.c.material_id,
        )
        .where(models.ReadingLog.c.date <= stop)
        .group_by(models.Materials.c.material_type, sa.literal_column("day"))
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    read: dict[enums.MaterialTypesEnum, dict[dt.date | None, int]] = {}
    for row in rows:
        read.setdefault(enums.MaterialTypesEnum(row.material_type), {})[row.day] = row.cnt

    dates = [start + ONE_DAY * shift for shift in range((stop - start).days + 1)]
    series = {}
    for material_type in sorted(read):
        by_day = read[material_type]
        total = by_day.get(None, 0)
        totals = []
        for date in dates:
            total += by_day.get(date, 0)
            totals.append(total)
        if total:
            series[material_type] = totals

    return TotalRead(dates=dates, series=series)


def _first_month(today: dt.date, months: int) -> dt.date:
    """First day of the month `months - 1` months before the month of `today`."""
    index = today.year * 12 + today.month - months
    return dt.date(index // 12, index % 12 + 1, 1)


async def _amounts_by_day_and_type(
    day: sa.ColumnElement[dt.date],
    amount: sa.ColumnElement[int],
    material_id: sa.ColumnElement[UUID],
    *where: sa.ColumnElement[bool],
) -> list[Row]:
    # A row whose material is gone still counts for its month, with no type.
    stmt = (
        sa.select(
            day.label("date"),
            models.Materials.c.material_type,
            amount.label("cnt"),
        )
        .outerjoin(models.Materials, models.Materials.c.material_id == material_id)
        .where(*where)
        .group_by(day, models.Materials.c.material_type)
    )

    async with database.session() as ses:
        return list((await ses.execute(stmt)).all())


async def get_note_density(*, months: int) -> NoteDensity:
    """Live notes against pages read in each of the last months, the current included."""
    today = database.utc_today()
    start = _first_month(today, months)

    pages_rows = await _amounts_by_day_and_type(
        models.ReadingLog.c.date,
        sa.func.sum(models.ReadingLog.c.count),
        models.ReadingLog.c.material_id,
        models.ReadingLog.c.date >= start,
        models.ReadingLog.c.date <= today,
    )
    notes_rows = await _amounts_by_day_and_type(
        _note_day(),
        sa.func.count(1),
        models.Notes.c.material_id,
        ~models.Notes.c.is_deleted,
        _note_day() >= start,
        _note_day() <= today,
    )

    by_month = {
        _first_month(today, shift): {"notes": 0, "pages": 0}
        for shift in range(months, 0, -1)
    }
    by_type: dict[enums.MaterialTypesEnum, dict[str, int]] = {}
    for field, rows in (("pages", pages_rows), ("notes", notes_rows)):
        for row in rows:
            by_month[row.date.replace(day=1)][field] += row.cnt
            if row.material_type is not None:
                counts = by_type.setdefault(
                    enums.MaterialTypesEnum(row.material_type),
                    {"notes": 0, "pages": 0},
                )
                counts[field] += row.cnt

    months_density = [
        MonthDensity(month=month, **counts) for month, counts in by_month.items()
    ]
    types_density = [
        TypeDensity(material_type=material_type, **by_type[material_type])
        for material_type in sorted(by_type)
    ]

    return NoteDensity(months=months_density, by_type=types_density)


async def _running_count(
    added_at: sa.ColumnElement[dt.datetime],
    dates: list[dt.date],
    *where: sa.ColumnElement[bool],
) -> list[int]:
    """Rows added by the end of each of `dates`, consecutive days."""
    added = sa.func.date(added_at)
    # Everything added before the first day falls into the single NULL day.
    day = sa.case((added >= dates[0], added), else_=None).label("day")
    stmt = (
        sa.select(day, sa.func.count(1).label("cnt"))
        .where(added <= dates[-1], *where)
        .group_by(sa.literal_column("day"))
    )

    async with database.session() as ses:
        by_day = {row.day: row.cnt for row in (await ses.execute(stmt)).all()}

    total = by_day.get(None, 0)
    totals = []
    for date in dates:
        total += by_day.get(date, 0)
        totals.append(total)
    return totals


async def get_knowledge_growth(*, last_days: int) -> KnowledgeGrowth:
    """Count live notes, the linked ones among them, and cards by the end of each day."""
    today = database.utc_today()
    dates = [today - ONE_DAY * shift for shift in range(last_days - 1, -1, -1)]
    is_live = ~models.Notes.c.is_deleted

    notes = await _running_count(models.Notes.c.added_at, dates, is_live)
    links = await _running_count(
        models.Notes.c.added_at,
        dates,
        is_live,
        models.Notes.c.link_id.is_not(None),
    )
    cards = await _running_count(models.Cards.c.added_at, dates)

    return KnowledgeGrowth(dates=dates, notes=notes, links=links, cards=cards)


# Exact counts (not reltuples estimates) in one round trip.
TABLES_ROWS_COUNT_QUERY = """
SELECT
    t.table_name || '_count' AS name,
    (xpath(
        '/row/cnt/text()',
        query_to_xml(
            format('SELECT count(*) AS cnt FROM %I.%I', t.table_schema, t.table_name),
            false,
            true,
            ''
        )
    ))[1]::text::bigint AS cnt
FROM information_schema.tables t
WHERE t.table_schema = current_schema()
  AND t.table_type = 'BASE TABLE'
  AND t.table_name::text = ANY(CAST(:names AS text[]))
"""


async def get_tables_analytics() -> dict[str, int]:
    tables = sorted(models.metadata.tables)
    async with database.session() as ses:
        stmt = sa.text(TABLES_ROWS_COUNT_QUERY).bindparams(names=tables)
        res = (await ses.execute(stmt)).all()

    counts = {r.name: r.cnt for r in res}
    keys = [f"{table}_count" for table in tables]
    if missing := [key for key in keys if key not in counts]:
        raise database.DatabaseException(f"Missing row counts: {', '.join(missing)}")
    return {key: counts[key] for key in keys}
