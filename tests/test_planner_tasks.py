"""Daily planning chat → /done → today's tasks land in goal_tasks (what the web Goals page shows)."""
from datetime import date, time
from types import SimpleNamespace

from app.features.goals import tools as goal_tools
from app.features.planner import commands as p

REPLY = ('Sure: [{"title": "Học LangGraph", "minutes": 90, "start": "09:00"}, '
         '{"title": "TOEIC listening", "minutes": "x", "start": "25:99"}, {"title": ""}]')


def test_parse_tasks_keeps_good_items_and_fixes_bad_fields():
    assert p.parse_tasks(REPLY) == [("Học LangGraph", 90, time(9, 0)), ("TOEIC listening", 30, None)]
    assert p.parse_tasks("no json") == [] and p.parse_tasks("[broken") == []


def test_done_saves_daily_tasks_for_today(temp_db, alice):
    session = SimpleNamespace(session_type="daily", history=[{"role": "assistant", "content": "Focus?"},
                                                             {"role": "user", "content": "LangGraph 9h, TOEIC"}])
    msg = p.save_daily_tasks(alice, session, lambda max_tokens=None: (lambda messages: REPLY))
    assert "Học LangGraph" in msg
    tasks = goal_tools.get_briefing(alice, date.today()).tasks
    assert sorted(t.title for t in tasks) == ["Học LangGraph", "TOEIC listening"]


def test_done_on_other_sessions_saves_nothing(temp_db, alice):
    weekly = SimpleNamespace(session_type="weekly", history=[{}, {}])
    boom = lambda max_tokens=None: (_ for _ in ()).throw(AssertionError("LLM must not be called"))  # noqa: E731
    assert p.save_daily_tasks(alice, weekly, boom).startswith("Session ended")
    assert p.save_daily_tasks(alice, None, boom).startswith("Session ended")
