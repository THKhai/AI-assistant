"""Planner commands. One planning chat per user, shared by Telegram and the web: start on the phone,
finish on the desk. Sessions live in RAM (a restart drops an unfinished chat; saved plans are in the DB).
Handlers are sync and run off the event loop via the bus.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.bus import Command, Context
from app.features.planner import board
from app.features.planner.coach import Coach

# shortcut: in-memory sessions, one process only; move to the DB if the app ever runs more than one worker.
_sessions: dict[int, Coach] = {}


class StartPlanner(Command):
    kind: Literal["daily", "evening", "weekly", "monthly"]


class PlannerReply(Command):
    text: str = Field(max_length=4000)


class PlannerStatus(Command):
    pass


class EndPlanner(Command):
    pass


class PlannerOverview(Command):
    pass


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]   # "   " → 422


class AddPlanItem(Command):
    level: Literal["month", "week"]
    title: Title


class SetPlanItem(Command):
    item_id: int
    status: Literal["open", "done", "dropped"]


class DeletePlanItem(Command):
    item_id: int


def start(cmd: StartPlanner, ctx: Context) -> dict:
    coach = Coach(ctx.user.id, cmd.kind, ctx.ports["llm"])
    _sessions[ctx.user.id] = coach
    return {"kind": coach.kind, "message": coach.start()}


def reply(cmd: PlannerReply, ctx: Context) -> dict:
    coach = _sessions.get(ctx.user.id)
    if coach is None:
        return {"kind": None, "message": (
            "No planning chat is open. Start one:\n/daily — plan today\n/evening — check in\n"
            "/weekly — plan the week\n/monthly — plan the month\n/status — the board")}
    if cmd.text.strip().lower() in ("/done", "done"):
        return end(EndPlanner(), ctx)
    return {"kind": coach.kind, "message": coach.reply(cmd.text)}


def end(cmd: EndPlanner, ctx: Context) -> dict:
    coach = _sessions.pop(ctx.user.id, None)
    if coach is None:
        return {"kind": None, "message": "No planning chat is open.", "saved": 0}
    return {"kind": coach.kind, **coach.finish()}


def status(cmd: PlannerStatus, ctx: Context) -> str:
    return board.status_text(ctx.user.id)


def overview(cmd: PlannerOverview, ctx: Context) -> dict:
    o = board.overview(ctx.user.id)
    coach = _sessions.get(ctx.user.id)
    o["session"] = {"kind": coach.kind, "history": coach.history} if coach else None
    return o


def add_item(cmd: AddPlanItem, ctx: Context) -> dict:
    added = board.add_items(ctx.user.id, cmd.level, board.period_of(cmd.level, board.date.today()), [cmd.title])
    return added[0] if added else {"duplicate": True}


def set_item(cmd: SetPlanItem, ctx: Context) -> dict:
    return board.set_status(ctx.user.id, cmd.item_id, cmd.status)


def delete_item(cmd: DeletePlanItem, ctx: Context) -> dict:
    board.delete_item(ctx.user.id, cmd.item_id)
    return {"ok": True}


HANDLERS = {StartPlanner: start, PlannerReply: reply, PlannerStatus: status, EndPlanner: end,
            PlannerOverview: overview, AddPlanItem: add_item, SetPlanItem: set_item, DeletePlanItem: delete_item}
