"""E0.2 web API for goals / tasks / progress / pace.

Routes are thin: auth → resolve user_id → call a tool in app/features/goals/tools.py.
Every query is scoped by the caller's user_id (another user's id → 404, not 403,
so ids of other people's rows are not confirmed to exist).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from src.core import services
from src.core.auth import require_api_user
from app.features.goals import tools as t
from app.features.goals.service import InvalidStateError, NotFoundError

router = APIRouter(prefix="/api", tags=["goals"])


def current_user_id(user: dict = Depends(require_api_user)) -> int:
    row = services.users.get(user["username"])
    if not row or row.get("deleted"):
        raise HTTPException(status_code=401, detail="unauthorized")
    return row["id"]


# ── goals ──

@router.post("/goals", response_model=t.GoalOut, status_code=201)
def create_goal(data: t.CreateGoalIn, uid: int = Depends(current_user_id)):
    return t.create_goal(uid, data)


@router.get("/goals", response_model=list[t.GoalOut])
def list_goals(uid: int = Depends(current_user_id)):
    return t.list_goals(uid)


@router.get("/goals/{goal_id}", response_model=t.GoalOut)
def get_goal(goal_id: int, uid: int = Depends(current_user_id)):
    return t.get_goal(uid, goal_id)


@router.patch("/goals/{goal_id}", response_model=t.GoalOut)
def update_goal(goal_id: int, data: t.UpdateGoalIn, uid: int = Depends(current_user_id)):
    return t.update_goal(uid, goal_id, data)


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: int, uid: int = Depends(current_user_id)):
    t.delete_goal(uid, goal_id)


@router.get("/goals/{goal_id}/pace", response_model=t.PaceOut)
def goal_pace(goal_id: int, uid: int = Depends(current_user_id)):
    return t.get_pace(uid, goal_id)


@router.get("/briefing", response_model=t.BriefingOut)
def briefing(uid: int = Depends(current_user_id)):
    """Called when the PC starts (desktop bot, E0 phase 1b): today's tasks + pace per goal."""
    return t.get_briefing(uid)


# ── tasks ──

@router.post("/tasks", response_model=t.TaskOut, status_code=201)
def create_task(data: t.CreateTaskIn, uid: int = Depends(current_user_id)):
    return t.create_task(uid, data)


@router.get("/tasks", response_model=list[t.TaskOut])
def list_tasks(goal_id: Optional[int] = None,
               status: Optional[Literal["pending", "running", "done"]] = None,
               uid: int = Depends(current_user_id)):
    return t.list_tasks(uid, goal_id, status)


@router.get("/tasks/{task_id}", response_model=t.TaskOut)
def get_task(task_id: int, uid: int = Depends(current_user_id)):
    return t.get_task(uid, task_id)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, uid: int = Depends(current_user_id)):
    t.delete_task(uid, task_id)


@router.post("/tasks/{task_id}/start", response_model=t.TaskOut)
def start_task(task_id: int, uid: int = Depends(current_user_id)):
    return t.start_task(uid, task_id)


@router.post("/tasks/{task_id}/log", response_model=t.ProgressOut, status_code=201)
def log_progress(task_id: int, data: t.LogProgressIn, uid: int = Depends(current_user_id)):
    return t.log_progress(uid, task_id, data)


@router.post("/tasks/{task_id}/extend", response_model=t.TaskOut)
def extend_task(task_id: int, data: t.ExtendTaskIn, uid: int = Depends(current_user_id)):
    return t.extend_task(uid, task_id, data)


@router.post("/tasks/{task_id}/done", response_model=t.TaskOut)
def mark_done(task_id: int, uid: int = Depends(current_user_id)):
    return t.mark_done(uid, task_id)


# ── domain errors → HTTP ──

def register_error_handlers(app) -> None:
    @app.exception_handler(NotFoundError)
    async def _not_found(_: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InvalidStateError)
    async def _conflict(_: Request, exc: InvalidStateError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})
