"""K2: retrieval metric functions."""
from app.features.knowledge.eval import hit_at, reciprocal_rank, summarize


def test_hit_and_rr():
    assert hit_at(["a", "b"], "b", 1) == 0 and hit_at(["a", "b"], "b", 2) == 1
    assert reciprocal_rank(["a", "b", "c"], "c") == 1 / 3 and reciprocal_rank([], "a") == 0


def test_summarize_by_kind_and_refusal():
    rows = [{"kind": "exact", "expect": "a", "ranked": ["a"]},
            {"kind": "exact", "expect": "a", "ranked": ["b", "a"]},
            {"kind": "none", "expect": None, "ranked": []},
            {"kind": "none", "expect": None, "ranked": ["x"]}]
    s = summarize(rows)
    assert s["exact"] == {"n": 2, "hit@1": 0.5, "hit@5": 1.0, "mrr": 0.75}
    assert s["all"]["n"] == 2 and s["none"] == {"n": 2, "refusal": 0.5}
