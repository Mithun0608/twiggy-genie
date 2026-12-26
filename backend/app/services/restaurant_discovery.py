from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Literal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.models import Restaurant
from backend.app.models import Dish, User
from backend.app.repositories.catalog import (
    get_restaurant,
    list_dishes,
    search_restaurant_candidates,
)
from backend.app.schemas.catalog import (
    DeliveryEstimate,
    DishRead,
    MenuDishRead,
    RestaurantAvailabilityRead,
    RestaurantDiscoveryRead,
    RestaurantMenuRead,
    RestaurantRead,
    RestaurantSearchRead,
    DishDiscoveryItem,
    DishDiscoveryRead,
)
from backend.app.services.delivery_estimation import estimate_delivery
from backend.app.schemas.search_intent import SearchIntent


_FILTER_WORDS = {
    "a", "an", "the", "me", "my", "some", "something", "good", "best", "top",
    "nice", "great", "find", "give", "show", "get", "want", "need", "order",
    "search", "recommend", "suggest", "looking", "for", "of", "in", "on", "at",
    "to", "from", "food", "foods", "meal", "meals", "dish", "dishes", "item",
    "items", "menu", "option", "options", "restaurant", "restaurants", "restorent",
    "restraunt", "resturant", "restro", "restros", "place", "places", "spot",
    "spots", "eatery", "eateries", "which", "serves", "serve", "serving",
    "under", "below", "less", "than", "with", "without", "no", "free", "avoid",
    "and", "or", "near", "nearby", "around", "spicy", "hot", "mild", "not",
    "too", "healthy", "any", "that", "has", "have", "available", "open", "veg",
    "vegetarian", "nonveg", "non", "jain", "friendly", "eggetarian", "rated",
    "rating", "ratings", "above", "over", "least", "most", "up", "upto",
    "within", "arriving", "arrive", "deliver", "delivered", "delivery",
    "minutes", "minute", "min", "mins", "budget", "price", "cost", "rs",
    "rupees", "inr", "star", "stars", "please", "allergy", "allergies",
    "allergen", "allergens", "bengaluru", "bangalore", "city",
}

_UNKNOWN_ALLERGEN_MARKERS = (
    "unknown",
    "uncertain",
    "unspecified",
    "not provided",
    "not available",
    "may contain",
    "cross contact",
    "cross contamination",
    "cross-contamination",
    "n/a",
    "n a",
    "none",
)

_ALLERGEN_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("peanut", ("peanuts", "peanut", "groundnuts", "groundnut")),
    ("milk", ("milk", "dairy", "lactose")),
    ("egg", ("eggs", "egg")),
    ("shellfish", ("shellfish", "prawns", "prawn", "shrimp", "crab", "lobster")),
    ("fish", ("fish",)),
    ("soy", ("soy", "soya")),
    ("wheat", ("wheat", "gluten")),
    ("tree nut", ("tree nuts", "tree_nuts", "tree nut", "nuts", "almonds", "cashews", "walnuts")),
    ("sesame", ("sesame",)),
    ("coconut", ("coconut",)),
)


def normalize_allergen(value: str) -> str:
    normalized = " ".join(
        value.strip().casefold().replace("_", " ").replace("-", " ").split()
    )
    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "soya": "soy",
        "eggs": "egg",
        "dairy": "milk",
        "tree nuts": "tree nut",
        "nuts": "tree nut",
    }
    return aliases.get(normalized, normalized)


@dataclass(frozen=True)
class ParsedDiscoveryQuery:
    maximum_price: Decimal | None
    spice_filter: Literal["spicy", "mild"] | None
    terms: tuple[str, ...]
    minimum_rating: Decimal | None
    maximum_delivery_minutes: int | None
    dietary_preference: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None
    jain_friendly: bool
    excluded_allergens: tuple[str, ...]
    is_restaurant_query: bool
    needs_location_hint: bool


