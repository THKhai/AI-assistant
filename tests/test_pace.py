"""compute_pace is pure: no DB, so we can pin every case with fixed dates."""
from datetime import date

import pytest

from src.core.services.goal_service import compute_pace

START = date(2026, 12, 1)
DEADLINE = date(2026, 12, 8)     # 8 days inclusive, 8 chapters → 1 chapter/day


def test_on_track_when_progress_matches_the_line():
    # Dec 4: days 1–3 are over → line expects 3 chapters
    p = compute_pace(8, 3, START, DEADLINE, today=date(2026, 12, 4))
    assert p.status == "on_track"
    assert p.expected_done == pytest.approx(3)
    assert p.days_left == 5
    assert p.required_per_day == pytest.approx(1.0)


def test_behind_when_under_the_line():
    # plan sentence 3: "need 1 chapter/day, doing 0.5"
    p = compute_pace(8, 2, START, DEADLINE, today=date(2026, 12, 5))
    assert p.status == "behind"
    assert p.behind_by == pytest.approx(2)
    assert p.current_per_day == pytest.approx(0.4)
    assert p.required_per_day == pytest.approx(6 / 4)


def test_done_when_all_units_finished():
    p = compute_pace(8, 8, START, DEADLINE, today=date(2026, 12, 6))
    assert p.status == "done"
    assert p.units_left == 0 and p.required_per_day == 0 and p.behind_by == 0


def test_first_day_with_nothing_done_is_on_track():
    p = compute_pace(8, 0, START, DEADLINE, today=START)
    assert p.status == "on_track"
    assert p.expected_done == 0


def test_overdue_after_deadline_with_work_left():
    p = compute_pace(8, 5, START, DEADLINE, today=date(2026, 12, 9))
    assert p.status == "overdue"
    assert p.days_left == 0
    assert p.units_left == 3


def test_more_units_than_total_counts_as_done():
    p = compute_pace(8, 10, START, DEADLINE, today=date(2026, 12, 3))
    assert p.status == "done" and p.units_left == 0
