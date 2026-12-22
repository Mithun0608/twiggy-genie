from __future__ import annotations

import math
import re
from datetime import datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models import (
    Dish,
    Order,
    OrderItem,
    User,
    UserFavoriteDish,
    UserFavoriteRestaurant,
    UserRecommendationFeedback,
)
from backend.app.schemas.recommendations import RecommendationItem, RecommendationRead
from backend.app.schemas.search_intent import SearchIntent
from backend.app.services.restaurant_discovery import discover_menu_items
from backend.app.services.search_intent import extract_search_intent


def _cosine(left: list[float] | None, right: list[float] | None) -> float | None:
    if not left or not right or len(left) != len(right):
        return None
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if not left_norm or not right_norm:
        return None
    return max(0.0, min(1.0, (dot / (left_norm * right_norm) + 1.0) / 2.0))


def _history_signals(session: Session, user: User) -> list[tuple[Dish, datetime, int]]:
    rows = session.execute(
        select(Dish, Order.created_at, OrderItem.quantity)
        .join(OrderItem, OrderItem.dish_id == Dish.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.user_id == user.id, Order.status == "delivered")
        .order_by(Order.created_at.desc())
    ).all()
    history = [(dish, created_at, quantity) for dish, created_at, quantity in rows]
    return history


def _load_preference_signals(session: Session, user: User):
    favorite_dish_ids = set(session.scalars(
        select(UserFavoriteDish.dish_id).where(UserFavoriteDish.user_id == user.id)
    ).all())
    favorite_restaurant_ids = set(session.scalars(
        select(UserFavoriteRestaurant.restaurant_id).where(UserFavoriteRestaurant.user_id == user.id)
    ).all())
    favorite_restaurant_cuisines = set(session.scalars(
        select(Dish.cuisine)
        .join(UserFavoriteRestaurant, UserFavoriteRestaurant.restaurant_id == Dish.restaurant_id)
        .where(UserFavoriteRestaurant.user_id == user.id)
        .distinct()
    ).all())
    feedback = {
        row.dish_id: row.action
        for row in session.scalars(
            select(UserRecommendationFeedback).where(UserRecommendationFeedback.user_id == user.id)
        ).all()
    }
    return favorite_dish_ids, favorite_restaurant_ids, favorite_restaurant_cuisines, feedback


def _normalize_weights(weights: dict[str, float], available: set[str]) -> dict[str, float]:
    total = sum(weights[name] for name in available)
    if total <= 0:
        return {}
    return {name: weights[name] / total for name in available}


def _ranking_weights() -> dict[str, float]:
    settings = get_settings()
    return {
        "order_history": settings.recommendation_weight_order_history,
        "favorites": settings.recommendation_weight_favorites,
        "feedback": settings.recommendation_weight_feedback,
        "cuisine": settings.recommendation_weight_cuisine,
        "semantic": settings.recommendation_weight_semantic,
        "price": settings.recommendation_weight_price,
        "context": settings.recommendation_weight_context,
    }


def meal_period_for_time(local_time: time) -> str:
    """Map an explicit local clock time to configured, non-overlapping periods."""
    settings = get_settings()
    configured = [
        ("breakfast", settings.recommendation_meal_breakfast_start),
        ("lunch", settings.recommendation_meal_lunch_start),
        ("evening_snacks", settings.recommendation_meal_evening_snacks_start),
        ("dinner", settings.recommendation_meal_dinner_start),
        ("late_night", settings.recommendation_meal_late_night_start),
    ]
    boundaries = sorted((time.fromisoformat(value), name) for name, value in configured)
    if len({boundary for boundary, _ in boundaries}) != len(boundaries):
        raise ValueError("Meal-period start boundaries must be distinct")
    current = local_time.replace(tzinfo=None)
    active = max((entry for entry in boundaries if entry[0] <= current), default=boundaries[-1])
    return active[1]


