# Evals

## RAG retrieval (K2)
```
HF_HUB_OFFLINE=1 python311 evals/run_rag.py      # free: no LLM call, real embedding model
```
Corpus `evals/corpus/` (10 short notes, 2 in Vietnamese) · cases `evals/rag_cases.json` (27 answerable: paraphrase / exact token / Vietnamese, 3 not in the notes).
Results land in `evals/results/rag-<date>.json`.

### 2026-12-24 (bge-small-en-v1.5, VECTOR_MAX_DISTANCE 0.45, k=5)
| mode | hit@1 | hit@5 | MRR | refusal (not-in-notes) |
|---|---|---|---|---|
| keyword (FTS5 BM25) | 1.000 | 1.000 | 1.000 | 1.000 |
| vector (Chroma) | 0.963 | 1.000 | 0.981 | 0.667 |
| **hybrid (RRF)** | **1.000** | **1.000** | **1.000** | 0.667 |

What the numbers do and do not say:
- The corpus is small and each note has its own topic, so retrieval is easy. Treat 1.0 as "no regression", not as quality. The real test is your own notes: add them to the corpus and cases.
- Vector search ranked an exact-token question (`minimum ease 1.3`) second; keyword search fixed it, so hybrid beats vector alone on exact tokens.
- Stop-words: before removing question words ("how", "do", "là", "gì"…) from the keyword query, keyword refusal was 0.333; now 1.0.
- **Known weakness (risk R5):** "Best pho recipe in Hanoi" sits at cosine distance 0.33 from the Vietnamese notes, inside the "related" range (0.14–0.37). The English-only model clusters Vietnamese text, so no cutoff separates them. Fix = a multilingual embedding model (e.g. `multilingual-e5-small`); decision for the owner (new ~0.5 GB model, re-ingest).
- Not measured yet: answer faithfulness (LLM-as-judge, costs DeepSeek calls) and a reranker (only worth its ~1 GB model if a harder corpus shows ranking errors).
