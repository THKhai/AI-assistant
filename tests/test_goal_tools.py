"""Tools on a temp SQLite DB: happy path, state rules, validation, user isolation."""
from datetime import date

import pytest
from pydantic import ValidationError

from src.core.services import InvalidStateError, NotFoundError
from src.tools import goal_tools as t


def _goal(uid, units=8):
    return t.create_goal(uid, t.CreateGoalIn(title="Probability exam", deadline=date(2026, 12, 20), total_units=units))


def test_full_task_lifecycle(alice):
    goal = _goal(alice)
    task = t.create_task(alice, t.CreateTaskIn(title="Review chapter 3", est_minutes=40, goal_id=goal.id))
    assert task.status == "pending"

    task = t.start_task(alice, task.id)
    assert task.status == "running" and task.started_at is not None

    task = t.extend_task(alice, task.id, t.ExtendTaskIn(minutes=15))
    assert task.extended_minutes == 15 and task.extend_count == 1

    log = t.log_progress(alice, task.id, t.LogProgressIn(minutes=55, units_done=1, note="harder than expected"))
    assert log.units_done == 1

    task = t.mark_done(alice, task.id)
    assert task.status == "done"
    assert [x.id for x in t.list_tasks(alice, status="done")] == [task.id]


def test_pace_sums_logs_across_tasks(alice):
    goal = _goal(alice)
    for minutes, units in [(40, 1), (30, 1)]:
        task = t.create_task(alice, t.CreateTaskIn(title="study", est_minutes=40, goal_id=goal.id))
        t.log_progress(alice, task.id, t.LogProgressIn(minutes=minutes, units_done=units))
    pace = t.get_pace(alice, goal.id)
    assert pace.units_done == 2 and pace.minutes_logged == 70 and pace.units_left == 6


def test_deleted_task_logs_do_not_count_in_pace(alice):
    goal = _goal(alice)
    task = t.create_task(alice, t.CreateTaskIn(title="study", est_minutes=40, goal_id=goal.id))
    t.log_progress(alice, task.id, t.LogProgressIn(minutes=40, units_done=3))
    t.delete_task(alice, task.id)
    assert t.get_pace(alice, goal.id).units_done == 0


def test_cannot_start_a_task_twice(alice):
    task = t.create_task(alice, t.CreateTaskIn(title="x", est_minutes=10))
    t.start_task(alice, task.id)
    with pytest.raises(InvalidStateError):
        t.start_task(alice, task.id)


def test_cannot_extend_a_done_task(alice):
    task = t.create_task(alice, t.CreateTaskIn(title="x", est_minutes=10))
    t.mark_done(alice, task.id)
    with pytest.raises(InvalidStateError):
        t.extend_task(alice, task.id, t.ExtendTaskIn(minutes=10))


@pytest.mark.parametrize("bad", [
    {"title": "", "deadline": "2026-12-20"},
    {"title": "ok", "deadline": "not-a-date"},
    {"title": "ok", "deadline": "2026-12-20", "total_units": 0},
])
def test_goal_input_is_validated(bad):
    with pytest.raises(ValidationError):
        t.CreateGoalIn(**bad)


def test_task_input_rejects_zero_minutes():
    with pytest.raises(ValidationError):
        t.CreateTaskIn(title="x", est_minutes=0)


def test_users_cannot_see_or_touch_each_others_data(alice, bob):
    goal = _goal(alice)
    task = t.create_task(alice, t.CreateTaskIn(title="secret", est_minutes=10, goal_id=goal.id))

    assert t.list_goals(bob) == [] and t.list_tasks(bob) == []
    for call in (lambda: t.get_goal(bob, goal.id),
                 lambda: t.get_pace(bob, goal.id),
                 lambda: t.start_task(bob, task.id),
                 lambda: t.log_progress(bob, task.id, t.LogProgressIn(units_done=1)),
                 lambda: t.create_task(bob, t.CreateTaskIn(title="hijack", est_minutes=5, goal_id=goal.id))):
        with pytest.raises(NotFoundError):
            call()


def test_soft_deleted_goal_is_gone(alice):
    goal = _goal(alice)
    t.delete_goal(alice, goal.id)
    assert t.list_goals(alice) == []
    with pytest.raises(NotFoundError):
        t.get_goal(alice, goal.id)
