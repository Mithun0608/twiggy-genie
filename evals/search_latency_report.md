# Search latency benchmark

```json
{
  "api": "http://127.0.0.1:8021",
  "warmup_ms": [
    883.0643999972381,
    577.6897000032477,
    2125.355199998012,
    716.5052999916952,
    743.3527999965008
  ],
  "sequential_api": {
    "samples": 100,
    "average_ms": 1798.2883960014442,
    "median_ms": 2105.258750001667,
    "p95_ms": 2132.8981000115164,
    "p99_ms": 2168.7663000193425,
    "p99_status": "available",
    "error_rate": 0.0
  },
  "concurrency": {
    "5": {
      "per_user": 1,
      "samples": 5,
      "average_ms": 2131.270560011035,
      "median_ms": 2469.039400020847,
      "p95_ms": 2572.555100021418,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    },
    "10": {
      "per_user": 1,
      "samples": 10,
      "average_ms": 2673.4869499952765,
      "median_ms": 2933.2752999907825,
      "p95_ms": 2935.4074000148103,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    }
  },
  "components": {
    "keyword": {
      "samples": 50,
      "average_ms": 57.98062600370031,
      "median_ms": 53.089799999725074,
      "p95_ms": 72.60549999773502,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    },
    "query_embedding": {
      "samples": 50,
      "average_ms": 257.97598999983165,
      "median_ms": 14.41234999219887,
      "p95_ms": 15.451500017661601,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    },
    "vector_retrieval": {
      "samples": 50,
      "average_ms": 16.620920001296327,
      "median_ms": 16.67404999898281,
      "p95_ms": 18.28729998669587,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    },
    "rrf": {
      "samples": 50,
      "average_ms": 0.04005399707239121,
      "median_ms": 0.040000013541430235,
      "p95_ms": 0.08460000390186906,
      "p99_ms": null,
      "p99_status": "not_reported: fewer than 100 samples",
      "error_rate": 0.0
    }
  },
  "model_initialization_cold_ms": 12199.55389999086,
  "model_embedding_warm": {
    "samples": 49,
    "average_ms": 14.27031836736168,
    "median_ms": 14.404699992155656,
    "p95_ms": 15.440599992871284,
    "p99_ms": null,
    "p99_status": "not_reported: fewer than 100 samples",
    "error_rate": 0.0
  },
  "db_plans": {
    "hnsw_lines": [
      "Limit",
      "  InitPlan 1 (returns $0)",
      "    ->  Limit",
      "          ->  Seq Scan on dishes dishes_1",
      "                Filter: (embedding IS NOT NULL)",
      "  ->  Index Scan using ix_dishes_embedding_hnsw on dishes",
      "        Order By: (embedding <=> $0)",
      "        Filter: (embedding IS NOT NULL)"
    ],
    "gin_lines": [
      "Bitmap Heap Scan on dishes",
      "  Recheck Cond: (to_tsvector('simple'::regconfig, (((((COALESCE(name, ''::character varying))::text || ' '::text) || (COALESCE(description, ''::character varying))::text) || ' '::text) || (COALESCE(cuisine, ''::character varying))::text)) @@ '''biryani'''::tsquery)",
      "  ->  Bitmap Index Scan on ix_dishes_search_fts",
      "        Index Cond: (to_tsvector('simple'::regconfig, (((((COALESCE(name, ''::character varying))::text || ' '::text) || (COALESCE(description, ''::character varying))::text) || ' '::text) || (COALESCE(cuisine, ''::character varying))::text)) @@ '''biryani'''::tsquery)"
    ]
  },
  "candidate_limits": {
    "semantic_candidate_limit": 80,
    "semantic_result_limit": 60
  },
  "notes": [
    "API requests invoke configured intent extraction; provider/network effects are included in end-to-end latency.",
    "Cold model initialization means process-cold loading from the local Hugging Face cache; it does not include first-time model download."
  ]
}
```


## Actual PostgreSQL EXPLAIN ANALYZE

Warm local run on the 3,000-row dishes catalog:

- HNSW vector query: index scan on `ix_dishes_embedding_hnsw`; execution **2.704 ms** (planning 11.255 ms), 40 rows.
- Full-text query: bitmap index scan on `ix_dishes_search_fts`; execution **0.488 ms** (planning 0.345 ms), 120 rows.

The reproducible benchmark script now runs `EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)` for both indexes. These are single warm plan samples, not latency percentiles.
