import datetime as dt
import statistics
from collections.abc import Generator, Iterator
from decimal import Decimal
from typing import Any

import sqlalchemy.sql as sa
from pydantic import NonNegativeInt, computed_field, model_validator
lazy from matplotlib import ticker

from tracker.common import database, settings
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.common.theme import Theme
from tracker.models import models
from tracker.reading_log import db as logs_db
from tracker.system import figures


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
    def max_record(self) -> DayStatistics:
        return max(self.data, key=lambda day: day.amount)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def min_record(self) -> DayStatistics:
        data = filter(lambda day: day.amount != 0, self.data)
        try:
            return min(data, key=lambda day: day.amount)
        except ValueError:
            return self.data[0]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def zero_days(self) -> int:
        return sum(1 for day in self.data if day.amount == 0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def lost_pages(self) -> int:
        return round(self.zero_days * self.mean)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def would_be_total(self) -> int:
        return self.total + self.lost_pages

    def dump(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "median": self.median,
            "mean": self.mean,
            "lost_count": self.lost_pages,
            "zero_days": self.zero_days,
            "would_be_total": self.would_be_total,
        }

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


async def _calculate_span_total_read(
    *,
    span: TimeSpan,
) -> dict[dt.date, int]:
    logger.debug("Calculating span total read statistics")

    records = await logs_db.list_log_records(from_date=span.start, to_date=span.stop)
    sum_before_date = span.start - dt.timedelta(days=1)
    sum_before = await logs_db.records_sum(to_date=sum_before_date)

    date_to_count: dict[dt.date, int] = {}
    for r in records:
        date_to_count[r.date] = date_to_count.get(r.date, 0) + r.count

    res = {}
    for date in span.iter():
        if count := date_to_count.get(date):
            sum_before += count
        res[date] = sum_before
    return res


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


async def get_span_total_read_statistics(*, span_size: int) -> dict[dt.date, int]:
    span = _get_span(span_size)
    return await _calculate_span_total_read(span=span)


def _get_colors(
    completion_dates: dict[Any, dt.datetime] | None,
    days: list[str],
    palette: figures.Palette,
) -> list[str] | None:
    """Highlight the days when a material was completed."""
    if not completion_dates:
        return None

    dates = {
        date.date().strftime(settings.DATE_FORMAT) for date in completion_dates.values()
    }
    return [palette.highlighted_bar if day in dates else palette.bar for day in days]


def _create_graphic(
    *,
    stat: SpanStatistics,
    theme: Theme,
    title: str = "Total items completed",
    show_mean_line: bool = True,
    completion_dates: dict[Any, dt.datetime] | None = None,
) -> str:
    logger.debug("Creating graphic started")

    days = stat.days
    palette = figures.PALETTES[theme]
    colors = _get_colors(completion_dates, days, palette)

    fig, ax = figures.create_figure(theme)
    bar = ax.barh(days, stat.values, edgecolor=palette.background, color=colors)
    ax.bar_label(bar, color=palette.text)

    if show_mean_line:
        line = ax.axvline(x=float(stat.mean), color=palette.marker_line, linestyle="-")
        line.set_label(f"Mean {stat.mean} items")

    a_percent = stat.max_record.amount / 100
    xlim = -a_percent, a_percent * 115 or 100

    ax.set_title(title)
    ax.set_xlabel("Items count")
    ax.set_ylabel("Date")
    ax.set_xlim(xlim)
    if show_mean_line:
        ax.legend()
    ax.invert_yaxis()

    image = figures.render_themed_svg_base64(fig, theme)

    logger.debug("Creating graphic completed")
    return image


def create_reading_graphic(
    stat: SpanStatistics,
    *,
    theme: Theme,
    completion_dates: dict[Any, dt.datetime] | None = None,
) -> str:
    logger.info("Creating reading graphic")

    return _create_graphic(
        stat=stat,
        theme=theme,
        title="Total pages read",
        completion_dates=completion_dates,
    )


def create_notes_graphic(
    stat: SpanStatistics,
    *,
    theme: Theme,
) -> str:
    logger.info("Creating notes graphic")

    return _create_graphic(stat=stat, theme=theme, title="Total notes inserted")


def create_completed_materials_graphic(
    stat: SpanStatistics,
    *,
    theme: Theme,
) -> str:
    logger.info("Creating completed materials graphic")

    return _create_graphic(stat=stat, theme=theme, title="Total materials completed")


def create_repeated_materials_graphic(
    stat: SpanStatistics,
    *,
    theme: Theme,
) -> str:
    logger.info("Creating repeated materials graphic")

    return _create_graphic(stat=stat, theme=theme, title="Total materials repeated")


def create_outlined_materials_graphic(
    stat: SpanStatistics,
    *,
    theme: Theme,
) -> str:
    logger.info("Creating outlined materials graphic")

    return _create_graphic(stat=stat, theme=theme, title="Total materials outlined")


def create_total_read_graphic(
    stat: dict[dt.date, int],
    *,
    theme: Theme,
) -> str:
    logger.info("Creating total pages read graphic")

    keys = [d.strftime(settings.DATE_FORMAT) for d in stat]
    text_color = figures.PALETTES[theme].text
    fig, ax = figures.create_figure(theme)
    ax.plot(keys, list(stat.values()))
    ax.set_yscale("log")

    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"{int(x)}"))

    for i, v in enumerate(stat.values()):
        ax.text(i, v + 10, str(v), ha="center", color=text_color)

    ax.legend()

    image = figures.render_themed_svg_base64(fig, theme)

    logger.debug("Creating graphic completed")
    return image
