from decimal import Decimal
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.api.auth import get_current_user
from backend.app.models import User
from backend.app.repositories.catalog import (
    get_restaurant,
    list_dishes,
)
from backend.app.schemas.catalog import (
    DietaryClassification,
    DishDiscoveryRead,
    RestaurantAvailabilityRead,
    RestaurantMenuRead,
    RestaurantRead,
    RestaurantSearchRead,
)
from backend.app.services.restaurant_discovery import (
    build_restaurant_availability,
    discover_restaurants,
    discover_menu_items,
    get_restaurant_menu,
)

router = APIRouter(prefix="/api", tags=["restaurant discovery"])

Coordinate = Annotated[Decimal | None, Query(ge=-90, le=90)]
Longitude = Annotated[Decimal | None, Query(ge=-180, le=180)]


@router.get("/dishes/search", response_model=DishDiscoveryRead)
def search_menu_items(
    query: str = Query(min_length=1, max_length=200),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> DishDiscoveryRead:
    """Deterministic food discovery: every result is an available linked menu row."""
    cleaned_query = query.strip()
    if not cleaned_query:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="query must not be blank",
        )
    return discover_menu_items(session, user, cleaned_query)


def _validate_destination(
    latitude: Decimal | None,
    longitude: Decimal | None,
    maximum_delivery_eta_minutes: int | None = None,
) -> None:
    if (latitude is None) != (longitude is None):
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Destination latitude and longitude must be supplied together",
        )
    if maximum_delivery_eta_minutes is not None and latitude is None:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail="Destination coordinates are required for an ETA filter",
        )


def _clean_filter(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"{field_name} must not be blank",
        )
    return cleaned


@router.get("/restaurants", response_model=list[RestaurantSearchRead])
def search_restaurants(
    city: str | None = Query(default=None, max_length=100),
    cuisine: str | None = Query(default=None, max_length=100),
    restaurant_name: str | None = Query(default=None, max_length=160),
    dish_query: str | None = Query(default=None, max_length=160),
    dietary_classification: DietaryClassification | None = None,
    maximum_dish_price: Decimal | None = Query(
        default=None, ge=0, le=1_000_000
    ),
    minimum_rating: Decimal | None = Query(default=None, ge=0, le=5),
    maximum_delivery_eta_minutes: int | None = Query(
        default=None, ge=1, le=1440
    ),
    is_open: bool | None = None,
    jain_friendly: bool | None = None,
    destination_latitude: Coordinate = None,
    destination_longitude: Longitude = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[RestaurantSearchRead]:
    _validate_destination(
        destination_latitude,
        destination_longitude,
        maximum_delivery_eta_minutes,
    )
    results = discover_restaurants(
        session,
        city=_clean_filter(city, "city"),
        cuisine=_clean_filter(cuisine, "cuisine"),
        restaurant_name=_clean_filter(restaurant_name, "restaurant_name"),
        dish_query=_clean_filter(dish_query, "dish_query"),
        dietary_classification=dietary_classification,
        maximum_dish_price=maximum_dish_price,
        minimum_rating=minimum_rating,
        maximum_delivery_eta_minutes=maximum_delivery_eta_minutes,
        is_open=is_open,
        jain_friendly=jain_friendly,
        destination_latitude=destination_latitude,
        destination_longitude=destination_longitude,
        limit=limit,
        offset=offset,
    )
    return [
        RestaurantSearchRead(
            **RestaurantRead.model_validate(restaurant).model_dump(),
            can_accept_orders=can_accept_orders,
            estimated_delivery=estimate,
        )
        for restaurant, estimate, can_accept_orders in results
    ]


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantAvailabilityRead)
def read_restaurant(
    restaurant_id: UUID,
    session: Session = Depends(get_db),
) -> RestaurantAvailabilityRead:
    restaurant = get_restaurant(session, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    restaurant_read = RestaurantRead.model_validate(restaurant)
    has_available_dishes = any(
        dish.is_available
        for dish in list_dishes(
            session,
            restaurant_id=restaurant.id,
            is_available=True,
            limit=1,
        )
    )
    return build_restaurant_availability(
        restaurant_read, has_available_dishes=has_available_dishes
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuRead)
def read_restaurant_menu(
    restaurant_id: UUID,
    destination_latitude: Coordinate = None,
    destination_longitude: Longitude = None,
    session: Session = Depends(get_db),
) -> RestaurantMenuRead:
    _validate_destination(destination_latitude, destination_longitude)
    menu = get_restaurant_menu(
        session,
        restaurant_id,
        destination_latitude=destination_latitude,
        destination_longitude=destination_longitude,
    )
    if menu is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return menu
