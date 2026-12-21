from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.catalog import DishRead


class CartItemAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: UUID
    quantity: int = Field(default=1, ge=1, le=99, strict=True)


class CartItemQuantityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=99, strict=True)


class CartItemRead(BaseModel):
    id: UUID
    dish: DishRead
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    orderable: bool


class CartRead(BaseModel):
    id: UUID
    status: Literal["active"]
    version: int
    restaurant_id: UUID | None
    items: list[CartItemRead]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