def parse_discovery_query(query: str) -> ParsedDiscoveryQuery:
    normalized = query.casefold()
    eta_match = re.search(
        r"\b(?:within|under|below|less\s+than|at\s+most|in|arriving\s+(?:within|in))\s*(\d+)\s*(?:min|minutes|mins)\b"
        r"|\b(\d+)\s*(?:min|minutes|mins)\s*(?:delivery|or\s+less)\b",
        normalized,
    )
    maximum_delivery_minutes = (
        int(eta_match.group(1) or eta_match.group(2)) if eta_match else None
    )

    price_text = re.sub(
        r"\b(?:within|under|below|less\s+than|at\s+most|in)\s*\d+\s*(?:min|minutes|mins)\b",
        " ",
        normalized,
    )
    price_match = re.search(
        r"(?:\b(?:under|below|less\s+than|at\s+most|up\s+to|upto|budget(?:\s+of)?)\s*(?:\u20b9|rs\.?\s*|inr\s*)?([\d,]+))"
        r"|(?:(?:\u20b9|rs\.?\s*|inr\s+)([\d,]+))",
        price_text,
    )
    raw_price = (price_match.group(1) or price_match.group(2)) if price_match else None
    maximum_price = Decimal(raw_price.replace(",", "")) if raw_price else None

    rating_match = re.search(
        r"\b(?:rating|rated)\s*(?:above|over|at\s+least|>=|of)?\s*(\d(?:\.\d)?)\b"
        r"|\babove\s+(\d(?:\.\d)?)\s*(?:stars?|rating)\b"
        r"|\b(\d(?:\.\d)?)\+\s*(?:stars?|rated|rating)\b",
        normalized,
    )
    raw_rating = (
        (rating_match.group(1) or rating_match.group(2) or rating_match.group(3))
        if rating_match
        else None
    )
    minimum_rating = Decimal(raw_rating) if raw_rating else None
    if minimum_rating is not None and minimum_rating > Decimal("5"):
        minimum_rating = None

    if re.search(r"\b(?:mild|less\s+spicy|not\s+(?:too\s+)?spicy)\b", normalized):
        spice_filter: Literal["spicy", "mild"] | None = "mild"
    elif re.search(r"\b(?:spicy|hot)\b", normalized):
        spice_filter = "spicy"
    else:
        spice_filter = None

    explicit_jain = bool(re.search(r"\bjain(?:-friendly)?\b", normalized))
    explicit_vegetarian = bool(
        re.search(r"\bvegetarian\b|(?<!non[- ])\bveg\b", normalized)
        and not re.search(r"\bnon[ -]vegetarian\b|\bnon[ -]veg\b", normalized)
    )
    explicit_eggetarian = bool(re.search(r"\beggetarian\b", normalized))
    dietary_preference: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = None
    if explicit_jain or explicit_vegetarian:
        dietary_preference = "vegetarian"
    elif explicit_eggetarian:
        dietary_preference = "eggetarian"

    excluded_allergens_list: list[str] = []
    cleaned = normalized
    for canonical, variants in _ALLERGEN_PATTERNS:
        for variant in variants:
            escaped = re.escape(variant)
            neg_pattern = (
                rf"\b(?:without|no|free\s+of|avoid|allergic\s+to)\s+{escaped}\b"
                rf"|\b{escaped}[\s-]+free\b"
            )
            if re.search(neg_pattern, cleaned):
                if canonical not in excluded_allergens_list:
                    excluded_allergens_list.append(canonical)
                cleaned = re.sub(neg_pattern, " ", cleaned)

    cleaned = re.sub(
        r"\b(?:under|below|less\s+than|at\s+most|up\s+to|upto|budget(?:\s+of)?)\s*(?:\u20b9|rs\.?\s*|inr\s*)?[\d,]+\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\u20b9\s*[\d,]+|\brs\.?\s*[\d,]+\b|\binr\s*[\d,]+\b|\b\d+\s*(?:minutes?|mins?)\b", " ", cleaned)
    cleaned = re.sub(
        r"\b(?:rating|rated)\s*(?:above|over|at\s+least|>=|of)?\s*\d(?:\.\d)?\b"
        r"|\babove\s+\d(?:\.\d)?\s*(?:stars?|rating)\b"
        r"|\b\d(?:\.\d)?\+\s*(?:stars?|rated|rating)\b",
        " ",
        cleaned,
    )
    query_terms = tuple(
        token
        for token in re.findall(r"[a-z0-9]+", cleaned)
        if token not in _FILTER_WORDS and not token.isdigit()
    )
    is_restaurant_query = bool(
        re.search(
            r"\b(?:restaurant|restaurants|restorent|restraunt|resturant|restro|restros|eatery|eateries|places?\s+to\s+eat)\b",
            normalized,
        )
    )
    needs_location_hint = bool(
        maximum_delivery_minutes is not None
        or re.search(r"\b(?:near\s+me|nearby|around\s+me)\b", normalized)
    )
    return ParsedDiscoveryQuery(
        maximum_price=maximum_price,
        spice_filter=spice_filter,
        terms=query_terms,
        minimum_rating=minimum_rating,
        maximum_delivery_minutes=maximum_delivery_minutes,
        dietary_preference=dietary_preference,
        jain_friendly=explicit_jain,
        excluded_allergens=tuple(excluded_allergens_list),
        is_restaurant_query=is_restaurant_query,
        needs_location_hint=needs_location_hint,
    )


