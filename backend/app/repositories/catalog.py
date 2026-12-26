from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from backend.app.models import Dish, Restaurant


def list_restaurants(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    is_open: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Restaurant]:
    statement: Select[tuple[Restaurant]] = select(Restaurant).order_by(Restaurant.name)
    if city is not None:
        statement = statement.where(Restaurant.city.ilike(city))
    if cuisine is not None:
        statement = statement.where(Restaurant.cuisine.ilike(cuisine))
    if is_open is not None:
        statement = statement.where(Restaurant.is_open.is_(is_open))
    return list(session.scalars(statement.limit(limit).offset(offset)).all())


def get_restaurant(session: Session, restaurant_id: UUID) -> Restaurant | None:
    return session.get(Restaurant, restaurant_id)


def search_restaurant_candidates(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_name: str | None = None,
    dietary_classification: str | None = None,
    maximum_dish_price: Decimal | None = None,
    dish_query: str | None = None,
    minimum_rating: Decimal | None = None,
    is_open: bool | None = None,
    jain_friendly: bool | None = None,
    limit: int | None = 50,
    offset: int = 0,
) -> list[tuple[Restaurant, int | None]]:
    matching_dishes = [Dish.is_available.is_(True)]
    if dietary_classification is not None:
        matching_dishes.append(Dish.dietary_classification == dietary_classification)
    if maximum_dish_price is not None:
        matching_dishes.append(Dish.price <= maximum_dish_price)
    if jain_friendly is not None:
        matching_dishes.append(Dish.jain_friendly.is_(jain_friendly))
    # Search the actual menu before paginating restaurants. Without this, a
    # restaurant can be returned even when none of its dishes match the food
    # request, and relevant restaurants can be pushed beyond the result limit.
    ignored_words = {
        "a", "an", "the", "me", "my", "some", "good", "best", "top", "nice",
        "great", "find", "give", "gives", "want", "please", "food", "dish", "dishes",
        "restaurant", "restaurants", "restorent", "restraunt", "resturant", "restro",
        "restros", "place", "places", "eatery", "eateries", "which", "serves", "serve",
        "serving", "under", "below", "less", "than", "with", "without", "and", "for",
        "near", "nearby", "around", "spicy", "mild", "hot", "healthy", "something",
        "any", "that", "has", "have", "show", "recommend", "suggest", "breakfast",
        "meal", "veg", "vegetarian", "jain", "rated", "rating", "above", "over",
        "within", "arriving", "minutes", "minute", "min", "mins", "deliver", "delivery",
    }
    query_terms = [
        term for term in re.findall(r"[a-z0-9]+", dish_query.casefold())
        if term not in ignored_words and not term.isdigit()
    ] if dish_query else []
    term_aliases = {
        "sweet": ("sweet", "cake", "brownie", "jamun", "halwa", "ice cream", "muffin", "tart"),
    }
    for term in query_terms:
        alternatives = term_aliases.get(term)
        if alternatives:
            matching_dishes.append(
                or_(*(Dish.name.ilike(f"%{alternative}%") for alternative in alternatives))
            )
        else:
            matching_dishes.append(Dish.name.ilike(f"%{term}%"))

    minimum_preparation = (
        select(func.min(Dish.preparation_time_minutes))
        .where(Dish.restaurant_id == Restaurant.id, *matching_dishes)
        .correlate(Restaurant)
        .scalar_subquery()
    )
    statement = select(Restaurant, minimum_preparation).order_by(
        Restaurant.rating.desc(), Restaurant.name, Restaurant.id
    )
    if city is not None:
        statement = statement.where(Restaurant.city.ilike(city))
    if cuisine is not None:
        statement = statement.where(Restaurant.cuisine.ilike(cuisine))
    if restaurant_name is not None:
        statement = statement.where(Restaurant.name.ilike(f"%{restaurant_name}%"))
    if minimum_rating is not None:
        statement = statement.where(Restaurant.rating >= minimum_rating)
    if is_open is not None:
        statement = statement.where(Restaurant.is_open.is_(is_open))

    if any(
        value is not None
        for value in (dietary_classification, maximum_dish_price, jain_friendly, query_terms)
    ):
        statement = statement.where(minimum_preparation.is_not(None))
    if limit is not None:
        statement = statement.limit(limit)
    if offset:
        statement = statement.offset(offset)
    return [(row[0], row[1]) for row in session.execute(statement).all()]


def list_dishes(
    session: Session,
    *,
    restaurant_id: UUID | None = None,
    restaurant_city: str | None = None,
    cuisine: str | None = None,
    dietary_classification: str | None = None,
    jain_friendly: bool | None = None,
    egg_classification: str | None = None,
    spice_level: str | None = None,
    is_available: bool | None = None,
    maximum_price: Decimal | None = None,
    maximum_preparation_time_minutes: int | None = None,
    limit: int | None = 50,
    offset: int = 0,
) -> list[Dish]:
    statement: Select[tuple[Dish]] = select(Dish).order_by(Dish.name, Dish.price)
    if restaurant_city is not None:
        statement = statement.join(Dish.restaurant).where(Restaurant.city.ilike(restaurant_city))
    if restaurant_id is not None:
        statement = statement.where(Dish.restaurant_id == restaurant_id)
    if cuisine is not None:
        statement = statement.where(Dish.cuisine.ilike(cuisine))
    if dietary_classification is not None:
        statement = statement.where(Dish.dietary_classification == dietary_classification)
    if jain_friendly is not None:
        statement = statement.where(Dish.jain_friendly.is_(jain_friendly))
    if egg_classification is not None:
        statement = statement.where(Dish.egg_classification == egg_classification)
    if spice_level is not None:
        statement = statement.where(Dish.spice_level == spice_level)
    if is_available is not None:
        statement = statement.where(Dish.is_available.is_(is_available))
    if maximum_price is not None:
        statement = statement.where(Dish.price <= maximum_price)
    if maximum_preparation_time_minutes is not None:
        statement = statement.where(
            Dish.preparation_time_minutes <= maximum_preparation_time_minutes
        )
    if limit is not None:
        statement = statement.limit(limit)
    return list(session.scalars(statement.offset(offset)).all())


def get_dish(session: Session, dish_id: UUID) -> Dish | None:
    return session.get(Dish, dish_id)
