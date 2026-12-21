from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import (
    AuditLog,
    Base,
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    OrderEvent,
    Restaurant,
    User,
)
from backend.app.services.orders import (
    OrderPolicyViolation,
    advance_due_orders,
    place_order,
)


@pytest.fixture
def order_client(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, Engine, dict[str, UUID]], None, None]:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'orders.db'}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )
    Base.metadata.create_all(engine)
    monkeypatch.setenv("JWT_SECRET_KEY", "orders-test-signing-key-with-sufficient-length")
    get_settings.cache_clear()

    with Session(engine) as session:
        restaurant = Restaurant(
            source_type="synthetic",
            source_dataset="order-test",
            source_id="R-ORDER",
            name="Order Kitchen",
            city="Bengaluru",
            address="1 Order Road",
            cuisine="Indian",
            rating=Decimal("4.5"),
            opening_time=time(9, 0),
            closing_time=time(22, 0),
            is_open=True,
            description="Order test restaurant.",
            latitude=Decimal("12.971600"),
            longitude=Decimal("77.594600"),
            delivery_min_minutes=20,
            delivery_max_minutes=40,
            delivery_fee=Decimal("30.00"),
            minimum_order=Decimal("0"),
            delivery_radius_km=Decimal("10"),
            delivery_available=True,
        )
        session.add(restaurant)
        session.flush()
        dishes = [
            _dish(restaurant, "D-VEG", "Vegetable Curry", "100.00"),
            _dish(restaurant, "D-VEG-2", "Vegetable Roti", "50.00"),
            _dish(restaurant, "D-OVER-BUDGET", "Large Feast", "2000.00"),
            _dish(restaurant, "D-EXACT-THRESHOLD", "Exact Threshold Meal", "1970.00"),
            _dish(restaurant, "D-PEANUT", "Peanut Rice", "120.00", ["peanuts"]),
            _dish(restaurant, "D-UNAVAILABLE", "Unavailable Curry", "90.00", is_available=False),
        ]
        session.add_all(dishes)
        session.commit()
        identifiers = {
            "restaurant": restaurant.id,
            **{dish.source_id: dish.id for dish in dishes},
        }

    def override_get_db() -> Generator[Session, None, None]:
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, engine, identifiers
    finally:
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()
        engine.dispose()


def _dish(
    restaurant: Restaurant,
    source_id: str,
    name: str,
    price: str,
    allergens: list[str] | None = None,
    *,
    is_available: bool = True,
) -> Dish:
    return Dish(
        restaurant_id=restaurant.id,
        source_type="synthetic",
        source_dataset="order-test",
        source_id=source_id,
        name=name,
        portion_size="regular",
        price=Decimal(price),
        cuisine="Indian",
        dietary_classification="vegetarian",
        jain_friendly=True,
        egg_classification="egg_free",
        spice_level="mild",
        allergens=allergens or [],
        allergen_information_complete=True,
        preparation_time_minutes=20,
        description="Order test dish.",
        is_available=is_available,
    )


def _signup(
    client: TestClient,
    email: str,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
) -> tuple[dict[str, str], str]:
    response = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "valid-password-123",
            "profile": {
                "diet": diet,
                "allergens": allergens or [],
                "city": "Bengaluru",
                "addresses": [
                    {
                        "label": "Home",
                        "recipient_name": "Order User",
                        "line1": "1 Home Road",
                        "city": "Bengaluru",
                        "state": "Karnataka",
                        "postal_code": "560001",
                    }
                ],
            },
        },
    )
    assert response.status_code == 201
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    account = client.get("/api/users/me", headers=headers).json()
    return headers, account["profile"]["addresses"][0]["id"]


def _add_dish(
    client: TestClient,
    headers: dict[str, str],
    dish_id: UUID,
    quantity: int = 1,
) -> dict[str, object]:
    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": str(dish_id), "quantity": quantity},
    )
    assert response.status_code == 201
    return response.json()


def _preview(
    client: TestClient,
    headers: dict[str, str],
    address_id: str,
) -> dict[str, object]:
    response = client.post(
        "/api/orders/preview",
        headers=headers,
        json={
            "delivery_address_id": address_id,
            "destination_latitude": 12.9716,
            "destination_longitude": 77.5946,
        },
    )
    assert response.status_code == 200
    return response.json()


def _place(
    client: TestClient,
    headers: dict[str, str],
    confirmation_id: str,
    **approval: bool,
):
    return client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": confirmation_id, **approval},
    )


