"""QC edge cases for planner v2 (commits 6fb4d36, 681ab5e). Tests marked BUG fail on purpose until the feature is fixed."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.features.planner import board
from app.features.planner import commands as c
from src.core import config
from tests.test_planner_v2 import REPLIES, _chat, fake_llm, run  # noqa: F401  (run is a fixture)


@pytest.fixture()
def web(temp_db, monkeypatch):
    """TestClient factory: web(username) → client signed in as that user."""
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    with sqlite3.connect(temp_db) as conn:
        conn.execute("INSERT INTO users (username, password_hash, role) VALUES ('demo', 'x', 'demo')")
    import src.web.app as app_module
    from app.bootstrap import get_bus
    from src.core.auth import issue_token
    c._sessions.clear()
    get_bus().ports["llm"] = fake_llm(REPLIES)

    def client(username: str) -> TestClient:
        cl = TestClient(app_module.app)
        cl.cookies.set("ai_token", issue_token(username))
        return cl
    yield client
    c._sessions.clear()


# ── roles over HTTP ──

@pytest.mark.parametrize("method,path,body", [
    ("get", "/api/planner/overview", None),
    ("get", "/api/planner/status", None),
    ("post", "/api/planner/start", {"kind": "daily"}),
    ("post", "/api/planner/reply", {"text": "hi"}),
    ("post", "/api/planner/done", None),
    ("post", "/api/planner/items", {"level": "week", "title": "x"}),
    ("post", "/api/planner/items/1/status", {"status": "done"}),
    ("delete", "/api/planner/items/1", None),
])
def test_demo_gets_403_not_500_on_every_planner_route(web, method, path, body):
    r = getattr(web("demo"), method)(path, **({"json": body} if body else {}))
    assert r.status_code == 403, r.text


def test_anonymous_gets_401(web, temp_db):
    assert TestClient(__import__("src.web.app", fromlist=["app"]).app).get("/api/planner/overview").status_code == 401


def test_member_can_plan_and_cannot_touch_admin_items(web):
    admin, member = web("alice"), web("bob")
    item = admin.post("/api/planner/items", json={"level": "month", "title": "Admin goal"}).json()
    assert member.get("/api/planner/overview").json()["month"]["items"] == []
    assert member.post(f"/api/planner/items/{item['id']}/status", json={"status": "done"}).status_code == 404
    assert member.delete(f"/api/planner/items/{item['id']}").status_code == 404
    assert member.post("/api/planner/items", json={"level": "week", "title": "Mine"}).status_code == 200


def test_session_started_on_web_continues_and_ends_on_same_user_only(web):
    alice, bob = web("alice"), web("bob")
    alice.post("/api/planner/start", json={"kind": "weekly"})
    assert bob.post("/api/planner/done").json()["message"].startswith("No planning chat")
    assert alice.get("/api/planner/overview").json()["session"]["kind"] == "weekly"


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "x" * 4001}, {}])
def test_reply_validation(web, body):
    assert web("alice").post("/api/planner/reply", json=body).status_code == 422


@pytest.mark.parametrize("body", [{"level": "week", "title": ""}, {"level": "week", "title": "x" * 201},
                                  {"level": "day", "title": "x"}])
def test_item_validation(web, body):
    assert web("alice").post("/api/planner/items", json=body).status_code == 422


def test_item_status_rejects_unknown_value(web):
    item = web("alice").post("/api/planner/items", json={"level": "week", "title": "A"}).json()
    assert web("alice").post(f"/api/planner/items/{item['id']}/status", json={"status": "archived"}).status_code == 422


def test_deleted_item_cannot_be_updated_or_deleted_again(web):
    cl = web("alice")
    item = cl.post("/api/planner/items", json={"level": "week", "title": "A"}).json()
    assert cl.delete(f"/api/planner/items/{item['id']}").status_code == 200
    assert cl.delete(f"/api/planner/items/{item['id']}").status_code == 404
    assert cl.post(f"/api/planner/items/{item['id']}/status", json={"status": "done"}).status_code == 404


def test_deleted_item_title_can_be_added_again(web):
    cl = web("alice")
    item = cl.post("/api/planner/items", json={"level": "week", "title": "A"}).json()
    cl.delete(f"/api/planner/items/{item['id']}")
    assert "id" in cl.post("/api/planner/items", json={"level": "week", "title": "A"}).json()


def test_markdown_chars_in_titles_survive_status(run, alice):
    run(c.AddPlanItem(level="week", title="fix *bold_ [link](x)"), alice)
    assert "fix *bold_ [link](x)" in run(c.PlannerStatus(), alice)


# ── BUG: whitespace-only item title ──

def test_BUG_whitespace_title_is_rejected_not_reported_as_duplicate(web):
    """POST /api/planner/items {"title": "   "} returns 200 {"duplicate": true}: nothing with that title exists."""
    r = web("alice").post("/api/planner/items", json={"level": "week", "title": "   "})
    assert r.status_code == 422, r.json()


# ── BUG: evening check-in copies unfinished tasks instead of moving them ──

def test_BUG_evening_moves_unfinished_task_instead_of_copying_it(run, alice):
    """Commit 6fb4d36: "evening marks tasks done and moves the rest to tomorrow".
    Actual: the unfinished task stays pending today AND a new copy is created for tomorrow."""
    _chat(run, alice, "daily")                     # today: "LangGraph chapter 2", "TOEIC listening"
    run(c.StartPlanner(kind="evening"), alice)
    c._sessions[alice].llm = fake_llm({**REPLIES, "evening": '{"done": ["LangGraph chapter 2"], '
                                       '"tomorrow": [{"title": "TOEIC listening", "minutes": 30, "start": "09:00"}]}'})
    run(c.PlannerReply(text="chapter 2 done, TOEIC moves"), alice)
    run(c.EndPlanner(), alice)

    o = board.overview(alice)
    open_toeic = [t for t in o["today"]["tasks"] + o["tomorrow"]["tasks"]
                  if t["title"] == "TOEIC listening" and t["status"] != "done"]
    assert len(open_toeic) == 1, f"{len(open_toeic)} open copies: {[(t['start_at'], t['status']) for t in open_toeic]}"


# ── BUG: a second daily /done duplicates tasks (items dedup, tasks do not) ──

def test_BUG_daily_done_twice_does_not_duplicate_tasks(run, alice):
    """board.add_items skips titles already saved "so a re-run /done adds nothing twice"; daily tasks do not."""
    _chat(run, alice, "daily")
    again = _chat(run, alice, "daily")
    titles = [t["title"] for t in board.overview(alice)["today"]["tasks"]]
    assert again["saved"] == 0 and len(titles) == 2, titles
