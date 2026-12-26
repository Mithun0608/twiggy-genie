from __future__ import annotations

from decimal import Decimal
import inspect
import logging
import time
from typing import Sequence
from uuid import UUID

from sqlalchemy import Boolean, and_, func, literal_column, or_, select, text
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.observability import log_event
from backend.app.models import Dish, Restaurant
from backend.app.schemas.search_intent import SearchIntent
from backend.app.services.embeddings import encode_texts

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


def _apply_scope_filters(
    statement,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    dietary_filter: str | None = None,
    require_jain: bool = False,
    maximum_price: Decimal | None = None,
    minimum_rating: Decimal | None = None,
    spice_filter: str | None = None,
):
    if city:
        statement = statement.where(Restaurant.city.ilike(city))
    if cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(cuisine))
    if minimum_rating is not None:
        statement = statement.where(Restaurant.rating >= minimum_rating)
    if maximum_price is not None:
        statement = statement.where(Dish.price <= maximum_price)
    if spice_filter == "spicy":
        statement = statement.where(Dish.spice_level.in_(("medium", "hot")))
    elif spice_filter == "mild":
        statement = statement.where(Dish.spice_level.in_(("mild", "medium")))
    if dietary_filter == "vegetarian":
        statement = statement.where(Dish.dietary_classification == "vegetarian")
    elif dietary_filter == "eggetarian":
        statement = statement.where(Dish.dietary_classification.in_(("vegetarian", "eggetarian")))
    if require_jain:
        statement = statement.where(Dish.jain_friendly.is_(True))
    return statement


def _keyword_candidates(
    session: Session,
    query: str,
    intent: SearchIntent | None,
    limit: int,
    *,
    terms: Sequence[str] | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    dietary_filter: str | None = None,
    require_jain: bool = False,
    maximum_price: Decimal | None = None,
    minimum_rating: Decimal | None = None,
    spice_filter: str | None = None,
) -> list[UUID]:
    if terms is not None:
        term_list = [t for t in terms if t]
        search_text = " ".join(term_list) or query
    else:
        intent_terms = [intent.dish if intent else None, intent.cuisine if intent else None]
        if intent:
            intent_terms.extend(intent.ingredients)
        search_text = " ".join(value for value in intent_terms if value) or query
        term_list = [t for t in search_text.split() if t]

    statement = (
        select(Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Dish.is_available.is_(True),
            Restaurant.is_open.is_(True),
            Restaurant.delivery_available.is_(True),
        )
    )
    statement = _apply_scope_filters(
        statement,
        city=city,
        cuisine=cuisine,
        dietary_filter=dietary_filter,
        require_jain=require_jain,
        maximum_price=maximum_price,
        minimum_rating=minimum_rating,
        spice_filter=spice_filter,
    )
    if session.bind and session.bind.dialect.name == "postgresql":
        document = func.to_tsvector(
            literal_column("'simple'::regconfig"),
            func.coalesce(Dish.name, "") + " " + func.coalesce(Dish.description, "") + " " +
            func.coalesce(Dish.cuisine, ""),
        )
        ts_terms = func.plainto_tsquery("simple", search_text)
        rank = func.ts_rank_cd(document, ts_terms)
        restaurant_match = (
            Restaurant.name.ilike(f"%{search_text}%") |
            Restaurant.cuisine.ilike(f"%{search_text}%") |
            Restaurant.description.ilike(f"%{search_text}%")
        )
        dish_match = Dish.name.ilike(f"%{search_text}%")
        term_match = (
            and_(*(
                or_(Dish.name.ilike(f"%{term}%"), Dish.cuisine.ilike(f"%{term}%"), Dish.description.ilike(f"%{term}%"))
                for term in term_list
            ))
            if term_list
            else dish_match
        )
        exact_match = func.lower(Dish.name) == search_text.casefold()
        text_match = document.op("@@", return_type=Boolean)(ts_terms)
        statement = statement.where(text_match | dish_match | term_match | restaurant_match).order_by(
            exact_match.desc(), rank.desc(), Dish.id
        )
    else:
        if term_list:
            text_pred = and_(*(
                or_(
                    Dish.name.ilike(f"%{term}%"),
                    Dish.description.ilike(f"%{term}%"),
                    Dish.cuisine.ilike(f"%{term}%"),
                    Restaurant.name.ilike(f"%{term}%"),
                    Restaurant.cuisine.ilike(f"%{term}%"),
                )
                for term in term_list
            ))
        else:
            pattern = f"%{search_text}%"
            text_pred = (
                Dish.name.ilike(pattern) | Dish.description.ilike(pattern) |
                Dish.cuisine.ilike(pattern) | Restaurant.name.ilike(pattern) | Restaurant.cuisine.ilike(pattern)
            )
        statement = statement.where(text_pred).order_by(Dish.name, Dish.id)
    return list(session.scalars(statement.limit(limit)).all())


