"""Moved to app/features/goals (S2). Re-export only; delete in S9 once nothing imports it."""
from app.features.goals.logic import REMIND_FRACTION, REMIND_MIN_MINUTES, Pace, compute_pace, remind_at  # noqa: F401
from app.features.goals.service import GoalService, InvalidStateError, NotFoundError  # noqa: F401
