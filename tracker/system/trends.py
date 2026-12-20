import datetime as dt
import statistics
from collections.abc import Generator, Iterator
from decimal import Decimal
from typing import Any

import sqlalchemy.sql as sa
from pydantic import NonNegativeInt, computed_field, model_validator

from tracker.common import database, settings
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.models import enums, models


class TrendException(database.DatabaseException):
    pass


class DayStatistics(CustomBaseModel):
    date: dt.date
    amount: int

    def format(self) -> str:
        return self.date.strftime(settings.DATE_FORMAT)

    def __str__(self) -> str:
        return f"{self.date.strftime(settings.DATE_FORMAT)}: {self.amount}"


class SpanStatistics(CustomBaseModel):
    data: list[DayStatistics]
    span_size: NonNegativeInt

    @model_validator(mode="before")
    @classmethod
    def validate_span_size(cls, data: dict[str, Any]) -> dict[str, Any]:
        if len(data["data"]) != (span_size := data["span_size"]):
            raise TrendException(
                f"Wrong span size: expected={span_size}, found={len(data['data'])}",
            )
        return data

    @property
    def start(self) -> dt.date:
        if not self.data:
            raise TrendException("Span statistics is empty")

        return self.data[0].date

    @property
    def stop(self) -> dt.date:
        if not self.data:
            raise TrendException("Span statistics is empty")

        return self.data[-1].date

    @property
    def days(self) -> list[str]:
        return [day.format() for day in self.data]

    @property
    def values(self) -> list[int]:
        return [day.amount for day in self.data]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def mean(self) -> Decimal:
        value = Decimal(self.total) / self.span_size
        return round(value, 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def median(self) -> float:
        return round(statistics.median(self.values), 2)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total(self) -> int:
        return sum(day.amount for day in self.data)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def active_days(self) -> int:
        return sum(1 for day in self.data if day.amount != 0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def best_day(self) -> DayStatistics | None:
        """The first of the days with the largest amount, None when every day is empty."""
        if not self.active_days:
            return None
        return max(self.data, key=lambda day: day.amount)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def typical_day(self) -> float:
        """Median of the days something was done in."""
        active = [day.amount for day in self.data if day.amount != 0]
        return round(statistics.median(active), 2) if active else 0.0

    def __str__(self) -> str:
        return "\n".join(str(day) for day in self.data)


class TimeSpan(CustomBaseModel):
    start: dt.date
    stop: dt.date
    span_size: NonNegativeInt

    @model_validator(mode="before")
    @classmethod
    def validate_span_size_equality(cls, data: dict[str, Any]) -> dict[str, Any]:
        start, stop = data["start"], data["stop"]

        # + 1 because the border is included to the range
        if (stop - start).days + 1 != (span_size := data["span_size"]):
            raise TrendException(f"Wrong span got: [{start}; {stop}; {span_size}]")

        return data

    @model_validator(mode="before")
    @classmethod
    def validate_start_stop_order(cls, data: dict[str, Any]) -> dict[str, Any]:
        if (start := data["start"]) > (stop := data["stop"]):
            raise TrendException(f"Start is better than stop: {start} > {stop}")
        return data

    def format(self) -> str:
        return (
            f"{self.start.strftime(settings.DATE_FORMAT)}_"
            f"{self.stop.strftime(settings.DATE_FORMAT)}"
        )

    def iter(self) -> Iterator[dt.date]:
        for days in range(self.span_size):
            yield self.start + dt.timedelta(days=days)

    def __str__(self) -> str:
        return (
            f"[{self.start.strftime(settings.DATE_FORMAT)}; "
            f"{self.stop.strftime(settings.DATE_FORMAT)}]"
        )


def _get_span(size: int) -> TimeSpan:
    now = database.utcnow().date()
    start = now - dt.timedelta(days=size - 1)

    return TimeSpan(start=start, stop=now, span_size=size)


def _iterate_over_span(
    span: TimeSpan,
    *,
    size: int,
) -> Generator[dt.date]:
    start = span.start
    for day in range(size):
        yield start + dt.timedelta(days=day)


async def _calculate_span_reading_statistics(span: TimeSpan) -> dict[dt.date, int]:
    logger.debug("Calculating span reading statistics")

    stmt = (
        sa.select(
            models.ReadingLog.c.date,
            sa.func.sum(models.ReadingLog.c.count).label("cnt"),
        )
        .where(models.ReadingLog.c.date >= span.start)
        .where(models.ReadingLog.c.date <= span.stop)
        .group_by(models.ReadingLog.c.date)
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    logger.debug("Span reading statistics calculated")

    return {row.date: row.cnt for row in rows}


async def _calculate_span_notes_statistics(span: TimeSpan) -> dict[dt.date, int]:
    logger.debug("Calculating span notes statistics")

    stmt = (
        sa.select(
            sa.func.date(models.Notes.c.added_at).label("date"),
            sa.func.count(models.Notes.c.note_id).label("cnt"),
        )
        .group_by(sa.func.date(models.Notes.c.added_at))
        .where(~models.Notes.c.is_deleted)
        .where(sa.func.date(models.Notes.c.added_at) >= span.start)
        .where(sa.func.date(models.Notes.c.added_at) <= span.stop)
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    logger.debug("Span notes statistics calculated")

    return {row.date: row.cnt for row in rows}


async def _calculate_span_completed_materials_statistics(
    span: TimeSpan,
) -> dict[dt.date, int]:
    logger.debug("Calculating span completed materials statistics")

    stmt = (
        sa.select(
            sa.func.date(models.Materials.c.completed_at).label("date"),
            sa.func.count(models.Materials.c.material_id).label("cnt"),
        )
        .group_by(sa.func.date(models.Materials.c.completed_at))
        .where(sa.func.date(models.Materials.c.completed_at) >= span.start)
        .where(sa.func.date(models.Materials.c.completed_at) <= span.stop)
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    logger.debug("Span completed materials statistics calculated")

    return {row.date: row.cnt for row in rows}


async def _calculate_span_repeated_materials_statistics(
    span: TimeSpan,
) -> dict[dt.date, int]:
    logger.debug("Calculating span repeated materials statistics")

    stmt = (
        sa.select(
            sa.func.date(models.Repeats.c.repeated_at).label("date"),
            sa.func.count(models.Repeats.c.material_id).label("cnt"),
        )
        .group_by(sa.func.date(models.Repeats.c.repeated_at))
        .where(sa.func.date(models.Repeats.c.repeated_at) >= span.start)
        .where(sa.func.date(models.Repeats.c.repeated_at) <= span.stop)
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    logger.debug("Span repeated materials statistics calculated")

    return {row.date: row.cnt for row in rows}


async def _calculate_span_outlined_materials_statistics(
    span: TimeSpan,
) -> dict[dt.date, int]:
    logger.debug("Calculating span outlined materials statistics")

    last_inserted_notes_stmt = (
        sa.select(
            sa.func.max(models.Notes.c.added_at).label("date"),
            models.Notes.c.material_id,
        )
        .group_by(models.Notes.c.material_id)
        .where(~models.Notes.c.is_deleted)
        .where(sa.func.date(models.Notes.c.added_at) >= span.start)
        .where(sa.func.date(models.Notes.c.added_at) <= span.stop)
    ).cte("last_inserted_notes")

    stmt = (
        sa.select(
            sa.func.date(last_inserted_notes_stmt.c.date).label("date"),
            sa.func.count(1).label("cnt"),
        )
        .select_from(models.Materials)
        .join(
            last_inserted_notes_stmt,
            last_inserted_notes_stmt.c.material_id == models.Materials.c.material_id,
        )
        .where(models.Materials.c.is_outlined)
        .group_by(sa.func.date(last_inserted_notes_stmt.c.date))
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    logger.debug("Span outlined materials statistics calculated")

    return {row.date: row.cnt for row in rows}


class TotalRead(CustomBaseModel):
    """Running totals of every material type that has something read by the span end."""

    dates: list[dt.date]
    series: dict[enums.MaterialTypesEnum, list[int]]


async def _calculate_span_total_read(*, span: TimeSpan) -> TotalRead:
    logger.debug("Calculating span total read statistics")

    # Everything read before the span falls into the single NULL day of its type.
    day = sa.case(
        (models.ReadingLog.c.date >= span.start, models.ReadingLog.c.date),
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
        .where(models.ReadingLog.c.date <= span.stop)
        .group_by(models.Materials.c.material_type, sa.literal_column("day"))
    )

    async with database.session() as ses:
        rows = (await ses.execute(stmt)).all()

    read: dict[enums.MaterialTypesEnum, dict[dt.date | None, int]] = {}
    for row in rows:
        read.setdefault(enums.MaterialTypesEnum(row.material_type), {})[row.day] = row.cnt

    dates = list(span.iter())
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

    logger.debug("Span total read statistics calculated")
    return TotalRead(dates=dates, series=series)


def _get_span_statistics(
    *,
    stat: dict[dt.date, int],
    span: TimeSpan,
    span_size: int,
) -> SpanStatistics:
    logger.debug("Getting span statistics of size = %s", span_size)

    days = [
        DayStatistics(date=date, amount=stat.get(date, 0))
        for date in _iterate_over_span(span, size=span_size)
    ]

    logger.debug("Span statistics got")
    return SpanStatistics(data=days, span_size=span_size)


async def get_span_reading_statistics(*, span_size: int) -> SpanStatistics:
    span = _get_span(span_size)
    stat = await _calculate_span_reading_statistics(span=span)

    return _get_span_statistics(stat=stat, span=span, span_size=span_size)


async def get_span_notes_statistics(*, span_size: int) -> SpanStatistics:
    span = _get_span(span_size)
    stat = await _calculate_span_notes_statistics(span=span)

    return _get_span_statistics(stat=stat, span=span, span_size=span_size)


async def get_span_completed_materials_statistics(*, span_size: int) -> SpanStatistics:
    span = _get_span(span_size)
    stat = await _calculate_span_completed_materials_statistics(span=span)

    return _get_span_statistics(stat=stat, span=span, span_size=span_size)


async def get_span_repeated_materials_statistics(*, span_size: int) -> SpanStatistics:
    span = _get_span(span_size)
    stat = await _calculate_span_repeated_materials_statistics(span=span)

    return _get_span_statistics(stat=stat, span=span, span_size=span_size)


async def get_span_outlined_materials_statistics(*, span_size: int) -> SpanStatistics:
    span = _get_span(span_size)
    stat = await _calculate_span_outlined_materials_statistics(span=span)

    return _get_span_statistics(stat=stat, span=span, span_size=span_size)


async def get_span_total_read_statistics(*, span_size: int) -> TotalRead:
    span = _get_span(span_size)
    return await _calculate_span_total_read(span=span)