def _enable_pgvector_iterative_scan(session: Session) -> None:
    if not (session.bind and session.bind.dialect.name == "postgresql"):
        return
    try:
        with session.begin_nested():
            session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    except Exception:
        pass


def _vector_candidates(
    session: Session,
    query: str,
    limit: int,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    dietary_filter: str | None = None,
    require_jain: bool = False,
    maximum_price: Decimal | None = None,
    minimum_rating: Decimal | None = None,
    spice_filter: str | None = None,
) -> list[UUID]:
    vector = encode_texts([query])[0]
    _enable_pgvector_iterative_scan(session)
    distance = Dish.embedding.cosine_distance(vector)
    statement = (
        select(Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Dish.embedding.is_not(None),
            Dish.is_available.is_(True),
            Restaurant.is_open.is_(True),
            Restaurant.delivery_available.is_(True),
        )
    )
    statement = _apply_scope_filters(
        statement,
        city=city,
        cuisine=cuisine,
        dietary_filter=dietary_filter,
        require_jain=require_jain,
        maximum_price=maximum_price,
        minimum_rating=minimum_rating,
        spice_filter=spice_filter,
    )
    statement = statement.order_by(distance).limit(limit)
    return list(session.scalars(statement).all())


def _call_with_supported_kwargs(fn, *args, **kwargs):
    try:
        params = inspect.signature(fn).parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return fn(*args, **kwargs)
        supported = {k: v for k, v in kwargs.items() if k in params}
        return fn(*args, **supported)
    except (TypeError, ValueError):
        return fn(*args)


def retrieve_hybrid_candidates(
    session: Session,
    query: str,
    intent: SearchIntent | None,
    *,
    request_id: str,
    terms: Sequence[str] | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    dietary_filter: str | None = None,
    require_jain: bool = False,
    maximum_price: Decimal | None = None,
    minimum_rating: Decimal | None = None,
    spice_filter: str | None = None,
    skip_when_no_terms: bool = False,
) -> tuple[set[UUID], str, dict[UUID, float], set[UUID], set[UUID]]:
    if skip_when_no_terms and terms is not None and not terms:
        return set(), "keyword", {}, set(), set()

    settings = get_settings()
    limit = settings.semantic_candidate_limit
    started = time.monotonic()
    keyword: list[UUID] = []
    semantic: list[UUID] = []
    semantic_query = " ".join(terms) if terms else query
    try:
        keyword = _call_with_supported_kwargs(
            _keyword_candidates,
            session,
            query,
            intent,
            limit,
            terms=terms,
            city=city,
            cuisine=cuisine,
            dietary_filter=dietary_filter,
            require_jain=require_jain,
            maximum_price=maximum_price,
            minimum_rating=minimum_rating,
            spice_filter=spice_filter,
        )
    except Exception:
        log_event(logger, logging.WARNING, "retrieval_stage_failed", component="search",
                  phase="keyword", outcome="failure", category="other")
    try:
        semantic = _call_with_supported_kwargs(
            _vector_candidates,
            session,
            semantic_query,
            limit,
            city=city,
            cuisine=cuisine,
            dietary_filter=dietary_filter,
            require_jain=require_jain,
            maximum_price=maximum_price,
            minimum_rating=minimum_rating,
            spice_filter=spice_filter,
        )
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
