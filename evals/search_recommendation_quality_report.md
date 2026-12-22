# Twiggy Genie search and recommendation quality evaluation

**Evaluation date:** 2026-12-22  
**Scope:** Existing keyword, semantic, hybrid/RRF search and read-only personalized recommendations. No search or recommendation algorithm was changed.

## Executive result

Search relevance and recommendation relevance are **not yet measurable**: the available search pool contains 964 actual result rows across 50 queries, all unlabelled; the isolated recommendation demo contains 82 actual returned candidates across 11 scenarios, all unlabelled. Precision@5, Recall@5, MRR and NDCG@5 therefore remain unavailable. The demo confirms that endpoint paths and safety filters were exercised, but returned results alone do not establish recommendation quality.

## Dataset and manual annotation

`semantic_search_queries.json` has 50 unlabelled cases: exact dish names, natural language descriptions, cuisine requests, price limits/ranges, dietary and allergen constraints, location/delivery requests, similarity requests, and general attributes. `search_relevance_annotations.json` pools catalog rows with IDs and names from keyword, semantic and hybrid retrieval. It has 964 rows and 0 human-labelled queries. No method has a valid relevance score yet.

`recommendation_relevance_annotations.json` was created from the existing isolated demo report, not from a live user database. It contains 11 scenario records and 82 candidate result rows, with rank, dish ID/name, catalog price/cuisine, source, explanation, and blank judgment/notes fields. All 11 scenarios are unlabelled. The source demo had 8 synthetic accounts, 11 synthetic delivered orders, and a copied 500-dish/20-restaurant catalog snapshot. It reported zero writes to its source database. Recommendation result rows include catalog fields from that snapshot; they are not newly invented records.

### Review workflow

For each query/scenario, reviewers should label every candidate in the supplied pool `relevant`, `partially_relevant`, or `irrelevant`, add a short rationale in `notes`, and record reviewer/date at the dataset level. For recommendation scenarios, judge fit to the stated synthetic history/profile and explanation independently from safety; a safe result is not automatically relevant. Do not infer a label from retrieval rank. Once labels are complete, run:

```powershell
.\.venv\Scripts\python.exe evals\search_metrics.py
.\.venv\Scripts\python.exe evals\recommendation_metrics.py
```

The recommendation evaluator only calculates metrics for fully labelled scenario pools so that unknown rows do not get silently removed and shift ranks. Recall is over the reviewed pool, not the whole catalog. This is a pooled-candidate evaluation, not a catalog-wide recall estimate.

## Search relevance metrics

The existing `search_metrics.py` was executed. It reported 50 queries, 0 manually labelled, and `null` for Precision@5, Recall@5, reciprocal rank/MRR, and NDCG@5 for keyword, semantic, and hybrid. These are **NOT MEASURED**, not zero. There is no supported comparison or relevance-improvement claim.

## Recommendation observations (synthetic demo, not relevance judgments)

The isolated endpoint report records HTTP 200 for each recommendation scenario and 401 for unauthenticated access. It also reports that responses do not expose order history. Observed top results included:

| Scenario | Source/count | Observed output | Interpretation limit |
|---|---:|---|---|
| Repeated-dish history | personalized / 10 | Repeated Shrikhand was first; explanation cited repeat purchases | Ranking behavior observed; preference quality unlabelled |
| Different cuisine history | personalized / 10 | Baked Potato first; candidate list included Continental/Mexican items | History/candidate alignment observed, not a human relevance score |
| Consistent price history | personalized / 10 | Ordered prices were ₹242–₹246.40; Vegetable Tacos (₹242) first | Price proximity observed; no judged relevance |
| Vegetarian profile | personalized / 10 | Demo verification recorded vegetarian-safe results | Safety check, not relevance validation |
| Jain profile | personalized / 10 | Demo verification recorded Jain-compatible results | Safety check, not relevance validation |
| Peanut allergy | personalized / 10 | Demo verification recorded peanut restriction enforcement | Safety check, not relevance validation |
| No personal history, no popularity | popular_suggestion / 0 | Empty result | Correct empty fallback case in this fixture |
| No personal history, aggregate popularity | popular_suggestion / 6 each for two users | Clearly sourced as popular suggestions | Popularity fallback observed, not personalized quality |
| Maximum price ₹200 | personalized / 10 | All listed prices in the response were at or below the limit | Budget constraint observed |
| Outside delivery radius | popular_suggestion / 0 | Empty result | Eligibility behavior observed |

The copied demo catalog had 500 dishes, all with embeddings; 30 were unavailable, 7 restaurants were closed, and none had delivery disabled. Thus this run does not exercise a copied delivery-disabled restaurant, and it does not measure missing-embedding recommendation behavior. A standalone synthetic order history cannot establish quality for real users. Recommendation precision/recall/MRR/NDCG and an expert-rated diversity score are all **NOT MEASURED**. Cuisine coverage can be reviewed from the annotation rows, but should not be presented as a preference-quality score without a declared and reviewed protocol.

