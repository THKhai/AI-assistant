"""Butler core (E0.2): goals with a deadline, timed tasks, progress logs, pace.

Every method takes `user_id` and only ever touches that user's rows, so a demo
account can never read or change the owner's data (B4).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlmodel import Session, select

from src.core.db import _to_dict, get_engine
from src.core.models import Goal, GoalTask, ProgressLog


class NotFoundError(LookupError):
    """The row does not exist, is soft-deleted, or belongs to another user."""


class InvalidStateError(ValueError):
    """The action is not allowed in the row's current state (e.g. log on a done task)."""


# ── Pace: pure function, no DB (easy to unit test) ──

@dataclass(frozen=True)
class Pace:
    status: str                    # done | on_track | behind | overdue
    units_done: int
    units_left: int
    total_units: int
    days_elapsed: int              # including today
    days_left: int                 # including today and the deadline day
    expected_done: float           # where a straight-line plan says you should be by now
    behind_by: float               # units behind the straight line (0 when on track)
    current_per_day: float         # your real speed so far
    required_per_day: float        # speed needed from today to make the deadline
    minutes_logged: int

    def to_dict(self) -> dict:
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def compute_pace(total_units: int, units_done: int, start: date, deadline: date,
                 today: date, minutes_logged: int = 0) -> Pace:
    """Compare real progress with a straight line from `start` to `deadline`.

    Day 1 with nothing done is on track (the plan only expects units for days
    that are already over). "Behind" means fewer units than the line expects by
    the end of yesterday.
    """
    units_done = max(units_done, 0)
    units_left = max(total_units - units_done, 0)
    days_elapsed = max((today - start).days + 1, 1)
    days_left = (deadline - today).days + 1
    total_days = max((deadline - start).days + 1, 1)

    finished_days = min(days_elapsed - 1, total_days)
    expected = total_units * finished_days / total_days
    current = units_done / days_elapsed

    if units_left == 0:
        status, required = "done", 0.0
    elif days_left <= 0:
        status, required = "overdue", float(units_left)
    else:
        required = units_left / days_left
        # small epsilon so float noise (2.9999…) never flips a real "on track"
        status = "behind" if units_done < expected - 1e-9 else "on_track"

    return Pace(
        status=status, units_done=units_done, units_left=units_left, total_units=total_units,
        days_elapsed=days_elapsed, days_left=max(days_left, 0),
        expected_done=expected, behind_by=max(expected - units_done, 0.0) if status != "done" else 0.0,
        current_per_day=current, required_per_day=required, minutes_logged=minutes_logged,
    )


# ── Reminder time: pure function ──

REMIND_FRACTION = 0.25      # ask when ~25% of the planned time is left…
REMIND_MIN_MINUTES = 5      # …but never later than 5 minutes before the end


def remind_at(started_at: datetime, est_minutes: int, extended_minutes: int = 0) -> datetime:
    """When to ask "X min left, done?" for a running task (40 min task → minute 30)."""
    total = est_minutes + extended_minutes
    before_end = min(max(round(total * REMIND_FRACTION), REMIND_MIN_MINUTES), total)
    return started_at + timedelta(minutes=total - before_end)


# ── Service ──

