from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from functools import wraps
import logging
import time
from typing import Annotated, Generator, Literal, NoReturn
from uuid import UUID

from fastapi import HTTPException
from mcp import MCPError
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session

from backend.app.mcp_server.auth import (
    get_mcp_session_factory,
    require_mcp_user,
)
from backend.app.mcp_server.schemas import RestaurantSearchResult
from backend.app.models import OrderEvent, User
from backend.app.core.observability import log_event, metrics
from backend.app.schemas.catalog import (
    RestaurantRead,
    RestaurantSearchRead,
    RestaurantMenuRead,
)
from backend.app.schemas.cart import CartRead
from backend.app.schemas.orders import (
    OrderDetailRead,
    OrderPreviewRead,
    OrderRead,
    OrderTrackRead,
)
from backend.app.services.cart import (
    CartPolicyViolation,
    add_cart_item,
    cart_read,
)
from backend.app.services.orders import (
    OrderNotFound,
    OrderPolicyViolation,
    cancel_user_order,
    can_cancel_order,
    get_user_order,
    place_order as place_order_service,
    preview_order as preview_order_service,
)
from backend.app.services.restaurant_discovery import (
    discover_restaurants,
    get_restaurant_menu,
)

MCP_ERROR_CODE = -32000
ORDER_EVENT_STATUS_ORDER = {
    "placed": 0,
    "accepted": 1,
    "preparing": 2,
    "out_for_delivery": 3,
    "delivered": 4,
    "cancelled": 5,
}


def observe_mcp_tool(name: str):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            started = time.perf_counter()
            try:
                result = function(*args, **kwargs)
            except Exception:
                metrics.record_mcp_tool(name, "failure")
                if name == "place_order":
                    metrics.record_order("place", "failure", "other")
                elif name == "cancel_order":
                    metrics.record_order("cancel", "failure", "other")
                log_event(logging.getLogger("backend.mcp"), logging.WARNING,
                          "mcp_tool_failed", component="mcp", tool=name,
                          outcome="failure", category="other",
                          duration_ms=round((time.perf_counter() - started) * 1000, 2))
                raise
            metrics.record_mcp_tool(name, "success")
            if name == "place_order":
                metrics.record_order("place", "success", "success")
            elif name == "cancel_order":
                metrics.record_order("cancel", "success", "success")
            log_event(logging.getLogger("backend.mcp"), logging.INFO,
                      "mcp_tool_completed", component="mcp", tool=name,
                      outcome="success",
                      duration_ms=round((time.perf_counter() - started) * 1000, 2))
            return result
        return wrapped
    return decorate

mcp = MCPServer(
    "Twiggy Genie",
    instructions=(
        "Use preview_order before place_order. Pass the real confirmation_id "
        "returned by preview_order; place_order enforces its expiry, ownership, "
        "cart snapshot, budget approval, and all commerce policies."
    ),
)


@contextmanager
def authenticated_session() -> Generator[tuple[Session, User], None, None]:
    with get_mcp_session_factory()() as session:
        try:
            user = require_mcp_user(session)
        except HTTPException as error:
            raise MCPError(
                code=MCP_ERROR_CODE,
                message=error.detail,
                data={
                    "code": "UNAUTHENTICATED",
                    "message": error.detail,
                },
            ) from error
        yield session, user


def raise_structured_error(code: str, message: str) -> NoReturn:
    raise MCPError(
        code=MCP_ERROR_CODE,
        message=message,
        data={"code": code, "message": message},
    )


def _validate_destination(
    latitude: Decimal | None,
    longitude: Decimal | None,
    maximum_delivery_eta_minutes: int | None = None,
) -> None:
    if (latitude is None) != (longitude is None):
        raise_structured_error(
            "INVALID_COORDINATES",
            "Destination latitude and longitude must be supplied together",
        )
    if maximum_delivery_eta_minutes is not None and latitude is None:
        raise_structured_error(
            "INVALID_COORDINATES",
            "Destination coordinates are required for an ETA filter",
        )


