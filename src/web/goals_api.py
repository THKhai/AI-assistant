"""Moved to app/features/goals/api.py (S2). Re-export only; delete in S9 once nothing imports it."""
from app.features.goals.api import current_user_id, register_error_handlers, router  # noqa: F401
