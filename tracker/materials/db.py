import asyncio
import datetime as dt
import re
import time
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, cast
from uuid import UUID

import sqlalchemy.sql as sa
from pydantic import ConfigDict, NonNegativeInt, computed_field, field_validator
from sqlalchemy import Date, Integer, Row
lazy import aiohttp
lazy import bs4

from tracker.common import database, pagination, schemas, settings, sort_keys
from tracker.common.logger import logger
from tracker.common.schemas import CustomBaseModel
from tracker.materials import pace
from tracker.models import enums, models
from tracker.notes import db as notes_db
lazy from tracker.reading_log import (
    db as logs_db,
    statistics as logs_statistics,
)


REPEAT_PERIOD_DAYS: Final[int] = 30
DAYS_IN_MONTH: Final[int] = 30
# Measured on the real titles: lower lets unrelated titles in, higher loses typos.
TITLE_SIMILARITY_THRESHOLD: Final[float] = 0.4
_AUTHORS_SEPARATOR: Final[str] = ","
_TITLE_MATCH_KEY: Final[str] = "title_match"


@dataclass(frozen=True, slots=True)
class MaterialsPage[T](pagination.Page[T]):
    """A page of a material search; `title_match` is None when no title is searched."""

    title_match: enums.TitleMatch | None = None


class Material(CustomBaseModel):
    # Values are trimmed on write and by migration 0009; read them as stored.
    model_config = ConfigDict(str_strip_whitespace=False)

    material_id: UUID
    title: str
    authors: str
    pages: int
    material_type: enums.MaterialTypesEnum
    tags: list[str]
    link: str | None
    added_at: dt.datetime
    is_outlined: bool
    started_at: dt.datetime | None
    completed_at: dt.datetime | None
    sort_key: str


class QueueItem(Material):
    """A queued material and its reading as if it started today.

    Nothing is expected of a material whose type has no mean, or one that rounds to zero.
    """

    expected_mean: int | None = None
    expected_duration: int | None = None
    expected_completion_date: dt.date | None = None


class ReadingRemaining(CustomBaseModel):
    material_id: UUID
    title: str
    material_type: enums.MaterialTypesEnum
    pages: int
    pages_read: NonNegativeInt
    read_days: NonNegativeInt

    @property
    def remaining_pages(self) -> int:
        """Negative when more pages are logged than the material has."""
        return self.pages - self.pages_read


class ReadingProgress(CustomBaseModel):
    material_id: UUID
    percent_completed: float
    remaining_pages: int
    # None when the pace is zero
    remaining_days: int | None


class MaterialStatistics(CustomBaseModel):
    material: Material
    started_at: dt.date
    duration: int
    lost_time: int
    total: int
    mean: int
    notes_count: int
    remaining_pages: int | None = None
    remaining_days: int | None = None
    completed_at: dt.date | None = None
    total_reading_duration: str | None = None
    # date when the material would be completed
    # according to mean read pages count
    would_be_completed: dt.date | None = None
    # completed rereads of a completed material
    rereads_count: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def percent_completed(self) -> float:
        return pace.percent_read(pages_read=self.total, pages=self.material.pages)


class Reread(CustomBaseModel):
    reread_id: UUID
    material_id: UUID
    started_at: dt.date
    # None while the reread is open
    completed_at: dt.date | None


class RereadingMaterial(CustomBaseModel):
    """A completed material with an open reread and the progress of the reread."""

    reread_id: UUID
    material_id: UUID
    title: str
    authors: str
    material_type: enums.MaterialTypesEnum
    pages: int
    started_at: dt.date
    pages_read: int
    percent_read: float


class RepeatAnalytics(CustomBaseModel):
    repeats_count: int
    last_repeated_at: dt.datetime | None
    # total days since last seen
    priority_days: int

    @field_validator("priority_days", mode="before")
    def replace_none(cls, v: int | None) -> int:
        return v or 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def priority_months(self) -> float:
        return _calculate_priority_months(
            self.priority_days,
            repeats_count=self.repeats_count,
        )


class RepeatingQueue(CustomBaseModel):
    material_id: UUID
    title: str
    pages: int
    material_type: enums.MaterialTypesEnum
    is_outlined: bool
    notes_count: int
    cards_count: int
    repeats_count: int
    completed_at: dt.datetime | None
    last_repeated_at: dt.datetime | None
    priority_days: int
    priority_months: float


async def get_means() -> enums.MEANS:
    """Mean amount of a day with reading, by material type."""
    totals = await logs_db.get_type_totals()
    return {
        material_type: by_type.mean_per_day for material_type, by_type in totals.items()
    }


async def get_material(*, material_id: UUID) -> Material:
    logger.debug("Getting material=%s", material_id)
    stmt = sa.select(models.Materials).where(
        models.Materials.c.material_id == material_id,
    )

    async with database.session() as ses:
        if material := (await ses.execute(stmt)).one_or_none():
            logger.debug("Material got")
            return Material.model_validate(material, from_attributes=True)

    msg = f"Material id={material_id!r} not found"
    raise database.NotFoundException(msg)


async def get_materials() -> list[Material]:
    stmt = sa.select(models.Materials)

    async with database.session() as ses:
        return [
            Material.model_validate(material, from_attributes=True)
            for material in (await ses.execute(stmt)).all()
        ]


