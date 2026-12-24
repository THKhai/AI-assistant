"""Planner commands (S3). Handlers bridge to the legacy session code in src/bot/router.py
until the planner rewrite (S5) replaces it. They are sync and run off the event loop via the bus.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time
from typing import Literal

from app.bus import Command, Context
from app.features.goals import tools as goal_tools
from src.bot import router as legacy

TASKS_SYSTEM = (
    "You read a daily planning chat between a coach and a user. List the tasks the user agreed to do TODAY. "
    'Reply with JSON only: [{"title": "...", "minutes": 30, "start": "HH:MM"}]. '
    '"start" is null when no time was agreed. Keep titles short, in the user\'s language. Nothing agreed: [].'
)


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


def parse_tasks(text: str, max_tasks: int = 12) -> list[tuple[str, int, time | None]]:
    """LLM text → [(title, minutes, start)]. Tolerates prose around the JSON; drops bad items."""
    m = re.search(r"\[.*\]", text, re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title", "")).strip()[:200]
        try:
            minutes = int(it.get("minutes") or 30)
        except (TypeError, ValueError):
            minutes = 30
        start = None
        if isinstance(it.get("start"), str) and re.fullmatch(r"\d{1,2}:\d{2}", it["start"].strip()):
            h, mi = map(int, it["start"].strip().split(":"))
            start = time(h, mi) if h < 24 and mi < 60 else None
        if title:
            out.append((title, min(max(minutes, 5), 8 * 60), start))
    return out[:max_tasks]


def save_daily_tasks(user_id: int, session, llm_port) -> str:
    """End of a daily planning chat (Telegram /done or web "/done"): LLM lists today's tasks → goal_tasks."""
    if not session or session.session_type != "daily" or len(session.history) < 2:
        return "Session ended. Use a command to start a new one."
    chat = "\n".join(f"{t['role']}: {t['content']}" for t in session.history)[-12000:]
    text = llm_port(None)([("system", TASKS_SYSTEM), ("user", chat)])     # calls DeepSeek: slow
    now = datetime.now()                       # local time, like the briefing's "today"
    saved = []
    for title, minutes, start in parse_tasks(text):
        at = datetime.combine(now.date(), start) if start else now
        goal_tools.create_task(user_id, goal_tools.CreateTaskIn(title=title, est_minutes=minutes, start_at=at))
        saved.append(f"• {start.strftime('%H:%M') + ' ' if start else ''}{title} ({minutes} min)")
    if not saved:
        return "Session ended. No task for today was found in this chat."
    return "Saved for today (see Goals & pace on the web):\n" + "\n".join(saved)


def end(cmd: EndPlanner, ctx: Context) -> str:
    session = legacy._active_sessions.get(ctx.user.id)
    legacy.end_session(ctx.user.id)
    return save_daily_tasks(ctx.user.id, session, ctx.ports["llm"])


HANDLERS = {StartPlanner: start, PlannerReply: reply, PlannerStatus: status, EndPlanner: end}
