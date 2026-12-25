import asyncio
import datetime as dt
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from tracker.common import database
from tracker.common.pagination import PageParams
from tracker.materials import (
    db as materials_db,
    rereads,
)
from tracker.reading_log import db, schemas


router = APIRouter(prefix="/reading_logs", tags=["reading-logs-api"])


@router.get("/", response_model=schemas.ListReadingLogsResponse)
async def list_reading_logs(
    params: Annotated[PageParams, Depends()],
    material_id: UUID | None = None,
    from_date: Annotated[
        dt.date | None,
        Query(description="First day, inclusive"),
    ] = None,
    to_date: Annotated[dt.date | None, Query(description="Last day, inclusive")] = None,
):
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=400, detail="from_date is after to_date")

    page = await db.list_log_records_page(
        material_id=material_id,
        from_date=from_date,
        to_date=to_date,
        params=params,
    )
    return {
        "items": page.items,
        "next_token": page.next_token,
        "total_count": page.total_count,
    }


async def _create_reread_record(
    log: schemas.CreateReadingLogsRequest,
    *,
    reread: materials_db.Reread,
    today: dt.date,
) -> UUID:
    material, records, has_record_on_date = await asyncio.gather(
        materials_db.get_material(material_id=log.material_id),
        db.list_reread_records(reread_id=reread.reread_id),
        db.has_record(material_id=log.material_id, date=log.date),
    )
    pages = material.pages
    pages_read = sum(record.count for record in records)
    try:
        rereads.check_record(
            reread_started_at=reread.started_at,
            has_record_on_date=has_record_on_date,
            pages=pages,
            pages_read=pages_read,
            date=log.date,
            count=log.count,
            today=today,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None

    reread_completed_at = None
    if rereads.is_read_to_the_end(pages=pages, pages_read=pages_read + log.count):
        record_dates = [log.date, *(record.date for record in records)]
        reread_completed_at = max(record_dates)

    try:
        return await db.insert_reread_record(
            reread_id=reread.reread_id,
            material_id=log.material_id,
            date=log.date,
            count=log.count,
            reread_completed_at=reread_completed_at,
        )
    except database.AlreadyExistsException:
        # a record logged since the check above: `uix_reading_log` refused this one
        raise HTTPException(
            status_code=409,
            detail=f"Material already has a record on {log.date}",
        ) from None


@router.post(
    "/",
    status_code=201,
    response_model=schemas.CreateReadingLogsResponse,
    description=(
        "Log a material being read, or the open reread of a completed one; "
        "the record that reads the reread to the end completes it"
    ),
)
async def create_log_record(
    log: schemas.CreateReadingLogsRequest,
    today: Annotated[dt.date, Depends(database.utc_today)],
):
    reread = await materials_db.get_open_reread(material_id=log.material_id)
    if reread is not None:
        log_id = await _create_reread_record(log, reread=reread, today=today)
        return {"log_id": log_id}

    try:
        await db.check_record_correct(
            material_id=log.material_id,
            date=log.date,
            count=log.count,
            today=today,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None

    log_id = await db.insert_log_record(
        material_id=log.material_id,
        date=log.date,
        count=log.count,
    )

    return {"log_id": log_id}


@router.get("/material-reading-now", response_model=schemas.GetMaterialReadingNowResponse)
async def get_material_reading_now():
    return {"material_id": await db.get_material_reading_now()}
