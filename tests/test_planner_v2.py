"""Planner v2: coach chats end in saved plans (month/week items, today's tasks, evening check-in), per user."""
import asyncio
from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import build_bus
from app.bus import Caller, Forbidden
from app.features.planner import board, coach as co
from app.features.planner import commands as c
from src.core import config

TODAY = date.today()


def fake_llm(replies: dict):
    """Chat turns get a coach line; the extraction call (system prompt = EXTRACT[kind]) gets the JSON for that kind."""
    def factory(max_tokens=None):
        def chat(messages):
            system = messages[0][1]
            for kind, prompt in co.EXTRACT.items():
                if system == prompt:
                    return replies[kind]
            return "Got it. Anything else? Send /done to save."
        return chat
    return factory


REPLIES = {
    "monthly": 'Sure {"items": ["Ship the knowledge demo", "TOEIC 750", "  "]}',
    "weekly": '{"items": ["Finish LangGraph basics", "3 TOEIC mocks"]}',
    "daily": '{"tasks": [{"title": "LangGraph chapter 2", "minutes": 90, "start": "09:00"},'
             ' {"title": "TOEIC listening", "minutes": "x", "start": "99:99"}, {"title": ""}]}',
    "evening": '{"done": ["LangGraph chapter 2", "not a task"], "tomorrow": [{"title": "Review notes", "minutes": 20, "start": "08:30"}]}',
}


@pytest.fixture()
def run(temp_db):
    c._sessions.clear()
    bus = build_bus()
    bus.ports["llm"] = fake_llm(REPLIES)
    yield lambda cmd, uid, role="admin": asyncio.run(bus.dispatch(cmd, Caller(uid, role)))
    c._sessions.clear()


def test_parsers_keep_good_items_only():
    assert co.parse_items(REPLIES["monthly"]) == ["Ship the knowledge demo", "TOEIC 750"]
    assert co.parse_tasks(REPLIES["daily"]) == [("LangGraph chapter 2", 90, time(9, 0)), ("TOEIC listening", 30, None)]
    assert co.parse_evening(REPLIES["evening"]) == (["LangGraph chapter 2", "not a task"], [("Review notes", 20, time(8, 30))])
    for bad in ("no json", "{broken", '{"items": "x"}', "[]"):
        assert co.parse_items(bad) == [] and co.parse_tasks(bad) == []


def _chat(run, uid, kind, text="plan it"):
    run(c.StartPlanner(kind=kind), uid)
    run(c.PlannerReply(text=text), uid)
    return run(c.EndPlanner(), uid)


def test_month_week_day_evening_end_to_end(run, alice):
    assert "Ship the knowledge demo" in _chat(run, alice, "monthly")["message"]
    _chat(run, alice, "weekly")
    out = _chat(run, alice, "daily")
    assert out["saved"] == 2
    o = board.overview(alice)
    assert [i["title"] for i in o["month"]["items"]] == ["Ship the knowledge demo", "TOEIC 750"]
    assert [i["title"] for i in o["week"]["items"]] == ["Finish LangGraph basics", "3 TOEIC mocks"]
    assert sorted(t["title"] for t in o["today"]["tasks"]) == ["LangGraph chapter 2", "TOEIC listening"]

    ev = _chat(run, alice, "evening")
    assert "LangGraph chapter 2" in ev["message"] and "Review notes" in ev["message"]
    o = board.overview(alice)
    done = {t["title"]: t["status"] for t in o["today"]["tasks"]}
    assert done == {"LangGraph chapter 2": "done", "TOEIC listening": "pending"}
    assert [t["title"] for t in o["tomorrow"]["tasks"]] == ["Review notes"]


def test_done_twice_does_not_duplicate_items(run, alice):
    _chat(run, alice, "weekly")
    again = _chat(run, alice, "weekly")
    assert again["saved"] == 0 and len(board.overview(alice)["week"]["items"]) == 2


def test_done_without_user_input_saves_nothing_and_skips_llm(run, alice):
    run(c.StartPlanner(kind="daily"), alice)
    assert run(c.EndPlanner(), alice)["saved"] == 0
    assert run(c.EndPlanner(), alice)["message"].startswith("No planning chat")


def test_typing_done_in_the_chat_ends_it(run, alice):
    run(c.StartPlanner(kind="daily"), alice)
    run(c.PlannerReply(text="LangGraph at 9"), alice)
    assert run(c.PlannerReply(text="/done"), alice)["saved"] == 2


def test_reply_without_session_explains_commands(run, alice):
    assert "/daily" in run(c.PlannerReply(text="hi"), alice)["message"]


def test_users_do_not_see_or_edit_each_others_plans(run, alice, bob):
    _chat(run, alice, "weekly")
    assert board.overview(bob)["week"]["items"] == []
    item = board.overview(alice)["week"]["items"][0]
    with pytest.raises(board.NotFound):
        run(c.SetPlanItem(item_id=item["id"], status="done"), bob)
    with pytest.raises(board.NotFound):
        run(c.DeletePlanItem(item_id=item["id"]), bob)


def test_sessions_are_per_user(run, alice, bob):
    run(c.StartPlanner(kind="monthly"), alice)
    assert run(c.PlannerReply(text="hello"), bob)["kind"] is None


def test_demo_cannot_plan(run, alice):
    with pytest.raises(Forbidden):
        run(c.StartPlanner(kind="daily"), alice, role="demo")


def test_manual_items_and_status(run, alice):
    a = run(c.AddPlanItem(level="month", title="Run 50 km"), alice)
    assert run(c.AddPlanItem(level="month", title="run 50 KM"), alice) == {"duplicate": True}
    assert run(c.SetPlanItem(item_id=a["id"], status="done"), alice)["status"] == "done"
    run(c.DeletePlanItem(item_id=a["id"]), alice)
    assert board.overview(alice)["month"]["items"] == []


def test_status_text_summarises_the_board(run, alice):
    assert "Nothing planned" in run(c.PlannerStatus(), alice)
    _chat(run, alice, "weekly")
    text = run(c.PlannerStatus(), alice)
    assert "Week" in text and "Finish LangGraph basics" in text


def test_week_key_is_iso():
    assert board.week_key(date(2026, 12, 28)) == "2026-W53" and board.week_key(date(2027, 1, 4)) == "2027-W01"


def test_web_api_round_trip(temp_db, alice, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    import src.web.app as web
    from app.bootstrap import get_bus
    from src.core.auth import issue_token
    c._sessions.clear()
    get_bus().ports["llm"] = fake_llm(REPLIES)
    cl = TestClient(web.app)
    cl.cookies.set("ai_token", issue_token("alice"))
    assert cl.post("/api/planner/start", json={"kind": "weekly"}).json()["kind"] == "weekly"
    assert cl.get("/api/planner/overview").json()["session"]["kind"] == "weekly"
    cl.post("/api/planner/reply", json={"text": "LangGraph + TOEIC"})
    assert cl.post("/api/planner/done").json()["saved"] == 2
    item = cl.get("/api/planner/overview").json()["week"]["items"][0]
    assert cl.post(f"/api/planner/items/{item['id']}/status", json={"status": "done"}).json()["status"] == "done"
    assert cl.post("/api/planner/items/99999/status", json={"status": "done"}).status_code == 404
    assert cl.post("/api/planner/items", json={"level": "year", "title": "x"}).status_code == 422
    assert "Week" in cl.get("/api/status").json()["message"]
    c._sessions.clear()