def _explicit_meal_tag(dish: Dish) -> str | None:
    # The catalog has no dedicated meal category. Use only an explicit stored
    # label in known text; do not infer one from a dish or cuisine name.
    text = f"{dish.name} {dish.description}".casefold()
    explicit = (
        ("breakfast", ("breakfast",)),
        ("lunch", ("lunch",)),
        ("evening_snacks", ("evening snack", "evening snacks")),
        ("dinner", ("dinner",)),
        ("late_night", ("late night", "late-night")),
    )
    return next((period for period, markers in explicit if any(marker in text for marker in markers)), None)


def _context_component(
    dish: Dish,
    *,
    meal_period: str | None,
    distance_km: float | None,
    delivery_radius_km: float | None,
) -> float | None:
    values: list[float] = []
    if meal_period is not None:
        tag = _explicit_meal_tag(dish)
        if tag is not None:
            values.append(1.0 if tag == meal_period else 0.0)
    if distance_km is not None and delivery_radius_km and delivery_radius_km > 0:
        values.append(max(0.0, min(1.0, 1.0 - distance_km / delivery_radius_km)))
    return sum(values) / len(values) if values else None


def _explanation_evidence(
    candidate: Dish,
    result,
    *,
    history: list[tuple[Dish, datetime, int]],
    favorite_dish_ids: set,
    favorite_restaurant_ids: set,
    feedback: dict,
    liked_sources: list[Dish],
    components: dict[str, float],
    meal_period: str | None,
    maximum_price: Decimal | None,
) -> tuple[str, list[str], str]:
    exact_orders = [entry for entry in history if entry[0].id == candidate.id]
    repeated = len(exact_orders) > 1 or any(quantity > 1 for _, _, quantity in exact_orders)
    codes: list[str] = []
    if repeated:
        codes.append("ordered_repeatedly")
    elif exact_orders:
        codes.append("ordered_before")
    if candidate.id in favorite_dish_ids:
        codes.append("favorite_dish")
    if candidate.restaurant_id in favorite_restaurant_ids:
        codes.append("favorite_restaurant")
    if feedback.get(candidate.id) == "like":
        codes.append("liked_dish")

    if not feedback.get(candidate.id) == "like":
        if any(
            source.id != candidate.id
            and (similarity := _cosine(candidate.embedding, source.embedding)) is not None
            and similarity >= 0.72
            for source in liked_sources
        ):
            codes.append("similar_to_liked_dish")
    if not exact_orders and not any(code in codes for code in ("similar_to_liked_dish",)):
        if any(
            source.id != candidate.id
            and (similarity := _cosine(candidate.embedding, source.embedding)) is not None
            and similarity >= 0.72
            for source, _, _ in history
        ):
            codes.append("similar_to_ordered_dish")
    if components.get("cuisine", 0.0) > 0:
        codes.append("cuisine_preference")
    if meal_period is not None and _explicit_meal_tag(candidate) == meal_period:
        codes.append("meal_period_match")
    if maximum_price is not None and candidate.price <= maximum_price:
        codes.append("budget_fit")
    if bool(getattr(result.restaurant, "can_accept_orders", False)):
        codes.append("delivery_eligible")
    if result.dish.estimated_delivery is not None:
        codes.append("within_delivery_radius")
    if components.get("price", 0.0) >= 0.75:
        codes.append("historical_price_fit")

    labels = {
        "ordered_repeatedly": "You have ordered this dish repeatedly.",
        "ordered_before": "You ordered this dish before.",
        "favorite_dish": "You saved this dish as a favourite.",
        "favorite_restaurant": "From a restaurant you saved as a favourite.",
        "liked_dish": "You liked this dish before.",
        "similar_to_liked_dish": "Similar to a dish you liked.",
        "similar_to_ordered_dish": "Similar to a dish in your previous orders.",
        "cuisine_preference": "Matches a cuisine preference reflected in your activity.",
        "meal_period_match": f"Matches the explicit {(meal_period or 'meal').replace('_', ' ')} label in the menu.",
        "budget_fit": "Fits your current budget.",
        "delivery_eligible": "Restaurant is open and delivery is enabled.",
        "within_delivery_radius": "Within the restaurant's delivery radius.",
        "historical_price_fit": "Close to the price range of your completed orders.",
    }
    personal_codes = {
        "ordered_repeatedly", "ordered_before", "favorite_dish", "favorite_restaurant",
        "liked_dish", "similar_to_liked_dish", "similar_to_ordered_dish", "cuisine_preference",
        "historical_price_fit",
    }
    selected = codes[:3]
    if selected:
        source = "personalized" if any(code in personal_codes for code in selected) else "contextual"
        explanation = " ".join(labels[code] for code in selected)
        return explanation, selected, source
    return "Selected from dishes currently eligible for you.", ["eligible_catalog_match"], "contextual"


