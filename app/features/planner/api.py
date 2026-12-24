"""Planner v2 web API. Thin: auth → Caller → bus command (all data scoped by user in the handlers)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.features.planner import board
from app.features.planner import commands as c
from app.features.planner.commands import Title
from app.features.recall.api import _send, current_caller
from app.bus import Caller

router = APIRouter(prefix="/api/planner", tags=["planner"])


class StartIn(BaseModel):
    kind: Literal["daily", "evening", "weekly", "monthly"]


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ItemIn(BaseModel):
    level: Literal["month", "week"]
    title: Title


class StatusIn(BaseModel):
    status: Literal["open", "done", "dropped"]


@router.get("/overview")
async def overview(me: Caller = Depends(current_caller)):
    return await _send(c.PlannerOverview(), me)


@router.get("/status")
async def status(me: Caller = Depends(current_caller)):
    return {"message": await _send(c.PlannerStatus(), me)}


@router.post("/start")
async def start(body: StartIn, me: Caller = Depends(current_caller)):
    return await _send(c.StartPlanner(kind=body.kind), me)


@router.post("/reply")
async def reply(body: ReplyIn, me: Caller = Depends(current_caller)):
    return await _send(c.PlannerReply(text=body.text), me)


@router.post("/done")
async def done(me: Caller = Depends(current_caller)):
    return await _send(c.EndPlanner(), me)


@router.post("/items")
async def add_item(body: ItemIn, me: Caller = Depends(current_caller)):
    return await _send(c.AddPlanItem(level=body.level, title=body.title), me)


@router.post("/items/{item_id}/status")
async def set_item(item_id: int, body: StatusIn, me: Caller = Depends(current_caller)):
    try:
        return await _send(c.SetPlanItem(item_id=item_id, status=body.status), me)
    except board.NotFound:
        raise HTTPException(status_code=404, detail="Item not found")


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, me: Caller = Depends(current_caller)):
    try:
        return await _send(c.DeletePlanItem(item_id=item_id), me)
    except board.NotFound:
        raise HTTPException(status_code=404, detail="Item not found")
