"""Reciprocal Rank Fusion: merge ranked lists from keyword (BM25) and vector search. Pure function."""
from __future__ import annotations

RRF_K = 60   # standard constant from the RRF paper; dampens the weight of top ranks


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """Each ranking is a list of ids, best first. Returns (id, score) best first.

    score(id) = Σ 1 / (k + rank), rank starting at 1. An id found by both searches
    beats one found by only one of them, without having to compare BM25 with cosine.
    """
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
