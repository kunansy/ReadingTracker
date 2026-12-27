from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from tracker.cards import db, schemas
from tracker.materials import db as materials_db
from tracker.notes import db as notes_db


router = APIRouter(prefix="/cards", tags=["cards-api"])


@router.get("/")
async def list_cards(
    params: Annotated[schemas.ListCardsParams, Query()],
) -> schemas.ListCardsResponse:
    page = await db.get_cards_page(
        material_id=params.material_id,
        note_id=params.note_id,
        params=params,
    )
    return schemas.ListCardsResponse.model_validate(page, from_attributes=True)


@router.post("/", status_code=201)
async def create_card(card: schemas.CreateCardRequest) -> schemas.CreateCardResponse:
    await materials_db.get_material(material_id=card.material_id)
    note = await notes_db.get_note(note_id=card.note_id)
    if note.material_id != card.material_id:
        raise HTTPException(status_code=400, detail="Note belongs to another material")

    card_id = await db.add_card(
        material_id=card.material_id,
        note_id=card.note_id,
        question=card.question,
        answer=card.answer,
    )

    return schemas.CreateCardResponse(card_id=card_id)


@router.get("/notes-with-cards")
async def list_notes_with_cards(
    material_id: UUID | None = None,
) -> schemas.ListNotesWithCardsResponse:
    note_ids = await db.get_notes_with_cards(material_id=material_id)
    items = sorted(note_ids)

    return schemas.ListNotesWithCardsResponse(items=items)
