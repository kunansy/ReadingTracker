import asyncio
import datetime as dt
from collections.abc import Mapping
from uuid import UUID

import sqlalchemy.sql as sa
from pydantic import NonNegativeInt, computed_field
from sqlalchemy.engine import Row

from tracker.common import database
from tracker.common.schemas import CustomBaseModel, UtcDatetime
from tracker.materials import db as materials_db
from tracker.models import enums, models


CALENDAR_DAYS = 53 * 7
OUTLINE_CANDIDATES_LIMIT = 10
ONE_DAY = dt.timedelta(days=1)


class ReadingRemaining(CustomBaseModel):
    material_id: UUID
    title: str
    material_type: enums.MaterialTypesEnum
    # Negative when more pages are logged than the material has.
    remaining_pages: int
    pages_read: NonNegativeInt
    read_days: NonNegativeInt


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


class TotalRead(CustomBaseModel):
    """Running totals of every material type that has something read by the span end."""

    dates: list[dt.date]
    series: dict[enums.MaterialTypesEnum, list[int]]


def _running_totals(
    by_day: Mapping[dt.date, int],
    *,
    last_days: int,
) -> list[ProgressDay]:
    """Totals by the end of the last days, from the first to the last day of `by_day`."""
    if not by_day:
        return []

    first_day, days_count = min(by_day), (max(by_day) - min(by_day)).days + 1
    days, total = [], 0
    for shift in range(days_count):
        date = first_day + ONE_DAY * shift
        total += by_day.get(date, 0)
        days.append(ProgressDay(date=date, total=total))
    return days[-last_days:]


async def get_material_pages_by_day(*, material_id: UUID) -> dict[dt.date, int]:
    # `uix_reading_log` keeps one record of a material a day.
    stmt = sa.select(
        models.ReadingLog.c.date,
        models.ReadingLog.c.count.label("cnt"),
    ).where(models.ReadingLog.c.material_id == material_id)

    return await _get_amounts_by_day(stmt)


async def get_reading_progress(*, material_id: UUID, last_days: int) -> ReadingProgress:
    async with asyncio.TaskGroup() as tg:
        material_task = tg.create_task(materials_db.get_material(material_id=material_id))
        pages_task = tg.create_task(get_material_pages_by_day(material_id=material_id))

    material = material_task.result()
    days = _running_totals(pages_task.result(), last_days=last_days)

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


async def _count_by_day(
    column: sa.ColumnElement[dt.datetime],
    *,
    from_date: dt.date | None,
    to_date: dt.date | None,
) -> dict[dt.date, int]:
    day = sa.func.date(column)
    stmt = (
        sa.select(day.label("date"), sa.func.count(1).label("cnt"))
        .where(column.is_not(None))
        .where(*_in_days(day, from_date=from_date, to_date=to_date))
        .group_by(day)
    )

    return await _get_amounts_by_day(stmt)


async def get_completed_materials_by_day(
    *,
    from_date: dt.date | None,
    to_date: dt.date | None,
) -> dict[dt.date, int]:
    return await _count_by_day(
        models.Materials.c.completed_at,
        from_date=from_date,
        to_date=to_date,
    )


async def get_repeated_materials_by_day(
    *,
    from_date: dt.date | None,
    to_date: dt.date | None,
) -> dict[dt.date, int]:
    return await _count_by_day(
        models.Repeats.c.repeated_at,
        from_date=from_date,
        to_date=to_date,
    )


async def list_reading_remaining() -> list[ReadingRemaining]:
    """Pages left and read, and the days of reading of every material being read."""
    pages_read = sa.func.coalesce(sa.func.sum(models.ReadingLog.c.count), 0)
    read_days = sa.func.count(models.ReadingLog.c.log_id).filter(
        models.ReadingLog.c.count != 0,
    )
    stmt = (
        sa.select(
            models.Materials.c.material_id,
            models.Materials.c.title,
            models.Materials.c.material_type,
            (models.Materials.c.pages - pages_read).label("remaining_pages"),
            pages_read.label("pages_read"),
            read_days.label("read_days"),
        )
        .join(
            models.ReadingLog,
            models.ReadingLog.c.material_id == models.Materials.c.material_id,
            isouter=True,
        )
        .where(models.MATERIAL_IS_READING)
        .group_by(models.Materials.c.material_id)
        .order_by(models.Materials.c.sort_key)
    )

    async with database.session() as ses:
        return [
            ReadingRemaining.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]


async def get_outlined_materials_by_day(
    *,
    from_date: dt.date | None,
    to_date: dt.date | None,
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


async def get_activity_calendar(*, today: dt.date) -> ActivityCalendar:
    start = today - ONE_DAY * (CALENDAR_DAYS - 1)

    async with asyncio.TaskGroup() as tg:
        pages_task = tg.create_task(get_pages_by_day(from_date=start, to_date=today))
        notes_task = tg.create_task(get_notes_by_day(from_date=start, to_date=today))
    pages, notes = pages_task.result(), notes_task.result()

    days = []
    for date in sorted(pages.keys() | notes.keys()):
        day_pages, day_notes = pages.get(date, 0), notes.get(date, 0)
        days.append(ActivityDay(date=date, pages=day_pages, notes=day_notes))

    return ActivityCalendar(start=start, stop=today, days=days)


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


async def _list_amounts_by_day_and_type(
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


async def get_note_density(*, months: int, today: dt.date) -> NoteDensity:
    """Live notes against pages read in each of the last months, the current included."""
    start = _first_month(today, months)

    async with asyncio.TaskGroup() as tg:
        pages_task = tg.create_task(
            _list_amounts_by_day_and_type(
                models.ReadingLog.c.date,
                sa.func.sum(models.ReadingLog.c.count),
                models.ReadingLog.c.material_id,
                models.ReadingLog.c.date >= start,
                models.ReadingLog.c.date <= today,
            ),
        )
        notes_task = tg.create_task(
            _list_amounts_by_day_and_type(
                _note_day(),
                sa.func.count(1),
                models.Notes.c.material_id,
                ~models.Notes.c.is_deleted,
                _note_day() >= start,
                _note_day() <= today,
            ),
        )
    pages_rows, notes_rows = pages_task.result(), notes_task.result()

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


async def get_knowledge_growth(*, last_days: int, today: dt.date) -> KnowledgeGrowth:
    """Count live notes, the linked ones among them, and cards by the end of each day."""
    dates = [today - ONE_DAY * shift for shift in range(last_days - 1, -1, -1)]
    is_live = ~models.Notes.c.is_deleted
    is_linked = models.Notes.c.link_id.is_not(None)

    async with asyncio.TaskGroup() as tg:
        notes_task = tg.create_task(
            _running_count(models.Notes.c.added_at, dates, is_live),
        )
        links_task = tg.create_task(
            _running_count(models.Notes.c.added_at, dates, is_live, is_linked),
        )
        cards_task = tg.create_task(_running_count(models.Cards.c.added_at, dates))
    notes, links, cards = notes_task.result(), links_task.result(), cards_task.result()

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