def test_preview_stores_confirmation_and_order_is_user_scoped(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "order-owner@example.com")
    _add_dish(client, headers, identifiers["D-VEG"])

    preview = _preview(client, headers, address_id)
    assert preview["items"][0]["dish_name"] == "Vegetable Curry"
    assert preview["items"][0]["quantity"] == 1
    assert preview["items"][0]["unit_price"] == "100.00"
    assert preview["items"][0]["estimated_delivery"]["total_eta_minutes"] == 20
    assert preview["total"] == "130.00"
    assert preview["requires_budget_approval"] is False

    with Session(engine) as session:
        confirmation = session.get(Confirmation, UUID(preview["confirmation_id"]))
        assert confirmation is not None
        assert confirmation.user_id is not None
        assert confirmation.cart_id is not None
        assert confirmation.cart_version == 1
        assert confirmation.confirmed_total == Decimal("130.00")
        assert confirmation.expires_at.replace(tzinfo=timezone.utc) > datetime.now(
            timezone.utc
        )
        assert confirmation.used_at is None
        assert confirmation.cart_snapshot["cart"]["items"][0]["dish"]["name"] == "Vegetable Curry"

    order_response = _place(client, headers, preview["confirmation_id"])
    assert order_response.status_code == 201
    order = order_response.json()
    assert order["total"] == "130.00"
    assert order["items"][0]["dish_name"] == "Vegetable Curry"

    with Session(engine) as session:
        confirmation = session.get(Confirmation, UUID(preview["confirmation_id"]))
        assert confirmation is not None
        assert confirmation.used_at is not None
        assert confirmation.order_id == UUID(order["id"])
        assert session.scalar(select(Cart.status).where(Cart.id == confirmation.cart_id)) == "checked_out"

    assert len(client.get("/api/orders", headers=headers).json()) == 1
    other_headers, _ = _signup(client, "other-order-user@example.com")
    assert client.get("/api/orders", headers=other_headers).json() == []


def test_missing_invalid_expired_reused_and_foreign_confirmations(order_client) -> None:
    client, engine, identifiers = order_client
    owner_headers, address_id = _signup(client, "confirmation-owner@example.com")
    other_headers, _ = _signup(client, "confirmation-other@example.com")
    _add_dish(client, owner_headers, identifiers["D-VEG"])
    preview = _preview(client, owner_headers, address_id)

    assert client.post("/api/orders", headers=owner_headers, json={}).status_code == 422
    assert _place(client, owner_headers, str(UUID(int=0))).status_code == 404
    assert _place(client, other_headers, preview["confirmation_id"]).status_code == 404
    assert _place(client, owner_headers, preview["confirmation_id"]).status_code == 201
    assert _place(client, owner_headers, preview["confirmation_id"]).status_code == 409

    _add_dish(client, owner_headers, identifiers["D-VEG-2"])
    expired_preview = _preview(client, owner_headers, address_id)
    with Session(engine) as session:
        confirmation = session.get(
            Confirmation, UUID(expired_preview["confirmation_id"])
        )
        assert confirmation is not None
        confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()
    assert _place(
        client, owner_headers, expired_preview["confirmation_id"]
    ).status_code == 409


def test_cart_changes_and_increased_total_invalidate_old_preview(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "cart-change@example.com")
    cart_item = _add_dish(client, headers, identifiers["D-VEG"])
    preview = _preview(client, headers, address_id)

    _add_dish(client, headers, identifiers["D-VEG-2"])
    changed = _place(client, headers, preview["confirmation_id"])
    assert changed.status_code == 409
    assert client.get("/api/orders", headers=headers).json() == []

    current_cart = client.get("/api/cart", headers=headers).json()
    current_preview = _preview(client, headers, address_id)
    with Session(engine) as session:
        item = session.get(CartItem, UUID(cart_item["id"]))
        assert item is not None
        item.unit_price = Decimal("2100.00")
        session.commit()

    increased = _place(
        client,
        headers,
        current_preview["confirmation_id"],
        budget_approved=True,
    )
    assert increased.status_code == 409
    assert client.get("/api/orders", headers=headers).json() == []
    with Session(engine) as session:
        confirmation = session.get(
            Confirmation, UUID(current_preview["confirmation_id"])
        )
        assert confirmation is not None
        assert confirmation.used_at is None
        assert session.scalar(select(func.count()).select_from(Order)) == 0
    assert current_cart["total"] == "180.00"


def test_budget_approval_is_specific_to_previewed_total(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "budget@example.com")
    _add_dish(client, headers, identifiers["D-OVER-BUDGET"])
    preview = _preview(client, headers, address_id)

    assert preview["total"] == "2030.00"
    assert preview["requires_budget_approval"] is True
    confirmation_id = preview["confirmation_id"]
    assert _place(client, headers, confirmation_id).status_code == 409
    with Session(engine) as session:
        confirmation = session.get(Confirmation, UUID(confirmation_id))
        assert confirmation is not None
        assert confirmation.used_at is None

    approved = _place(client, headers, confirmation_id, budget_approved=True)
    assert approved.status_code == 201
    with Session(engine) as session:
        confirmation = session.get(Confirmation, UUID(confirmation_id))
        assert confirmation is not None
        assert confirmation.budget_approved_at is not None