def _discovery_filters(query: str) -> tuple[Decimal | None, str | None, list[str], Decimal | None, int | None]:
    parsed = parse_discovery_query(query)
    return (
        parsed.maximum_price,
        parsed.spice_filter,
        list(parsed.terms),
        parsed.minimum_rating,
        parsed.maximum_delivery_minutes,
    )


def resolve_discovery_scope(
    session: Session,
    user: User,
    query: str,
    *,
    intent: SearchIntent | None = None,
    location_override: tuple[Decimal, Decimal] | None = None,
) -> dict[str, object]:
    """Combine LLM intent (when available) with deterministic filters and user profile."""
    parsed = parse_discovery_query(query)
    maximum_price = (
        intent.maximum_price
        if intent is not None and intent.maximum_price is not None
        else parsed.maximum_price
    )
    minimum_rating = (
        intent.minimum_rating
        if intent is not None and intent.minimum_rating is not None
        else parsed.minimum_rating
    )
    maximum_delivery_minutes = (
        intent.maximum_delivery_minutes
        if intent is not None and intent.maximum_delivery_minutes is not None
        else parsed.maximum_delivery_minutes
    )
    spice_filter: Literal["spicy", "mild"] | None = parsed.spice_filter
    if intent is not None and intent.spice_level is not None:
        spice_filter = "mild" if intent.spice_level == "mild" else "spicy"

    terms = list(parsed.terms)
    if intent is not None:
        intent_raw_terms: list[str] = []
        if intent.dish:
            intent_raw_terms.extend(re.findall(r"[a-z0-9]+", intent.dish.casefold()))
        elif intent.ingredients:
            for value in intent.ingredients:
                intent_raw_terms.extend(re.findall(r"[a-z0-9]+", value.casefold()))
        cleaned_intent_terms = [
            token for token in intent_raw_terms if token not in _FILTER_WORDS and not token.isdigit()
        ]
        if cleaned_intent_terms:
            terms = cleaned_intent_terms

    city_values = sorted(
        (value for value in session.scalars(select(Restaurant.city).distinct()).all() if value),
        key=len,
        reverse=True,
    )
    cuisine_values = sorted(
        (value for value in session.scalars(select(Restaurant.cuisine).distinct()).all() if value),
        key=len,
        reverse=True,
    )
    lowered_query = query.casefold()
    explicit_city = next((value for value in city_values if value.casefold() in lowered_query), None)
    explicit_cuisine = next(
        (value for value in cuisine_values if re.search(rf"\b{re.escape(value.casefold())}\b", lowered_query)),
        None,
    )
    if intent is not None and intent.cuisine:
        matched_cuisine = next(
            (value for value in cuisine_values if value.casefold() == intent.cuisine.casefold()),
            None,
        )
        if matched_cuisine is not None:
            explicit_cuisine = matched_cuisine
        else:
            # Guard against an LLM placing a dish name like "biryani" into cuisine.
            for token in re.findall(r"[a-z0-9]+", intent.cuisine.casefold()):
                if token not in _FILTER_WORDS and not token.isdigit() and token not in terms:
                    terms.append(token)

    location_terms = {
        token
        for label in (explicit_city, explicit_cuisine)
        if label
        for token in re.findall(r"[a-z0-9]+", label.casefold())
    }
    terms = [term for term in terms if term not in location_terms]

    profile = user.profile
    city = explicit_city or (
        (profile.location_city or profile.default_city)
        if profile and location_override is None
        else None
    )

    explicit_jain = parsed.jain_friendly
    explicit_vegetarian = parsed.dietary_preference == "vegetarian" or (
        intent is not None and intent.dietary_preference == "vegetarian"
    )
    explicit_eggetarian = parsed.dietary_preference == "eggetarian" or (
        intent is not None and intent.dietary_preference == "eggetarian"
    )
    explicit_nonveg = bool(
        re.search(
            r"\b(?:chicken|fish|mutton|lamb|beef|pork|prawn|prawns|shrimp|seafood|non[ -]?veg(?:etarian)?)\b",
            lowered_query,
        )
    )
    explicit_meat_or_fish = bool(
        re.search(r"\b(?:chicken|fish|mutton|lamb|beef|pork|prawn|prawns|shrimp|seafood)\b", lowered_query)
    )

    dietary_filter: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = None
    require_jain = bool(explicit_jain or (profile and profile.diet == "jain"))
    if profile and profile.diet in {"veg", "jain"}:
        dietary_filter = "vegetarian"
    elif profile and profile.diet == "eggetarian":
        dietary_filter = "vegetarian" if (explicit_jain or explicit_vegetarian) else "eggetarian"
    elif explicit_jain or explicit_vegetarian:
        dietary_filter = "vegetarian"
    elif explicit_eggetarian:
        dietary_filter = "eggetarian"

    excluded_allergens = {
        normalize_allergen(str(value))
        for value in [
            *(profile.allergens if profile and profile.allergens else ()),
            *(intent.allergens_to_avoid if intent else ()),
            *parsed.excluded_allergens,
        ]
        if str(value).strip()
    }

    dietary_conflict = bool(
        (profile and profile.diet in {"veg", "jain"} and explicit_nonveg)
        or (profile and profile.diet == "eggetarian" and explicit_meat_or_fish)
    )
    return {
        "parsed": parsed,
        "maximum_price": maximum_price,
        "minimum_rating": minimum_rating,
        "maximum_delivery_minutes": maximum_delivery_minutes,
        "spice_filter": spice_filter,
        "terms": terms,
        "city": city,
        "explicit_cuisine": explicit_cuisine,
        "dietary_filter": dietary_filter,
        "require_jain": require_jain,
        "excluded_allergens": excluded_allergens,
        "dietary_conflict": dietary_conflict,
    }


