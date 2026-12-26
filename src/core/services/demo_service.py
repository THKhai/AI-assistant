"""B4 demo mode: throwaway accounts for recruiters, a daily LLM quota, and the nightly wipe.

Each "Try demo" click gets its own account (`demo-xxxxxxxx`, role demo), so demo visitors
never see each other's data, and goals/tasks are already scoped by user_id.
"""
import secrets
from datetime import date, datetime, timedelta

import bcrypt
from sqlalchemy import text

from src.core import config
from src.core.db import get_engine
from src.core.logger import get_logger

from app.features.goals.service import GoalService
from .user_service import UserService

log = get_logger(__name__)

DEMO_ROLE = "demo"
DEMO_PREFIX = "demo-"


class QuotaExceeded(Exception):
    """Raised before an LLM call when a demo account or all demo accounts hit today's cap."""


class DemoService:
    def __init__(self, users: UserService, goals: GoalService):
        self._users = users
        self._goals = goals

    # ── accounts ──

    def create_account(self, today: date | None = None) -> str:
        """New demo user with sample data. Returns the username. Nobody knows its password."""
        username = DEMO_PREFIX + secrets.token_hex(4)
        unusable = bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt()).decode()
        uid = self._users.create(username, unusable, role=DEMO_ROLE)
        self.seed(uid, today or date.today())
        return username

    def seed(self, user_id: int, today: date) -> None:
        """Sample goals: one on track, one behind, so the pace check has something to say."""
        g1 = self._goals.create_goal(user_id, "Finish the LangGraph course", today + timedelta(days=14), total_units=20)
        g2 = self._goals.create_goal(user_id, "Read 'Designing Data-Intensive Applications'", today + timedelta(days=5), total_units=12)
        # backdate g2 so it started a week ago with little progress -> "behind"
        with get_engine().begin() as c:
            c.execute(text("UPDATE goals SET created_at = :t WHERE id = :id"),
                      {"t": datetime.utcnow() - timedelta(days=7), "id": g2["id"]})
        start = datetime.combine(today, datetime.min.time()).replace(hour=9)
        t1 = self._goals.create_task(user_id, "Lesson 3: tool calling", 45, goal_id=g1["id"], start_at=start)
        self._goals.create_task(user_id, "Lesson 4: human-in-the-loop", 40, goal_id=g1["id"], start_at=start + timedelta(hours=1))
        t3 = self._goals.create_task(user_id, "Chapter 2", 60, goal_id=g2["id"], start_at=start + timedelta(hours=3))
        self._goals.log_progress(user_id, t1["id"], minutes=45, units_done=2)
        self._goals.log_progress(user_id, t3["id"], minutes=30, units_done=1)

    # ── quota ──

    def charge(self, user_id: int, today: date | None = None) -> None:
        """Count one LLM call for a demo user, or raise QuotaExceeded if a cap is hit."""
        day = (today or date.today()).isoformat()
        with get_engine().begin() as c:
            mine = c.execute(text("SELECT COALESCE(SUM(count), 0) FROM llm_usage WHERE user_id = :u AND day = :d"),
                             {"u": user_id, "d": day}).scalar()
            if mine >= config.DEMO_DAILY_QUESTIONS:
                raise QuotaExceeded(
                    f"Demo limit reached: {config.DEMO_DAILY_QUESTIONS} questions per day. Come back tomorrow.")
            total = c.execute(text("SELECT COALESCE(SUM(count), 0) FROM llm_usage WHERE day = :d"),
                              {"d": day}).scalar()
            if total >= config.DEMO_GLOBAL_DAILY:
                raise QuotaExceeded("The demo is busy today (daily budget used up). Please try again tomorrow.")
            c.execute(text("""INSERT INTO llm_usage (user_id, day, count) VALUES (:u, :d, 1)
                           ON CONFLICT (user_id, day) DO UPDATE SET count = count + 1, updated_at = CURRENT_TIMESTAMP"""),
                      {"u": user_id, "d": day})

    # ── nightly wipe ──

    def reset(self) -> int:
        """Hard-delete every demo account and everything it owns. Returns how many accounts went.

        Hard delete is on purpose: demo data is throwaway (CLAUDE.md allows it for cleanup).
        """
        with get_engine().begin() as c:
            rows = c.execute(text("SELECT id, username FROM users WHERE role = :r"), {"r": DEMO_ROLE}).all()
            for uid, username in rows:
                p = {"u": uid, "n": username, "c": f"u{uid}:%"}
                for sql in (
                    "DELETE FROM llm_usage WHERE user_id = :u",
                    "DELETE FROM progress_logs WHERE user_id = :u",
                    "DELETE FROM goal_tasks WHERE user_id = :u",
                    "DELETE FROM goals WHERE user_id = :u",
                    "DELETE FROM conversations WHERE session_id LIKE :c",
                    "DELETE FROM refresh_tokens WHERE username = :n",
                    "DELETE FROM totp_secrets WHERE username = :n",
                    "DELETE FROM users WHERE id = :u",
                ):
                    c.execute(text(sql), p)
        from app.features.chat import memory
        for uid, username in rows:
            self._users._invalidate(username)
            try:
                memory.forget(f"u{uid}:")   # the chat's working memory lives in memory.db, outside this transaction
            except Exception as exc:        # the accounts are already gone; a leftover thread is unreachable, so log and go on
                log.warning("demo reset: could not forget chat memory of user %s: %s", uid, exc)
        return len(rows)
