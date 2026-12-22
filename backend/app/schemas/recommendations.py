from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from backend.app.schemas.catalog import DishDiscoveryItem

RecommendationReasonCode = Literal[
    "ordered_before",
    "ordered_repeatedly",
    "favorite_dish",
    "favorite_restaurant",
    "liked_dish",
    "similar_to_liked_dish",
    "similar_to_ordered_dish",
    "cuisine_preference",
    "meal_period_match",
    "budget_fit",
    "delivery_eligible",
    "within_delivery_radius",
    "historical_price_fit",
    "popular_completed_orders",
    "eligible_catalog_match",
]


class RecommendationItem(BaseModel):
    source: Literal["personalized", "popular_suggestion"]
    explanation: str = Field(min_length=1, max_length=240)
    score: float = Field(ge=0, le=1)
    result: DishDiscoveryItem
    ranking_components: dict[str, float] | None = None
    reason_codes: list[RecommendationReasonCode] | None = None
    explanation_source: Literal["personalized", "contextual", "popularity_fallback"] | None = None


class RecommendationRead(BaseModel):
    recommendations: list[RecommendationItem]
    source: Literal["personalized", "popular_suggestion"]
    applied_maximum_price: Decimal | None = None
    personalization_available: bool
