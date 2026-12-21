from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    AuditLog,
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    User,
)
from backend.app.schemas.auth import AddressRead
from backend.app.schemas.cart import CartRead
from backend.app.schemas.catalog import DeliveryEstimate
from backend.app.schemas.orders import (
    OrderStatus,
    OrderPreviewItemRead,
    OrderPreviewRead,
)
from backend.app.services.cart import (
    CartPolicyViolation,
    build_cart_read,
    load_active_cart,
    validate_dish_for_user,
)
from backend.app.services.delivery_estimation import estimate_delivery

CONFIRMATION_TTL = timedelta(minutes=5)
BUDGET_APPROVAL_THRESHOLD = Decimal("2000.00")
ORDER_TRANSITIONS: dict[str, OrderStatus] = {
    "placed": "accepted",
    "accepted": "preparing",
    "preparing": "out_for_delivery",
    "out_for_delivery": "delivered",
}
CANCELLABLE_ORDER_STATUSES = frozenset({"placed", "accepted"})


class OrderPolicyViolation(Exception):
    pass


class OrderNotFound(Exception):
    pass


def can_cancel_order(status: str) -> bool:
    return status in CANCELLABLE_ORDER_STATUSES


def _record_order_transition(
    session: Session,
    *,
    order_id: UUID,
    from_status: str | None,
    to_status: OrderStatus,
    actor_user_id: UUID | None,
    source: str,
    occurred_at: datetime,
) -> None:
    details: dict[str, object] = {
        "from_status": from_status,
        "to_status": to_status,
        "source": source,
    }
    session.add(
        OrderEvent(
            order_id=order_id,
            event_type="status_transition",
            details=details,
            actor_user_id=actor_user_id,
            created_at=occurred_at,
        )
    )
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action="order.status_transition",
            entity_type="order",
            entity_id=str(order_id),
            details=details,
            created_at=occurred_at,
        )
    )


def _transition_order(
    session: Session,
    order: Order,
    *,
    to_status: OrderStatus,
    actor_user_id: UUID | None,
    source: str,
    occurred_at: datetime,
) -> bool:
    from_status = order.status
    valid_next_status = ORDER_TRANSITIONS.get(from_status)
    if to_status == "cancelled":
        if not can_cancel_order(from_status):
            raise OrderPolicyViolation(
                f"Orders cannot be cancelled while they are {from_status}"
            )
    elif valid_next_status != to_status:
        raise OrderPolicyViolation(
            f"Cannot transition an order from {from_status} to {to_status}"
        )

    result = session.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == from_status)
        .values(status=to_status, updated_at=occurred_at)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        return False

    order.status = to_status
    order.updated_at = occurred_at
    _record_order_transition(
        session,
        order_id=order.id,
        from_status=from_status,
        to_status=to_status,
        actor_user_id=actor_user_id,
        source=source,
        occurred_at=occurred_at,
    )
    return True


def _saved_address(user: User, address_id: UUID) -> dict[str, object] | None:
    if user.profile is None:
        return None
    for address in user.profile.saved_addresses:
        if address.get("id") == str(address_id):
            return dict(address)
    return None


def _delivery_estimates(
    cart: Cart,
    destination_latitude: Decimal,
    destination_longitude: Decimal,
) -> list[tuple[CartItem, DeliveryEstimate]]:
    estimates: list[tuple[CartItem, DeliveryEstimate]] = []
    for item in sorted(cart.items, key=lambda cart_item: str(cart_item.id)):
        estimate = estimate_delivery(
            item.dish.restaurant,
            item.dish.preparation_time_minutes,
            destination_latitude,
            destination_longitude,
        )
        if estimate.distance_km > float(item.dish.restaurant.delivery_radius_km):
            raise OrderPolicyViolation(
                f"Delivery address is outside the delivery radius for {item.dish.restaurant.name}"
            )
        estimates.append((item, estimate))
    return estimates


