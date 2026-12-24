"""K3 web API for flashcards. Thin: auth → Caller → bus command (scoped by user in the handlers)."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.bootstrap import get_bus
from app.bus import Caller, Forbidden
from app.features.recall import commands as c
from src.core import services
from src.core.auth import require_api_user

router = APIRouter(prefix="/api", tags=["recall"])


def current_caller(user: dict = Depends(require_api_user)) -> Caller:
    row = services.users.get(user["username"])
    if not row or row.get("deleted"):
        raise HTTPException(status_code=401, detail="unauthorized")
    return Caller(row["id"], row.get("role") or "member")


async def _send(cmd, me: Caller):
    try:
        return await get_bus().dispatch(cmd, me)
    except Forbidden:
        raise HTTPException(status_code=403, detail="Not available in the demo.")


class GenerateIn(BaseModel):
    max_cards: int = 5


class EditIn(BaseModel):
    question: Optional[str] = None
    answer: Optional[str] = None


class GradeIn(BaseModel):
    grade: Literal["again", "hard", "good", "easy"]


@router.post("/notes/{note_id}/cards", response_model=list[c.CardOut], status_code=201)
async def generate(note_id: int, data: GenerateIn = GenerateIn(), me: Caller = Depends(current_caller)):
    return await _send(c.GenerateCards(note_id=note_id, max_cards=data.max_cards), me)


@router.get("/cards", response_model=list[c.CardOut])
async def list_cards(status: Optional[Literal["draft", "active", "suspended"]] = None,
                     me: Caller = Depends(current_caller)):
    return await _send(c.ListCards(status=status), me)


@router.post("/cards/{card_id}/approve", response_model=c.CardOut)
async def approve(card_id: int, data: EditIn = EditIn(), me: Caller = Depends(current_caller)):
    return await _send(c.ApproveCard(card_id=card_id, question=data.question, answer=data.answer), me)


@router.post("/cards/{card_id}/suspend", response_model=c.CardOut)
async def suspend(card_id: int, me: Caller = Depends(current_caller)):
    return await _send(c.SuspendCard(card_id=card_id), me)


@router.post("/cards/{card_id}/grade", response_model=c.CardOut)
async def grade(card_id: int, data: GradeIn, me: Caller = Depends(current_caller)):
    return await _send(c.GradeCard(card_id=card_id, grade=data.grade), me)
