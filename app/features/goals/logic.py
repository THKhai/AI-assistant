"""Goals: pure functions (functional core). No DB, no Telegram, no clock: easy to unit test."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta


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
