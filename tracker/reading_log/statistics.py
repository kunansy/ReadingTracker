import asyncio
import datetime as dt
from uuid import UUID

from pydantic import computed_field

from tracker.common import database
from tracker.common.schemas import CustomBaseModel
from tracker.materials.db import _convert_duration_to_period
from tracker.models import enums
from tracker.reading_log import db


class LogStatistics(CustomBaseModel):
    material_id: UUID
    # total spent time including empty days
    total: int
    lost_time: int
    # days the material was being reading
    duration: int
    min_record: database.MinMax | None = None
    max_record: database.MinMax | None = None

    @computed_field
    def mean(self) -> int:
        return round(self.total / (self.duration or 1))


class TrackerStatistics(CustomBaseModel):
    # total tracker statistics
    # TODO: some fields should be computed inside the model
    started_at: dt.date
    finished_at: dt.date
    duration: int
    active_days: int
    mean: float
    median: float
    pages_read: dict[enums.MaterialTypesEnum, int]
    materials_completed: dict[enums.MaterialTypesEnum, int]
    total_materials_completed: int
    max_log_record: database.MinMax | None

    @computed_field
    def duration_period(self) -> str:
        return _convert_duration_to_period(self.duration)

    @computed_field
    def total_pages_read(self) -> int:
        return sum(self.pages_read.values())


async def calculate_materials_stat(material_ids: set[UUID]) -> dict[UUID, LogStatistics]:
    """Get materials statistic from logs.

    Calculating several stats should reduce iteration over logs.data().
    """
    stat: dict[UUID, LogStatistics] = {}

    async for date, info in db.data():
        if (material_id := info.material_id) not in material_ids:
            continue
        if material_id not in stat:
            stat[material_id] = LogStatistics(
                material_id=material_id,
                total=0,
                lost_time=0,
                duration=0,
            )
        count = info.count
        row = stat[material_id]

        row.duration += count != 0
        row.lost_time += count == 0
        row.total += count
        if not (min_r := row.min_record) or min_r.count > count != 0:
            row.min_record = database.MinMax(
                log_id=info.log_id,  # type: ignore[arg-type]
                material_id=material_id,
                date=date,
                count=count,
            )
        if not (max_r := row.max_record) or max_r.count < count:
            row.max_record = database.MinMax(
                log_id=info.log_id,  # type: ignore[arg-type]
                material_id=material_id,
                date=date,
                count=count,
            )

    return stat


def _calc_log_duration(started_at: dt.date, finished_at: dt.date) -> int:
    return (finished_at - started_at).days + 1


def _tracker_mean(means: enums.MEANS) -> float:
    # to avoid changing source dict we should
    # escape the ignored material type
    total = float(
        sum(
            count
            for material_type, count in means.items()
            if material_type != enums.MaterialTypesEnum.course
        ),
    )
    count = sum(
        1 for material_type in means if material_type != enums.MaterialTypesEnum.course
    )

    try:
        return round(total / count, 2)
    except ZeroDivisionError:
        return 0.0


async def get_tracker_statistics() -> TrackerStatistics | None:
    """Statistics of the whole reading log, None while the log is empty."""
    async with asyncio.TaskGroup() as tg:
        log_task = tg.create_task(db.get_log_totals())
        by_type_task = tg.create_task(db.get_type_totals())
        completed_task = tg.create_task(db.get_completed_counts())
        max_record_task = tg.create_task(db.get_max_record())

    if not (log := log_task.result()):
        return None

    means: enums.MEANS = {}
    pages_read = {}
    for material_type, totals in by_type_task.result().items():
        means[material_type] = totals.mean_per_day
        pages_read[material_type] = totals.pages
    materials_completed = completed_task.result()
    duration = _calc_log_duration(log.started_at, log.finished_at)
    mean = _tracker_mean(means)
    median = round(log.median, 2)
    total_materials_completed = sum(materials_completed.values())

    return TrackerStatistics(
        started_at=log.started_at,
        finished_at=log.finished_at,
        duration=duration,
        active_days=log.active_days,
        mean=mean,
        median=median,
        pages_read=pages_read,
        total_materials_completed=total_materials_completed,
        materials_completed=materials_completed,
        max_log_record=max_record_task.result(),
    )
