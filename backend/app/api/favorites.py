from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_db
from backend.app.models import User
from backend.app.schemas.favorites import (
    DishFavoriteRead,
    FavoritesRead,
    RestaurantFavoriteRead,
)
from backend.app.services.favorites import (
    FavoriteTargetNotFound,
    add_dish_favorite,
    add_restaurant_favorite,
    list_favorites,
    remove_dish_favorite,
    remove_restaurant_favorite,
)

router = APIRouter(prefix="/api/favorites", tags=["favorites"])


def _dish_read(favorite) -> DishFavoriteRead:
    dish = favorite.dish
    return DishFavoriteRead(
        favorite_id=favorite.id,
        dish_id=dish.id,
        dish_name=dish.name,
        restaurant_id=dish.restaurant.id,
        restaurant_name=dish.restaurant.name,
        price=dish.price,
        cuisine=dish.cuisine,
        created_at=favorite.created_at,
    )


def _restaurant_read(favorite) -> RestaurantFavoriteRead:
    restaurant = favorite.restaurant
    return RestaurantFavoriteRead(
        favorite_id=favorite.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        created_at=favorite.created_at,
    )


@router.get("/me", response_model=FavoritesRead)
def get_my_favorites(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> FavoritesRead:
    dishes, restaurants = list_favorites(session, user.id)
    return FavoritesRead(
        dishes=[_dish_read(item) for item in dishes],
        restaurants=[_restaurant_read(item) for item in restaurants],
    )


@router.put("/dishes/{dish_id}", response_model=DishFavoriteRead)
def favorite_dish(
    dish_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> DishFavoriteRead:
    try:
        favorite = add_dish_favorite(session, user.id, dish_id)
    except FavoriteTargetNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found") from None
    return _dish_read(favorite)


@router.delete("/dishes/{dish_id}", status_code=status.HTTP_204_NO_CONTENT)
def unfavorite_dish(
    dish_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    remove_dish_favorite(session, user.id, dish_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/restaurants/{restaurant_id}", response_model=RestaurantFavoriteRead)
def favorite_restaurant(
    restaurant_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> RestaurantFavoriteRead:
    try:
        favorite = add_restaurant_favorite(session, user.id, restaurant_id)
    except FavoriteTargetNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found") from None
    return _restaurant_read(favorite)


@router.delete("/restaurants/{restaurant_id}", status_code=status.HTTP_204_NO_CONTENT)
def unfavorite_restaurant(
    restaurant_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    remove_restaurant_favorite(session, user.id, restaurant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

