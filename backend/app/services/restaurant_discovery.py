from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import select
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
    RestaurantMenuRead,
    RestaurantRead,
    DishDiscoveryItem,
    DishDiscoveryRead,
)
from backend.app.services.delivery_estimation import estimate_delivery
from backend.app.schemas.search_intent import SearchIntent


_FILTER_WORDS = {
    "a", "an", "the", "me", "my", "some", "something", "good", "best", "nice",
    "find", "give", "show", "search", "recommend", "suggest", "looking", "for",
    "food", "dish", "dishes", "item", "items", "restaurant", "restaurants", "restro",
    "which", "serves", "serve", "serving", "under", "below", "less", "than", "with",
    "and", "near", "spicy", "hot", "mild", "not", "too", "healthy", "any", "that",
    "has", "have", "available", "veg", "vegetarian", "nonveg", "non", "jain", "egg",
    "rated", "rating", "above", "over", "at", "least", "within", "minutes", "minute",
    "min", "budget", "of", "rs", "in", "bengaluru", "bangalore", "city",
}


def _discovery_filters(query: str) -> tuple[Decimal | None, str | None, list[str], Decimal | None, int | None]:
    normalized = query.casefold()
    price_text = re.sub(r"\b(?:within|under|below|less\s+than|at\s+most)\s*\d+\s*(?:min|minutes|mins)\b", " ", normalized)
    price_match = re.search(
        r"\b(?:under|below|less\s+than|at\s+most|up\s+to|upto|budget(?:\s+of)?)\s*(?:\u20b9|rs\.?\s*)?([\d,]+)",
        price_text,
    )
    maximum_price = Decimal(price_match.group(1).replace(",", "")) if price_match else None
    rating_match = re.search(r"\b(?:rating|rated)\s*(?:above|over|at\s+least|of)?\s*(\d(?:\.\d)?)\b", normalized)
    minimum_rating = Decimal(rating_match.group(1)) if rating_match else None
    eta_match = re.search(r"\b(?:within|under|below|less\s+than|at\s+most)\s*(\d+)\s*(?:min|minutes|mins)\b", normalized)
    maximum_delivery_minutes = int(eta_match.group(1)) if eta_match else None
    if re.search(r"\b(?:mild|less\s+spicy|not\s+(?:too\s+)?spicy)\b", normalized):
        spice_filter = "mild"
    elif re.search(r"\b(?:spicy|hot)\b", normalized):
        spice_filter = "spicy"
    else:
        spice_filter = None
    cleaned = re.sub(r"(?:under|below|less\s+than|at\s+most|up\s+to|upto|budget(?:\s+of)?)\s*(?:\u20b9|rs\.?\s*)?[\d,]+", " ", normalized)
    cleaned = re.sub(r"\u20b9\s*[\d,]+|\brs\.?\s*[\d,]+|\b\d+\s*(?:minutes?|mins?)\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:rating|rated)\s*(?:above|over|at\s+least|of)?\s*\d(?:\.\d)?\b", " ", cleaned)
    query_terms = [
        token for token in re.findall(r"[a-z0-9]+", cleaned)
        if token not in _FILTER_WORDS and not token.isdigit()
    ]
    return maximum_price, spice_filter, query_terms, minimum_rating, maximum_delivery_minutes


