"""Planner commands (S3). Handlers bridge to the legacy session code in src/bot/router.py
until the planner rewrite (S5) replaces it. They are sync and run off the event loop via the bus.
"""
from __future__ import annotations

from typing import Literal

from app.bus import Command, Context
from src.bot import router as legacy


class StartPlanner(Command):
    kind: Literal["daily", "evening", "weekly", "monthly"]


class PlannerReply(Command):
    text: str


class PlannerStatus(Command):
    pass


class EndPlanner(Command):
    pass


def start(cmd: StartPlanner, ctx: Context) -> str:
    return legacy.start_planner_session(ctx.user.id, cmd.kind)       # calls DeepSeek: slow


def reply(cmd: PlannerReply, ctx: Context) -> str:
    return legacy.handle_message(ctx.user.id, cmd.text)              # calls DeepSeek: slow


def status(cmd: PlannerStatus, ctx: Context) -> str:
    return legacy.handle_status()


def end(cmd: EndPlanner, ctx: Context) -> str:
    legacy.end_session(ctx.user.id)
    return "Session ended. Use a command to start a new one."


HANDLERS = {StartPlanner: start, PlannerReply: reply, PlannerStatus: status, EndPlanner: end}
