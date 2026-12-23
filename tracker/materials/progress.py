"""How far the materials being read are."""

import asyncio
from uuid import UUID

from tracker.common.schemas import CustomBaseModel
from tracker.materials import db, pace
from tracker.models import enums


class ReadingProgress(CustomBaseModel):
    material_id: UUID
    percent_completed: float
    remaining_pages: int
    # None when the pace is zero
    remaining_days: int | None


def _percent_completed(material: db.ReadingRemaining) -> float:
    pages = material.remaining_pages + material.pages_read
    if pages == 0:
        return 0.0
    return round(material.pages_read / pages * 100, 2)


def _to_progress(
    material: db.ReadingRemaining,
    *,
    means: enums.MEANS,
) -> ReadingProgress:
    per_day = pace.daily_pace(
        pages_read=material.pages_read,
        read_days=material.read_days,
        type_mean=means.get(material.material_type),
    )
    percent_completed = _percent_completed(material)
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
        materials_task = tg.create_task(db.list_reading_remaining())
        means_task = tg.create_task(db.get_means())

    means = means_task.result()
    return [_to_progress(material, means=means) for material in materials_task.result()]