def preview_order(
    session: Session,
    user: User,
    *,
    delivery_address_id: UUID,
    destination_latitude: Decimal,
    destination_longitude: Decimal,
) -> OrderPreviewRead:
    try:
        cart = load_active_cart(session, user.id)
        if cart is None or not cart.items:
            raise OrderPolicyViolation("The active cart is empty")
        cart_state = build_cart_read(user, cart)
        for item in cart.items:
            validate_dish_for_user(user, item.dish)

        address = _saved_address(user, delivery_address_id)
        if address is None:
            raise OrderNotFound("Saved delivery address not found")
        delivery_address = AddressRead.model_validate(address)
        estimates = _delivery_estimates(
            cart, destination_latitude, destination_longitude
        )

        now = datetime.now(timezone.utc)
        expires_at = now + CONFIRMATION_TTL
        cart_snapshot: dict[str, object] = {
            "cart": cart_state.model_dump(mode="json"),
            "delivery_address": delivery_address.model_dump(mode="json"),
            "destination": {
                "latitude": str(destination_latitude),
                "longitude": str(destination_longitude),
            },
        }
        confirmation = Confirmation(
            id=uuid4(),
            user_id=user.id,
            cart_id=cart.id,
            cart_version=cart.version,
            cart_snapshot=cart_snapshot,
            confirmed_total=cart_state.total,
            expires_at=expires_at,
            status="pending",
        )
        session.add(confirmation)
        session.commit()

        return OrderPreviewRead(
            confirmation_id=confirmation.id,
            cart_id=cart.id,
            cart_version=cart.version,
            expires_at=expires_at,
            delivery_address=delivery_address,
            items=[
                OrderPreviewItemRead(
                    cart_item_id=item.id,
                    dish_name=item.dish.name,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    subtotal=item.unit_price * item.quantity,
                    estimated_delivery=estimate,
                )
                for item, estimate in estimates
            ],
            subtotal=cart_state.subtotal,
            delivery_fee=cart_state.delivery_fee,
            total=cart_state.total,
            requires_budget_approval=cart_state.total > BUDGET_APPROVAL_THRESHOLD,
            budget_approval_threshold=BUDGET_APPROVAL_THRESHOLD,
        )
    except CartPolicyViolation as error:
        session.rollback()
        raise OrderPolicyViolation(str(error)) from error
    except (OrderPolicyViolation, OrderNotFound):
        session.rollback()
        raise


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _read_confirmation_failure(
    session: Session,
    user: User,
    confirmation_id: UUID,
    now: datetime,
) -> None:
    confirmation = session.scalar(
        select(Confirmation).where(Confirmation.id == confirmation_id)
    )
    session.rollback()
    if confirmation is None or confirmation.user_id != user.id:
        raise OrderNotFound("Confirmation not found")
    if confirmation.used_at is not None or confirmation.status != "pending":
        raise OrderPolicyViolation("Confirmation has already been used")
    if _as_utc(confirmation.expires_at) <= now:
        raise OrderPolicyViolation("Confirmation has expired")
    raise OrderPolicyViolation("Confirmation is no longer valid")


def _confirmed_cart_snapshot(confirmation: Confirmation) -> dict[str, object]:
    snapshot = confirmation.cart_snapshot
    if not isinstance(snapshot, dict):
        raise OrderPolicyViolation("Confirmation snapshot is invalid")
    cart_snapshot = snapshot.get("cart")
    delivery_address = snapshot.get("delivery_address")
    destination = snapshot.get("destination")
    if (
        not isinstance(cart_snapshot, dict)
        or not isinstance(delivery_address, dict)
        or not isinstance(destination, dict)
    ):
        raise OrderPolicyViolation("Confirmation snapshot is incomplete")
    return snapshot


