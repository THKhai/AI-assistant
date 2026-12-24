"""Retrieval metrics for the RAG eval (K2). Pure functions over ranked note titles."""
from __future__ import annotations

from collections import defaultdict


def hit_at(ranked: list[str], expect: str, k: int) -> float:
    return 1.0 if expect in ranked[:k] else 0.0


def reciprocal_rank(ranked: list[str], expect: str) -> float:
    return 1.0 / (ranked.index(expect) + 1) if expect in ranked else 0.0


def summarize(rows: list[dict]) -> dict:
    """rows: {kind, expect, ranked}. Answerable kinds → hit@1, hit@5, MRR; kind 'none' → refusal rate
    (nothing retrieved, so no LLM call and no invented answer)."""
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r)
    out = {}
    answerable = [r for r in rows if r["expect"] is not None]
    groups = {**by_kind, "all": answerable}
    for kind, rs in groups.items():
        if kind == "none":
            out[kind] = {"n": len(rs), "refusal": round(sum(not r["ranked"] for r in rs) / len(rs), 3)}
            continue
        n = len(rs)
        out[kind] = {
            "n": n,
            "hit@1": round(sum(hit_at(r["ranked"], r["expect"], 1) for r in rs) / n, 3),
            "hit@5": round(sum(hit_at(r["ranked"], r["expect"], 5) for r in rs) / n, 3),
            "mrr": round(sum(reciprocal_rank(r["ranked"], r["expect"]) for r in rs) / n, 3),
        }
    return out