## Performance measurements

These are existing recorded measurements, not fresh measurements from this evaluation. The search report does not include a timestamp; it records API `http://127.0.0.1:8021`. The benchmark script signs up a new account before running, so it was not re-run against the configured database during this read-only evaluation.

| Search component / endpoint | Samples | Average | Median | P95 | Errors |
|---|---:|---:|---:|---:|---:|
| Full search API, sequential | 100 | 1798.29 ms | 2105.26 ms | 2132.90 ms | 0% |
| Search API, 5 concurrent requests | 5 | 2131.27 ms | 2469.04 ms | 2572.56 ms | 0% |
| Search API, 10 concurrent requests | 10 | 2673.49 ms | 2933.28 ms | 2935.41 ms | 0% |
| Keyword retrieval | 50 | 57.98 ms | 53.09 ms | 72.61 ms | 0% |
| Query embedding | 50 | 257.98 ms | 14.41 ms | 15.45 ms | 0% |
| Vector retrieval | 50 | 16.62 ms | 16.67 ms | 18.29 ms | 0% |
| RRF merge | 50 | 0.040 ms | 0.040 ms | 0.085 ms | 0% |
| Warm embedding only | 49 | 14.27 ms | 14.40 ms | 15.44 ms | 0% |

The query-embedding mean includes the recorded cold model initialization sample; cold initialization was 12199.55 ms (local cache, excluding first download). Search API P99 was 2168.77 ms for 100 requests. P99 was not reported for concurrent groups under 100 samples. Search requests include configured intent extraction/provider/network time, so total latency is materially higher than the measured retrieval components; this benchmark does not isolate the provider contribution.

Recommendation performance was measured in the existing temporary isolated SQLite demo with 100 sequential warm in-process TestClient requests: API average 114.8 ms, median 116.002 ms, P95 137.375 ms, P99 143.09 ms, error rate 0%. History-query average/median/P95 were 2.677/2.697/3.046 ms; catalog eligibility-query average/median/P95 were 28.528/28.081/35.789 ms. These local SQLite timings are not comparable to production PostgreSQL/network API timings.

Recommendation-specific embedding-generation latency is **NOT MEASURED**. Recommendation scoring compares stored candidate/history embeddings in application code; the report has no isolated timing for that computation. Search embedding generation is measured above.

## Database plans

The existing report contains one warm local PostgreSQL `EXPLAIN ANALYZE` example per retrieval path on a 3,000-dish catalog. The HNSW query used `ix_dishes_embedding_hnsw` (40 rows; execution 2.704 ms, planning 11.255 ms). The full-text query used bitmap index scan `ix_dishes_search_fts` (120 rows; execution 0.488 ms, planning 0.345 ms). These are single plan samples, not latency distributions. Candidate settings recorded were 80 semantic candidates and 60 semantic results. No index changes were made.

## Safety evaluation

The existing synthetic demo report records checks for authenticated access (unauthenticated 401), private order-history non-disclosure, vegetarian/Jain/allergen profile restrictions, maximum-price filtering, unavailable/closed candidates, and delivery-radius exclusion. These are fixture-level behavioral checks, not independently human-reviewed recommendations. Real-user history quality is not evaluated here. No real user/order data was modified as part of this quality evaluation.

## Weaknesses and next evaluation opportunities

1. Have reviewers label the 50 search queries and all 964 pooled rows, ideally with two reviewers and adjudication for disagreements.
2. Label recommendation results by synthetic scenario, keeping relevance, diversity, and safety as distinct dimensions.
3. Add real but privacy-safe, consented evaluation examples only through an approved data process; this report makes no claim about real-user recommendation effectiveness.
4. Capture fresh benchmark metadata (commit, machine, database, model state, provider, timestamp), measure concurrent recommendation requests, and separately instrument provider, embedding, database, and API time.
5. Add a demo fixture for delivery-disabled restaurants and missing embeddings if those are acceptance cases; current demo data covers none of the former and no missing embeddings.

## Files created or changed for this evaluation

- Created `evals/recommendation_relevance_annotations.json` from the existing demo response report with all labels blank.
- Created `evals/prepare_recommendation_annotations.py` to reproduce that template.
- Created `evals/recommendation_metrics.py`; it calculates recommendation ranking metrics only for fully reviewed scenario pools.
- No search/recommendation implementation, database schema, or database records were changed for this evaluation.

## Commands executed

```powershell
.\.venv\Scripts\python.exe evals\prepare_recommendation_annotations.py
.\.venv\Scripts\python.exe evals\search_metrics.py
.\.venv\Scripts\python.exe evals\recommendation_metrics.py
```

Observed outcomes: template generation completed (11 scenarios, 82 candidate rows, 0 labels); search evaluator completed (50 queries, 0 labelled); recommendation evaluator completed (11 scenarios, 82 rows, 0 fully labelled). Search and recommendation quality metrics remain **NOT MEASURED** pending human review.
