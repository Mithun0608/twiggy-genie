from __future__ import annotations

import logging
import time
from uuid import UUID

from sqlalchemy import Boolean, func, select, literal_column
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.observability import log_event
from backend.app.models import Dish, Restaurant
from backend.app.services.embeddings import encode_texts
from backend.app.schemas.search_intent import SearchIntent

logger = logging.getLogger(__name__)


def reciprocal_rank_fusion(rankings: list[list[UUID]], *, k: int = 60) -> list[tuple[UUID, float]]:
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        seen: set[UUID] = set()
        for rank, dish_id in enumerate(ranking, 1):
            if dish_id in seen:
                continue
            seen.add(dish_id)
            scores[dish_id] = scores.get(dish_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


def _keyword_candidates(session: Session, query: str, intent: SearchIntent | None, limit: int) -> list[UUID]:
    intent_terms = [intent.dish if intent else None, intent.cuisine if intent else None]
    if intent:
        intent_terms.extend(intent.ingredients)
    search_text = " ".join(value for value in intent_terms if value) or query
    statement = select(Dish.id).join(Restaurant, Dish.restaurant_id == Restaurant.id)
    if session.bind and session.bind.dialect.name == "postgresql":
        document = func.to_tsvector(
            literal_column("'simple'::regconfig"),
            func.coalesce(Dish.name, "") + " " + func.coalesce(Dish.description, "") + " " +
            func.coalesce(Dish.cuisine, ""),
        )
        terms = func.plainto_tsquery("simple", search_text)
        rank = func.ts_rank_cd(document, terms)
        restaurant_match = (
            Restaurant.name.ilike(f"%{search_text}%") |
            Restaurant.cuisine.ilike(f"%{search_text}%") |
            Restaurant.description.ilike(f"%{search_text}%")
        )
        dish_match = Dish.name.ilike(f"%{search_text}%")
        exact_match = func.lower(Dish.name) == search_text.casefold()
        text_match = document.op("@@", return_type=Boolean)(terms)
        statement = statement.where(text_match | dish_match | restaurant_match).order_by(exact_match.desc(), rank.desc(), Dish.id)
    else:
        pattern = f"%{search_text}%"
        statement = statement.where(
            Dish.name.ilike(pattern) | Dish.description.ilike(pattern) |
            Dish.cuisine.ilike(pattern) | Restaurant.name.ilike(pattern) | Restaurant.cuisine.ilike(pattern)
        ).order_by(Dish.name, Dish.id)
    return list(session.scalars(statement.limit(limit)).all())


def _vector_candidates(session: Session, query: str, limit: int) -> list[UUID]:
    vector = encode_texts([query])[0]
    distance = Dish.embedding.cosine_distance(vector)
    statement = (
        select(Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Dish.embedding.is_not(None), Dish.is_available.is_(True), Restaurant.is_open.is_(True), Restaurant.delivery_available.is_(True))
        .order_by(distance)
        .limit(limit)
    )
    return list(session.scalars(statement).all())


def retrieve_hybrid_candidates(
    session: Session,
    query: str,
    intent: SearchIntent | None,
    *,
    request_id: str,
) -> tuple[set[UUID], str, dict[UUID, float]]:
    settings = get_settings()
    limit = settings.semantic_candidate_limit
    started = time.monotonic()
    keyword: list[UUID] = []
    semantic: list[UUID] = []
    try:
        keyword = _keyword_candidates(session, query, intent, limit)
    except Exception:
        log_event(logger, logging.WARNING, "retrieval_stage_failed", component="search",
                  phase="keyword", outcome="failure", category="other")
    try:
        semantic = _vector_candidates(session, query, limit)
    except Exception:
        log_event(logger, logging.WARNING, "retrieval_stage_failed", component="search",
                  phase="semantic", outcome="failure", category="other")
    if keyword and semantic:
        fused = reciprocal_rank_fusion([keyword, semantic], k=settings.semantic_rrf_constant)
        mode = "hybrid"
    elif semantic:
        fused = reciprocal_rank_fusion([semantic], k=settings.semantic_rrf_constant)
        mode = "semantic"
    else:
        fused = reciprocal_rank_fusion([keyword], k=settings.semantic_rrf_constant)
        mode = "keyword"
    ids = {dish_id for dish_id, _ in fused[:settings.semantic_result_limit]}
    scores = dict(fused)
    log_event(logger, logging.INFO, "retrieval_completed", component="search",
              mode=mode, keyword_candidates=len(keyword), semantic_candidates=len(semantic),
              result_candidates=len(ids), duration_ms=int((time.monotonic()-started)*1000),
              outcome="success")
    return ids, mode, scores, set(keyword), set(semantic)
