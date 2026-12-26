"""S4: `main.py both` starts the bot on FastAPI's own event loop and stops it cleanly."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.core import config


class FakeBotApp:
    def __init__(self, calls):
        self.calls, self.running = calls, False

        async def start_polling(drop_pending_updates=False):
            calls.append("polling")
            self.updater.running = True

        async def stop_updater():
            calls.append("stop_polling")
            self.updater.running = False

        self.updater = SimpleNamespace(running=False, start_polling=start_polling, stop=stop_updater)

        async def post_init(app):
            calls.append("post_init")

        async def post_shutdown(app):
            calls.append("post_shutdown")

        self.post_init, self.post_shutdown = post_init, post_shutdown

    async def initialize(self):
        self.calls.append("initialize")

    async def start(self):
        self.calls.append("start")
        self.running = True

    async def stop(self):
        self.calls.append("stop")
        self.running = False

    async def shutdown(self):
        self.calls.append("shutdown")


@pytest.fixture()
def web(temp_db, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    calls: list[str] = []
    import src.bot.handler as handler
    monkeypatch.setattr(handler, "build_app", lambda: FakeBotApp(calls))
    from src.web.app import app
    return app, calls


def test_both_mode_runs_bot_lifecycle_in_order(web, monkeypatch):
    app, calls = web
    monkeypatch.setattr(config, "RUN_BOT_IN_WEB", True)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:fake")
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert calls == ["initialize", "post_init", "start", "polling"]
    assert calls[4:] == ["stop_polling", "stop", "post_shutdown", "shutdown"]


def test_web_mode_does_not_start_bot(web, monkeypatch):
    app, calls = web
    monkeypatch.setattr(config, "RUN_BOT_IN_WEB", False)
    with TestClient(app):
        pass
    assert calls == []


def test_missing_token_keeps_web_running(web, monkeypatch):
    app, calls = web
    monkeypatch.setattr(config, "RUN_BOT_IN_WEB", True)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert calls == []


def test_startup_warms_the_embedder_in_the_background(web, monkeypatch):
    import sys
    import time
    app, _ = web
    loaded = []
    monkeypatch.setattr(config, "RUN_BOT_IN_WEB", False)
    monkeypatch.setattr(config, "EMBED_WARMUP", True)
    # a stand-in module: importing the real one pulls in torch (~1 min cold)
    fake = SimpleNamespace(get_embedder=lambda: time.sleep(0.3) or loaded.append(1))
    monkeypatch.setitem(sys.modules, "src.core.embedder", fake)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200   # answers while the model is still loading
        assert loaded == []
        deadline = time.time() + 5
        while not loaded and time.time() < deadline:
            time.sleep(0.05)
    assert loaded == [1]