def _advanced_components(
    candidate: Dish,
    history: list[tuple[Dish, datetime, int]],
    favorite_dish_ids: set,
    favorite_restaurant_ids: set,
    favorite_restaurant_cuisines: set[str],
    feedback: dict,
    semantic_sources: list[Dish],
    now: datetime,
) -> dict[str, float]:
    components: dict[str, float] = {}
    if history:
        recency_weights: list[float] = []
        for old_dish, created_at, quantity in history:
            created = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - created.astimezone(timezone.utc)).total_seconds() / 86400)
            recency_weights.append(math.exp(-age_days / 45.0))
        exact = [entry for entry in history if entry[0].id == candidate.id]
        recency = max((weight for (dish, _, _), weight in zip(history, recency_weights) if dish.id == candidate.id), default=0.0)
        repeat_orders = len(exact)
        repeat_quantity = sum(max(1, quantity) for _, _, quantity in exact)
        repeat = min(1.0, math.log1p(repeat_quantity) / math.log(5)) if repeat_orders > 1 or repeat_quantity > 1 else 0.0
        components["order_history"] = min(1.0, 0.7 * recency + 0.3 * repeat)
        weights: list[float] = []
        for old_dish, created_at, quantity in history:
            created = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - created.astimezone(timezone.utc)).total_seconds() / 86400)
            weights.append(math.exp(-age_days / 45.0) * max(1, quantity))
        total = sum(weights)
        if total:
            history_cuisines = {
                cuisine: sum(
                    weight for (dish, _, _), weight in zip(history, weights)
                    if dish.cuisine.casefold() == cuisine
                ) / total
                for cuisine in {dish.cuisine.casefold() for dish, _, _ in history}
            }
            components["cuisine"] = history_cuisines.get(candidate.cuisine.casefold(), 0.0)
        prices = [dish.price for dish, _, _ in history if dish.price > 0]
        if prices:
            average_price = sum(prices, Decimal("0")) / len(prices)
            components["price"] = math.exp(-float(abs(candidate.price - average_price) / average_price))

    if favorite_dish_ids or favorite_restaurant_ids:
        components["favorites"] = 1.0 if candidate.id in favorite_dish_ids else (
            0.75 if candidate.restaurant_id in favorite_restaurant_ids else 0.0
        )
        if "cuisine" not in components and favorite_restaurant_cuisines:
            preferred_cuisines = {cuisine.casefold() for cuisine in favorite_restaurant_cuisines}
            components["cuisine"] = 1.0 if candidate.cuisine.casefold() in preferred_cuisines else 0.0

    if feedback:
        exact = feedback.get(candidate.id)
        if exact == "like":
            components["feedback"] = 1.0
        elif exact == "dislike":
            components["feedback"] = 0.0
        else:
            components["feedback"] = 0.5

    liked_ids = [dish_id for dish_id, action in feedback.items() if action == "like"]
    similarities = [value for source in semantic_sources if (value := _cosine(candidate.embedding, source.embedding)) is not None]
    if similarities or liked_ids or favorite_dish_ids:
        components["semantic"] = max(similarities, default=0.0)
        if candidate.id in liked_ids or candidate.id in favorite_dish_ids:
            components["semantic"] = 1.0
    return components


