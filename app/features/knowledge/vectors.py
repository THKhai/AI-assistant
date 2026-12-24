"""Vector side of the knowledge store: one Chroma client per process, one collection per scope.

Scope = whose notes: `kb_u{user_id}` (personal) or `kb_demo` (shared sample notes).
Chunk ids in Chroma are the `note_chunks.id` values, so both searches speak the same ids.
"""
from __future__ import annotations

import chromadb

from src.core import config

_client = None


def client():
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=config.CHROMA_PATH)
    return _client


def collection_name(user_id: int | None, kb: str) -> str:
    return "kb_demo" if kb == "demo" else f"kb_u{user_id}"


def embed_texts(texts: list[str]) -> list[list[float]]:
    from src.core.embedder import get_embedder
    return get_embedder().get_text_embedding_batch(texts)


def embed_query(text: str) -> list[float]:
    from src.core.embedder import get_embedder
    return get_embedder().get_query_embedding(text)


def add(user_id: int | None, kb: str, chunk_ids: list[int], texts: list[str]) -> None:
    if not chunk_ids:
        return
    col = client().get_or_create_collection(collection_name(user_id, kb), metadata={"hnsw:space": "cosine"})
    col.upsert(ids=[str(i) for i in chunk_ids], embeddings=embed_texts(texts))


def search(user_id: int | None, kb: str, query: str, k: int) -> list[int]:
    try:
        col = client().get_collection(collection_name(user_id, kb))
    except Exception:            # nothing ingested yet for this scope
        return []
    n = col.count()
    if n == 0:
        return []
    res = col.query(query_embeddings=[embed_query(query)], n_results=min(k, n))
    # Nearest neighbours always exist, even for an unrelated question: drop the far ones so
    # "not in your notes" stays possible. shortcut: fixed cutoff, tune it with the K2 eval.
    return [int(i) for i, d in zip(res["ids"][0], res["distances"][0]) if d <= config.VECTOR_MAX_DISTANCE]


def delete(user_id: int | None, kb: str, chunk_ids: list[int]) -> None:
    if chunk_ids:
        try:
            client().get_collection(collection_name(user_id, kb)).delete(ids=[str(i) for i in chunk_ids])
        except Exception:
            pass
