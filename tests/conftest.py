"""Shared fixtures: every test gets its own temporary SQLite DB built by the real migrations."""
from __future__ import annotations

import sqlite3

import pytest

from src.core import config, db, migrate
from src.core.services import user_service


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(config, "SQLITE_PATH", str(path))
    monkeypatch.setattr(db, "_engine", None)          # force a new engine on the temp file
    user_service._cache.clear()
    migrate.run(db_path=str(path))

    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO users (username, password_hash, role) VALUES (?, 'x', ?)",
            [("alice", "admin"), ("bob", "member")],
        )
    yield path

    if db._engine is not None:
        db._engine.dispose()
    user_service._cache.clear()


@pytest.fixture()
def alice(temp_db) -> int:
    return user_service.UserService().get("alice")["id"]


@pytest.fixture()
def bob(temp_db) -> int:
    return user_service.UserService().get("bob")["id"]
