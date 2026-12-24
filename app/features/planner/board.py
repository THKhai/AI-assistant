"""Planner v2 board: month outcomes + week focus (plan_items) and the day (goal_tasks), per user.

One read model, `overview()`, feeds the web workspace, the Telegram /status text and the coach's
opening lines, so all three always tell the same story.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from sqlmodel import Session, select

from app.features.goals import tools as goal_tools
from src.core.db import _to_dict, get_engine
from src.core.models import PlanItem

Level = Literal["month", "week"]
Status = Literal["open", "done", "dropped"]


class NotFound(Exception):
    pass


def month_key(d: date) -> str:
    return d.strftime("%Y-%m")


def week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def period_of(level: Level, d: date) -> str:
    return month_key(d) if level == "month" else week_key(d)


def list_items(user_id: int, level: Level, period: str) -> list[dict]:
    with Session(get_engine()) as s:
        rows = s.exec(select(PlanItem).where(
            PlanItem.user_id == user_id, PlanItem.level == level, PlanItem.period == period,
            PlanItem.deleted == 0).order_by(PlanItem.position, PlanItem.id)).all()
        return [_to_dict(r) for r in rows]


def add_items(user_id: int, level: Level, period: str, titles: list[str]) -> list[dict]:
    """Append items; a title already in this period (case-insensitive) is skipped, so a re-run /done adds nothing twice."""
    existing = {i["title"].casefold() for i in list_items(user_id, level, period)}
    added = []
    with Session(get_engine()) as s:
        pos = len(existing)
        for t in titles:
            t = t.strip()[:200]
            if not t or t.casefold() in existing:
                continue
            existing.add(t.casefold())
            row = PlanItem(user_id=user_id, level=level, period=period, title=t, position=pos)
            pos += 1
            s.add(row)
            s.commit()
            s.refresh(row)
            added.append(_to_dict(row))
    return added


def set_status(user_id: int, item_id: int, status: Status) -> dict:
    with Session(get_engine()) as s:
        row = s.get(PlanItem, item_id)
        if not row or row.user_id != user_id or row.deleted:
            raise NotFound(item_id)
        row.status = status
        row.updated_at = datetime.utcnow()
        s.add(row)
        s.commit()
        s.refresh(row)
        return _to_dict(row)


def delete_item(user_id: int, item_id: int) -> None:
    with Session(get_engine()) as s:
        row = s.get(PlanItem, item_id)
        if not row or row.user_id != user_id or row.deleted:
            raise NotFound(item_id)
        row.deleted = 1
        row.updated_at = datetime.utcnow()
        s.add(row)
        s.commit()


def tasks_on(user_id: int, day: date) -> list[dict]:
    """goal_tasks planned for `day` (by start_at), plus anything still running."""
    out = []
    for t in goal_tools.list_tasks(user_id):
        on_day = t.start_at is not None and t.start_at.date() == day
        if on_day or t.status == "running":
            out.append(t.model_dump(mode="json"))
    return out


def overview(user_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    briefing = goal_tools.get_briefing(user_id, today)
    return {
        "date": today.isoformat(),
        "month": {"period": month_key(today), "items": list_items(user_id, "month", month_key(today))},
        "week": {"period": week_key(today), "items": list_items(user_id, "week", week_key(today))},
        "today": {"tasks": tasks_on(user_id, today)},
        "tomorrow": {"tasks": tasks_on(user_id, today + timedelta(days=1))},
        "goals": [g.model_dump(mode="json") for g in briefing.goals],
    }


def status_text(user_id: int, today: date | None = None) -> str:
    """Plain summary for Telegram /status and the web Status page."""
    o = overview(user_id, today)

    def block(title: str, items: list[dict], done_key: str = "status") -> list[str]:
        if not items:
            return []
        done = sum(1 for i in items if i[done_key] == "done")
        lines = [f"*{title}* ({done}/{len(items)} done)"]
        lines += [f"{'✅' if i[done_key] == 'done' else '•'} {i['title']}" for i in items]
        return lines + [""]

    lines = [f"*Status — {o['date']}*", ""]
    lines += block(f"Month {o['month']['period']}", o["month"]["items"])
    lines += block(f"Week {o['week']['period']}", o["week"]["items"])
    lines += block("Today", o["today"]["tasks"])
    behind = [g for g in o["goals"] if g["status"] in ("behind", "overdue")]
    if behind:
        lines += ["*Behind*"] + [f"• {g['title']}: {g['units_done']}/{g['total_units']}" for g in behind]
    if len(lines) == 2:
        lines.append("Nothing planned yet. Start with /monthly, /weekly or /daily.")
    return "\n".join(lines).strip()
