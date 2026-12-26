from __future__ import annotations

from functools import lru_cache
import hashlib
import logging
import os
from pathlib import Path
import threading
from typing import Sequence

from backend.app.core.config import get_settings
from backend.app.core.observability import log_event

logger = logging.getLogger(__name__)
EMBEDDING_DIMENSION = 384
_MODEL_LOAD_LOCK = threading.Lock()


def dish_embedding_text(dish, restaurant) -> str:
    """Build text solely from known catalog values; omit absent ingredient/category data."""
    parts = [f"Dish: {dish.name}"]
    if dish.description:
        parts.append(f"Description: {dish.description}")
    if dish.cuisine:
        parts.append(f"Cuisine: {dish.cuisine}")
    if dish.dietary_classification:
        parts.append(f"Diet: {dish.dietary_classification}")
    if dish.spice_level:
        parts.append(f"Spice: {dish.spice_level}")
    if restaurant is not None:
        parts.append(f"Restaurant: {restaurant.name}")
        if restaurant.cuisine:
            parts.append(f"Restaurant cuisine: {restaurant.cuisine}")
        if restaurant.description:
            parts.append(f"Restaurant description: {restaurant.description}")
    return ". ".join(parts)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _has_local_model_cache(cache_path: str, model_name: str) -> bool:
    hub_name = f"models--{model_name.replace('/', '--')}"
    snapshots_dir = Path(cache_path) / "hub" / hub_name / "snapshots"
    return snapshots_dir.is_dir() and any(snapshots_dir.iterdir())


@lru_cache(maxsize=2)
def _load_model(model_name: str):
    settings = get_settings()
    with _MODEL_LOAD_LOCK:
        os.environ.setdefault("HF_HOME", settings.embedding_cache_path)
        local_cached = _has_local_model_cache(settings.embedding_cache_path, model_name)
        from sentence_transformers import SentenceTransformer

        if local_cached:
            try:
                return SentenceTransformer(model_name, device="cpu", local_files_only=True)
            except Exception:
                pass
        return SentenceTransformer(model_name, device="cpu")


def warmup_embedding_model() -> bool:
    """Preload the embedding model so the first semantic search has no cold-start delay."""
    settings = get_settings()
    if not settings.semantic_embeddings_enabled:
        return False
    try:
        _load_model(settings.embedding_model_name)
        return True
    except Exception:
        log_event(logger, logging.WARNING, "embedding_warmup_failed", component="embeddings", category="other")
        return False


def encode_texts(texts: Sequence[str], *, model=None, batch_size: int | None = None) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    if not settings.semantic_embeddings_enabled:
        raise RuntimeError("Semantic embeddings are disabled")
    model = model or _load_model(settings.embedding_model_name)
    values = model.encode(
        list(texts), batch_size=batch_size or settings.embedding_batch_size,
        normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
    )
    vectors = values.tolist() if hasattr(values, "tolist") else values
    if len(vectors) != len(texts):
        raise ValueError("Embedding model returned an unexpected batch size")
    validated: list[list[float]] = []
    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSION:
            raise ValueError(f"Embedding dimension must be {EMBEDDING_DIMENSION}")
        validated.append([float(value) for value in vector])
    return validated


def embed_stale_dishes(session, *, batch_size: int | None = None) -> dict[str, int]:
    """Backfill/update only dishes whose text hash or model version changed."""
    from sqlalchemy import select
    from sqlalchemy.orm import joinedload
    from backend.app.models import Dish

    settings = get_settings()
    page_size = max(32, batch_size or settings.embedding_batch_size)
    total = updated = unchanged = failed = 0
    size = batch_size or settings.embedding_batch_size
    last_id = None
    while True:
        statement = select(Dish).options(joinedload(Dish.restaurant)).order_by(Dish.id).limit(page_size)
        if last_id is not None:
            statement = statement.where(Dish.id > last_id)
        rows = session.scalars(statement).all()
        if not rows:
            break
        total += len(rows)
        last_id = rows[-1].id
        stale = []
        for dish in rows:
            text = dish_embedding_text(dish, dish.restaurant)
            digest = content_hash(text)
            if dish.embedding is None or dish.embedding_model != settings.embedding_model_name or dish.embedding_content_hash != digest:
                stale.append((dish, text, digest))
            else:
                unchanged += 1
        for start in range(0, len(stale), size):
            batch = stale[start:start + size]
            try:
                vectors = encode_texts([text for _, text, _ in batch], batch_size=size)
            except Exception:
                log_event(logger, logging.WARNING, "dish_embedding_batch_failed", component="embeddings",
                          category="other", count=len(batch))
                vectors = []
                for dish, text, digest in batch:
                    try:
                        vector = encode_texts([text], batch_size=1)[0]
                        dish.embedding = vector
                        dish.embedding_model = settings.embedding_model_name
                        dish.embedding_content_hash = digest
                        updated += 1
                    except Exception:
                        failed += 1
                        log_event(logger, logging.WARNING, "dish_embedding_failed", component="embeddings",
                                  category="other")
                session.flush()
                continue
            for (dish, _, digest), vector in zip(batch, vectors):
                dish.embedding = vector
                dish.embedding_model = settings.embedding_model_name
                dish.embedding_content_hash = digest
                updated += 1
            session.flush()
        session.commit()
    log_event(logger, logging.INFO, "dish_embeddings_completed", component="embeddings",
              count=total, outcome="success")
    return {"total": total, "updated": updated, "unchanged": unchanged, "failed": failed}


def preview_stale_dishes(session, *, page_size: int = 500) -> dict[str, int]:
    """Count total, stale and reusable rows without loading the model or writing data."""
    from sqlalchemy import select
    from sqlalchemy.orm import joinedload
    from backend.app.models import Dish

    settings = get_settings()
    total = stale = unchanged = 0
    last_id = None
    while True:
        statement = select(Dish).options(joinedload(Dish.restaurant)).order_by(Dish.id).limit(page_size)
        if last_id is not None:
            statement = statement.where(Dish.id > last_id)
        rows = session.scalars(statement).all()
        if not rows:
            break
        last_id = rows[-1].id
        total += len(rows)
        for dish in rows:
            digest = content_hash(dish_embedding_text(dish, dish.restaurant))
            if dish.embedding is not None and dish.embedding_model == settings.embedding_model_name and dish.embedding_content_hash == digest:
                unchanged += 1
            else:
                stale += 1
    return {"total": total, "to_process": stale, "skipped": unchanged, "updated": 0}