def test_budget_threshold_requires_approval_only_above_two_thousand(order_client) -> None:
    client, _, identifiers = order_client
    headers, address_id = _signup(client, "budget-boundary@example.com")
    _add_dish(client, headers, identifiers["D-EXACT-THRESHOLD"])
    preview = _preview(client, headers, address_id)
    assert preview["total"] == "2000.00"
    assert preview["requires_budget_approval"] is False
    assert _place(client, headers, preview["confirmation_id"]).status_code == 201


def test_order_placement_rechecks_new_allergen_profile(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "allergen-change@example.com", diet="nonveg")
    _add_dish(client, headers, identifiers["D-PEANUT"])
    preview = _preview(client, headers, address_id)
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == "allergen-change@example.com"))
        assert user is not None and user.profile is not None
        user.profile.allergens = ["peanut"]
        session.commit()
    response = _place(client, headers, preview["confirmation_id"], budget_approved=True)
    assert response.status_code == 409
    assert client.get("/api/orders", headers=headers).json() == []


def test_preview_rechecks_availability_diet_and_allergens(order_client) -> None:
    client, engine, identifiers = order_client

    headers, address_id = _signup(client, "dish-availability@example.com")
    _add_dish(client, headers, identifiers["D-VEG"])
    with Session(engine) as session:
        dish = session.get(Dish, identifiers["D-VEG"])
        assert dish is not None
        dish.is_available = False
        session.commit()
    assert client.post(
        "/api/orders/preview",
        headers=headers,
        json={
            "delivery_address_id": address_id,
            "destination_latitude": 12.9716,
            "destination_longitude": 77.5946,
        },
    ).status_code == 409

    vegetarian_headers, vegetarian_address = _signup(
        client, "diet-recheck@example.com", diet="nonveg"
    )
    _add_dish(client, vegetarian_headers, identifiers["D-VEG-2"])
    preview = _preview(client, vegetarian_headers, vegetarian_address)
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == "diet-recheck@example.com"))
        assert user is not None and user.profile is not None
        user.profile.diet = "jain"
        dish = session.get(Dish, identifiers["D-VEG-2"])
        assert dish is not None
        dish.jain_friendly = False
        session.commit()
    assert _place(client, vegetarian_headers, preview["confirmation_id"]).status_code == 409


def test_duplicate_concurrent_order_attempts_create_only_one_order(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "concurrent-order@example.com")
    _add_dish(client, headers, identifiers["D-VEG"])
    preview = _preview(client, headers, address_id)
    account = client.get("/api/users/me", headers=headers).json()
    user_id = UUID(account["id"])
    confirmation_id = UUID(preview["confirmation_id"])

    with Session(engine, expire_on_commit=False) as session:
        detached_user = session.get(User, user_id)
        assert detached_user is not None
        assert detached_user.profile is not None
        session.expunge(detached_user.profile)
        session.expunge(detached_user)

    barrier = Barrier(2)

    def attempt_order() -> str:
        with Session(engine, expire_on_commit=False) as session:
            barrier.wait(timeout=10)
            try:
                place_order(
                    session,
                    detached_user,
                    confirmation_id=confirmation_id,
                    budget_approved=False,
                )
                return "created"
            except OrderPolicyViolation:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: attempt_order(), range(2)))

    assert sorted(results) == ["created", "rejected"]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 1


def test_simulator_advances_only_through_valid_stages(order_client) -> None:
    client, engine, identifiers = order_client
    headers, address_id = _signup(client, "simulated-order@example.com")
    _add_dish(client, headers, identifiers["D-VEG"])
    preview = _preview(client, headers, address_id)
    placed = _place(client, headers, preview["confirmation_id"])
    assert placed.status_code == 201
    order_id = UUID(placed.json()["id"])
    stage_time = datetime.now(timezone.utc) + timedelta(hours=1)

    with Session(engine, expire_on_commit=False) as session:
        expected_statuses = [
            "accepted",
            "preparing",
            "out_for_delivery",
            "delivered",
        ]
        for index, expected_status in enumerate(expected_statuses):
            assert advance_due_orders(
                session,
                now=stage_time + timedelta(seconds=index),
                stage_seconds=0,
            ) == 1
            assert session.get(Order, order_id).status == expected_status
            if expected_status == "preparing":
                assert client.post(
                    f"/api/orders/{order_id}/cancel",
                    headers=headers,
                ).status_code == 409

    track = client.get(
        f"/api/orders/{order_id}/track",
        headers=headers,
    )
    assert track.status_code == 200
    assert track.json()["status"] == "delivered"
    assert [event["details"]["to_status"] for event in track.json()["history"]] == [
        "placed",
        "accepted",
        "preparing",
        "out_for_delivery",
        "delivered",
    ]
    assert track.json()["cancellation_allowed"] is False
    assert client.post(
        f"/api/orders/{order_id}/cancel", headers=headers
    ).status_code == 409

    with Session(engine) as session:
        assert session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.entity_id == str(order_id))
        ) == 5
        assert session.scalar(
            select(func.count())
            .select_from(OrderEvent)
            .where(OrderEvent.order_id == order_id)
        ) == 5


