from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.schemas.auth import AddressRead
from backend.app.schemas.catalog import DeliveryEstimate

OrderStatus = Literal[
    "placed",
    "accepted",
    "preparing",
    "out_for_delivery",
    "delivered",
    "cancelled",
]


class OrderPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_address_id: UUID
    destination_latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    destination_longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinate_pair(self) -> "OrderPreviewRequest":
        if (self.destination_latitude is None) != (self.destination_longitude is None):
            raise ValueError("Destination latitude and longitude must be supplied together.")
        return self


class OrderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: UUID
    budget_approved: bool = Field(default=False, strict=True)


class OrderPreviewItemRead(BaseModel):
    cart_item_id: UUID
    dish_name: str
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    estimated_delivery: DeliveryEstimate


class OrderPreviewRead(BaseModel):
    confirmation_id: UUID
    cart_id: UUID
    cart_version: int
    expires_at: datetime
    delivery_address: AddressRead
    items: list[OrderPreviewItemRead]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    requires_budget_approval: bool
    budget_approval_threshold: Decimal


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dish_id: UUID | None
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    cart_id: UUID | None
    status: OrderStatus
    currency: str
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    delivery_address: dict[str, object]
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemRead]


class OrderEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    details: dict[str, object]
    actor_user_id: UUID | None
    created_at: datetime


class OrderDetailRead(OrderRead):
    events: list[OrderEventRead]


class OrderTrackRead(BaseModel):
    order_id: UUID
    status: OrderStatus
    created_at: datetime
    updated_at: datetime
    cancellation_allowed: bool
    history: list[OrderEventRead]