def place_order(
    session: Session,
    user: User,
    *,
    confirmation_id: UUID,
    budget_approved: bool,
) -> Order:
    now = datetime.now(timezone.utc)
    try:
        claim = session.execute(
            update(Confirmation)
            .where(
                Confirmation.id == confirmation_id,
                Confirmation.user_id == user.id,
                Confirmation.status == "pending",
                Confirmation.used_at.is_(None),
                Confirmation.expires_at > now,
            )
            .values(used_at=now, status="confirmed")
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            _read_confirmation_failure(session, user, confirmation_id, now)

        confirmation = session.scalar(
            select(Confirmation)
            .where(
                Confirmation.id == confirmation_id,
                Confirmation.user_id == user.id,
            )
            .with_for_update()
        )
        if confirmation is None or confirmation.cart_id is None:
            raise OrderPolicyViolation("Confirmation is not attached to an active cart")
        snapshot = _confirmed_cart_snapshot(confirmation)

        cart = session.scalar(
            select(Cart)
            .options(
                selectinload(Cart.items)
                .joinedload(CartItem.dish)
                .joinedload(Dish.restaurant)
            )
            .where(
                Cart.id == confirmation.cart_id,
                Cart.user_id == user.id,
                Cart.status == "active",
            )
            .with_for_update()
        )
        if cart is None or not cart.items:
            raise OrderPolicyViolation("Confirmed cart is no longer active")
        if cart.version != confirmation.cart_version:
            raise OrderPolicyViolation("Cart changed after preview; create a new preview")

        cart_state: CartRead = build_cart_read(user, cart)
        if cart_state.model_dump(mode="json") != snapshot["cart"]:
            raise OrderPolicyViolation("Cart changed after preview; create a new preview")
        if cart_state.total != confirmation.confirmed_total:
            raise OrderPolicyViolation("Order total changed after preview")

        for item in cart.items:
            validate_dish_for_user(user, item.dish)
        destination = snapshot["destination"]
        try:
            destination_latitude = Decimal(str(destination["latitude"]))
            destination_longitude = Decimal(str(destination["longitude"]))
        except (KeyError, TypeError, ValueError):
            raise OrderPolicyViolation("Confirmation destination is invalid") from None
        _delivery_estimates(cart, destination_latitude, destination_longitude)

        if (
            cart_state.total > BUDGET_APPROVAL_THRESHOLD
            and not budget_approved
        ):
            raise OrderPolicyViolation(
                "Explicit budget approval is required for totals above ₹2,000"
            )
        if _as_utc(confirmation.expires_at) <= datetime.now(timezone.utc):
            raise OrderPolicyViolation("Confirmation has expired")

        cart_update = session.execute(
            update(Cart)
            .where(
                Cart.id == cart.id,
                Cart.user_id == user.id,
                Cart.status == "active",
                Cart.version == confirmation.cart_version,
            )
            .values(status="checked_out", version=Cart.version + 1)
            .execution_options(synchronize_session=False)
        )
        if cart_update.rowcount != 1:
            raise OrderPolicyViolation("Cart changed concurrently; create a new preview")

        placed_at = datetime.now(timezone.utc)
        order = Order(
            user_id=user.id,
            cart_id=cart.id,
            status="placed",
            currency="INR",
            subtotal=cart_state.subtotal,
            delivery_fee=cart_state.delivery_fee,
            total=cart_state.total,
            delivery_address=snapshot["delivery_address"],
            created_at=placed_at,
            updated_at=placed_at,
        )
        order.items = [
            OrderItem(
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.unit_price * item.quantity,
            )
            for item in sorted(cart.items, key=lambda cart_item: str(cart_item.id))
        ]
        session.add(order)
        session.flush()
        confirmation.order_id = order.id
        confirmation.responded_at = placed_at
        if cart_state.total > BUDGET_APPROVAL_THRESHOLD:
            confirmation.budget_approved_at = placed_at
        _record_order_transition(
            session,
            order_id=order.id,
            from_status=None,
            to_status="placed",
            actor_user_id=user.id,
            source="checkout",
            occurred_at=placed_at,
        )
        session.commit()
        return order
    except CartPolicyViolation as error:
        session.rollback()
        raise OrderPolicyViolation(str(error)) from error
    except (OrderPolicyViolation, OrderNotFound):
        session.rollback()
        raise


def list_user_orders(
    session: Session,
    user_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[Order]:
    statement = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc(), Order.id)
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(statement).all())


def get_user_order(
    session: Session,
    user_id: UUID,
    order_id: UUID,
) -> Order | None:
    statement = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.events))
        .where(Order.id == order_id, Order.user_id == user_id)
    )
    return session.scalar(statement)


def cancel_user_order(
    session: Session,
    user_id: UUID,
    order_id: UUID,
) -> Order:
    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.events))
        .where(Order.id == order_id, Order.user_id == user_id)
        .with_for_update()
    )
    if order is None:
        raise OrderNotFound("Order not found")
    try:
        transitioned = _transition_order(
            session,
            order,
            to_status="cancelled",
            actor_user_id=user_id,
            source="customer_cancellation",
            occurred_at=datetime.now(timezone.utc),
        )
        if not transitioned:
            raise OrderPolicyViolation("Order status changed concurrently; reload and retry")
        session.commit()
        return order
    except OrderPolicyViolation:
        session.rollback()
        raise


def advance_due_orders(
    session: Session,
    *,
    now: datetime | None = None,
    stage_seconds: float = 30,
) -> int:
    if stage_seconds < 0:
        raise ValueError("stage_seconds must be non-negative")
    current_time = _as_utc(now or datetime.now(timezone.utc))
    orders = list(
        session.scalars(
            select(Order)
            .where(Order.status.in_(ORDER_TRANSITIONS))
            .order_by(Order.created_at, Order.id)
            .with_for_update(skip_locked=True)
        ).all()
    )
    transitioned_count = 0
    stage_delay = timedelta(seconds=stage_seconds)
    for order in orders:
        next_status = ORDER_TRANSITIONS.get(order.status)
        if next_status is None:
            continue
        last_event = session.scalar(
            select(OrderEvent.created_at)
            .where(
                OrderEvent.order_id == order.id,
                OrderEvent.event_type == "status_transition",
            )
            .order_by(OrderEvent.created_at.desc(), OrderEvent.id.desc())
            .limit(1)
        )
        last_transition_at = _as_utc(last_event or order.created_at)
        if current_time < last_transition_at + stage_delay:
            continue
        if _transition_order(
            session,
            order,
            to_status=next_status,
            actor_user_id=None,
            source="simulator",
            occurred_at=current_time,
        ):
            transitioned_count += 1
    session.commit()
    return transitioned_count
