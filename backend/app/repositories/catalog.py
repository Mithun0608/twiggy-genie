from decimal import Decimal
from uuid import UUID

from sqlalchemy import Select, func, select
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
    dietary_classification: str | None = None,
    maximum_dish_price: Decimal | None = None,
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

    minimum_preparation = (
        select(func.min(Dish.preparation_time_minutes))
        .where(Dish.restaurant_id == Restaurant.id, *matching_dishes)
        .correlate(Restaurant)
        .scalar_subquery()
    )
    statement = select(Restaurant, minimum_preparation).order_by(
        Restaurant.name, Restaurant.id
    )
    if city is not None:
        statement = statement.where(Restaurant.city.ilike(city))
    if cuisine is not None:
        statement = statement.where(Restaurant.cuisine.ilike(cuisine))
    if minimum_rating is not None:
        statement = statement.where(Restaurant.rating >= minimum_rating)
    if is_open is not None:
        statement = statement.where(Restaurant.is_open.is_(is_open))

    if any(
        value is not None
        for value in (dietary_classification, maximum_dish_price, jain_friendly)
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
