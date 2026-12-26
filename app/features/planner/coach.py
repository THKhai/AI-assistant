"""Planner v2 coach: a short planning chat per level that ends in saved, structured plans.

    monthly → 3–5 outcomes for the month   (plan_items level=month)
    weekly  → focus items for the week     (plan_items level=week)
    daily   → today's tasks with times     (goal_tasks → web board, reminders)
    evening → marks today's tasks done, moves the rest / new ones to tomorrow

The chat itself is free text. Structure comes once, at the end (`finish`, i.e. /done): the LLM reads the
transcript and returns JSON, which `parse_*` validates before anything is written.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, time, timedelta
from typing import Callable, Literal

from app.features.goals import tools as goal_tools
from app.features.planner import board
from src.core import services
from src.core.logger import get_logger

log = get_logger("planner")
Kind = Literal["daily", "evening", "weekly", "monthly"]
LLM = Callable[[int | None], Callable[[list[tuple[str, str]]], str]]   # app.ports.llm.deepseek

COACH = (
    "You are Thurday, the user's personal assistant, acting as their planning coach. Be concise, practical and warm. "
    "Ask one focused question at a time. Reply in the user's language. Use *bold* sparingly. "
    "Help the user turn intentions into a few concrete items. When the plan looks settled, say so in one line "
    "and remind them to send /done to save it."
)

EXTRACT = {
    "monthly": ("List the outcomes the user wants this month. "
                'JSON only: {"items": ["..."]}. 3–6 short titles in the user\'s language. Nothing agreed: {"items": []}.'),
    "weekly": ("List the focus items the user agreed for this week. "
               'JSON only: {"items": ["..."]}. Short titles in the user\'s language. Nothing agreed: {"items": []}.'),
    "daily": ("List the tasks the user agreed to do TODAY. "
              'JSON only: {"tasks": [{"title": "...", "minutes": 30, "start": "HH:MM"}]}. '
              '"start" is null when no time was agreed. Short titles in the user\'s language. Nothing agreed: {"tasks": []}.'),
    "evening": ("From this evening check-in: which of today's tasks did the user finish, and what moves to tomorrow? "
                'JSON only: {"done": ["exact task title"], "tomorrow": [{"title": "...", "minutes": 30, "start": "HH:MM"}]}. '
                'Use the exact titles from the list for "done". "start" may be null.'),
}


# ── parsing (pure, tested) ──

def _json_obj(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}
    return d if isinstance(d, dict) else {}


def _clock(v) -> time | None:
    if isinstance(v, str) and re.fullmatch(r"\d{1,2}:\d{2}", v.strip()):
        h, m = map(int, v.strip().split(":"))
        if h < 24 and m < 60:
            return time(h, m)
    return None


def _tasks(items, limit: int = 12) -> list[tuple[str, int, time | None]]:
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title", "")).strip()[:200]
        try:
            minutes = int(it.get("minutes") or 30)
        except (TypeError, ValueError):
            minutes = 30
        if title:
            out.append((title, min(max(minutes, 5), 8 * 60), _clock(it.get("start"))))
    return out[:limit]


def parse_items(text: str, limit: int = 8) -> list[str]:
    items = _json_obj(text).get("items")
    return [str(i).strip()[:200] for i in (items if isinstance(items, list) else []) if str(i).strip()][:limit]


def parse_tasks(text: str) -> list[tuple[str, int, time | None]]:
    return _tasks(_json_obj(text).get("tasks"))


def parse_evening(text: str) -> tuple[list[str], list[tuple[str, int, time | None]]]:
    d = _json_obj(text)
    done = [str(t).strip() for t in d.get("done", []) if str(t).strip()] if isinstance(d.get("done"), list) else []
    return done, _tasks(d.get("tomorrow"))


# ── session ──

class Coach:
    def __init__(self, user_id: int, kind: Kind, llm: LLM, today: date | None = None):
        self.user_id, self.kind, self.llm = user_id, kind, llm
        self.today = today or date.today()
        self.session_id = str(uuid.uuid4())
        self.history: list[dict] = []
        self.turn = 0

    def _save_turn(self, role: str, content: str) -> None:
        self.turn += 1
        self.history.append({"role": role, "content": content})
        try:
            services.conversations.save_turn(self.session_id, "planner", self.kind, self.turn, role, content)
        except Exception:                      # the transcript log is nice to have, never worth failing a chat for
            log.exception("planner turn not logged")

    def _context(self) -> str:
        o = board.overview(self.user_id, self.today)
        bullets = lambda items, key="title": "\n".join(f"• {i[key]}" for i in items)  # noqa: E731
        open_week = [i for i in o["week"]["items"] if i["status"] == "open"]
        parts = []
        if self.kind in ("weekly", "monthly") and o["month"]["items"]:
            parts.append(f"This month ({o['month']['period']}):\n" + bullets(o["month"]["items"]))
        if self.kind == "weekly" and o["week"]["items"]:
            parts.append(f"Already on this week's list:\n" + bullets(o["week"]["items"]))
        if self.kind == "daily" and open_week:
            parts.append("Open this week:\n" + bullets(open_week))
        if self.kind in ("daily", "evening") and o["today"]["tasks"]:
            parts.append("Today:\n" + "\n".join(
                f"{'✅' if t['status'] == 'done' else '•'} {t['title']} ({t['est_minutes']} min)" for t in o["today"]["tasks"]))
        return "\n\n".join(parts)

    def start(self) -> str:
        day = self.today.strftime("%A, %d %B")
        opener = {
            "monthly": f"*Month plan — {board.month_key(self.today)}*\n\nWhat 3–5 outcomes would make this month a good one?",
            "weekly": f"*Week plan — {board.week_key(self.today)}*\n\nWhat must be true by Sunday? List the few things that matter most.",
            "daily": f"*Plan for {day}*\n\nWhat are the 2–3 things you want done today, and roughly when?",
            "evening": "*Evening check-in*\n\nWhat got done today, and what moves to tomorrow?",
        }[self.kind]
        ctx = self._context()
        msg = (ctx + "\n\n" if ctx else "") + opener + "\n\n_Send /done when the plan is set and I will save it._"
        self._save_turn("assistant", msg)
        return msg

    def reply(self, text: str) -> str:
        self._save_turn("user", text)
        messages = [("system", COACH)] + [(t["role"], t["content"]) for t in self.history]
        answer = self.llm(None)(messages)                              # calls DeepSeek: slow
        self._save_turn("assistant", answer)
        return answer

    def finish(self) -> dict:
        """Read the chat once more and save the plan. Returns {"message", "saved"}; nothing saved without user input."""
        if not any(t["role"] == "user" for t in self.history):
            return {"message": "Session ended. Nothing to save yet.", "saved": 0}
        chat = "\n".join(f"{t['role']}: {t['content']}" for t in self.history)[-12000:]
        text = self.llm(None)([("system", EXTRACT[self.kind]), ("user", chat)])   # calls DeepSeek: slow
        return getattr(self, f"_save_{self.kind}")(text)

    def _save_monthly(self, text: str) -> dict:
        added = board.add_items(self.user_id, "month", board.month_key(self.today), parse_items(text))
        return _saved("this month", [i["title"] for i in added])

    def _save_weekly(self, text: str) -> dict:
        added = board.add_items(self.user_id, "week", board.week_key(self.today), parse_items(text))
        return _saved("this week", [i["title"] for i in added])

    def _create(self, tasks, day: date, movable: dict[str, dict] | None = None) -> list[str]:
        """Put tasks on `day`. A title already on that day is skipped (a second /done adds nothing);
        a title in `movable` (today's unfinished tasks) is moved there instead of copied."""
        now = datetime.now()
        taken = {t["title"].casefold() for t in board.tasks_on(self.user_id, day)}
        movable = movable or {}
        lines = []
        for title, minutes, start in tasks:
            key = title.casefold()
            if key in taken:
                continue
            taken.add(key)
            at = datetime.combine(day, start) if start else (now if day == now.date() else datetime.combine(day, time(9, 0)))
            if key in movable:
                goal_tools.reschedule_task(self.user_id, movable.pop(key)["id"], at, minutes)
            else:
                goal_tools.create_task(self.user_id, goal_tools.CreateTaskIn(title=title, est_minutes=minutes, start_at=at))
            lines.append(f"{start.strftime('%H:%M') + ' ' if start else ''}{title} ({minutes} min)")
        return lines

    def _save_daily(self, text: str) -> dict:
        return _saved("today", self._create(parse_tasks(text), self.today))

    def _save_evening(self, text: str) -> dict:
        done_titles, tomorrow = parse_evening(text)
        wanted = {t.casefold() for t in done_titles}
        marked = []
        for t in board.tasks_on(self.user_id, self.today):
            if t["status"] != "done" and t["title"].casefold() in wanted:
                goal_tools.mark_done(self.user_id, t["id"])
                marked.append(t["title"])
        unfinished = {t["title"].casefold(): t for t in board.tasks_on(self.user_id, self.today) if t["status"] == "pending"}
        moved = self._create(tomorrow, self.today + timedelta(days=1), movable=unfinished)
        lines = [f"✅ {t}" for t in marked] + [f"→ tomorrow: {t}" for t in moved]
        if not lines:
            return {"message": "Check-in saved. Nothing changed on the board.", "saved": 0}
        return {"message": "Updated your board:\n" + "\n".join(f"• {line}" for line in lines), "saved": len(lines)}


def _saved(where: str, titles: list[str]) -> dict:
    if not titles:
        return {"message": f"Session ended. Nothing new to save for {where}.", "saved": 0}
    return {"message": f"Saved for {where}:\n" + "\n".join(f"• {t}" for t in titles), "saved": len(titles)}