def test_order_detail_tracking_and_cancellation_are_user_scoped(order_client) -> None:
    client, engine, identifiers = order_client
    owner_headers, address_id = _signup(client, "lifecycle-owner@example.com")
    _add_dish(client, owner_headers, identifiers["D-VEG"])
    preview = _preview(client, owner_headers, address_id)
    response = _place(client, owner_headers, preview["confirmation_id"])
    order_id = UUID(response.json()["id"])
    other_headers, _ = _signup(client, "lifecycle-other@example.com")

    details = client.get(f"/api/orders/{order_id}", headers=owner_headers)
    assert details.status_code == 200
    assert details.json()["status"] == "placed"
    assert details.json()["events"][0]["details"]["to_status"] == "placed"
    assert client.get(
        f"/api/orders/{order_id}", headers=other_headers
    ).status_code == 404
    assert client.get(
        f"/api/orders/{order_id}/track", headers=other_headers
    ).status_code == 404
    assert client.post(
        f"/api/orders/{order_id}/cancel", headers=other_headers
    ).status_code == 404

    cancelled = client.post(
        f"/api/orders/{order_id}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert [
        event["details"]["to_status"] for event in cancelled.json()["events"]
    ] == ["placed", "cancelled"]
    assert client.post(
        f"/api/orders/{order_id}/cancel", headers=owner_headers
    ).status_code == 409

    with Session(engine) as session:
        item = session.scalar(
            select(CartItem).where(CartItem.dish_id == identifiers["D-VEG"])
        )
        dish = session.get(Dish, identifiers["D-VEG"])
        assert item is not None and dish is not None
        dish.name = "Changed catalog name"
        dish.price = Decimal("999.00")
        session.commit()
    snapshot = client.get(f"/api/orders/{order_id}", headers=owner_headers).json()
    assert snapshot["items"][0]["dish_name"] == "Vegetable Curry"
    assert snapshot["items"][0]["unit_price"] == "100.00"


def test_day1_workflow_from_eval_token_through_tracking_and_cancel(order_client) -> None:
    client, _, _ = order_client
    token_response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert token_response.status_code == 200
    assert set(token_response.json()) == {"token"}
    headers = {"Authorization": f"Bearer {token_response.json()['token']}"}

    restaurants = client.get(
        "/api/restaurants", params={"city": "Bengaluru"}
    )
    assert restaurants.status_code == 200
    restaurant_id = restaurants.json()[0]["id"]
    restaurant = client.get(f"/api/restaurants/{restaurant_id}")
    assert restaurant.status_code == 200
    menu = client.get(f"/api/restaurants/{restaurant_id}/menu")
    assert menu.status_code == 200
    dish = next(
        item
        for item in menu.json()["dishes"]
        if item["dietary_classification"] == "vegetarian"
        and item["orderable"]
        and Decimal(item["price"]) + Decimal(restaurant.json()["delivery_fee"])
        <= Decimal("2000")
    )

    address_response = client.post(
        "/api/users/me/addresses",
        headers=headers,
        json={
            "label": "Home",
            "recipient_name": "Eval User",
            "line1": "1 Home Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
        },
    )
    assert address_response.status_code == 201
    cart_add = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish["id"], "quantity": 1},
    )
    assert cart_add.status_code == 201
    cart = client.get("/api/cart", headers=headers)
    assert cart.status_code == 200
    assert cart.json()["items"][0]["dish"]["id"] == dish["id"]

    preview = client.post(
        "/api/orders/preview",
        headers=headers,
        json={
            "delivery_address_id": address_response.json()["id"],
            "destination_latitude": restaurant.json()["latitude"],
            "destination_longitude": restaurant.json()["longitude"],
        },
    )
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]
    placed = _place(client, headers, confirmation_id)
    assert placed.status_code == 201, placed.text
    order_id = placed.json()["id"]

    tracking = client.get(f"/api/orders/{order_id}/track", headers=headers)
    assert tracking.status_code == 200
    assert tracking.json()["status"] == "placed"
    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
