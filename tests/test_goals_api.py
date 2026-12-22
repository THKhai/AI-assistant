"""HTTP layer: auth cookie → user_id scoping, status codes, domain errors → 404/409."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from src.core import config


@pytest.fixture()
def client(temp_db, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    from src.web.app import app
    return TestClient(app)


def _login(client, username):
    from src.core.auth import issue_token
    client.cookies.set("ai_token", issue_token(username))


def test_requires_auth(client):
    assert client.get("/api/goals").status_code == 401


def test_goal_task_flow_and_isolation(client, alice, bob):
    _login(client, "alice")
    r = client.post("/api/goals", json={"title": "Exam", "deadline": (date.today() + timedelta(days=30)).isoformat(), "total_units": 8})
    assert r.status_code == 201
    goal_id = r.json()["id"]

    r = client.post("/api/tasks", json={"title": "Ch 1", "est_minutes": 40, "goal_id": goal_id})
    task_id = r.json()["id"]
    assert client.post(f"/api/tasks/{task_id}/start").json()["status"] == "running"
    assert client.post(f"/api/tasks/{task_id}/start").status_code == 409
    assert client.post(f"/api/tasks/{task_id}/log", json={"minutes": 40, "units_done": 1}).status_code == 201
    assert client.post(f"/api/tasks/{task_id}/extend", json={"minutes": 10}).json()["extended_minutes"] == 10
    pace = client.get(f"/api/goals/{goal_id}/pace").json()
    assert pace["units_done"] == 1 and pace["status"] in {"on_track", "behind"}

    _login(client, "bob")
    assert client.get("/api/goals").json() == []
    assert client.get(f"/api/goals/{goal_id}").status_code == 404
    assert client.post(f"/api/tasks/{task_id}/done").status_code == 404


def test_validation_error_is_422(client, alice):
    _login(client, "alice")
    assert client.post("/api/goals", json={"title": "", "deadline": "2026-12-20"}).status_code == 422
