"""Butler tools (E0.1 / E0.2): plain functions with pydantic input and output.

No Telegram, no FastAPI, no LLM here. The planner, the web API and later the
LangGraph agent (E1) and the MCP server (E2) all call these same functions.
The input models double as the JSON schema for LLM tool-calling
(`CreateGoalIn.model_json_schema()`).

C# view: each *In class is a request DTO with DataAnnotations, each *Out class
is a response DTO, and each function is a thin application-service method.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.core import services


# ── Output DTOs ──

class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class GoalOut(_Out):
    id: int
    title: str
    deadline: date
    total_units: int


class TaskOut(_Out):
    id: int
    goal_id: Optional[int]
    title: str
    est_minutes: int
    start_at: Optional[datetime]
    started_at: Optional[datetime]
    status: Literal["pending", "running", "done"]
    extended_minutes: int
    extend_count: int


class ProgressOut(_Out):
    id: int
    task_id: int
    minutes: int
    units_done: int
    note: Optional[str]


class PaceOut(_Out):
    goal_id: int
    title: str
    deadline: date
    status: Literal["done", "on_track", "behind", "overdue"]
    units_done: int
    units_left: int
    total_units: int
    days_elapsed: int
    days_left: int
    expected_done: float
    behind_by: float
    current_per_day: float
    required_per_day: float
    minutes_logged: int


# ── Input DTOs (validated before anything touches the DB) ──

class CreateGoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="What you want to finish, e.g. 'Probability exam'")
    deadline: date = Field(description="Last day, inclusive (YYYY-MM-DD)")
    total_units: int = Field(default=1, ge=1, le=10_000, description="Parts to finish, e.g. 8 chapters")


class UpdateGoalIn(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    deadline: Optional[date] = None
    total_units: Optional[int] = Field(default=None, ge=1, le=10_000)


class CreateTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    est_minutes: int = Field(ge=1, le=24 * 60, description="Planned duration in minutes")
    goal_id: Optional[int] = Field(default=None, description="Goal this task moves forward, if any")
    start_at: Optional[datetime] = Field(default=None, description="Planned start time")


class LogProgressIn(BaseModel):
    minutes: int = Field(default=0, ge=0, le=24 * 60)
    units_done: int = Field(default=0, ge=0, le=10_000, description="Parts finished in this session")
    note: Optional[str] = Field(default=None, max_length=1000, description="Why late, what blocked you…")


class ExtendTaskIn(BaseModel):
    minutes: int = Field(ge=1, le=240)


# ── Tools ──

def create_goal(user_id: int, data: CreateGoalIn) -> GoalOut:
    return GoalOut.model_validate(services.goals.create_goal(user_id, data.title, data.deadline, data.total_units))


def list_goals(user_id: int) -> list[GoalOut]:
    return [GoalOut.model_validate(g) for g in services.goals.list_goals(user_id)]


def get_goal(user_id: int, goal_id: int) -> GoalOut:
    return GoalOut.model_validate(services.goals.get_goal(user_id, goal_id))


def update_goal(user_id: int, goal_id: int, data: UpdateGoalIn) -> GoalOut:
    return GoalOut.model_validate(services.goals.update_goal(user_id, goal_id, **data.model_dump(exclude_none=True)))


def delete_goal(user_id: int, goal_id: int) -> None:
    services.goals.delete_goal(user_id, goal_id)


def create_task(user_id: int, data: CreateTaskIn) -> TaskOut:
    return TaskOut.model_validate(services.goals.create_task(
        user_id, data.title, data.est_minutes, goal_id=data.goal_id, start_at=data.start_at))


def list_tasks(user_id: int, goal_id: int | None = None, status: str | None = None) -> list[TaskOut]:
    return [TaskOut.model_validate(t) for t in services.goals.list_tasks(user_id, goal_id, status)]


def get_task(user_id: int, task_id: int) -> TaskOut:
    return TaskOut.model_validate(services.goals.get_task(user_id, task_id))


def delete_task(user_id: int, task_id: int) -> None:
    services.goals.delete_task(user_id, task_id)


def start_task(user_id: int, task_id: int) -> TaskOut:
    return TaskOut.model_validate(services.goals.start_task(user_id, task_id))


def extend_task(user_id: int, task_id: int, data: ExtendTaskIn) -> TaskOut:
    return TaskOut.model_validate(services.goals.extend_task(user_id, task_id, data.minutes))


def reschedule_task(user_id: int, task_id: int, start_at: datetime, est_minutes: int) -> TaskOut:
    return TaskOut.model_validate(services.goals.reschedule_task(user_id, task_id, start_at, est_minutes))


def mark_done(user_id: int, task_id: int) -> TaskOut:
    return TaskOut.model_validate(services.goals.mark_done(user_id, task_id))


def log_progress(user_id: int, task_id: int, data: LogProgressIn) -> ProgressOut:
    return ProgressOut.model_validate(services.goals.log_progress(
        user_id, task_id, data.minutes, data.units_done, data.note))


def get_pace(user_id: int, goal_id: int, today: date | None = None) -> PaceOut:
    return PaceOut.model_validate(services.goals.get_pace(user_id, goal_id, today))


# ── Briefing (E0.3): "what's on today + am I on track", for PC start / evening ──

class BriefingOut(BaseModel):
    day: date
    tasks: list[TaskOut]        # running, or planned to start today
    goals: list[PaceOut]


def get_briefing(user_id: int, today: date | None = None) -> BriefingOut:
    today = today or date.today()
    tasks = [x for x in list_tasks(user_id)
             if x.status == "running" or (x.status == "pending" and x.start_at and x.start_at.date() == today)]
    goals = [get_pace(user_id, g.id, today) for g in list_goals(user_id)]
    return BriefingOut(day=today, tasks=tasks, goals=goals)