def _event_sort_key(event: OrderEvent) -> tuple[datetime, int, str]:
    to_status = event.details.get("to_status")
    return (
        event.created_at,
        ORDER_EVENT_STATUS_ORDER.get(str(to_status), 99),
        str(event.id),
    )


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False)
)
@observe_mcp_tool("search_restaurants")
def search_restaurants(
    city: Annotated[str | None, Field(max_length=100, description="Exact city filter.")] = None,
    cuisine: Annotated[str | None, Field(max_length=100, description="Exact cuisine filter.")] = None,
    restaurant_name: Annotated[str | None, Field(max_length=160, description="Restaurant name preference.")] = None,
    dish_query: Annotated[str | None, Field(max_length=160, description="Requested dish or menu-item terms.")] = None,
    dietary_classification: Literal["vegetarian", "eggetarian", "non_vegetarian"] | None = None,
    maximum_dish_price: Annotated[Decimal | None, Field(ge=0, le=1_000_000)] = None,
    minimum_rating: Annotated[Decimal | None, Field(ge=0, le=5)] = None,
    maximum_delivery_eta_minutes: Annotated[int | None, Field(ge=1, le=1440)] = None,
    is_open: bool | None = None,
    jain_friendly: bool | None = None,
    destination_latitude: Annotated[Decimal | None, Field(ge=-90, le=90)] = None,
    destination_longitude: Annotated[Decimal | None, Field(ge=-180, le=180)] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 50,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> RestaurantSearchResult:
    """Search stored restaurants with catalog, availability, and delivery filters."""
    _validate_destination(destination_latitude, destination_longitude)
    cleaned_city = city.strip() if city is not None else None
    cleaned_cuisine = cuisine.strip() if cuisine is not None else None
    cleaned_restaurant_name = restaurant_name.strip() if restaurant_name is not None else None
    cleaned_dish_query = dish_query.strip() if dish_query is not None else None
    if city is not None and not cleaned_city:
        raise_structured_error("INVALID_CITY", "City must not be blank")
    if cuisine is not None and not cleaned_cuisine:
        raise_structured_error("INVALID_CUISINE", "Cuisine must not be blank")
    if restaurant_name is not None and not cleaned_restaurant_name:
        raise_structured_error("INVALID_RESTAURANT_NAME", "Restaurant name must not be blank")
    if dish_query is not None and not cleaned_dish_query:
        raise_structured_error("INVALID_DISH_QUERY", "Dish query must not be blank")

    with authenticated_session() as (session, user):
        profile = user.profile
        if profile is not None:
            cleaned_city = cleaned_city or profile.location_city or profile.default_city
            if destination_latitude is None:
                destination_latitude = profile.current_latitude
            if destination_longitude is None:
                destination_longitude = profile.current_longitude
        _validate_destination(destination_latitude, destination_longitude, maximum_delivery_eta_minutes)
        matches = discover_restaurants(
            session,
            city=cleaned_city,
            cuisine=cleaned_cuisine,
            restaurant_name=cleaned_restaurant_name,
            dish_query=cleaned_dish_query,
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
        return RestaurantSearchResult(
            restaurants=[
                RestaurantSearchRead(
                    **RestaurantRead.model_validate(restaurant).model_dump(),
                    can_accept_orders=can_accept_orders,
                    estimated_delivery=estimate,
                )
                for restaurant, estimate, can_accept_orders in matches
            ]
        )


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False)
)
@observe_mcp_tool("get_menu")
def get_menu(
    restaurant_id: UUID,
    destination_latitude: Annotated[Decimal | None, Field(ge=-90, le=90)] = None,
    destination_longitude: Annotated[Decimal | None, Field(ge=-180, le=180)] = None,
) -> RestaurantMenuRead:
    """Get an existing restaurant's available menu and orderability estimates."""
    _validate_destination(destination_latitude, destination_longitude)
    with authenticated_session() as (session, _):
        menu = get_restaurant_menu(
            session,
            restaurant_id,
            destination_latitude=destination_latitude,
            destination_longitude=destination_longitude,
        )
        if menu is None:
            raise_structured_error("RESTAURANT_NOT_FOUND", "Restaurant not found")
        return menu


