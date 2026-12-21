from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.repositories.catalog import (
    get_dish,
    get_restaurant,
    list_dishes,
    list_restaurants,
)
from backend.app.schemas.catalog import DishRead, RestaurantRead

router = APIRouter(tags=["catalog"])


@router.get("/restaurants", response_model=list[RestaurantRead])
def read_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    is_open: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[RestaurantRead]:
    return list(
        list_restaurants(
            session,
            city=city,
            cuisine=cuisine,
            is_open=is_open,
            limit=limit,
            offset=offset,
        )
    )


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantRead)
def read_restaurant(restaurant_id: UUID, session: Session = Depends(get_db)) -> RestaurantRead:
    restaurant = get_restaurant(session, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return restaurant


@router.get("/dishes", response_model=list[DishRead])
def read_dishes(
    restaurant_id: UUID | None = None,
    restaurant_city: str | None = None,
    cuisine: str | None = None,
    dietary_classification: str | None = None,
    jain_friendly: bool | None = None,
    egg_classification: str | None = None,
    spice_level: str | None = None,
    is_available: bool | None = None,
    maximum_price: Decimal | None = Query(default=None, ge=0),
    maximum_preparation_time_minutes: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[DishRead]:
    return list(
        list_dishes(
            session,
            restaurant_id=restaurant_id,
            restaurant_city=restaurant_city,
            cuisine=cuisine,
            dietary_classification=dietary_classification,
            jain_friendly=jain_friendly,
            egg_classification=egg_classification,
            spice_level=spice_level,
            is_available=is_available,
            maximum_price=maximum_price,
            maximum_preparation_time_minutes=maximum_preparation_time_minutes,
            limit=limit,
            offset=offset,
        )
    )


@router.get("/dishes/{dish_id}", response_model=DishRead)
def read_dish(dish_id: UUID, session: Session = Depends(get_db)) -> DishRead:
    dish = get_dish(session, dish_id)
    if dish is None:
        raise HTTPException(status_code=404, detail="Dish not found")
    return dish
