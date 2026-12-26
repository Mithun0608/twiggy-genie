from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.schemas.orders import OrderPreviewRead


AgentAction = Literal[
    "order",
    "modify",
    "another",
    "approve",
    "reject",
    "track",
    "cancel",
    "clarify",
]


class GenieIntent(BaseModel):
    """Validated intent extracted from one user turn."""

    model_config = ConfigDict(extra="forbid")

    action: AgentAction = "order"
    city: str | None = Field(default=None, max_length=100)
    cuisine: str | None = Field(default=None, max_length=100)
    food_query: str | None = Field(default=None, max_length=160)
    restaurant_name: str | None = Field(default=None, max_length=160)
    quantity: int = Field(default=1, ge=1, le=99)
    budget: Decimal | None = Field(default=None, ge=0, le=1_000_000)
    minimum_rating: Decimal | None = Field(default=None, ge=0, le=5)
    maximum_delivery_eta_minutes: int | None = Field(default=None, ge=1, le=1440)
    dietary_classification: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = None
    allergens_to_avoid: list[str] = Field(default_factory=list, max_length=50)
    spicy: bool = False
    less_spicy: bool = False
    destination_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    destination_longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    address_label: str | None = Field(default=None, max_length=60)
    target_cart_item: str | None = Field(default=None, max_length=160)
    order_id: UUID | None = None
    clarification: str | None = Field(default=None, max_length=400)

    @model_validator(mode="before")
    @classmethod
    def coerce_llm_nulls(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        cleaned = dict(value)
        if "allergens_to_avoid" in cleaned and cleaned["allergens_to_avoid"] is None:
            cleaned["allergens_to_avoid"] = []
        for bool_field in ("spicy", "less_spicy"):
            if bool_field in cleaned and cleaned[bool_field] is None:
                cleaned[bool_field] = False
        if "quantity" in cleaned and cleaned["quantity"] is None:
            cleaned["quantity"] = 1
        return cleaned

    @model_validator(mode="after")
    def require_coordinate_pair(self) -> "GenieIntent":
        if (self.destination_latitude is None) != (self.destination_longitude is None):
            raise ValueError("destination latitude and longitude must be supplied together")
        return self


class GenieChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID


class GenieChatResponse(BaseModel):
    conversation_id: UUID
    message: str
    awaiting_approval: bool = False
    confirmation_id: UUID | None = None
    order_id: UUID | None = None
    preview: OrderPreviewRead | None = None
    trace: list[dict[str, object]] = Field(default_factory=list)
    llm_provider: str | None = None
    llm_model: str | None = None