def _dish_passes_allergens(dish: Dish, excluded_allergens: set[str]) -> bool:
    if not excluded_allergens:
        return True
    if not dish.allergen_information_complete or not isinstance(dish.allergens, list):
        return False
    dish_allergens: set[str] = set()
    for value in dish.allergens:
        if not isinstance(value, str) or not value.strip():
            return False
        normalized = normalize_allergen(value)
        if any(marker in normalized for marker in _UNKNOWN_ALLERGEN_MARKERS):
            return False
        dish_allergens.add(normalized)
    if dish.egg_classification == "contains_egg" and "egg" not in dish_allergens:
        return False
    if dish.egg_classification == "egg_free" and "egg" in dish_allergens:
        return False
    return not bool(excluded_allergens.intersection(dish_allergens))


def discover_menu_items(
    session: Session,
    user: User,
    query: str,
    *,
    intent: SearchIntent | None = None,
    candidate_dish_ids: set[UUID] | None = None,
    location_override: tuple[Decimal, Decimal] | None = None,
    scope: dict[str, object] | None = None,
) -> DishDiscoveryRead:
    resolved = scope or resolve_discovery_scope(
        session, user, query, intent=intent, location_override=location_override
    )
    maximum_price: Decimal | None = resolved["maximum_price"]  # type: ignore[assignment]
    minimum_rating: Decimal | None = resolved["minimum_rating"]  # type: ignore[assignment]
    maximum_delivery_minutes: int | None = resolved["maximum_delivery_minutes"]  # type: ignore[assignment]
    spice_filter: Literal["spicy", "mild"] | None = resolved["spice_filter"]  # type: ignore[assignment]
    terms: list[str] = list(resolved["terms"])  # type: ignore[arg-type]
    city: str | None = resolved["city"]  # type: ignore[assignment]
    explicit_cuisine: str | None = resolved["explicit_cuisine"]  # type: ignore[assignment]
    dietary_filter: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = resolved["dietary_filter"]  # type: ignore[assignment]
    require_jain: bool = bool(resolved["require_jain"])
    excluded_allergens: set[str] = set(resolved["excluded_allergens"])  # type: ignore[arg-type]
    dietary_conflict: bool = bool(resolved["dietary_conflict"])
    profile = user.profile

    statement = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Dish.is_available.is_(True),
            Restaurant.is_open.is_(True),
            Restaurant.delivery_available.is_(True),
        )
    )
    if candidate_dish_ids is not None:
        if not candidate_dish_ids:
            statement = statement.where(Dish.id.is_(None))
        else:
            statement = statement.where(Dish.id.in_(candidate_dish_ids))
    if city:
        statement = statement.where(Restaurant.city.ilike(city))
    if explicit_cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(explicit_cuisine))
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
    if candidate_dish_ids is None:
        for term in terms:
            statement = statement.where(
                or_(Dish.name.ilike(f"%{term}%"), Dish.cuisine.ilike(f"%{term}%"))
            )
    # Order before Python eligibility checks (radius, ETA, allergens) and slice [:60] afterwards
    # so closer/allergen-safe restaurants are never truncated by distant high-rated restaurants.
    statement = statement.order_by(Restaurant.rating.desc(), Dish.price, Dish.name)

    latitude = location_override[0] if location_override else (profile.current_latitude if profile else None)
    longitude = location_override[1] if location_override else (profile.current_longitude if profile else None)
    needs_location = bool(
        maximum_delivery_minutes is not None
        and (latitude is None or longitude is None)
    )
    results: list[DishDiscoveryItem] = []
    if not needs_location and not dietary_conflict:
        for dish, restaurant in session.execute(statement).all():
            delivery_estimate = None
            if latitude is not None and longitude is not None:
                delivery_estimate = estimate_delivery(
                    restaurant, dish.preparation_time_minutes,
                    latitude, longitude,
                )
                if delivery_estimate.distance_km > float(restaurant.delivery_radius_km):
                    continue
                if maximum_delivery_minutes is not None and delivery_estimate.total_eta_minutes > maximum_delivery_minutes:
                    continue
            if not _dish_passes_allergens(dish, excluded_allergens):
                continue
            restaurant_read = RestaurantRead.model_validate(restaurant)
            availability = build_restaurant_availability(
                restaurant_read,
                has_available_dishes=True,
            )
            results.append(
                DishDiscoveryItem(
                    restaurant=availability,
                    dish=MenuDishRead(
                        **DishRead.model_validate(dish).model_dump(),
                        estimated_delivery=delivery_estimate,
                        orderable=restaurant.is_open and restaurant.delivery_available,
                    ),
                )
            )
            if candidate_dish_ids is None and len(results) >= 60:
                break

    explanation = None
    if dietary_conflict:
        diet_label = profile.diet if profile else "dietary"
        explanation = (
            f"The requested {', '.join(terms) or 'dish'} conflicts with your {diet_label} preference. "
            "I can help find a suitable alternative instead."
        )
    return DishDiscoveryRead(
        query=query,
        maximum_price=maximum_price,
        spice_filter=spice_filter,
        dietary_filter=dietary_filter,
        cuisine_filter=explicit_cuisine,
        minimum_rating=minimum_rating,
        maximum_delivery_minutes=maximum_delivery_minutes,
        needs_location=needs_location,
        explanation=explanation,
        conflict="dietary_preference" if dietary_conflict else None,
        results=results,
    )


