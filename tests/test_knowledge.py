"""K1: per-user notes, FTS5 + vector hybrid search (RRF), cited answers, isolation, demo scope."""
import asyncio
import hashlib
import math
import re

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import build_bus
from app.bus import Caller, Forbidden
from app.features.knowledge import ask as answering, store, vectors
from app.features.knowledge.commands import Ask, IngestFolder, IngestNote
from app.features.knowledge.fusion import rrf
from src.core import config

DIM = 64


def fake_embed(text: str) -> list[float]:
    """Deterministic bag-of-words vector: shared words → similar vectors. No model download."""
    v = [0.0] * DIM
    for w in re.findall(r"\w+", text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


@pytest.fixture()
def kb(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setattr(vectors, "_client", None)
    monkeypatch.setattr(vectors, "embed_texts", lambda texts: [fake_embed(t) for t in texts])
    monkeypatch.setattr(vectors, "embed_query", fake_embed)
    llm_calls = []

    def llm(max_tokens=None):
        def chat(messages):
            llm_calls.append((max_tokens, messages))
            return "Answer from notes [1]"
        return chat

    bus = build_bus()
    bus.ports["llm"] = llm
    run = lambda cmd, user: asyncio.run(bus.dispatch(cmd, user))  # noqa: E731
    yield run, llm_calls
    vectors._client = None


AC_NOTE = ("Air conditioner manual", "Error code E5 means the outdoor fan is blocked. Clean the filter every month.")
RAG_NOTE = ("RAG notes", "BM25 ranks documents by keyword overlap. Vector search ranks by embedding similarity.")


def test_rrf_prefers_items_found_by_both():
    assert [i for i, _ in rrf([[1, 2, 3], [3, 4]])] == [3, 1, 2, 4]
    assert rrf([]) == []


def test_fts_query_neutralises_fts_syntax():
    assert store.fts_query('E5 OR "x" NEAR(a b)*; DROP') == '"e5" OR "near" OR "drop"'
    assert store.fts_query("?!") == "" and store.fts_query("how do I") == ""


def test_ingest_dedupes_and_ask_cites_own_note(kb, alice):
    run, calls = kb
    me = Caller(alice, "admin")
    first = run(IngestNote(title=AC_NOTE[0], text=AC_NOTE[1]), me)
    assert first.chunks >= 1 and not first.duplicate
    assert run(IngestNote(title="same text again", text=AC_NOTE[1]), me).duplicate

    out = run(Ask(question="What does error E5 mean?"), me)
    assert out.answer == "Answer from notes [1]"
    assert out.sources[0]["title"] == AC_NOTE[0]
    assert "[1] Air conditioner manual" in out.message
    _, messages = calls[-1]
    assert "E5" in messages[1][1] and messages[0][0] == "system"


def test_keyword_search_finds_exact_codes(kb, alice):
    run, _ = kb
    run(IngestNote(title=AC_NOTE[0], text=AC_NOTE[1]), Caller(alice, "admin"))
    run(IngestNote(title=RAG_NOTE[0], text=RAG_NOTE[1]), Caller(alice, "admin"))
    from app.ports.db import UnitOfWork
    with UnitOfWork() as uow:
        ids = store.keyword_search(uow.session, alice, "personal", "e5", 5)
        hits = store.hits(uow.session, alice, "personal", ids)
    assert [h.title for h in hits] == [AC_NOTE[0]]


def test_users_never_see_each_others_notes(kb, alice, bob):
    run, calls = kb
    run(IngestNote(title=AC_NOTE[0], text=AC_NOTE[1]), Caller(alice, "admin"))
    out = run(Ask(question="error E5 outdoor fan"), Caller(bob, "member"))
    assert out.answer == answering.NOT_FOUND and out.sources == []
    assert calls == []                         # no passages → no paid LLM call


def test_demo_sees_only_demo_notes_and_cannot_write(kb, alice, bob):
    run, calls = kb
    run(IngestNote(title=AC_NOTE[0], text=AC_NOTE[1]), Caller(alice, "admin"))
    run(IngestNote(title=RAG_NOTE[0], text=RAG_NOTE[1], kb="demo"), Caller(alice, "admin"))
    demo = Caller(999, "demo")
    assert run(Ask(question="error E5"), demo).sources == []
    out = run(Ask(question="How does BM25 rank documents?"), demo)
    assert out.sources[0]["title"] == RAG_NOTE[0]
    assert calls[-1][0] == config.DEMO_MAX_TOKENS
    with pytest.raises(Forbidden):
        run(IngestNote(title="x", text="y"), demo)
    with pytest.raises(Forbidden):
        run(IngestNote(title="x", text="y", kb="demo"), Caller(bob, "member"))


def test_ingest_folder_reads_json_and_markdown(kb, alice, tmp_path):
    run, _ = kb
    folder = tmp_path / "raw"
    folder.mkdir()
    (folder / "a.json").write_text('{"title": "Json note", "content": "LangGraph interrupt pauses a graph."}', encoding="utf-8")
    (folder / "b.md").write_text("# SM-2\nEase factor starts at 2.5.", encoding="utf-8")
    (folder / "empty.json").write_text('{"title": "no content"}', encoding="utf-8")
    r = run(IngestFolder(path=str(folder)), Caller(alice, "admin"))
    assert (r["indexed"], r["skipped"], r["errors"]) == (2, 1, [])
    assert run(IngestFolder(path=str(folder)), Caller(alice, "admin"))["skipped"] == 3
    assert run(Ask(question="ease factor 2.5"), Caller(alice, "admin")).sources[0]["title"] == "SM-2"


def test_web_notes_and_ask(kb, alice, monkeypatch):
    monkeypatch.setattr(config, "JWT_SECRET", "t" * 64)
    from app import bootstrap
    from src.core.auth import issue_token
    from src.web.app import app
    monkeypatch.setitem(bootstrap.get_bus().ports, "llm", lambda max_tokens=None: (lambda m: "web answer [1]"))
    c = TestClient(app)
    c.cookies.set("ai_token", issue_token("alice"))
    r = c.post("/api/notes", json={"title": AC_NOTE[0], "text": AC_NOTE[1]})
    assert r.status_code == 201 and r.json()["chunks"] >= 1
    r = c.post("/api/ask", json={"question": "error E5?"})
    assert r.status_code == 200 and r.json()["sources"][0]["title"] == AC_NOTE[0]
    assert r.json()["answer"] == "web answer [1]"
    notes = c.get("/api/notes").json()
    assert [(n["title"], n["chunks"], n["cards"]) for n in notes] == [(AC_NOTE[0], 1, 0)]
    # bad input is a clean 422, never a 500 or a 200 carrying pydantic internals (QC 2026-12-26)
    for body in ({"title": "", "text": ""}, {"title": "t", "text": ""}):
        assert c.post("/api/notes", json=body).status_code == 422
    for q in ("", "   ", "x" * 2001):
        r = c.post("/api/ask", json={"question": q})
        assert r.status_code == 422 and "errors.pydantic.dev" not in r.text