def _filter_materials(
    stmt: database.AnySelect,
    *,
    material_type: enums.MaterialTypesEnum | None = None,
    is_outlined: bool | None = None,
    tags: set[str] | None = None,
    author: str | None = None,
) -> database.AnySelect:
    if material_type:
        stmt = stmt.where(models.Materials.c.material_type == material_type)
    if is_outlined is not None:
        stmt = stmt.where(models.Materials.c.is_outlined == is_outlined)
    if tags:
        stmt = stmt.where(models.Materials.c.tags.contains(sorted(tags)))
    if author:
        stmt = stmt.where(models.Materials.c.authors.icontains(author, autoescape=True))
    return stmt


def _title_has_words(stmt: database.AnySelect, title_query: str) -> database.AnySelect:
    for word in title_query.split():
        stmt = stmt.where(models.Materials.c.title.icontains(word, autoescape=True))
    return stmt


def _title_is_similar(stmt: database.AnySelect, title_query: str) -> database.AnySelect:
    similarity = sa.func.word_similarity(title_query, models.Materials.c.title)
    return stmt.where(similarity >= TITLE_SIMILARITY_THRESHOLD)


async def _find_title_match(
    stmt: database.AnySelect,
    title_query: str,
) -> enums.TitleMatch:
    with_words = _title_has_words(stmt, title_query).order_by(None)
    async with database.session() as ses:
        is_found = await ses.scalar(sa.select(with_words.exists()))
    if is_found:
        return enums.TitleMatch.words
    return enums.TitleMatch.similar


def _token_title_match(continue_from: pagination.TokenMap) -> enums.TitleMatch:
    try:
        return enums.TitleMatch(continue_from[_TITLE_MATCH_KEY])
    except (KeyError, ValueError) as e:
        raise database.InvalidNextTokenException(database.INVALID_NEXT_TOKEN_MSG) from e


async def _resolve_title_match(
    stmt: database.AnySelect,
    title_query: str | None,
    request: pagination.PageRequest,
) -> enums.TitleMatch | None:
    """Choose the titles with every word of the query, or the similar ones if none has.

    The first page makes the choice and the token carries it: a material added
    mid-walk must not switch the next pages to the other set of titles.
    """
    if not title_query:
        return None
    if request.continue_from is not None:
        return _token_title_match(request.continue_from)
    return await _find_title_match(stmt, title_query)


def _filter_title(
    stmt: database.AnySelect,
    title_query: str | None,
    title_match: enums.TitleMatch | None,
) -> database.AnySelect:
    if not title_query or title_match is None:
        return stmt
    if title_match is enums.TitleMatch.words:
        return _title_has_words(stmt, title_query)
    return _title_is_similar(stmt, title_query)


def _title_match_token(title_match: enums.TitleMatch | None) -> pagination.TokenMap:
    if title_match is None:
        return {}
    return {_TITLE_MATCH_KEY: title_match.value}


def _get_queue_stmt(
    *,
    material_type: enums.MaterialTypesEnum | None = None,
    tags: set[str] | None = None,
    author: str | None = None,
) -> database.AnySelect:
    stmt = (
        sa.select(models.Materials)
        .where(models.MATERIAL_IS_QUEUED)
        .order_by(models.Materials.c.sort_key)
    )
    return _filter_materials(
        stmt,
        material_type=material_type,
        tags=tags,
        author=author,
    )


def _get_reading_materials_stmt() -> database.AnySelect:
    return (
        sa.select(models.Materials)
        .where(models.MATERIAL_IS_READING)
        .order_by(models.Materials.c.sort_key)
    )


def _get_last_log_dates_stmt(
    material_ids: Collection[UUID],
) -> sa.Select[UUID, dt.date]:
    return (
        sa.select(
            models.ReadingLog.c.material_id,
            sa.func.max(models.ReadingLog.c.date).label("last_date"),
        )
        .where(models.ReadingLog.c.material_id.in_(material_ids))
        .group_by(models.ReadingLog.c.material_id)
    )


def _by_last_log_date(
    materials: Iterable[Material],
    last_log_dates: Mapping[UUID, dt.date],
) -> list[Material]:
    """Sort by the last record, the latest first; the ones without records lead."""
    return sorted(
        materials,
        key=lambda material: last_log_dates.get(material.material_id, dt.date.max),
        reverse=True,
    )


def _get_completed_materials_stmt(
    *,
    material_type: enums.MaterialTypesEnum | None = None,
    is_outlined: bool | None = None,
    tags: set[str] | None = None,
    author: str | None = None,
) -> database.AnySelect:
    stmt = (
        sa.select(models.Materials)
        .where(models.MATERIAL_IS_COMPLETED)
        .order_by(models.Materials.c.completed_at)
    )
    return _filter_materials(
        stmt,
        material_type=material_type,
        is_outlined=is_outlined,
        tags=tags,
        author=author,
    )


def _to_material(row: database.AnyRow) -> Material:
    return Material.model_validate(row, from_attributes=True)


async def get_reading_materials() -> list[Material]:
    logger.info("Getting reading materials")

    stmt = _get_reading_materials_stmt()
    async with database.session() as ses:
        materials = [_to_material(row) for row in (await ses.execute(stmt)).all()]
        material_ids = [material.material_id for material in materials]
        rows = (await ses.execute(_get_last_log_dates_stmt(material_ids))).all()

    last_log_dates = {row.material_id: row.last_date for row in rows}
    reading_materials = _by_last_log_date(materials, last_log_dates)

    logger.info("%s reading materials found", len(reading_materials))
    return reading_materials


