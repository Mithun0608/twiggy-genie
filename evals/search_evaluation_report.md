# Search relevance evaluation

## Dataset and labels

`semantic_search_queries.json` contains 50 query cases. `search_relevance_annotations.json` was generated against the actual PostgreSQL catalog and contains a pooled list of actual dish IDs/names returned by keyword, semantic and hybrid candidate retrieval. All **964 pooled result rows remain unlabelled**; no result was marked relevant by the engine.

Manual review process:

1. Review each query and each actual dish record in `search_relevance_annotations.json`.
2. Set `judgment` to `relevant`, `partially_relevant`, or `irrelevant`; keep it `null` until reviewed.
3. Enter a short human rationale in `notes`.
4. Run `python evals/search_metrics.py` from the repository root.

Judgment gains are 2/1/0. Precision@5 treats only `relevant` as relevant. Recall@5 is over the manually judged pooled candidate set, not the full catalog. MRR is reciprocal rank of the first fully relevant item. NDCG@5 uses graded gains. Metrics are computed only for queries with at least one manual judgment.

## Current results

- Query cases: **50**
- Manually labelled queries: **0**
- Unlabelled queries: **50**
- Precision@5, Recall@5, MRR, NDCG@5: **not computed**
- Keyword vs semantic vs hybrid relevance comparison: **not yet supported by labels**

Run the metric report with:

```powershell
.\.venv\Scripts\python.exe evals/search_metrics.py
```

No relevance improvement is claimed. Actual database-backed result examples and latency measurements are in `search_latency_report.md`.
