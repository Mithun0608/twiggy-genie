# Semantic search infrastructure — Stage 1

This document describes the PostgreSQL vector storage and reusable embedding generation infrastructure. Catalog embeddings are now populated, and the authenticated dish search endpoint uses keyword/full-text plus pgvector cosine retrieval fused by RRF. Final results still pass through the Phase 1 structured eligibility and safety filters.

## Database

The configured PostgreSQL database has the `vector` extension enabled. Migration `0013_dish_semantic_embeddings` adds nullable `vector(384)`, model-version, and source-content-hash columns to the existing `dishes` table and adds an HNSW cosine index. It does not alter catalog rows or remove the extension on downgrade.

Apply the additive migration from the repository root:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
```

## Embeddings

The default model is `BAAI/bge-small-en-v1.5`, loaded lazily once per process and run on CPU. `embedding_batch_size`, `embedding_model_name`, `semantic_embeddings_enabled`, and `embedding_cache_path` are configurable through environment settings. Dish text uses only stored dish name, description, cuisine, dietary class and spice level, plus linked restaurant name/cuisine/description. This schema has no ingredient or food-category fields, so those are omitted.

The idempotent maintenance command is:

```powershell
.\.venv\Scripts\python.exe backend/scripts/generate_dish_embeddings.py --batch-size 32
```

It uses keyset pages and only regenerates rows whose text hash or model version changed. The command is not part of normal search requests. A dry-run is available with `--dry-run`.

## Hybrid retrieval

The existing `/api/dishes/search` route takes a bounded keyword candidate list and a bounded pgvector cosine candidate list. PostgreSQL full-text search uses a GIN index over dish name, description and cuisine; exact/partial dish names and linked restaurant text also participate. Reciprocal Rank Fusion uses `semantic_rrf_constant`, then the union passes through the existing discovery service. Semantic inference/vector errors fall back to keyword candidates and Phase 1 deterministic search. `search_mode` and optional per-item keyword/semantic match and relevance metadata describe the method used.

Evaluation query cases live in `evals/semantic_search_queries.json`. They are unlabelled, so precision, recall and MRR are not claimed until real relevance judgments are supplied.

## Dependencies and tests

`pgvector` provides SQLAlchemy's PostgreSQL vector type. Sentence Transformers provides the model loader and normalized `encode()` output. Run infrastructure tests with:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_embeddings.py -q
```

Existing keyword retrieval, API, and safety behavior remain unchanged in Stage 1.
