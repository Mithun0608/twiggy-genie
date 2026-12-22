from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchIntent(BaseModel):
    """Untrusted natural-language interpretation, validated before use."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    dish: str | None = Field(default=None, max_length=160)
    ingredients: list[str] = Field(default_factory=list, max_length=20)
    cuisine: str | None = Field(default=None, max_length=100)
    maximum_price: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    minimum_price: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    spice_level: Literal["mild", "medium", "high"] | None = None
    dietary_preference: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = None
    allergens_to_avoid: list[str] = Field(default_factory=list, max_length=50)
    minimum_rating: Decimal | None = Field(default=None, ge=0, le=5)
    maximum_delivery_minutes: int | None = Field(default=None, ge=1, le=1440)
    needs_location: bool = False

    @classmethod
    def from_result(cls, value: object) -> "SearchIntent":
        if isinstance(value, cls):
            return value
        if isinstance(value, BaseModel):
            value = value.model_dump()
        if not isinstance(value, dict):
            raise ValueError("Intent output must be an object")
        return cls.model_validate(value)