async def get_last_material_started() -> UUID | None:
    """Get last started and not completed material."""
    logger.info("Getting the last material started")

    stmt = (
        _get_reading_materials_stmt()
        .order_by(None)
        .order_by(models.Materials.c.started_at.desc())
        .limit(1)
    )

    async with database.session() as ses:
        if material := (await ses.execute(stmt)).first():
            material_id: UUID = material.material_id
            logger.debug("The last material started='%s'", material_id)
            return material_id

    logger.debug("The last material started not found")
    return None


def convert_duration_to_period(duration: dt.timedelta | int) -> str:
    if isinstance(duration, dt.timedelta):
        total_days = duration.days
    else:
        total_days = duration

    period = []
    if years := total_days // 365:
        period.append(f"{years} years")
    if months := total_days % 365 // DAYS_IN_MONTH:
        period.append(f"{months} months")
    if days := total_days % 365 % DAYS_IN_MONTH:
        period.append(f"{days} days")

    return ", ".join(period)


def _get_total_reading_duration(
    *,
    started_at: dt.datetime,
    completed_at: dt.datetime | None,
) -> str:
    completion_date = completed_at or database.utcnow()
    duration = completion_date - started_at + dt.timedelta(days=1)

    return convert_duration_to_period(duration)


def _get_material_statistics(
    *,
    material: Material,
    notes_count: int,
    type_mean: Decimal | None,
    log_stat: logs_statistics.LogStatistics | None,
    today: dt.date,
    rereads_count: int,
) -> MaterialStatistics:
    """Calculate statistics for reading or completed material."""
    if (started_at := material.started_at) is None:
        msg = f"Material id={material.material_id!r} is not started"
        raise ValueError(msg)

    total = duration = lost_time = 0
    if log_stat is not None:
        total = log_stat.total
        duration, lost_time = log_stat.duration, log_stat.lost_time

    mean = pace.daily_pace(pages_read=total, read_days=duration, type_mean=type_mean)
    remaining_pages: int | None = None
    remaining_days: int | None = None
    would_be_completed: dt.date | None = None
    if material.completed_at is None:
        remaining_pages = max(0, material.pages - total)
        remaining_days = pace.days_to_read(remaining_pages, mean)
        if remaining_days is not None:
            would_be_completed = pace.last_day(remaining_days, today=today)

    total_reading_duration = _get_total_reading_duration(
        started_at=started_at,
        completed_at=material.completed_at,
    )

    return MaterialStatistics(
        material=material,
        started_at=started_at,
        completed_at=material.completed_at,
        total_reading_duration=total_reading_duration,
        duration=duration,
        lost_time=lost_time,
        total=total,
        mean=mean,
        notes_count=notes_count,
        remaining_pages=remaining_pages,
        remaining_days=remaining_days,
        would_be_completed=would_be_completed,
        rereads_count=rereads_count,
    )


async def get_completed_page(
    *,
    material_type: enums.MaterialTypesEnum | None = None,
    is_outlined: bool | None = None,
    tags: set[str] | None = None,
    title_query: str | None = None,
    author: str | None = None,
    params: pagination.PageParams,
) -> MaterialsPage[Material]:
    logger.info("Getting the completed materials page")
    request = pagination.page_request(
        params,
        default_order=pagination.Order.DESC,
        material_type=material_type,
        is_outlined=is_outlined,
        tags=tags,
        title_query=title_query,
        author=author,
    )

    scope = _get_completed_materials_stmt(
        material_type=material_type,
        is_outlined=is_outlined,
        tags=tags,
        author=author,
    )
    title_match = await _resolve_title_match(scope, title_query, request)
    page = await pagination.fetch_page(
        _filter_title(scope, title_query, title_match),
        key=pagination.Keyset(
            (
                pagination.datetime_key(models.Materials.c.completed_at),
                pagination.text_key(models.Materials.c.sort_key),
            ),
        ),
        request=request,
        to_item=_to_material,
        token_extras=_title_match_token(title_match),
    )

    return MaterialsPage(
        items=page.items,
        next_token=page.next_token,
        total_count=page.total_count,
        title_match=title_match,
    )


async def get_material_statistics(
    *,
    material_id: UUID,
    today: dt.date,
) -> MaterialStatistics:
    """Statistics of a material being read or completed; a queued one has none."""
    logger.info("Calculating material statistics, id=%s", material_id)
    start = time.perf_counter()

    material = await get_material(material_id=material_id)
    if material.started_at is None:
        msg = f"Material id={material_id!r} is not started"
        logger.info(msg)
        raise database.NotFoundException(msg)

    async with asyncio.TaskGroup() as tg:
        means_task = tg.create_task(get_means())
        notes_count_task = tg.create_task(
            notes_db.get_notes_count(material_id=material_id),
        )
        log_stats_task = tg.create_task(
            logs_statistics.calculate_material_stat(material_id=material_id),
        )
        rereads_task = tg.create_task(list_rereads(material_id=material_id))

    rereads_count = count_completed_rereads(rereads_task.result())
    notes_count = notes_count_task.result()
    type_mean = means_task.result().get(material.material_type)
    log_stat = log_stats_task.result()
    statistics = _get_material_statistics(
        material=material,
        notes_count=notes_count,
        type_mean=type_mean,
        log_stat=log_stat,
        today=today,
        rereads_count=rereads_count,
    )

    exec_time = round(time.perf_counter() - start, 2)
    logger.info("Material statistics calculated for %ss", exec_time)

    return statistics


