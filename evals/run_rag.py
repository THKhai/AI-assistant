"""RAG retrieval eval (K2): python311 evals/run_rag.py [--k 5]

Builds a throw-away DB + Chroma in a temp folder, ingests evals/corpus/ with the REAL
embedding model, then asks every case in evals/rag_cases.json three ways (keyword only,
vector only, hybrid RRF) and prints hit@1 / hit@5 / MRR per question kind. No LLM call,
so it is free. Results are written to evals/results/rag-<date>.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    args = ap.parse_args()

    from src.core import config, db, migrate
    tmp = Path(tempfile.mkdtemp(prefix="rag-eval-"))
    config.SQLITE_PATH = str(tmp / "eval.db")
    config.CHROMA_PATH = str(tmp / "chroma")
    db._engine = None
    migrate.run(db_path=config.SQLITE_PATH)
    with sqlite3.connect(config.SQLITE_PATH) as c:
        uid = c.execute("INSERT INTO users (username, password_hash, role) VALUES ('eval', 'x', 'admin')").lastrowid

    from app.bootstrap import build_bus
    from app.bus import Caller
    from app.features.knowledge import eval as metrics, store, vectors
    from app.features.knowledge.commands import IngestFolder
    from app.features.knowledge.fusion import rrf
    from app.ports.db import UnitOfWork

    bus = build_bus()
    ingested = asyncio.run(bus.dispatch(IngestFolder(path=str(ROOT / "evals" / "corpus")), Caller(uid, "admin")))
    assert not ingested["errors"], ingested["errors"]

    cases = json.loads((ROOT / "evals" / "rag_cases.json").read_text(encoding="utf-8"))["cases"]
    modes = {"keyword": [], "vector": [], "hybrid": []}
    with UnitOfWork() as uow:
        s = uow.session

        def titles(ids):
            seen = []
            for h in store.hits(s, uid, "personal", ids):
                if h.title not in seen:
                    seen.append(h.title)
            return seen

        for case in cases:
            kw = store.keyword_search(s, uid, "personal", case["q"], 20)
            vec = vectors.search(uid, "personal", case["q"], 20)
            ranked = {"keyword": kw[:args.k], "vector": vec[:args.k],
                      "hybrid": [i for i, _ in rrf([kw, vec])][:args.k]}
            for mode, ids in ranked.items():
                modes[mode].append({"kind": case["kind"], "expect": case["expect"], "q": case["q"], "ranked": titles(ids)})

    report = {"date": date.today().isoformat(), "k": args.k, "embed_model": config.EMBED_MODEL,
              "vector_max_distance": config.VECTOR_MAX_DISTANCE, "cases": len(cases),
              "summary": {m: metrics.summarize(rows) for m, rows in modes.items()},
              "misses": [r["q"] for r in modes["hybrid"] if r["expect"] and r["expect"] not in r["ranked"]]}

    out = ROOT / "evals" / "results" / f"rag-{report['date']}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{'mode':8} {'kind':11} {'n':>3} {'hit@1':>6} {'hit@5':>6} {'mrr':>6} {'refusal':>8}")
    for mode, summary in report["summary"].items():
        for kind, m in summary.items():
            print(f"{mode:8} {kind:11} {m['n']:>3} {m.get('hit@1', ''):>6} {m.get('hit@5', ''):>6} "
                  f"{m.get('mrr', ''):>6} {m.get('refusal', ''):>8}")
    print("hybrid misses:", report["misses"] or "none")
    print("written", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
