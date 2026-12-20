"""E0.3: reminder timing, extend shifting, restart safety, evening pace warning."""
import asyncio
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from src.bot import scheduler
from src.core import config, services
from src.core.services.goal_service import remind_at
from src.tools import goal_tools as t

T0 = datetime(2026, 12, 20, 9, 0)


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append(text)


@pytest.mark.parametrize("est, ext, minute", [(40, 0, 30), (12, 0, 7), (3, 0, 0), (40, 10, 38)])
def test_remind_at(est, ext, minute):
    # 25% left, but at least 5 min before the end, never before the start
    assert remind_at(T0, est, ext) == T0 + timedelta(minutes=minute)


def _running(uid, est=40, title="Review chapter 3"):
    task = t.create_task(uid, t.CreateTaskIn(title=title, est_minutes=est))
    services.goals.start_task(uid, task.id, now=T0)
    return task.id


def test_due_once_then_again_after_extend(alice):
    tid = _running(alice)
    assert services.goals.due_reminders(alice, T0 + timedelta(minutes=29)) == []
    due = services.goals.due_reminders(alice, T0 + timedelta(minutes=31))
    assert [d["id"] for d in due] == [tid] and due[0]["minutes_left"] == 9

    services.goals.mark_reminded(alice, tid, T0 + timedelta(minutes=31))
    assert services.goals.due_reminders(alice, T0 + timedelta(minutes=35)) == []   # no repeat

    t.extend_task(alice, tid, t.ExtendTaskIn(minutes=10))                           # 50 min now
    assert services.goals.due_reminders(alice, T0 + timedelta(minutes=37)) == []
    assert [d["id"] for d in services.goals.due_reminders(alice, T0 + timedelta(minutes=39))] == [tid]


def test_done_task_is_never_reminded(alice):
    tid = _running(alice)
    t.mark_done(alice, tid)
    assert services.goals.due_reminders(alice, T0 + timedelta(hours=2)) == []


def test_extend_shifts_only_todays_later_pending_tasks(alice):
    current = t.create_task(alice, t.CreateTaskIn(title="now", est_minutes=40, start_at=T0))
    later = t.create_task(alice, t.CreateTaskIn(title="paper", est_minutes=30, start_at=T0 + timedelta(minutes=40)))
    earlier = t.create_task(alice, t.CreateTaskIn(title="mail", est_minutes=10, start_at=T0 - timedelta(hours=1)))
    tomorrow = t.create_task(alice, t.CreateTaskIn(title="gym", est_minutes=60, start_at=T0 + timedelta(days=1)))
    services.goals.start_task(alice, current.id, now=T0)

    t.extend_task(alice, current.id, t.ExtendTaskIn(minutes=15))

    assert t.get_task(alice, later.id).start_at == T0 + timedelta(minutes=55)
    assert t.get_task(alice, earlier.id).start_at == earlier.start_at
    assert t.get_task(alice, tomorrow.id).start_at == tomorrow.start_at


def test_extend_never_shifts_another_users_tasks(alice, bob):
    current = t.create_task(alice, t.CreateTaskIn(title="now", est_minutes=40, start_at=T0))
    bobs = t.create_task(bob, t.CreateTaskIn(title="bob", est_minutes=30, start_at=T0 + timedelta(minutes=40)))
    t.extend_task(alice, current.id, t.ExtendTaskIn(minutes=15))
    assert t.get_task(bob, bobs.id).start_at == bobs.start_at


@pytest.fixture()
def tick(monkeypatch):
    monkeypatch.setattr(config, "EVENING_HOUR", 21)
    monkeypatch.setattr(scheduler, "_last_evening", None)

    def run(bot, uid, now_utc, now_local):
        return asyncio.run(scheduler.run_tick(bot, 123, uid, now_utc, now_local))
    return run


def test_tick_survives_restart_without_repeating(alice, tick):
    _running(alice)
    bot = FakeBot()
    morning = datetime(2026, 12, 20, 10, 0)
    assert tick(bot, alice, T0 + timedelta(minutes=31), morning) == 1
    assert "còn 9 phút" in bot.sent[0]
    # "restart": new process state, same DB → nothing is sent twice
    scheduler._last_evening = None
    assert tick(FakeBot(), alice, T0 + timedelta(minutes=32), morning) == 0


def test_evening_warns_only_behind_goals_once_per_day(alice, temp_db, tick):
    behind = t.create_goal(alice, t.CreateGoalIn(title="Xác suất", deadline=date(2026, 12, 28), total_units=8))
    t.create_goal(alice, t.CreateGoalIn(title="Fresh goal", deadline=date(2026, 12, 28), total_units=8))
    with sqlite3.connect(temp_db) as conn:   # goal started 5 days ago, nothing done → behind
        conn.execute("UPDATE goals SET created_at = '2026-12-15 08:00:00' WHERE id = ?", (behind.id,))

    bot = FakeBot()
    evening = datetime(2026, 12, 20, 21, 5)
    assert tick(bot, alice, evening, evening) == 1
    assert bot.sent[0].startswith("⚠️ Xác suất") and "Phương án" in bot.sent[0]
    assert tick(bot, alice, evening + timedelta(minutes=1), evening + timedelta(minutes=1)) == 0


def test_pace_warning_gives_hours_and_two_options():
    p = t.PaceOut(goal_id=1, title="Exam", deadline=date(2026, 12, 25), status="behind",
                  units_done=2, units_left=6, total_units=8, days_elapsed=5, days_left=4,
                  expected_done=4, behind_by=2, current_per_day=0.4, required_per_day=1.5,
                  minutes_logged=120)
    msg = scheduler.pace_warning(p)
    assert "1.5 phần/ngày" in msg and "~1.5 giờ/ngày" in msg and "bỏ bớt 5 phần" in msg
    assert scheduler.pace_warning(p.model_copy(update={"status": "on_track"})) is None


def test_briefing_lists_today_and_running(alice):
    today = date.today()
    now = datetime.combine(today, datetime.min.time()) + timedelta(hours=9)
    t.create_task(alice, t.CreateTaskIn(title="today", est_minutes=30, start_at=now))
    t.create_task(alice, t.CreateTaskIn(title="tomorrow", est_minutes=30, start_at=now + timedelta(days=1)))
    _running(alice, title="running")
    titles = {x.title for x in t.get_briefing(alice, today).tasks}
    assert titles == {"today", "running"}