def discover_restaurants_by_query(
    session: Session,
    user: User,
    query: str,
    *,
    intent: SearchIntent | None = None,
    location_override: tuple[Decimal, Decimal] | None = None,
    limit: int = 20,
) -> RestaurantDiscoveryRead:
    resolved = resolve_discovery_scope(
        session, user, query, intent=intent, location_override=location_override
    )
    profile = user.profile
    latitude = location_override[0] if location_override else (profile.current_latitude if profile else None)
    longitude = location_override[1] if location_override else (profile.current_longitude if profile else None)
    maximum_delivery_minutes: int | None = resolved["maximum_delivery_minutes"]  # type: ignore[assignment]
    needs_location = bool(
        maximum_delivery_minutes is not None and (latitude is None or longitude is None)
    )
    city: str | None = resolved["city"]  # type: ignore[assignment]
    explicit_cuisine: str | None = resolved["explicit_cuisine"]  # type: ignore[assignment]
    minimum_rating: Decimal | None = resolved["minimum_rating"]  # type: ignore[assignment]
    maximum_price: Decimal | None = resolved["maximum_price"]  # type: ignore[assignment]
    terms: list[str] = list(resolved["terms"])  # type: ignore[arg-type]
    require_jain: bool = bool(resolved["require_jain"])
    dietary_filter: str | None = resolved["dietary_filter"]  # type: ignore[assignment]

    if needs_location:
        return RestaurantDiscoveryRead(
            query=query,
            city_filter=city,
            cuisine_filter=explicit_cuisine,
            minimum_rating=minimum_rating,
            maximum_delivery_minutes=maximum_delivery_minutes,
            needs_location=True,
            explanation="Detect or save your delivery location so I can filter restaurants by delivery time.",
            results=[],
        )

    dish_query = " ".join(terms) if terms else None
    diet_arg = dietary_filter if dietary_filter in {"vegetarian", "eggetarian", "non_vegetarian"} else None
    matches = discover_restaurants(
        session,
        city=city,
        cuisine=explicit_cuisine,
        dish_query=dish_query,
        dietary_classification=diet_arg,
        maximum_dish_price=maximum_price,
        minimum_rating=minimum_rating,
        maximum_delivery_eta_minutes=maximum_delivery_minutes,
        is_open=True,
        jain_friendly=True if require_jain else None,
        destination_latitude=latitude,
        destination_longitude=longitude,
        only_orderable=True,
        limit=limit,
        offset=0,
    )
    results = [
        RestaurantSearchRead(
            **RestaurantRead.model_validate(restaurant).model_dump(),
            can_accept_orders=can_accept_orders,
            estimated_delivery=estimate,
        )
        for restaurant, estimate, can_accept_orders in matches
    ]
    return RestaurantDiscoveryRead(
        query=query,
        city_filter=city,
        cuisine_filter=explicit_cuisine,
        minimum_rating=minimum_rating,
        maximum_delivery_minutes=maximum_delivery_minutes,
        needs_location=False,
        results=results,
    )