def discover_menu_items(
    session: Session,
    user: User,
    query: str,
    *,
    intent: SearchIntent | None = None,
    candidate_dish_ids: set[UUID] | None = None,
    location_override: tuple[Decimal, Decimal] | None = None,
) -> DishDiscoveryRead:
    maximum_price, spice_filter, terms, minimum_rating, maximum_delivery_minutes = _discovery_filters(query)
    if intent is not None:
        maximum_price = intent.maximum_price if intent.maximum_price is not None else maximum_price
        minimum_rating = intent.minimum_rating if intent.minimum_rating is not None else minimum_rating
        maximum_delivery_minutes = intent.maximum_delivery_minutes if intent.maximum_delivery_minutes is not None else maximum_delivery_minutes
        if intent.spice_level is not None:
            spice_filter = "mild" if intent.spice_level == "mild" else "spicy"
        if intent.dish:
            terms = [token for token in re.findall(r"[a-z0-9]+", intent.dish.casefold()) if token not in _FILTER_WORDS]
        elif intent.ingredients:
            terms = [token for value in intent.ingredients for token in re.findall(r"[a-z0-9]+", value.casefold())]
    profile = user.profile
    city_values = list(session.scalars(select(Restaurant.city).distinct()).all())
    cuisine_values = list(session.scalars(select(Restaurant.cuisine).distinct()).all())
    explicit_city = next((value for value in city_values if value.casefold() in query.casefold()), None)
    explicit_cuisine = next((value for value in cuisine_values if value.casefold() in query.casefold()), None)
    if intent and intent.cuisine:
        explicit_cuisine = next((value for value in cuisine_values if value.casefold() == intent.cuisine.casefold()), None)
    location_terms = {
        token for label in (explicit_city, explicit_cuisine) if label
        for token in re.findall(r"[a-z0-9]+", label.casefold())
    }
    terms = [term for term in terms if term not in location_terms]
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
    city = explicit_city or (
        (profile.location_city or profile.default_city)
        if profile and location_override is None else None
    )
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
    explicit_jain = bool(re.search(r"\bjain\b", query, re.I))
    explicit_vegetarian = bool(
        re.search(r"\bvegetarian\b|(?<!non-)\bveg\b", query, re.I)
        and not re.search(r"\bnon[ -]vegetarian\b|\bnon[ -]veg\b", query, re.I)
    )
    explicit_eggetarian = bool(re.search(r"\beggetarian\b", query, re.I))
    explicit_nonveg = bool(re.search(r"\b(?:chicken|fish|mutton|beef|pork|non[ -]?veg(?:etarian)?)\b", query, re.I))
    if intent and intent.dietary_preference == "vegetarian":
        explicit_vegetarian = True
    elif intent and intent.dietary_preference == "eggetarian":
        explicit_eggetarian = True
    dietary_filter = None
    if profile and profile.diet in {"veg", "jain"}:
        dietary_filter = "vegetarian"
        statement = statement.where(Dish.dietary_classification == "vegetarian")
    elif profile and profile.diet == "eggetarian":
        dietary_filter = "eggetarian"
        statement = statement.where(Dish.dietary_classification.in_(("vegetarian", "eggetarian")))
    elif explicit_jain or explicit_vegetarian:
        dietary_filter = "vegetarian"
        statement = statement.where(Dish.dietary_classification == "vegetarian")
    elif explicit_eggetarian:
        dietary_filter = "eggetarian"
        statement = statement.where(Dish.dietary_classification.in_(("vegetarian", "eggetarian")))
    if (profile and profile.diet == "jain") or explicit_jain:
        statement = statement.where(Dish.jain_friendly.is_(True))
    if candidate_dish_ids is None:
        for term in terms:
            statement = statement.where(Dish.name.ilike(f"%{term}%"))
    statement = statement.order_by(Restaurant.rating.desc(), Dish.price, Dish.name).limit(60)

    latitude = location_override[0] if location_override else (profile.current_latitude if profile else None)
    longitude = location_override[1] if location_override else (profile.current_longitude if profile else None)
    needs_location = bool(
        maximum_delivery_minutes is not None
        and (latitude is None or longitude is None)
    )
    results: list[DishDiscoveryItem] = []
    for dish, restaurant in session.execute(statement).all():
        if needs_location:
            continue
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
        if profile and profile.allergens:
            if not dish.allergen_information_complete:
                continue
            dish_allergens = {str(value).casefold() for value in (dish.allergens or [])}
            if any(str(value).casefold() in dish_allergens for value in profile.allergens):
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
    dietary_conflict = bool(profile and profile.diet in {"veg", "jain"} and explicit_nonveg)
    explanation = (
        f"The requested {', '.join(terms) or 'dish'} conflicts with your vegetarian preference. "
        "I can help find a vegetarian alternative instead."
        if dietary_conflict else None
    )
    return DishDiscoveryRead(
        query=query,
        maximum_price=maximum_price,
        spice_filter=spice_filter,
        dietary_filter=dietary_filter,
        minimum_rating=minimum_rating,
        maximum_delivery_minutes=maximum_delivery_minutes,
        needs_location=needs_location,
        explanation=explanation,
        conflict="dietary_preference" if dietary_conflict else None,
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
    limit: int = 50,
    offset: int = 0,
) -> list[tuple[Restaurant, DeliveryEstimate | None, bool]]:
    has_destination = (
        destination_latitude is not None and destination_longitude is not None
    )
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
        limit=None if maximum_delivery_eta_minutes is not None else limit,
        offset=0 if maximum_delivery_eta_minutes is not None else offset,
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
        if maximum_delivery_eta_minutes is not None:
            if estimate is None or estimate.total_eta_minutes > maximum_delivery_eta_minutes:
                continue
            if not within_delivery_radius or not restaurant.delivery_available:
                continue
        matches.append((restaurant, estimate, can_accept_orders))

    if maximum_delivery_eta_minutes is not None:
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
