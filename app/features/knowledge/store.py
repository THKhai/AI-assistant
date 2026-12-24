"""SQL side of the knowledge store: notes, chunks, FTS5 keyword search. Uses the caller's Session (UoW)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from sqlalchemy import text as sql
from sqlmodel import Session, select

from src.core import config
from src.core.models import Note, NoteChunk


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    note_id: int
    title: str
    uri: str | None
    page: int | None
    text: str


def content_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def split(text: str) -> list[str]:
    from llama_index.core.node_parser import SentenceSplitter
    splitter = SentenceSplitter(chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP)
    return [c for c in splitter.split_text(text) if c.strip()]


def find_duplicate(s: Session, user_id: int, h: str) -> Note | None:
    return s.exec(select(Note).where(Note.user_id == user_id, Note.content_hash == h, Note.deleted == 0)).first()


def add_note(s: Session, user_id: int, kb: str, title: str, body: str, source_type: str,
             uri: str | None, tags: list[str]) -> tuple[Note, list[NoteChunk]]:
    note = Note(user_id=user_id, kb=kb, title=title, uri=uri, source_type=source_type,
                content_hash=content_hash(body), tags=json.dumps(tags, ensure_ascii=False))
    s.add(note)
    s.flush()                                       # note.id needed for the chunks
    chunks = [NoteChunk(note_id=note.id, user_id=user_id, ord=i, text=t) for i, t in enumerate(split(body))]
    s.add_all(chunks)
    s.flush()                                       # chunk ids → FTS rows via trigger, Chroma ids
    return note, chunks


# Question words that match almost every note; OR-ing them makes "not in your notes" impossible (K2 eval).
STOPWORDS = frozenset("""
a an and are as at be best but by can could did do does for from had has have how i if in is it its
me my of on or should that the their them then there these they this to was what when where which who
why will with would you your
anh bao bạn các cách cái có của cho chưa đã để được gì hay hãy không là làm lúc mà mấy nào này nên
nhiêu những như ở ra sao thì thế trong và về vì với
""".split())


def fts_query(question: str) -> str:
    """User text → safe FTS5 query: content words quoted, OR-ed (no FTS syntax from the user gets through)."""
    words = [w for w in re.findall(r"\w+", question.lower()) if len(w) > 1 and w not in STOPWORDS]
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words))


def _scope_sql(user_id: int | None, kb: str) -> tuple[str, dict]:
    if kb == "demo":
        return "n.kb = 'demo'", {}
    return "n.kb = 'personal' AND n.user_id = :uid", {"uid": user_id}


def keyword_search(s: Session, user_id: int | None, kb: str, question: str, k: int) -> list[int]:
    q = fts_query(question)
    if not q:
        return []
    where, params = _scope_sql(user_id, kb)
    rows = s.exec(sql(f"""
        SELECT c.id FROM note_chunks_fts
        JOIN note_chunks c ON c.id = note_chunks_fts.rowid
        JOIN notes n ON n.id = c.note_id
        WHERE note_chunks_fts MATCH :q AND c.deleted = 0 AND n.deleted = 0 AND {where}
        ORDER BY bm25(note_chunks_fts) LIMIT :k"""), params={"q": q, "k": k, **params}).all()
    return [r[0] for r in rows]


def hits(s: Session, user_id: int | None, kb: str, chunk_ids: list[int]) -> list[Hit]:
    """Load chunks by id, keeping the given order, and re-check the scope (defence in depth)."""
    if not chunk_ids:
        return []
    where, params = _scope_sql(user_id, kb)
    ids = ",".join(str(int(i)) for i in chunk_ids)
    rows = s.exec(sql(f"""
        SELECT c.id, n.id, n.title, n.uri, c.page, c.text FROM note_chunks c JOIN notes n ON n.id = c.note_id
        WHERE c.id IN ({ids}) AND c.deleted = 0 AND n.deleted = 0 AND {where}"""), params=params).all()
    by_id = {r[0]: Hit(*r) for r in rows}
    return [by_id[i] for i in chunk_ids if i in by_id]