async def get_reading_page(
    *,
    params: pagination.PageParams,
) -> pagination.Page[Material]:
    logger.info("Getting the reading materials page")

    # Ordered by started_at, not by the last log like `get_reading_materials`: the date
    # of the last log changes while a client walks the pages, started_at never does
    return await pagination.fetch_page(
        sa.select(models.Materials).where(models.MATERIAL_IS_READING),
        key=pagination.Keyset(
            (
                pagination.datetime_key(models.Materials.c.started_at),
                pagination.text_key(models.Materials.c.sort_key),
            ),
        ),
        request=pagination.page_request(params, default_order=pagination.Order.DESC),
        to_item=_to_material,
    )


async def list_reading_remaining() -> list[ReadingRemaining]:
    """Pages read and the days of reading of every material being read."""
    pages_read = sa.func.coalesce(sa.func.sum(models.ReadingLog.c.count), 0)
    read_days = sa.func.count(models.ReadingLog.c.log_id).filter(
        models.ReadingLog.c.count != 0,
    )
    stmt = (
        sa.select(
            models.Materials.c.material_id,
            models.Materials.c.title,
            models.Materials.c.material_type,
            models.Materials.c.pages,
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


def to_progress(
    material: ReadingRemaining,
    *,
    means: enums.MEANS,
) -> ReadingProgress:
    per_day = pace.daily_pace(
        pages_read=material.pages_read,
        read_days=material.read_days,
        type_mean=means.get(material.material_type),
    )
    percent_completed = pace.percent_read(
        pages_read=material.pages_read,
        pages=material.pages,
    )
    remaining_pages = max(0, material.remaining_pages)
    remaining_days = pace.days_to_read(remaining_pages, per_day)

    return ReadingProgress(
        material_id=material.material_id,
        percent_completed=percent_completed,
        remaining_pages=remaining_pages,
        remaining_days=remaining_days,
    )


async def list_reading_progress() -> list[ReadingProgress]:
    async with asyncio.TaskGroup() as tg:
        materials_task = tg.create_task(list_reading_remaining())
        means_task = tg.create_task(get_means())

    means = means_task.result()
    return [to_progress(material, means=means) for material in materials_task.result()]


async def get_material_tags() -> list[str]:
    logger.info("Getting material tags")

    elements = sa.func.jsonb_array_elements_text(models.Materials.c.tags)
    tag = sa.collate(elements, "C").label("tag")
    stmt = sa.select(tag).distinct().order_by(tag)

    async with database.session() as ses:
        tags = list(await ses.scalars(stmt))

    logger.debug("%s tags got", len(tags))
    return tags


async def get_authors() -> list[str]:
    """Every author once: the authors of a material are stored as one joined string."""
    logger.info("Getting material authors")

    stmt = sa.select(models.Materials.c.authors).distinct()

    async with database.session() as ses:
        joined_authors = list(await ses.scalars(stmt))

    names = {
        name.strip()
        for joined in joined_authors
        for name in joined.split(_AUTHORS_SEPARATOR)
    }
    authors = sorted(names - {""}, key=lambda name: (name.casefold(), name))

    logger.info("%s authors got", len(authors))

    return authors


async def get_titles(*, material_ids: Sequence[UUID] | None = None) -> dict[UUID, str]:
    """Titles of the given materials, or of all of them when no ids are given."""
    logger.info("Getting material titles")

    stmt = sa.select(models.Materials.c.material_id, models.Materials.c.title)
    if material_ids is not None:
        stmt = stmt.where(models.Materials.c.material_id.in_(material_ids))

    async with database.session() as ses:
        return {row.material_id: row.title for row in (await ses.execute(stmt)).all()}


async def insert_material(
    *,
    title: str,
    authors: str,
    pages: int,
    material_type: enums.MaterialTypesEnum,
    tags: list[str],
    link: str | None,
) -> UUID:
    logger.debug("Inserting material title=%s", title)

    material_id = models.generate_id()
    added_at = database.utcnow()
    stmt = models.Materials.insert().values(
        {
            "material_id": material_id,
            "added_at": added_at,
            "sort_key": sort_keys.material_sort_key(
                added_at=added_at,
                material_id=material_id,
            ),
            "title": title,
            "authors": authors,
            "pages": pages,
            "tags": tags,
            "link": link,
            "material_type": material_type,
        },
    )
    unique_index = models.UIX_MATERIALS_LINK
    if link is None:
        unique_index = models.UIX_MATERIALS_TYPE_AUTHORS_TITLE
    stmt = stmt.ext(database.OnConflictDoSelect(constraint=unique_index)).returning(
        models.Materials.c.material_id,
    )

    # At REPEATABLE READ a duplicate committed concurrently is a serialization error
    # instead of a conflict.
    async with database.session(
        isolation_level=database.IsolationLevel.READ_COMMITTED,
    ) as ses:
        result = await ses.execute(stmt)
        database.check_inserted_one(result, entity="Material")
        stored_id = result.scalar_one()

    database.check_not_existing(stored_id, new_id=material_id, entity="Material")

    logger.debug("Material inserted, id=%r", material_id)
    return material_id


async def update_material(
    *,
    material_id: UUID,
    title: str,
    authors: str,
    pages: int,
    material_type: enums.MaterialTypesEnum,
    tags: list[str],
    link: str | None,
) -> None:
    logger.debug("Updating material='%s'", material_id)

    values = {
        "title": title,
        "authors": authors,
        "pages": pages,
        "material_type": material_type,
        "tags": tags,
        "link": link,
    }

    stmt = (
        models.Materials.update()
        .values(values)
        .where(models.Materials.c.material_id == material_id)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_updated_one(result, entity="Material", entity_id=material_id)

    logger.debug("Material updated")


async def start_material(
    *,
    material_id: UUID,
    started_at: dt.date | None = None,
) -> None:
    started_at = started_at or database.utcnow().date()
    logger.debug("Starting material_id=%s", material_id)

    stmt = (
        models.Materials.update()
        .values(started_at=database.utc_midnight(started_at))
        .where(models.Materials.c.material_id == material_id)
        .where(models.MATERIAL_IS_QUEUED)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_state_changed(
        result,
        msg=f"Material id={material_id!r} is not in the queue",
    )

    logger.debug("Material started")


async def is_completion_request_valid(
    *,
    material_id: UUID,
    completed_at: dt.date | None = None,
) -> None:
    reading_logs, material = await asyncio.gather(
        logs_db.list_first_reading_records(material_id=material_id),
        get_material(material_id=material_id),
    )
    completed_at = completed_at or database.utc_today()

    if material.started_at is None:
        raise ValueError("Material is not started")
    if material.completed_at is not None:
        raise ValueError("Material is already completed")
    if completed_at > database.utc_today():
        raise ValueError("Completion date must not be in the future")
    if material.started_at.date() > completed_at:
        raise ValueError("Completion date must not be before the start date")
    if not reading_logs:
        raise ValueError("Reading logs not found")
    if sum(log.count for log in reading_logs) != material.pages:
        raise ValueError("Invalid pages count, something is unread")


async def complete_material(
    *,
    material_id: UUID,
    completed_at: dt.date | None = None,
    is_outlined: bool = False,
) -> None:
    logger.debug("Completing material_id=%s, is_outlined=%s", material_id, is_outlined)

    completed_at = completed_at or database.utcnow().date()
    # False must not reset a flag set while the material was being read
    values: dict[str, Any] = {"completed_at": database.utc_midnight(completed_at)}
    if is_outlined:
        values["is_outlined"] = True

    stmt = (
        models.Materials.update()
        .values(values)
        .where(models.Materials.c.material_id == material_id)
        .where(models.MATERIAL_IS_READING)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_state_changed(
        result,
        msg=f"Material id={material_id!r} is not being read",
    )

    logger.debug("Material completed at %s", completed_at)


async def outline_material(*, material_id: UUID) -> None:
    logger.info("Outlining material='%s'", material_id)

    values = {"is_outlined": True}

    stmt = (
        models.Materials.update()
        .values(values)
        .where(models.Materials.c.material_id == material_id)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_updated_one(result, entity="Material", entity_id=material_id)

    logger.info("Material outlined")


async def repeat_material(*, material_id: UUID) -> None:
    logger.debug("Repeating material_id='%s'", material_id)

    values = {"material_id": material_id, "repeated_at": database.utcnow()}
    stmt = models.Repeats.insert().values(values)

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_inserted_one(result, entity="Repeat")

    logger.debug("Material repeated")


async def list_rereads(*, material_id: UUID) -> list[Reread]:
    """Rereads of the material from the first one, the open one included."""
    stmt = (
        sa.select(models.Rereads)
        .where(models.Rereads.c.material_id == material_id)
        # the sort key begins with the start date
        .order_by(models.Rereads.c.sort_key)
    )

    async with database.session() as ses:
        return [
            Reread.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]


def find_open_reread(rereads: Sequence[Reread]) -> Reread | None:
    for reread in rereads:
        if reread.completed_at is None:
            return reread
    return None


def count_completed_rereads(rereads: Sequence[Reread]) -> int:
    return sum(1 for reread in rereads if reread.completed_at is not None)


def get_last_reread_completion(rereads: Sequence[Reread]) -> dt.date | None:
    completion_dates = [
        reread.completed_at for reread in rereads if reread.completed_at is not None
    ]
    return max(completion_dates, default=None)


async def get_open_reread(*, material_id: UUID) -> Reread | None:
    stmt = (
        sa.select(models.Rereads)
        .where(models.Rereads.c.material_id == material_id)
        .where(models.REREAD_IS_OPEN)
    )

    async with database.session() as ses:
        row = (await ses.execute(stmt)).one_or_none()

    if row is None:
        return None
    return Reread.model_validate(row, from_attributes=True)


async def start_reread(*, material_id: UUID, started_at: dt.date) -> UUID:
    """Open a reread; `uix_rereads_open` refuses a second open one of the material."""
    logger.debug("Starting a reread of material_id=%s", material_id)

    reread_id = models.generate_id()
    values = {
        "reread_id": reread_id,
        "material_id": material_id,
        "started_at": started_at,
        "sort_key": sort_keys.reread_sort_key(started_at=started_at, reread_id=reread_id),
    }
    stmt = models.Rereads.insert().values(values)

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_inserted_one(result, entity="Reread")

    logger.debug("Reread started, id=%s", reread_id)
    return reread_id


def complete_reread_stmt(*, reread_id: UUID, completed_at: dt.date | None) -> sa.Update:
    """Set the completion date of the reread if it is open; None keeps it open."""
    return (
        models.Rereads.update()
        .values(completed_at=completed_at)
        .where(models.Rereads.c.reread_id == reread_id)
        .where(models.REREAD_IS_OPEN)
    )


async def complete_reread(*, reread_id: UUID, completed_at: dt.date) -> None:
    logger.debug("Completing reread_id=%s", reread_id)

    stmt = complete_reread_stmt(reread_id=reread_id, completed_at=completed_at)

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_state_changed(result, msg=f"Reread id={reread_id!r} is not open")

    logger.debug("Reread completed at %s", completed_at)


async def delete_open_reread(*, reread_id: UUID) -> None:
    """Delete the reread if it is open and has no records."""
    logger.debug("Deleting open reread_id=%s", reread_id)

    has_records = sa.exists().where(models.ReadingLog.c.reread_id == reread_id)
    stmt = (
        models.Rereads.delete()
        .where(models.Rereads.c.reread_id == reread_id)
        .where(models.REREAD_IS_OPEN)
        .where(~has_records)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_state_changed(
        result,
        msg=f"Reread id={reread_id!r} is not open or has records",
    )

    logger.debug("Reread deleted")


# The last column is the cursor that `pagination.paginate` adds.
type _RereadingRow = Row[UUID, dt.date, UUID, str, str, enums.MaterialTypesEnum, int, str]


def _to_rereading_material(row: _RereadingRow, *, pages_read: int) -> RereadingMaterial:
    percent_read = pace.percent_read(pages_read=pages_read, pages=row.pages)
    return RereadingMaterial(
        reread_id=row.reread_id,
        material_id=row.material_id,
        title=row.title,
        authors=row.authors,
        material_type=row.material_type,
        pages=row.pages,
        started_at=row.started_at,
        pages_read=pages_read,
        percent_read=percent_read,
    )


async def get_rereading_page(
    *,
    params: pagination.PageParams,
) -> pagination.Page[RereadingMaterial]:
    """Materials with an open reread, the last started first."""
    logger.info("Getting the rereading materials page")

    stmt = (
        sa.select(
            models.Rereads.c.reread_id,
            models.Rereads.c.started_at,
            models.Materials.c.material_id,
            models.Materials.c.title,
            models.Materials.c.authors,
            models.Materials.c.material_type,
            models.Materials.c.pages,
        )
        .join(
            models.Materials,
            models.Materials.c.material_id == models.Rereads.c.material_id,
        )
        .where(models.REREAD_IS_OPEN)
    )
    page = await pagination.fetch_page(
        stmt,
        key=pagination.cursor(models.Rereads.c.sort_key),
        # without it a token of the reading materials, bound to the same params, passes
        request=pagination.page_request(
            params,
            default_order=pagination.Order.DESC,
            listing="rereading",
        ),
        to_item=lambda row: row,
    )

    reread_ids = [row.reread_id for row in page.items]
    pages_read = await logs_db.get_rereads_pages_read(reread_ids=reread_ids)
    items = [
        _to_rereading_material(row, pages_read=pages_read.get(row.reread_id, 0))
        for row in page.items
    ]

    return pagination.Page(
        items=items,
        next_token=page.next_token,
        total_count=page.total_count,
    )


async def get_rereading_material_titles() -> dict[UUID, str]:
    """Titles of the materials with an open reread."""
    stmt = (
        sa.select(models.Materials.c.material_id, models.Materials.c.title)
        .join(
            models.Rereads,
            models.Rereads.c.material_id == models.Materials.c.material_id,
        )
        .where(models.REREAD_IS_OPEN)
    )

    async with database.session() as ses:
        return {row.material_id: row.title for row in (await ses.execute(stmt)).all()}


def _to_queue_item(
    material: Material,
    *,
    mean: Decimal | None,
    today: dt.date,
) -> QueueItem:
    item = QueueItem.model_validate(material, from_attributes=True)
    if not mean:
        return item

    per_day = pace.daily_pace(pages_read=0, read_days=0, type_mean=mean)
    days = pace.days_to_read(material.pages, per_day)
    if days is None:
        return item

    duration = max(1, days)
    completion_date = pace.last_day(duration, today=today)
    expectations = {
        "expected_mean": per_day,
        "expected_duration": duration,
        "expected_completion_date": completion_date,
    }
    return item.model_copy(update=expectations)


async def get_queue_page(
    *,
    today: dt.date,
    material_type: enums.MaterialTypesEnum | None = None,
    tags: set[str] | None = None,
    title_query: str | None = None,
    author: str | None = None,
    params: pagination.PageParams,
) -> MaterialsPage[QueueItem]:
    logger.info("Getting the materials queue page")
    request = pagination.page_request(
        params,
        default_order=pagination.Order.DESC,
        material_type=material_type,
        tags=tags,
        title_query=title_query,
        author=author,
    )

    scope = _get_queue_stmt(
        material_type=material_type,
        tags=tags,
        author=author,
    )
    title_match = await _resolve_title_match(scope, title_query, request)
    async with asyncio.TaskGroup() as tg:
        page_task = tg.create_task(
            pagination.fetch_page(
                _filter_title(scope, title_query, title_match),
                key=pagination.cursor(models.Materials.c.sort_key),
                request=request,
                to_item=_to_material,
                token_extras=_title_match_token(title_match),
            ),
        )
        means_task = tg.create_task(get_means())

    page = page_task.result()
    means = means_task.result()
    items = [
        _to_queue_item(material, mean=means.get(material.material_type), today=today)
        for material in page.items
    ]

    return MaterialsPage(
        items=items,
        next_token=page.next_token,
        total_count=page.total_count,
        title_match=title_match,
    )


def _calculate_priority_months(
    priority_days: int | None,
    *,
    repeats_count: int,
) -> float:
    if not priority_days:
        return 0

    priority_limit = repeats_count * REPEAT_PERIOD_DAYS
    if (days := priority_days) < priority_limit:
        return 0
    # priority should decrease having repeats count increased
    return (days - priority_limit) / DAYS_IN_MONTH


def _get_priority_days(priority_days: dt.timedelta | None) -> int:
    return getattr(priority_days, "days", 0)


def _utc_today_param() -> sa.ColumnElement[dt.date]:
    return sa.literal(database.utc_today(), type_=Date)


async def get_repeats_analytics() -> dict[UUID, RepeatAnalytics]:
    logger.debug("Getting repeat analytics")

    last_repeated_at = sa.func.max(models.Repeats.c.repeated_at).label("last_repeated_at")
    repet_or_compl_date = sa.func.coalesce(
        last_repeated_at,
        sa.func.max(models.Materials.c.completed_at),
    )
    priority_days = _utc_today_param() - database.utc_day(repet_or_compl_date)
    stmt = (
        sa.select(
            models.Materials.c.material_id,
            sa.func.count(models.Repeats.c.repeat_id).label("repeats_count"),
            last_repeated_at,
            priority_days.label("priority_days"),
        )
        .join(
            models.Repeats,
            models.Repeats.c.material_id == models.Materials.c.material_id,
            isouter=True,
        )
        .where(models.MATERIAL_IS_STARTED)
        .group_by(models.Materials.c.material_id)
    )

    async with database.session() as ses:
        analytics = {
            row.material_id: RepeatAnalytics.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        }

    logger.debug("%s materials to repeat got", len(analytics))
    return analytics


def _get_repeating_queue_stmt(
    *,
    is_outlined: bool,
) -> tuple[
    sa.Select[
        UUID,
        str,
        int,
        enums.MaterialTypesEnum,
        bool,
        dt.datetime | None,
        dt.datetime | None,
        int,
        int,
        int,
        int,
    ],
    sa.ColumnElement[dt.date],
]:
    """Completed materials to repeat with the date they should be repeated at.

    Ordering by `repeat_at` ASC equals ordering by priority_months DESC.
    """
    repeats = (
        sa.select(
            models.Repeats.c.material_id,
            sa.func.count(models.Repeats.c.repeat_id).label("repeats_count"),
            sa.func.max(models.Repeats.c.repeated_at).label("last_repeated_at"),
        )
        .group_by(models.Repeats.c.material_id)
        .subquery("repeats_stat")
    )
    notes = (
        sa.select(
            models.Notes.c.material_id,
            sa.func.count(models.Notes.c.note_id).label("notes_count"),
        )
        .where(~models.Notes.c.is_deleted)
        .group_by(models.Notes.c.material_id)
        .subquery("notes_stat")
    )
    cards = (
        sa.select(
            models.Cards.c.material_id,
            sa.func.count(models.Cards.c.card_id).label("cards_count"),
        )
        .group_by(models.Cards.c.material_id)
        .subquery("cards_stat")
    )

    repeats_count = sa.func.coalesce(repeats.c.repeats_count, 0)
    notes_count = sa.func.coalesce(notes.c.notes_count, 0)
    last_seen_at = database.utc_day(
        sa.func.coalesce(repeats.c.last_repeated_at, models.Materials.c.completed_at),
    )
    priority_days = _utc_today_param() - last_seen_at
    repeat_at = last_seen_at + REPEAT_PERIOD_DAYS * sa.cast(repeats_count, Integer)

    stmt = (
        sa.select(
            models.Materials.c.material_id,
            models.Materials.c.title,
            models.Materials.c.pages,
            models.Materials.c.material_type,
            models.Materials.c.is_outlined,
            models.Materials.c.completed_at,
            repeats.c.last_repeated_at,
            repeats_count.label("repeats_count"),
            notes_count.label("notes_count"),
            sa.func.coalesce(cards.c.cards_count, 0).label("cards_count"),
            priority_days.label("priority_days"),
        )
        .join(
            repeats,
            repeats.c.material_id == models.Materials.c.material_id,
            isouter=True,
        )
        .join(notes, notes.c.material_id == models.Materials.c.material_id, isouter=True)
        .join(cards, cards.c.material_id == models.Materials.c.material_id, isouter=True)
        .where(models.MATERIAL_IS_COMPLETED)
        # skip materials without notes and notwithstanding outlined
        .where(~(models.Materials.c.is_outlined & (notes_count == 0)))
        # at least a month of priority
        .where(priority_days >= REPEAT_PERIOD_DAYS * (repeats_count + 1))
    )
    if is_outlined:
        stmt = stmt.where(models.Materials.c.is_outlined)

    return stmt, repeat_at


# The last column is the cursor that `pagination.paginate` adds.
type _RepeatingQueueRow = Row[
    UUID,
    str,
    int,
    enums.MaterialTypesEnum,
    bool,
    dt.datetime | None,
    dt.datetime | None,
    int,
    int,
    int,
    int,
    str,
]


def _to_repeating_queue(row: _RepeatingQueueRow) -> RepeatingQueue:
    return RepeatingQueue(
        material_id=row.material_id,
        title=row.title,
        pages=row.pages,
        material_type=row.material_type,
        is_outlined=row.is_outlined,
        completed_at=row.completed_at,
        notes_count=row.notes_count,
        cards_count=row.cards_count,
        repeats_count=row.repeats_count,
        last_repeated_at=row.last_repeated_at,
        priority_days=row.priority_days,
        priority_months=_calculate_priority_months(
            row.priority_days,
            repeats_count=row.repeats_count,
        ),
    )


async def get_repeating_queue_page(
    *,
    is_outlined: bool,
    params: pagination.PageParams,
) -> pagination.Page[RepeatingQueue]:
    logger.debug("Getting repeating queue page")

    request = pagination.page_request(
        params,
        default_order=pagination.Order.ASC,
        is_outlined=is_outlined,
    )

    stmt, repeat_at = _get_repeating_queue_stmt(is_outlined=is_outlined)
    page = await pagination.fetch_page(
        stmt,
        key=pagination.cursor(
            pagination.date_part(repeat_at),
            models.Materials.c.sort_key,
        ),
        request=request,
        to_item=_to_repeating_queue,
    )

    logger.debug("Repeating queue page got, %s materials found", len(page.items))
    return page


async def count_repeating_queue() -> int:
    stmt, _ = _get_repeating_queue_stmt(is_outlined=False)
    count_stmt = sa.select(sa.func.count(1)).select_from(stmt.subquery())

    async with database.session() as ses:
        return await ses.scalar(count_stmt) or 0


async def get_html(link: str, *, http_timeout: int = 5) -> str:
    timeout = aiohttp.ClientTimeout(http_timeout)
    async with (
        aiohttp.ClientSession(timeout=timeout, raise_for_status=True) as ses,
        ses.get(link) as resp,
    ):
        return await resp.text("utf-8")


def _get_text(field: bs4.Tag | bs4.NavigableString | None) -> str:
    if isinstance(field, bs4.Tag):
        return field.get_text(strip=True)
    return ""


class HabrArticle(schemas.CustomBaseModel):
    title: str
    authors: str


def parse_habr(html: str) -> HabrArticle:
    soup = bs4.BeautifulSoup(html, "lxml")

    title = authors = None
    snippet = cast("bs4.Tag", soup.find("div", {"class": "tm-article-presenter__header"}))
    if snippet:
        logger.info("snippet found, parsing")
        title = _get_text(snippet.find("h1", {"class": "tm-title"}))
        authors = _get_text(snippet.find("a", {"class": "tm-user-info__username"}))
    else:
        logger.warning(
            "snippet not found, could not find article title and authors, snippet=%r",
            snippet,
        )

    if not (title and authors):
        raise ValueError("Title or authors not found")

    return HabrArticle(title=title, authors=authors)


_YOUTUBE_ISO_DURATION = re.compile(
    r"^PT(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?$",
)


def _parse_duration(duration: str) -> int:
    stripped = duration.strip()
    if not stripped:
        return 0
    match = _YOUTUBE_ISO_DURATION.fullmatch(stripped)
    if not match:
        msg = f"unsupported duration format: {duration!r}"
        raise ValueError(msg)
    h = int(match.group("h") or 0)
    minutes = int(match.group("m") or 0)
    s = int(match.group("s") or 0)
    total_seconds = h * 3600 + minutes * 60 + s
    return round(total_seconds / 60)


class YoutubeVideo(schemas.CustomBaseModel):
    title: str
    authors: str
    duration: int


async def parse_youtube(video_id: str, *, http_timeout: int = 5) -> YoutubeVideo:
    params = {
        "part": "snippet,contentDetails",
        "id": video_id,
        "key": settings.YOUTUBE_API_KEY.get_secret_value(),
    }

    timeout = aiohttp.ClientTimeout(http_timeout)
    async with (
        aiohttp.ClientSession(timeout=timeout, raise_for_status=True) as ses,
        ses.get(settings.YOUTUBE_API_URL, params=params) as resp,
    ):
        resp_json = await resp.json()

    if not resp_json["items"]:
        raise ValueError("No items found")

    item = resp_json["items"][0]
    title = item["snippet"]["title"]
    authors = item["snippet"]["channelTitle"]
    duration = item["contentDetails"]["duration"]
    parsed_duration = _parse_duration(duration)

    return YoutubeVideo(title=title, authors=authors, duration=parsed_duration)


async def get_read_material_titles() -> dict[UUID, str]:
    """Get titles for materials even been read."""
    logger.debug("Getting read material titles")

    stmt = sa.select(models.Materials.c.material_id, models.Materials.c.title).where(
        models.MATERIAL_IS_STARTED,
    )

    async with database.session() as ses:
        titles = {  # noqa: C416
            material_id: title for material_id, title in (await ses.execute(stmt)).all()
        }

    logger.debug("%s materials titles got", len(titles))
    return titles


async def get_reading_material_titles() -> dict[UUID, str]:
    """Get titles for materials reading now."""
    logger.debug("Getting reading material titles")

    stmt = sa.select(models.Materials.c.material_id, models.Materials.c.title).where(
        models.MATERIAL_IS_READING,
    )

    async with database.session() as ses:
        titles: dict[UUID, str] = dict((await ses.execute(stmt)).all())

    logger.debug("%s reading materials titles got", len(titles))
    return titles


async def list_material_titles_with_cards() -> dict[UUID, str]:
    logger.debug("Getting material titles")

    stmt = (
        sa.select(models.Materials.c.material_id, models.Materials.c.title)
        .select_from(models.Cards)
        .join(
            models.Materials,
            models.Cards.c.material_id == models.Materials.c.material_id,
        )
    )

    async with database.session() as ses:
        titles: dict[UUID, str] = dict((await ses.execute(stmt)).all())

    logger.debug("Titles got")
    return titles
