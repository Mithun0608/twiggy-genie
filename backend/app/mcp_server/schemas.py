from pydantic import BaseModel

from backend.app.schemas.catalog import RestaurantSearchRead


class RestaurantSearchResult(BaseModel):
    restaurants: list[RestaurantSearchRead]
