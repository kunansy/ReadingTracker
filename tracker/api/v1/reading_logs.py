import datetime as dt
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from tracker.common.pagination import PageParams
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


@router.post("/", status_code=201, response_model=schemas.CreateReadingLogsResponse)
async def create_log_record(log: schemas.CreateReadingLogsRequest):
    try:
        await db.check_record_correct(
            material_id=log.material_id,
            date=log.date,
            count=log.count,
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