def _personal_score(
    candidate: Dish,
    history: list[tuple[Dish, datetime, int]],
    now: datetime,
) -> tuple[float, str]:
    weighted_history: list[tuple[Dish, float, float, int]] = []
    for old_dish, created_at, quantity in history:
        created = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
        age_days = max(0.0, (now - created.astimezone(timezone.utc)).total_seconds() / 86400)
        recency_weight = math.exp(-age_days / 45.0)
        weighted_history.append((old_dish, recency_weight, recency_weight * max(1, quantity), quantity))
    total_weight = sum(weight for _, _, weight, _ in weighted_history)
    recency = max((weight for old_dish, weight, _, _ in weighted_history if old_dish.id == candidate.id), default=0.0)
    matching_orders = [entry for entry in weighted_history if entry[0].id == candidate.id]
    repeat_order_count = len(matching_orders)
    repeat_quantity = sum(weight for _, _, weight, _ in matching_orders)
    repeat_count = repeat_quantity if repeat_order_count > 1 or any(quantity > 1 for _, _, _, quantity in matching_orders) else 0.0
    repeat = min(1.0, math.log1p(repeat_count) / math.log(5)) if repeat_count else 0.0
    cuisine = (
        sum(
            weight
            for old_dish, _, weight, _ in weighted_history
            if old_dish.cuisine.casefold() == candidate.cuisine.casefold()
        ) / total_weight
        if total_weight
        else 0.0
    )
    average_price = (
        sum((old_dish.price * Decimal(str(weight)) for old_dish, _, weight, _ in weighted_history), Decimal("0")) / Decimal(str(total_weight))
        if total_weight else None
    )
    price_similarity = (
        math.exp(-float(abs(candidate.price - average_price) / average_price))
        if average_price and average_price > 0
        else 0.0
    )
    embedding_similarity = max(
        (similarity * weight for old_dish, weight, _, _ in weighted_history if (similarity := _cosine(candidate.embedding, old_dish.embedding)) is not None),
        default=0.0,
    )
    score = 0.25 * recency + 0.20 * repeat + 0.20 * cuisine + 0.15 * price_similarity + 0.20 * embedding_similarity
    if repeat_order_count > 1 or any(quantity > 1 for _, _, _, quantity in matching_orders):
        reason = "Based on repeat purchases in your completed orders."
    elif embedding_similarity > 0.6:
        reason = "Similar to dishes in your completed order history."
    elif cuisine:
        reason = "Matches a cuisine found in your completed order history."
    elif price_similarity:
        reason = "Close to the price range of your completed orders."
    else:
        reason = "Selected using your completed order history."
    return score, reason


