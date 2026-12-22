from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class DishFavoriteRead(BaseModel):
    favorite_id: UUID
    dish_id: UUID
    dish_name: str
    restaurant_id: UUID
    restaurant_name: str
    price: Decimal
    cuisine: str
    created_at: datetime


class RestaurantFavoriteRead(BaseModel):
    favorite_id: UUID
    restaurant_id: UUID
    restaurant_name: str
    city: str
    cuisine: str
    rating: Decimal
    created_at: datetime


class FavoritesRead(BaseModel):
    dishes: list[DishFavoriteRead]
    restaurants: list[RestaurantFavoriteRead]

