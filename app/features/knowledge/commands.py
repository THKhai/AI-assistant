"""Knowledge commands (K1): per-user notes, hybrid search, cited answers.

Handlers are sync and run off the event loop via the bus. SQL rows are written through
ctx.uow (one commit per command); vectors go to Chroma just before that commit, so a
failed embed rolls the SQL back. An orphan vector after a failed commit is harmless:
every hit is re-checked against SQL.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.bus import Command, Context, Forbidden
from app.features.knowledge import ask as answering
from app.features.knowledge import search, store, vectors
from src.core import config
from src.core.models import User


class IngestNote(Command):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=500_000)
    source_type: Literal["md", "txt", "json", "chat"] = "md"
    uri: Optional[str] = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    kb: Literal["personal", "demo"] = "personal"


class IngestOut(BaseModel):
    note_id: int
    chunks: int
    duplicate: bool


class IngestFolder(Command):
    """Ingest every *.json / *.md / *.txt under a server folder (CLI and Telegram /ingest)."""
    path: Optional[str] = None                     # None → data/raw
    kb: Literal["personal", "demo"] = "personal"


class Ask(Command):
    question: str = Field(min_length=1, max_length=2000)


class AskOut(BaseModel):
    answer: str
    sources: list[dict]
    message: str                                   # answer + "Sources: …" for chat UIs


def _require_user(ctx: Context) -> int:
    if ctx.uow.session.get(User, ctx.user.id) is None:
        # Telegram without BOT_OWNER_USERNAME still sends the Telegram id (S3 shortcut)
        raise LookupError("no app user for this caller; set BOT_OWNER_USERNAME or link Telegram")
    return ctx.user.id


def _ingest(ctx: Context, title: str, body: str, source_type: str, uri: str | None,
            tags: list[str], kb: str) -> IngestOut:
    if kb == "demo" and ctx.user.role != "admin":
        raise Forbidden("only an admin can change the demo notes")
    uid = _require_user(ctx)
    s = ctx.uow.session
    dup = store.find_duplicate(s, uid, store.content_hash(body))
    if dup:
        return IngestOut(note_id=dup.id, chunks=0, duplicate=True)
    note, chunks = store.add_note(s, uid, kb, title, body, source_type, uri, tags)
    vectors.add(None if kb == "demo" else uid, kb, [c.id for c in chunks], [c.text for c in chunks])
    return IngestOut(note_id=note.id, chunks=len(chunks), duplicate=False)


def ingest_note(cmd: IngestNote, ctx: Context) -> IngestOut:
    return _ingest(ctx, cmd.title, cmd.text, cmd.source_type, cmd.uri, cmd.tags, cmd.kb)


def _read(path: Path) -> tuple[str, str, list[str], str | None] | None:
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        body = data.get("content", "")
        return (data.get("title") or path.stem, body, list(data.get("tags", [])), data.get("source") or None) if body else None
    body = path.read_text(encoding="utf-8")
    first = body.lstrip().splitlines()[0] if body.strip() else ""
    title = first.lstrip("#").strip() if first.startswith("#") else path.stem   # markdown "# Title" wins
    return (title, body, [], None) if body.strip() else None


def ingest_folder(cmd: IngestFolder, ctx: Context) -> dict:
    root = Path(cmd.path or config.RAW_DATA_PATH)
    result = {"indexed": 0, "skipped": 0, "errors": []}
    for path in sorted(p for p in root.rglob("*") if p.suffix in (".json", ".md", ".txt")):
        try:
            parsed = _read(path)
            if parsed is None:
                result["skipped"] += 1
                continue
            title, body, tags, uri = parsed
            out = _ingest(ctx, title, body, path.suffix.lstrip("."), uri or path.name, tags, cmd.kb)
            result["skipped" if out.duplicate else "indexed"] += 1
        except (Forbidden, LookupError):
            raise
        except Exception as exc:            # one bad file must not stop the folder
            result["errors"].append(f"{path.name}: {exc}")
    return result


def ask(cmd: Ask, ctx: Context) -> AskOut:
    user_id, kb = search.scope(ctx.user)
    hits = search.hybrid(ctx.uow.session, user_id, kb, cmd.question)
    max_tokens = config.DEMO_MAX_TOKENS if ctx.user.role == "demo" else None
    result = answering.answer(cmd.question, hits, ctx.ports["llm"](max_tokens))
    return AskOut(**result, message=answering.format_message(result))


class ListNotes(Command):
    """The caller's own notes, newest first, with chunk and card counts (web library)."""


def list_notes(cmd: ListNotes, ctx: Context) -> list[dict]:
    from sqlalchemy import text
    rows = ctx.uow.session.execute(text("""
        SELECT n.id, n.title, n.source_type, n.tags, n.created_at,
               (SELECT COUNT(*) FROM note_chunks c WHERE c.note_id = n.id AND c.deleted = 0) AS chunks,
               (SELECT COUNT(*) FROM cards k WHERE k.note_id = n.id AND k.deleted = 0) AS cards
        FROM notes n WHERE n.user_id = :uid AND n.kb = 'personal' AND n.deleted = 0
        ORDER BY n.id DESC"""), {"uid": ctx.user.id}).mappings().all()
    return [dict(r) for r in rows]


HANDLERS = {IngestNote: ingest_note, IngestFolder: ingest_folder, Ask: ask, ListNotes: list_notes}