async def get_recommendations(
    session: Session,
    user: User,
    *,
    query: str | None = None,
    maximum_price: Decimal | None = None,
    limit: int = 10,
    include_components: bool = False,
    local_time: time | None = None,
    timezone_name: str | None = None,
    location_latitude: Decimal | None = None,
    location_longitude: Decimal | None = None,
) -> RecommendationRead:
    """Generate user-scoped recommendations, then pass them through catalog safety filtering."""
    if query is not None and len(query) > 200:
        query = query[:200]
    intent: SearchIntent | None = None
    if query and query.strip():
        intent = await extract_search_intent(query.strip())

    effective_budget = maximum_price
    if effective_budget is None and user.profile and user.profile.default_food_budget > 0:
        effective_budget = user.profile.default_food_budget
    discovery_query = query.strip() if query and query.strip() else ""
    if effective_budget is not None and not re.search(
        r"(?:under|below|less\s+than|at\s+most|up\s+to|upto|budget)\s*(?:\u20b9|rs\.?\s*)?[\d,]+|\u20b9\s*[\d,]+",
        discovery_query,
        re.I,
    ):
        discovery_query = f"{discovery_query} under {effective_budget}".strip()

    if (location_latitude is None) != (location_longitude is None):
        raise ValueError("Both location coordinates are required")
    if location_latitude is not None and not (Decimal("-90") <= location_latitude <= Decimal("90")):
        raise ValueError("Latitude is outside the valid range")
    if location_longitude is not None and not (Decimal("-180") <= location_longitude <= Decimal("180")):
        raise ValueError("Longitude is outside the valid range")
    meal_period = None
    try:
        if local_time is not None:
            meal_period = meal_period_for_time(local_time)
        elif timezone_name:
            meal_period = meal_period_for_time(datetime.now(ZoneInfo(timezone_name)).time())
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Invalid timezone or meal-period configuration") from error

    location_override = (
        (location_latitude, location_longitude)
        if location_latitude is not None and location_longitude is not None
        else None
    )
    # The existing discovery service enforces profile diet/allergens, live availability,
    # restaurant open/delivery state, location radius and explicit query constraints.
    history = _history_signals(session, user)
    favorite_dish_ids, favorite_restaurant_ids, favorite_restaurant_cuisines, feedback = _load_preference_signals(session, user)
    eligible = discover_menu_items(
        session, user, discovery_query or "recommend dishes", intent=intent,
        location_override=location_override,
    )
    if eligible.maximum_price is not None and (
        effective_budget is None or eligible.maximum_price < effective_budget
    ):
        effective_budget = eligible.maximum_price
    if effective_budget is not None:
        eligible.results = [item for item in eligible.results if item.dish.price <= effective_budget]
    if not eligible.results:
        saved_location = bool(
            user.profile
            and user.profile.current_latitude is not None
            and user.profile.current_longitude is not None
        )
        has_personal_signals = bool(history or favorite_dish_ids or favorite_restaurant_ids or feedback or location_override or saved_location)
        source = "personalized" if has_personal_signals else "popular_suggestion"
        return RecommendationRead(recommendations=[], source=source, applied_maximum_price=effective_budget, personalization_available=has_personal_signals)

    saved_location = bool(
        user.profile
        and user.profile.current_latitude is not None
        and user.profile.current_longitude is not None
    )
    meal_context_available = bool(meal_period and any(_explicit_meal_tag(item.dish) for item in eligible.results))
    distance_context_available = bool(
        location_override or saved_location
    ) and any(item.dish.estimated_delivery is not None for item in eligible.results)
    context_available = meal_context_available or distance_context_available
    has_personal_signals = bool(history or favorite_dish_ids or favorite_restaurant_ids or feedback or context_available)
    if has_personal_signals:
        dismissed_ids = {dish_id for dish_id, action in feedback.items() if action == "dismiss"}
        eligible.results = [item for item in eligible.results if item.dish.id not in dismissed_ids]
        if not eligible.results:
            return RecommendationRead(recommendations=[], source="personalized", applied_maximum_price=effective_budget, personalization_available=True)

        candidate_models = {
            dish.id: dish
            for dish in session.scalars(
                select(Dish).where(Dish.id.in_([item.dish.id for item in eligible.results]))
            ).all()
        }
        semantic_ids = set(favorite_dish_ids) | {dish_id for dish_id, action in feedback.items() if action == "like"}
        semantic_models = list(session.scalars(select(Dish).where(Dish.id.in_(semantic_ids))).all()) if semantic_ids else []
        liked_ids = {dish_id for dish_id, action in feedback.items() if action == "like"}
        liked_sources = list(session.scalars(select(Dish).where(Dish.id.in_(liked_ids))).all()) if liked_ids else []
        semantic_sources = [dish for dish, _, _ in history] + semantic_models
        available_components = set()
        if history:
            available_components.add("order_history")
            available_components.add("cuisine")
            if any(dish.price > 0 for dish, _, _ in history):
                available_components.add("price")
        if favorite_dish_ids or favorite_restaurant_ids:
            available_components.add("favorites")
        if feedback:
            available_components.add("feedback")
        if any(dish.embedding is not None for dish in semantic_sources):
            available_components.add("semantic")
        if context_available:
            available_components.add("context")
        weights = _normalize_weights(_ranking_weights(), available_components)

        ranked: list[tuple[float, object, str, dict[str, float], list[str], str]] = []
        now = datetime.now(timezone.utc)
        for result in eligible.results:
            model = candidate_models[result.dish.id]
            components = _advanced_components(
                model,
                history,
                favorite_dish_ids,
                favorite_restaurant_ids,
                favorite_restaurant_cuisines,
                feedback,
                semantic_sources,
                now,
            )
            context_score = _context_component(
                model,
                meal_period=meal_period,
                distance_km=(result.dish.estimated_delivery.distance_km if result.dish.estimated_delivery else None),
                delivery_radius_km=float(model.restaurant.delivery_radius_km),
            )
            if context_score is not None:
                components["context"] = context_score
            candidate_weights = _normalize_weights(weights, set(components) & set(weights))
            weighted = {name: round(components[name] * candidate_weights[name], 6) for name in candidate_weights}
            score = sum(weighted.values())
            explanation, reason_codes, explanation_source = _explanation_evidence(
                model,
                result,
                history=history,
                favorite_dish_ids=favorite_dish_ids,
                favorite_restaurant_ids=favorite_restaurant_ids,
                feedback=feedback,
                liked_sources=liked_sources,
                components=components,
                meal_period=meal_period,
                maximum_price=effective_budget,
            )
            ranked.append((score, result, explanation, weighted, reason_codes, explanation_source))

        # Greedy light diversity adjustment prevents a high-score restaurant or
        # cuisine from taking the whole first page while preserving score order
        # when only one eligible category is available.
        selected: list[tuple[float, object, str, dict[str, float], list[str], str]] = []
        remaining = ranked[:]
        while remaining and len(selected) < limit:
            def adjusted(row):
                score, result, _, _, _, _ = row
                cuisine_count = sum(1 for _, prior, _, _, _, _ in selected if prior.dish.cuisine.casefold() == result.dish.cuisine.casefold())
                restaurant_count = sum(1 for _, prior, _, _, _, _ in selected if prior.restaurant.id == result.restaurant.id)
                return score - min(0.08, cuisine_count * 0.02) - min(0.06, restaurant_count * 0.015)
            best = min(remaining, key=lambda row: (-adjusted(row), row[1].dish.id.hex))
            selected.append(best)
            remaining.remove(best)

        items = [
            RecommendationItem(
                source="personalized",
                explanation=reason,
                score=round(max(0.0, min(1.0, score)), 6),
                ranking_components=components if include_components else None,
                reason_codes=reason_codes,
                explanation_source=explanation_source,
                result=result,
            )
            for score, result, reason, components, reason_codes, explanation_source in selected
        ]
        return RecommendationRead(recommendations=items, source="personalized", applied_maximum_price=effective_budget, personalization_available=True)

    popularity_rows = session.execute(
        select(OrderItem.dish_id, func.sum(OrderItem.quantity).label("orders"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status == "delivered", OrderItem.dish_id.is_not(None))
        .group_by(OrderItem.dish_id)
    ).all()
    popularity = {dish_id: int(count) for dish_id, count in popularity_rows}
    if not popularity:
        return RecommendationRead(recommendations=[], source="popular_suggestion", applied_maximum_price=effective_budget, personalization_available=False)
    max_count = max(popularity.values())
    popular_results = sorted(
        (item for item in eligible.results if item.dish.id in popularity),
        key=lambda item: (-popularity[item.dish.id], -float(item.restaurant.rating), item.dish.id.hex),
    )[:limit]
    items = [
        RecommendationItem(
            source="popular_suggestion",
            explanation="Popular among customers, based on completed orders.",
            score=round(popularity[item.dish.id] / max_count, 6),
            reason_codes=["popular_completed_orders"],
            explanation_source="popularity_fallback",
            result=item,
        )
        for item in popular_results
    ]
    return RecommendationRead(recommendations=items, source="popular_suggestion", applied_maximum_price=effective_budget, personalization_available=False)
