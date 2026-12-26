"""S3 gate: Telegram handlers go through the bus, so a slow LLM call no longer delays a reminder."""
import asyncio
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.bootstrap import build_bus
from app.features.planner import board, coach
from src.bot import handler, scheduler
from src.core import config, services
from src.tools import goal_tools as t

OWNER = 42
T0 = datetime(2026, 12, 20, 9, 0)


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append(text)


def fake_update(user_id: int, replies: list, text: str = ""):
    async def reply_text(msg, parse_mode=None):
        replies.append(msg)
    return SimpleNamespace(effective_user=SimpleNamespace(id=user_id),
                           message=SimpleNamespace(text=text, reply_text=reply_text))


@pytest.fixture()
def bot_ctx(temp_db, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_USER_ID", OWNER)
    monkeypatch.setattr(config, "EVENING_HOUR", 21)
    monkeypatch.setattr(scheduler, "_last_evening", None)

    def slow_start(self):
        time.sleep(0.5)                       # a blocking DeepSeek call
        return f"plan:{self.kind}"
    monkeypatch.setattr(coach.Coach, "start", slow_start)
    return SimpleNamespace(application=SimpleNamespace(bot_data={"bus": build_bus()}), args=[])


def test_slow_llm_does_not_delay_a_reminder(alice, bot_ctx):
    task = t.create_task(alice, t.CreateTaskIn(title="Review chapter 3", est_minutes=40))
    services.goals.start_task(alice, task.id, now=T0)
    replies, bot = [], FakeBot()

    async def main():
        daily = asyncio.create_task(handler._planner("daily")(fake_update(OWNER, replies), bot_ctx))
        await asyncio.sleep(0.05)             # /daily is now inside the slow call
        start = time.perf_counter()
        sent = await scheduler.run_tick(bot, 123, alice, T0 + timedelta(minutes=31), datetime(2026, 12, 20, 10, 0))
        took = time.perf_counter() - start
        still_running = not daily.done()
        await daily
        return sent, took, still_running

    sent, took, still_running = asyncio.run(main())
    assert sent == 1 and "còn 9 phút" in bot.sent[0]
    assert still_running and took < 0.25       # the reminder went out while the LLM call was still running
    assert replies == ["plan:daily"]


def test_stranger_is_ignored_and_nothing_runs(bot_ctx, monkeypatch):
    called = []
    monkeypatch.setattr(board, "status_text", lambda *a, **k: called.append(1) or "x")
    replies = []
    asyncio.run(handler.cmd_status(fake_update(OWNER + 1, replies), bot_ctx))
    asyncio.run(handler.cmd_ask(fake_update(OWNER + 1, replies), SimpleNamespace(**{**vars(bot_ctx), "args": ["hi"]})))
    assert replies == [] and called == []


def test_owner_gets_progress_then_answer(bot_ctx, alice, monkeypatch):
    from app.features.knowledge import ask as answering, search
    monkeypatch.setattr(config, "BOT_OWNER_USERNAME", "alice")
    seen = []
    monkeypatch.setattr(search, "hybrid", lambda s, uid, kb, q, k=None: seen.append((uid, kb, q)) or [])
    replies = []
    ctx = SimpleNamespace(**{**vars(bot_ctx), "args": ["what", "is", "RAG"]})
    asyncio.run(handler.cmd_ask(fake_update(OWNER, replies), ctx))
    assert replies == ["Searching...", answering.NOT_FOUND]
    assert seen == [(alice, "personal", "what is RAG")]


def test_unlinked_owner_is_told_why_instead_of_not_found(bot_ctx, monkeypatch):
    from app.features.knowledge import search
    monkeypatch.setattr(config, "BOT_OWNER_USERNAME", "")
    seen = []
    monkeypatch.setattr(search, "hybrid", lambda *a, **k: seen.append(a) or [])
    replies = []
    asyncio.run(handler.cmd_ask(fake_update(OWNER, replies), SimpleNamespace(**{**vars(bot_ctx), "args": ["hi"]})))
    assert replies == [handler.tg_markdown(handler.UNLINKED)] and seen == []


def test_progress_hint_timeout_does_not_kill_the_command(bot_ctx, alice, monkeypatch):
    from telegram.error import TimedOut
    from app.features.knowledge import ask as answering, search
    monkeypatch.setattr(config, "BOT_OWNER_USERNAME", "alice")
    monkeypatch.setattr(search, "hybrid", lambda *a, **k: [])
    replies = []
    update = fake_update(OWNER, replies)

    async def flaky(msg, parse_mode=None):
        if msg == "Searching...":
            raise TimedOut()
        replies.append(msg)
    update.message.reply_text = flaky
    asyncio.run(handler.cmd_ask(update, SimpleNamespace(**{**vars(bot_ctx), "args": ["hi"]})))
    assert replies == [answering.NOT_FOUND]


def test_tg_markdown_keeps_underscores_inside_words():
    assert handler.tg_markdown("Saved: QC_test_B and snake_case_name") == r"Saved: QC\_test\_B and snake\_case\_name"
    assert handler.tg_markdown("_Send /done when ready._") == "_Send /done when ready._"
    assert handler.tg_markdown("fan blocked [1]\n\nSources: [1] [QC-TEST] Plants") == \
        r"fan blocked \[1]" + "\n\nSources: " + r"\[1] \[QC-TEST] Plants"
    assert handler.tg_markdown("*bold* stays") == "*bold* stays"


def test_reply_retries_once_on_connect_error_not_on_timeout():
    from telegram.error import NetworkError, TimedOut

    class Msg:
        def __init__(self, errors):
            self.errors, self.sent = list(errors), []

        async def reply_text(self, text, parse_mode=None):
            if self.errors:
                raise self.errors.pop(0)
            self.sent.append(text)

    m = Msg([NetworkError("ConnectError")])
    asyncio.run(handler._reply(m, "board"))
    assert m.sent == ["board"]                                   # second try went out

    m = Msg([TimedOut()])
    with pytest.raises(TimedOut):
        asyncio.run(handler._reply(m, "board"))
    assert m.sent == []                                          # no retry: it may have been delivered

    m = Msg([NetworkError("a"), NetworkError("b")])
    with pytest.raises(NetworkError):
        asyncio.run(handler._reply(m, "board"))                  # gives up after one retry; on_error replies
