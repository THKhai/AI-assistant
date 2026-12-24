"""A bot that fails to start (bad token, no network) must not stop the web app."""
import asyncio

from src.bot import embedded
from src.core import config


class _Boom:
    post_init = None
    post_shutdown = None
    updater = None
    running = False

    async def initialize(self):
        raise RuntimeError("The token `123:SECRET` was rejected by the server.")

    async def shutdown(self):
        pass


def test_start_failure_returns_none_and_hides_token(monkeypatch, caplog):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:SECRET")
    import src.bot.handler as handler
    monkeypatch.setattr(handler, "build_app", lambda: _Boom())
    assert asyncio.run(embedded.start()) is None
    assert "SECRET" not in caplog.text
