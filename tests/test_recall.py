"""K3: LLM-drafted cards → owner approves → SM-2 schedule → one due card per tick → graded by button."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import build_bus
from app.bus import Caller, Forbidden
from app.features.goals.service import InvalidStateError, NotFoundError
from app.features.recall import commands as c
from src.core import config

NOW = datetime(2026, 12, 24, 9, 0)
LLM_REPLY = 'Here you go: [{"q": "What does E5 mean?", "a": "Outdoor fan blocked", "passage": 1}, ' \
            '{"q": "", "a": "dropped"}, {"q": "Filter?", "a": "Every 4 weeks", "passage": 9}]'


@pytest.fixture()
def env(temp_db, tmp_path, monkeypatch):
    from app.features.knowledge import vectors
    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setattr(vectors, "_client", None)
    monkeypatch.setattr(vectors, "embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    clock = {"now": NOW}
    bus = build_bus()
    bus.ports["llm"] = lambda max_tokens=None: (lambda messages: LLM_REPLY)
    bus.ports["clock"] = lambda: clock["now"]
    run = lambda cmd, user: asyncio.run(bus.dispatch(cmd, user))  # noqa: E731
    yield run, clock
    vectors._client = None


def _note(run, uid):
    from app.features.knowledge.commands import IngestNote
    return run(IngestNote(title="AC manual", text="Error E5 means the outdoor fan is blocked. Clean the filter every 4 weeks."),
               Caller(uid, "admin")).note_id


def test_parse_cards_tolerates_prose_and_drops_bad_items():
    assert c.parse_cards(LLM_REPLY, 5) == [("What does E5 mean?", "Outdoor fan blocked", 1), ("Filter?", "Every 4 weeks", 9)]
    assert c.parse_cards("no json here", 5) == [] and c.parse_cards("[not json]", 5) == []


def test_generate_drafts_then_approve_schedules(env, alice):
    run, _ = env
    me = Caller(alice, "admin")
    cards = run(c.GenerateCards(note_id=_note(run, alice)), me)
    assert [x.status for x in cards] == ["draft", "draft"] and cards[0].due_at is None
    a = run(c.ApproveCard(card_id=cards[0].id, answer="The outdoor fan is blocked"), me)
    assert a.status == "active" and a.answer == "The outdoor fan is blocked"
    assert a.due_at == NOW + timedelta(minutes=config.RECALL_FIRST_DELAY_MINUTES)
    assert [x.id for x in run(c.ListCards(status="draft"), me)] == [cards[1].id]


def test_due_card_is_asked_once_then_graded(env, alice):
    run, clock = env
    me = Caller(alice, "admin")
    card = run(c.GenerateCards(note_id=_note(run, alice)), me)[0]
    run(c.ApproveCard(card_id=card.id), me)
    assert run(c.NextDueCard(), me) is None                    # not due yet
    clock["now"] = NOW + timedelta(hours=2)
    assert run(c.NextDueCard(), me).id == card.id
    assert run(c.NextDueCard(), me) is None                    # waiting for an answer: no spam
    graded = run(c.GradeCard(card_id=card.id, grade="good"), me)
    assert (graded.interval_days, graded.repetitions) == (1, 1)
    assert graded.due_at == clock["now"] + timedelta(days=1)
    with pytest.raises(InvalidStateError):                     # a second tap before it is due again
        run(c.GradeCard(card_id=card.id, grade="easy"), me)
    assert run(c.GetCard(card_id=card.id), me).interval_days == 1
    clock["now"] += timedelta(hours=c.AWAIT_HOURS)
    assert run(c.NextDueCard(), me) is None                    # graded → not due for a day
    clock["now"] += timedelta(days=1)
    again = run(c.GradeCard(card_id=card.id, grade="again"), me)
    assert again.interval_days == 0 and again.due_at == clock["now"] + timedelta(minutes=10)   # owner: again = 10 min


def test_unanswered_card_stops_blocking_after_await_window(env, alice):
    run, clock = env
    me = Caller(alice, "admin")
    card = run(c.GenerateCards(note_id=_note(run, alice)), me)[0]
    run(c.ApproveCard(card_id=card.id), me)
    clock["now"] = NOW + timedelta(hours=2)
    run(c.NextDueCard(), me)
    clock["now"] += timedelta(hours=c.AWAIT_HOURS, minutes=1)
    assert run(c.NextDueCard(), me).id == card.id              # asked again


def test_cards_are_private_and_drafts_cannot_be_graded(env, alice, bob):
    run, _ = env
    card = run(c.GenerateCards(note_id=_note(run, alice)), Caller(alice, "admin"))[0]
    with pytest.raises(NotFoundError):
        run(c.ApproveCard(card_id=card.id), Caller(bob, "member"))
    with pytest.raises(NotFoundError):
        run(c.GenerateCards(note_id=card.note_id), Caller(bob, "member"))
    with pytest.raises(InvalidStateError):
        run(c.GradeCard(card_id=card.id, grade="good"), Caller(alice, "admin"))
    with pytest.raises(Forbidden):
        run(c.ListCards(), Caller(999, "demo"))


def test_telegram_buttons_show_then_grade(env, alice, monkeypatch):
    run, clock = env
    from app import bootstrap
    from src.bot import recall, scheduler
    me = Caller(alice, "admin")
    card = run(c.GenerateCards(note_id=_note(run, alice)), me)[0]
    run(c.ApproveCard(card_id=card.id), me)
    clock["now"] = NOW + timedelta(hours=2)
    monkeypatch.setattr(bootstrap, "get_bus", lambda: SimpleNamespace(dispatch=lambda cmd, u: _dispatch(run, cmd, u)))
    monkeypatch.setattr(recall, "get_bus", bootstrap.get_bus)
    monkeypatch.setattr(scheduler, "owner_id", lambda: alice)
    monkeypatch.setattr(config, "ALLOWED_USER_ID", 42)

    sent = []

    class Bot:
        async def send_message(self, chat_id, text, reply_markup=None):
            sent.append((text, reply_markup.inline_keyboard[0][0].callback_data))

    assert asyncio.run(recall.send_due(Bot(), 42, alice, hour_local=23)) == 0     # quiet hours
    assert asyncio.run(recall.send_due(Bot(), 42, alice, hour_local=9)) == 1
    assert sent == [(f"🧠 Ôn bài: {card.question}", f"card:{card.id}:show")]

    edits = []

    def press(data):
        async def answer(): pass
        async def edit(text, reply_markup=None): edits.append((text, reply_markup))
        q = SimpleNamespace(data=data, answer=answer, edit_message_text=edit)
        asyncio.run(recall.on_card_button(SimpleNamespace(callback_query=q, effective_user=SimpleNamespace(id=42)), None))

    press(f"card:{card.id}:show")
    assert card.answer in edits[-1][0] and edits[-1][1].inline_keyboard[0][1].callback_data == f"card:{card.id}:hard"
    press(f"card:{card.id}:easy")
    assert edits[-1][0].endswith("Dễ → ôn lại sau 4 ngày.")   # first easy = 4 days
    press(f"card:{card.id}:good")                              # a second, older message for the same card
    assert edits[-1][0].startswith(f"🧠 {card.question}") and "Thẻ này đã chấm rồi, hẹn ôn lại lúc" in edits[-1][0]
    assert run(c.GetCard(card_id=card.id), me).interval_days == 4   # schedule untouched


async def _dispatch(run, cmd, user):
    return await asyncio.to_thread(run, cmd, user)


def test_web_generate_approve_grade(env, alice, monkeypatch):
    run, _ = env
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    monkeypatch.setattr(config, "RECALL_FIRST_DELAY_MINUTES", 0)   # approved card is due at once
    from app import bootstrap
    from src.core.auth import issue_token
    from src.web.app import app
    bus = bootstrap.get_bus()
    monkeypatch.setitem(bus.ports, "llm", lambda max_tokens=None: (lambda m: LLM_REPLY))
    client = TestClient(app)
    client.cookies.set("ai_token", issue_token("alice"))
    note_id = _note(run, alice)
    r = client.post(f"/api/notes/{note_id}/cards", json={"max_cards": 1})
    assert r.status_code == 201 and len(r.json()) == 1
    cid = r.json()[0]["id"]
    assert client.post(f"/api/cards/{cid}/grade", json={"grade": "good"}).status_code == 409
    assert client.post(f"/api/cards/{cid}/approve", json={}).json()["status"] == "active"
    assert client.post(f"/api/cards/{cid}/grade", json={"grade": "good"}).json()["interval_days"] == 1
    assert client.post(f"/api/cards/{cid}/grade", json={"grade": "good"}).status_code == 409   # not due again yet
    assert client.post("/api/cards/99999/approve", json={}).status_code == 404


def test_quiz_command_asks_now_resends_waiting_and_ignores_strangers(env, alice, monkeypatch):
    run, clock = env
    from app import bootstrap
    from src.bot import recall, scheduler
    me = Caller(alice, "admin")
    monkeypatch.setattr(bootstrap, "get_bus", lambda: SimpleNamespace(dispatch=lambda cmd, u: _dispatch(run, cmd, u)))
    monkeypatch.setattr(recall, "get_bus", bootstrap.get_bus)
    monkeypatch.setattr(scheduler, "owner_id", lambda: alice)
    monkeypatch.setattr(config, "ALLOWED_USER_ID", 42)
    replies = []

    def quiz(user_id=42):
        async def reply_text(text, reply_markup=None, parse_mode=None):
            replies.append((text, reply_markup and reply_markup.inline_keyboard[0][0].callback_data))
        update = SimpleNamespace(effective_user=SimpleNamespace(id=user_id), message=SimpleNamespace(reply_text=reply_text))
        asyncio.run(recall.cmd_quiz(update, None))

    quiz()
    assert replies == [(recall.no_due(), None)]
    card = run(c.GenerateCards(note_id=_note(run, alice)), me)[0]
    run(c.ApproveCard(card_id=card.id), me)
    clock["now"] = NOW + timedelta(hours=2)
    quiz()
    quiz()                                         # unanswered: /quiz shows the same card again, not "nothing due"
    assert replies[1:] == [(f"🧠 Ôn bài: {card.question}", f"card:{card.id}:show")] * 2
    assert run(c.NextDueCard(), me) is None        # the tick still waits for the answer: no spam
    quiz(user_id=7)
    assert len(replies) == 3                       # a stranger gets nothing
