from datetime import datetime
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_db
from backend.app.core.config import get_settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.core.observability import log_event, metrics
from backend.app.models import User
from backend.app.schemas.orders import (
    OrderCreateRequest,
    OrderDetailRead,
    OrderPreviewRead,
    OrderPreviewRequest,
    OrderEventRead,
    OrderRead,
    OrderTrackRead,
)
from backend.app.services.orders import (
    OrderNotFound,
    OrderPolicyViolation,
    cancel_user_order,
    can_cancel_order,
    get_user_order,
    list_user_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])
_ORDER_EVENT_STATUS_ORDER = {
    "placed": 0,
    "accepted": 1,
    "preparing": 2,
    "out_for_delivery": 3,
    "delivered": 4,
    "cancelled": 5,
}


def _event_sort_key(event: OrderEventRead) -> tuple[datetime, int, str]:
    to_status = event.details.get("to_status")
    return (
        event.created_at,
        _ORDER_EVENT_STATUS_ORDER.get(str(to_status), 99),
        str(event.id),
    )


@router.post("/preview", response_model=OrderPreviewRead)
def create_order_preview(
    request: OrderPreviewRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderPreviewRead:
    latitude = request.destination_latitude if request.destination_latitude is not None else (user.profile.current_latitude if user.profile else None)
    longitude = request.destination_longitude if request.destination_longitude is not None else (user.profile.current_longitude if user.profile else None)
    if latitude is None or longitude is None:
        raise HTTPException(status_code=422, detail="Detect or set a delivery location before creating an order preview.")
    try:
        return preview_order(
            session,
            user,
            delivery_address_id=request.delivery_address_id,
            destination_latitude=latitude,
            destination_longitude=longitude,
        )
    except OrderNotFound as error:
        metrics.record_order("place", "rejected", "not_found")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except OrderPolicyViolation as error:
        metrics.record_order("place", "rejected", "policy")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def create_order(
    http_request: Request,
    request: OrderCreateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderRead:
    rate_limiter.check(http_request, "order", get_settings().rate_limit_order_per_minute)
    try:
        order = place_order(
            session,
            user,
            confirmation_id=request.confirmation_id,
            budget_approved=request.budget_approved,
        )
    except OrderNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except OrderPolicyViolation as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    metrics.record_order("place", "success", "success")
    log_event(logging.getLogger("backend.orders"), logging.INFO,
              "order_placement_completed", component="orders",
              operation="place", outcome="success")
    return OrderRead.model_validate(order)


@router.get("", response_model=list[OrderRead])
def get_orders(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> list[OrderRead]:
    orders = list_user_orders(
        session, user.id, limit=limit, offset=offset
    )
    return [OrderRead.model_validate(order) for order in orders]


@router.get("/{order_id}", response_model=OrderDetailRead)
def get_order(
    order_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderDetailRead:
    order = get_user_order(session, user.id, order_id)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )
    detail = OrderDetailRead.model_validate(order)
    detail.events.sort(key=_event_sort_key)
    return detail


@router.get("/{order_id}/track", response_model=OrderTrackRead)
def track_order(
    order_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderTrackRead:
    order = get_user_order(session, user.id, order_id)
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )
    events = sorted(
        (OrderEventRead.model_validate(event) for event in order.events),
        key=_event_sort_key,
    )
    return OrderTrackRead(
        order_id=order.id,
        status=order.status,
        created_at=order.created_at,
        updated_at=order.updated_at,
        cancellation_allowed=can_cancel_order(order.status),
        history=events,
    )


@router.post("/{order_id}/cancel", response_model=OrderDetailRead)
def cancel_order(
    order_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> OrderDetailRead:
    try:
        order = cancel_user_order(session, user.id, order_id)
    except OrderNotFound as error:
        metrics.record_order("cancel", "rejected", "not_found")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except OrderPolicyViolation as error:
        metrics.record_order("cancel", "rejected", "policy")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    session.expire(order, ["events"])
    detail = OrderDetailRead.model_validate(order)
    metrics.record_order("cancel", "success", "success")
    log_event(logging.getLogger("backend.orders"), logging.INFO,
              "order_cancellation_completed", component="orders",
              operation="cancel", outcome="success")
    detail.events.sort(key=_event_sort_key)
    return detail