class GoalService:
    """Goals, tasks and progress for one user at a time."""

    # goals
    def create_goal(self, user_id: int, title: str, deadline: date, total_units: int = 1) -> dict:
        with Session(get_engine()) as s:
            row = Goal(user_id=user_id, title=title, deadline=deadline, total_units=total_units)
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    def list_goals(self, user_id: int) -> list[dict]:
        with Session(get_engine()) as s:
            rows = s.exec(
                select(Goal).where(Goal.user_id == user_id, Goal.deleted == 0).order_by(Goal.deadline)
            ).all()
            return [_to_dict(r) for r in rows]

    def get_goal(self, user_id: int, goal_id: int) -> dict:
        with Session(get_engine()) as s:
            return _to_dict(self._goal(s, user_id, goal_id))

    def update_goal(self, user_id: int, goal_id: int, **fields) -> dict:
        allowed = {"title", "deadline", "total_units"}
        with Session(get_engine()) as s:
            row = self._goal(s, user_id, goal_id)
            for k, v in fields.items():
                if k in allowed and v is not None:
                    setattr(row, k, v)
            row.updated_at = datetime.utcnow()
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    def delete_goal(self, user_id: int, goal_id: int) -> None:
        with Session(get_engine()) as s:
            row = self._goal(s, user_id, goal_id)
            row.deleted = 1
            row.updated_at = datetime.utcnow()
            s.add(row)
            s.commit()

    # tasks
    def create_task(self, user_id: int, title: str, est_minutes: int,
                    goal_id: int | None = None, start_at: datetime | None = None) -> dict:
        with Session(get_engine()) as s:
            if goal_id is not None:
                self._goal(s, user_id, goal_id)  # must exist and be ours
            row = GoalTask(user_id=user_id, goal_id=goal_id, title=title,
                           est_minutes=est_minutes, start_at=start_at)
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    def list_tasks(self, user_id: int, goal_id: int | None = None, status: str | None = None) -> list[dict]:
        with Session(get_engine()) as s:
            q = select(GoalTask).where(GoalTask.user_id == user_id, GoalTask.deleted == 0)
            if goal_id is not None:
                q = q.where(GoalTask.goal_id == goal_id)
            if status is not None:
                q = q.where(GoalTask.status == status)
            rows = s.exec(q.order_by(GoalTask.start_at, GoalTask.id)).all()
            return [_to_dict(r) for r in rows]

    def get_task(self, user_id: int, task_id: int) -> dict:
        with Session(get_engine()) as s:
            return _to_dict(self._task(s, user_id, task_id))

    def delete_task(self, user_id: int, task_id: int) -> None:
        with Session(get_engine()) as s:
            row = self._task(s, user_id, task_id)
            row.deleted = 1
            row.updated_at = datetime.utcnow()
            s.add(row)
            s.commit()

    def start_task(self, user_id: int, task_id: int, now: datetime | None = None) -> dict:
        with Session(get_engine()) as s:
            row = self._task(s, user_id, task_id)
            if row.status != "pending":
                raise InvalidStateError(f"task {task_id} is {row.status}, only a pending task can start")
            row.status = "running"
            row.started_at = now or datetime.utcnow()
            row.updated_at = datetime.utcnow()
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    def extend_task(self, user_id: int, task_id: int, minutes: int) -> dict:
        with Session(get_engine()) as s:
            row = self._task(s, user_id, task_id)
            if row.status == "done":
                raise InvalidStateError(f"task {task_id} is already done")
            row.extended_minutes += minutes
            row.extend_count += 1
            row.reminded_at = None  # remind again near the new end
            row.updated_at = datetime.utcnow()
            s.add(row)
            self._shift_later_tasks(s, user_id, row, minutes)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    @staticmethod
    def _shift_later_tasks(s: Session, user_id: int, task: GoalTask, minutes: int) -> None:
        """Push today's later pending tasks back by the same minutes (plan sentence 2)."""
        anchor = task.start_at or task.started_at
        if anchor is None:
            return
        later = s.exec(
            select(GoalTask).where(
                GoalTask.user_id == user_id, GoalTask.status == "pending", GoalTask.deleted == 0,
                GoalTask.id != task.id, GoalTask.start_at != None, GoalTask.start_at >= anchor)  # noqa: E711
        ).all()
        for t in later:
            if t.start_at.date() == anchor.date():
                t.start_at += timedelta(minutes=minutes)
                t.updated_at = datetime.utcnow()
                s.add(t)

    # reminders (E0.3): everything the scheduler needs is in the DB → restart-safe
    def due_reminders(self, user_id: int, now: datetime) -> list[dict]:
        with Session(get_engine()) as s:
            rows = s.exec(
                select(GoalTask).where(GoalTask.user_id == user_id, GoalTask.status == "running",
                                       GoalTask.deleted == 0, GoalTask.reminded_at == None)  # noqa: E711
            ).all()
            due = []
            for r in rows:
                if r.started_at and now >= remind_at(r.started_at, r.est_minutes, r.extended_minutes):
                    end = r.started_at + timedelta(minutes=r.est_minutes + r.extended_minutes)
                    due.append({**_to_dict(r), "minutes_left": max(round((end - now).total_seconds() / 60), 0)})
            return due

    def mark_reminded(self, user_id: int, task_id: int, now: datetime) -> None:
        with Session(get_engine()) as s:
            row = self._task(s, user_id, task_id)
            row.reminded_at = now
            s.add(row)
            s.commit()

    def mark_done(self, user_id: int, task_id: int) -> dict:
        with Session(get_engine()) as s:
            row = self._task(s, user_id, task_id)
            row.status = "done"
            row.updated_at = datetime.utcnow()
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    # progress
    def log_progress(self, user_id: int, task_id: int, minutes: int = 0,
                     units_done: int = 0, note: str | None = None) -> dict:
        with Session(get_engine()) as s:
            task = self._task(s, user_id, task_id)
            if task.status == "done" and minutes == 0 and units_done == 0:
                raise InvalidStateError("nothing to log")
            row = ProgressLog(user_id=user_id, task_id=task_id, minutes=minutes,
                              units_done=units_done, note=note)
            s.add(row)
            s.commit()
            s.refresh(row)
            return _to_dict(row)

    def get_pace(self, user_id: int, goal_id: int, today: date | None = None) -> dict:
        with Session(get_engine()) as s:
            goal = self._goal(s, user_id, goal_id)
            minutes, units = s.exec(
                select(func.coalesce(func.sum(ProgressLog.minutes), 0),
                       func.coalesce(func.sum(ProgressLog.units_done), 0))
                .join(GoalTask, GoalTask.id == ProgressLog.task_id)
                .where(GoalTask.goal_id == goal_id, GoalTask.user_id == user_id,
                       GoalTask.deleted == 0, ProgressLog.deleted == 0)
            ).one()
            start = (goal.created_at or datetime.utcnow()).date()
            pace = compute_pace(goal.total_units, int(units), start, goal.deadline,
                                today or date.today(), int(minutes))
            return {"goal_id": goal.id, "title": goal.title,
                    "deadline": goal.deadline.isoformat(), **pace.to_dict()}

    # helpers: one place that enforces "exists, not deleted, and mine"
    @staticmethod
    def _goal(s: Session, user_id: int, goal_id: int) -> Goal:
        row = s.get(Goal, goal_id)
        if not row or row.deleted or row.user_id != user_id:
            raise NotFoundError(f"goal {goal_id} not found")
        return row

    @staticmethod
    def _task(s: Session, user_id: int, task_id: int) -> GoalTask:
        row = s.get(GoalTask, task_id)
        if not row or row.deleted or row.user_id != user_id:
            raise NotFoundError(f"task {task_id} not found")
        return row