@mcp.tool()
@observe_mcp_tool("add_to_cart")
def add_to_cart(
    dish_id: UUID,
    quantity: Annotated[int, Field(ge=1, le=99)] = 1,
) -> CartRead:
    """Add an available dish to the authenticated user's cart using catalog pricing."""
    with authenticated_session() as (session, user):
        try:
            item = add_cart_item(session, user, dish_id, quantity)
            if item is None:
                raise_structured_error("DISH_NOT_FOUND", "Dish not found")
            return cart_read(session, user)
        except CartPolicyViolation as error:
            raise_structured_error("CART_POLICY_VIOLATION", str(error))


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False)
)
@observe_mcp_tool("view_cart")
def view_cart() -> CartRead:
    """View the authenticated user's cart and backend-calculated totals."""
    with authenticated_session() as (session, user):
        try:
            return cart_read(session, user)
        except CartPolicyViolation as error:
            raise_structured_error("CART_POLICY_VIOLATION", str(error))


@mcp.tool()
@observe_mcp_tool("preview_order")
def preview_order(
    delivery_address_id: UUID,
    destination_latitude: Annotated[Decimal | None, Field(ge=-90, le=90)] = None,
    destination_longitude: Annotated[Decimal | None, Field(ge=-180, le=180)] = None,
) -> OrderPreviewRead:
    """Create a real expiring confirmation for the user's current cart."""
    with authenticated_session() as (session, user):
        latitude = destination_latitude if destination_latitude is not None else (user.profile.current_latitude if user.profile else None)
        longitude = destination_longitude if destination_longitude is not None else (user.profile.current_longitude if user.profile else None)
        if latitude is None or longitude is None:
            raise_structured_error("LOCATION_REQUIRED", "Detect or set a delivery location before previewing the order")
        try:
            return preview_order_service(
                session,
                user,
                delivery_address_id=delivery_address_id,
                destination_latitude=latitude,
                destination_longitude=longitude,
            )
        except OrderNotFound as error:
            raise_structured_error("ADDRESS_NOT_FOUND", str(error))
        except OrderPolicyViolation as error:
            raise_structured_error("ORDER_POLICY_VIOLATION", str(error))


@mcp.tool()
@observe_mcp_tool("place_order")
def place_order(
    confirmation_id: UUID,
    budget_approved: Annotated[bool, Field(strict=True)] = False,
) -> OrderRead:
    """Place an order only with its valid backend confirmation ID."""
    with authenticated_session() as (session, user):
        try:
            order = place_order_service(
                session,
                user,
                confirmation_id=confirmation_id,
                budget_approved=budget_approved,
            )
        except OrderNotFound as error:
            raise_structured_error("CONFIRMATION_NOT_FOUND", str(error))
        except OrderPolicyViolation as error:
            raise_structured_error("ORDER_POLICY_VIOLATION", str(error))
        return OrderRead.model_validate(order)


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False)
)
@observe_mcp_tool("track_order")
def track_order(order_id: UUID) -> OrderTrackRead:
    """Track only the authenticated user's order and its status history."""
    with authenticated_session() as (session, user):
        order = get_user_order(session, user.id, order_id)
        if order is None:
            raise_structured_error("ORDER_NOT_FOUND", "Order not found")
        history = sorted(order.events, key=_event_sort_key)
        return OrderTrackRead(
            order_id=order.id,
            status=order.status,
            created_at=order.created_at,
            updated_at=order.updated_at,
            cancellation_allowed=can_cancel_order(order.status),
            history=history,
        )


@mcp.tool()
@observe_mcp_tool("cancel_order")
def cancel_order(order_id: UUID) -> OrderDetailRead:
    """Cancel the authenticated user's order when its current status allows it."""
    with authenticated_session() as (session, user):
        try:
            order = cancel_user_order(session, user.id, order_id)
        except OrderNotFound as error:
            raise_structured_error("ORDER_NOT_FOUND", str(error))
        except OrderPolicyViolation as error:
            raise_structured_error("ORDER_POLICY_VIOLATION", str(error))
        session.expire(order, ["events"])
        detail = OrderDetailRead.model_validate(order)
        detail.events.sort(
            key=lambda event: (
                event.created_at,
                ORDER_EVENT_STATUS_ORDER.get(
                    str(event.details.get("to_status")),
                    99,
                ),
                str(event.id),
            )
        )
        return detail
