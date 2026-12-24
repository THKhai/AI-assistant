"""Hybrid retrieval: BM25 (FTS5) + vectors (Chroma), merged with Reciprocal Rank Fusion."""
from __future__ import annotations

from sqlmodel import Session

from app.bus import Caller
from app.features.knowledge import store, vectors
from app.features.knowledge.fusion import rrf
from src.core import config

CANDIDATES = 20     # per search, before fusion


def scope(user: Caller) -> tuple[int | None, str]:
    """Whose notes a caller may search: demo accounts see only the shared sample notes (BR-06)."""
    return (None, "demo") if user.role == "demo" else (user.id, "personal")


def hybrid(s: Session, user_id: int | None, kb: str, question: str, k: int | None = None) -> list[store.Hit]:
    k = k or config.RETRIEVAL_TOP_K
    keyword = store.keyword_search(s, user_id, kb, question, CANDIDATES)
    semantic = vectors.search(user_id, kb, question, CANDIDATES)
    fused = [cid for cid, _ in rrf([keyword, semantic])][:k]
    return store.hits(s, user_id, kb, fused)