def discover_restaurants(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_name: str | None = None,
    dietary_classification: str | None = None,
    maximum_dish_price: Decimal | None = None,
    dish_query: str | None = None,
    minimum_rating: Decimal | None = None,
    maximum_delivery_eta_minutes: int | None = None,
    is_open: bool | None = None,
    jain_friendly: bool | None = None,
    destination_latitude: Decimal | None = None,
    destination_longitude: Decimal | None = None,
    only_orderable: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[tuple[Restaurant, DeliveryEstimate | None, bool]]:
    has_destination = (
        destination_latitude is not None and destination_longitude is not None
    )
    paginate_in_python = maximum_delivery_eta_minutes is not None or only_orderable
    candidates = search_restaurant_candidates(
        session,
        city=city,
        cuisine=cuisine,
        restaurant_name=restaurant_name,
        dietary_classification=dietary_classification,
        maximum_dish_price=maximum_dish_price,
        dish_query=dish_query,
        minimum_rating=minimum_rating,
        is_open=is_open,
        jain_friendly=jain_friendly,
        limit=None if paginate_in_python else limit,
        offset=0 if paginate_in_python else offset,
    )

    matches: list[tuple[Restaurant, DeliveryEstimate | None, bool]] = []
    for restaurant, minimum_preparation in candidates:
        estimate = None
        if has_destination and minimum_preparation is not None:
            estimate = estimate_delivery(
                restaurant,
                minimum_preparation,
                destination_latitude,
                destination_longitude,
            )

        within_delivery_radius = (
            estimate is None
            or estimate.distance_km <= float(restaurant.delivery_radius_km)
        )
        can_accept_orders = (
            restaurant.is_open
            and restaurant.delivery_available
            and minimum_preparation is not None
            and within_delivery_radius
        )
        if only_orderable and not can_accept_orders:
            continue
        if maximum_delivery_eta_minutes is not None:
            if estimate is None or estimate.total_eta_minutes > maximum_delivery_eta_minutes:
                continue
            if not within_delivery_radius or not restaurant.delivery_available:
                continue
        matches.append((restaurant, estimate, can_accept_orders))

    if paginate_in_python:
        return matches[offset : offset + limit]
    return matches


def build_restaurant_availability(
    restaurant: RestaurantRead,
    *,
    has_available_dishes: bool,
    estimated_delivery: DeliveryEstimate | None = None,
) -> RestaurantAvailabilityRead:
    within_delivery_radius = (
        estimated_delivery is None
        or estimated_delivery.distance_km <= float(restaurant.delivery_radius_km)
    )
    return RestaurantAvailabilityRead(
        **restaurant.model_dump(),
        can_accept_orders=(
            restaurant.is_open
            and restaurant.delivery_available
            and has_available_dishes
            and within_delivery_radius
        ),
    )


def get_restaurant_menu(
    session: Session,
    restaurant_id: UUID,
    *,
    destination_latitude: Decimal | None = None,
    destination_longitude: Decimal | None = None,
) -> RestaurantMenuRead | None:
    restaurant = get_restaurant(session, restaurant_id)
    if restaurant is None:
        return None

    available_dishes = list_dishes(
        session,
        restaurant_id=restaurant.id,
        is_available=True,
        limit=None,
    )
    restaurant_read = RestaurantRead.model_validate(restaurant)
    menu_dishes: list[MenuDishRead] = []
    menu_estimate = None
    for dish in available_dishes:
        estimate = None
        if destination_latitude is not None and destination_longitude is not None:
            estimate = estimate_delivery(
                restaurant,
                dish.preparation_time_minutes,
                destination_latitude,
                destination_longitude,
            )
        if menu_estimate is None or (
            estimate is not None
            and estimate.total_eta_minutes < menu_estimate.total_eta_minutes
        ):
            menu_estimate = estimate
        can_order_dish = restaurant.is_open and restaurant.delivery_available
        if estimate is not None:
            can_order_dish = can_order_dish and (
                estimate.distance_km <= float(restaurant.delivery_radius_km)
            )
        menu_dishes.append(
            MenuDishRead(
                **DishRead.model_validate(dish).model_dump(),
                estimated_delivery=estimate,
                orderable=can_order_dish,
            )
        )

    availability = build_restaurant_availability(
        restaurant_read,
        has_available_dishes=bool(available_dishes),
        estimated_delivery=menu_estimate,
    )
    return RestaurantMenuRead(restaurant=availability, dishes=menu_dishes)
