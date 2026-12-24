"""B4 gate: demo never reads owner data, N+1-th question -> 429, reset wipes demo data,
pending sign-up cannot log in until approved."""
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.core import config, services
from src.web import app as web


@pytest.fixture()
def client(temp_db, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")   # no real Telegram call from tests
    web._ip_hits.clear()
    return TestClient(web.app)


@pytest.fixture()
def fake_llm(monkeypatch):
    """Records which LLM cap and RAG collection each call used; never calls DeepSeek."""
    calls = []

    class LLM:
        def __init__(self, max_tokens): self.max_tokens = max_tokens
        def chat(self, messages):
            calls.append(("chat", self.max_tokens))
            return SimpleNamespace(message=SimpleNamespace(content="ok"))

    from app import bootstrap
    from app.features.knowledge import search
    from app.features.knowledge.store import Hit
    scope = {}

    def fake_hybrid(session, user_id, kb, question, k=None):
        scope["kb"] = kb
        return [Hit(1, 1, "sample", None, None, "text")]

    def fake_rag_llm(max_tokens=None):
        def chat(messages):
            calls.append(("ask", scope["kb"], max_tokens))
            return "ok"
        return chat

    monkeypatch.setattr(web, "get_llm", lambda max_tokens=None: LLM(max_tokens))
    monkeypatch.setattr(search, "hybrid", fake_hybrid)
    monkeypatch.setitem(bootstrap.get_bus().ports, "llm", fake_rag_llm)
    return calls


def _demo_login(client) -> str:
    r = client.post("/login/demo", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    return client.get("/api/me").json()["username"]


def test_demo_gets_own_sample_data_and_no_owner_data(client, alice):
    services.goals.create_goal(alice, "Owner secret goal", __import__("datetime").date(2026, 12, 31), 5)
    name = _demo_login(client)
    assert name.startswith("demo-")
    assert client.get("/api/me").json()["role"] == "demo"

    titles = [g["title"] for g in client.get("/api/goals").json()]
    assert titles and "Owner secret goal" not in titles
    assert any(g["status"] == "behind" for g in client.get("/api/briefing").json()["goals"])

    # owner-only and account endpoints are closed
    assert client.post("/api/planner/start", json={"kind": "daily"}).status_code == 403
    assert client.get("/api/status").status_code == 403
    assert client.post("/api/gendb").status_code == 403
    assert client.get("/api/admin/users").status_code == 403
    assert client.post("/api/me/password", json={"current_password": "x", "new_password": "y" * 8}).status_code == 403
    assert client.post("/api/me/totp/setup").status_code == 403


def test_demo_rag_uses_demo_collection_and_quota(client, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "DEMO_DAILY_QUESTIONS", 2)
    _demo_login(client)
    assert client.post("/api/ask", json={"question": "q"}).status_code == 200
    assert fake_llm[-1] == ("ask", "demo", config.DEMO_MAX_TOKENS)
    assert client.post("/api/chat", json={"message": "hi", "session_id": "s"}).status_code == 200
    assert fake_llm[-1] == ("chat", config.DEMO_MAX_TOKENS)

    r = client.post("/api/chat", json={"message": "hi", "session_id": "s"})
    assert r.status_code == 429 and r.json()["error"] is True
    assert len(fake_llm) == 2   # the refused call never reached the LLM


def test_global_demo_cap(client, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "DEMO_GLOBAL_DAILY", 1)
    _demo_login(client)
    assert client.post("/api/ask", json={"question": "q"}).status_code == 200
    client.cookies.clear()
    _demo_login(client)   # a second demo visitor
    assert client.post("/api/ask", json={"question": "q"}).status_code == 429


def test_owner_uses_personal_kb_without_quota(client, alice, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "DEMO_DAILY_QUESTIONS", 0)
    from src.core.auth import issue_token
    client.cookies.set("ai_token", issue_token("alice"))
    assert client.post("/api/ask", json={"question": "q"}).status_code == 200
    assert fake_llm[-1] == ("ask", "personal", None)


def test_chat_history_is_namespaced_per_user(client, alice, bob, fake_llm):
    from src.core.auth import issue_token
    client.cookies.set("ai_token", issue_token("alice"))
    client.post("/api/chat", json={"message": "alice secret", "session_id": "same"})
    assert services.conversations.get_recent("same") == []           # raw id is not used
    assert services.conversations.get_recent(f"u{bob}:same") == []   # bob cannot reach it
    assert services.conversations.get_recent(f"u{alice}:same")[0]["content"] == "alice secret"


def test_reset_removes_demo_accounts_only(client, alice, temp_db, fake_llm):
    _demo_login(client)
    client.post("/api/chat", json={"message": "hi", "session_id": "s"})
    assert services.demo.reset() == 1
    with sqlite3.connect(temp_db) as c:
        assert c.execute("SELECT COUNT(*) FROM users WHERE role='demo'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM goals").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM llm_usage").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2   # alice + bob kept
    assert client.get("/api/me").status_code == 401   # old demo cookie is dead


def test_demo_login_rate_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_PER_IP_HOURLY", 1)
    _demo_login(client)
    r = client.post("/login/demo", follow_redirects=False)
    assert r.headers["location"].startswith("/login?error=")


def test_signup_pending_then_approved(client, alice):
    r = client.post("/signup", data={"username": "carol", "password": "longenough"}, follow_redirects=False)
    assert r.headers["location"] == "/signup?ok=1"
    assert services.users.get("carol")["status"] == "pending"

    r = client.post("/login", data={"username": "carol", "password": "longenough"}, follow_redirects=False)
    assert "approval" in r.headers["location"] and "ai_token" not in r.cookies

    from src.core.auth import issue_token
    client.cookies.set("ai_token", issue_token("alice"))
    assert client.post("/api/admin/users/carol/approve").json() == {"ok": True}
    client.cookies.clear()

    r = client.post("/login", data={"username": "carol", "password": "longenough"}, follow_redirects=False)
    assert r.headers["location"] == "/" and "ai_token" in r.cookies
    client.cookies.set("ai_token", r.cookies["ai_token"])
    assert client.get("/api/goals").json() == []           # own data only
    assert client.get("/api/status").status_code == 200    # planner v2: every account plans its own board


def test_signup_does_not_reveal_taken_names_and_validates(client, alice):
    r = client.post("/signup", data={"username": "alice", "password": "longenough"}, follow_redirects=False)
    assert r.headers["location"] == "/signup?ok=1"
    assert services.users.get("alice")["role"] == "admin"   # untouched
    for bad in ({"username": "demo-x", "password": "longenough"}, {"username": "ab", "password": "longenough"},
                {"username": "dave", "password": "short"}):
        r = client.post("/signup", data=bad, follow_redirects=False)
        assert r.headers["location"].startswith("/signup?error=")


def test_rejected_user_cannot_log_in(client, alice):
    client.post("/signup", data={"username": "erin", "password": "longenough"})
    from src.core.auth import issue_token
    client.cookies.set("ai_token", issue_token("alice"))
    assert client.post("/api/admin/users/erin/reject").json() == {"ok": True}
    assert client.post("/api/admin/users/alice/reject").status_code == 400
    client.cookies.clear()
    r = client.post("/login", data={"username": "erin", "password": "longenough"}, follow_redirects=False)
    assert "not%20approved" in r.headers["location"]
