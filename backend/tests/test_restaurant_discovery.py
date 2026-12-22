from collections.abc import Generator, Iterator
from decimal import Decimal
from datetime import time
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import Base, Dish, Restaurant
from backend.app.services.delivery_estimation import (
    estimate_delivery,
    estimate_delivery_distance_km,
)


@pytest.fixture
def db_engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def catalog_client(
    db_engine: Engine,
) -> Generator[tuple[TestClient, dict[str, UUID]], None, None]:
    with Session(db_engine) as session:
        restaurants = {
            "veg": Restaurant(
                source_type="synthetic",
                source_dataset="discovery-test",
                source_id="R-VEG",
                name="Bengaluru Veg Kitchen",
                city="Bengaluru",
                address="1 Sample Road",
                cuisine="North Indian",
                rating=Decimal("4.5"),
                opening_time=time(9, 0),
                closing_time=time(22, 0),
                is_open=True,
                description="Test restaurant.",
                latitude=Decimal("12.971600"),
                longitude=Decimal("77.594600"),
                delivery_min_minutes=20,
                delivery_max_minutes=40,
                delivery_fee=Decimal("20"),
                minimum_order=Decimal("0"),
                delivery_radius_km=Decimal("10"),
                delivery_available=True,
            ),
            "nonveg": Restaurant(
                source_type="synthetic",
                source_dataset="discovery-test",
                source_id="R-NONVEG",
                name="Bengaluru Grill",
                city="Bengaluru",
                address="2 Sample Road",
                cuisine="North Indian",
                rating=Decimal("3.5"),
                opening_time=time(9, 0),
                closing_time=time(22, 0),
                is_open=True,
                description="Test restaurant.",
                latitude=Decimal("12.971600"),
                longitude=Decimal("77.594600"),
                delivery_min_minutes=20,
                delivery_max_minutes=40,
                delivery_fee=Decimal("20"),
                minimum_order=Decimal("0"),
                delivery_radius_km=Decimal("10"),
                delivery_available=True,
            ),
            "closed": Restaurant(
                source_type="synthetic",
                source_dataset="discovery-test",
                source_id="R-CLOSED",
                name="Closed South Kitchen",
                city="Bengaluru",
                address="3 Sample Road",
                cuisine="South Indian",
                rating=Decimal("4.8"),
                opening_time=time(9, 0),
                closing_time=time(22, 0),
                is_open=False,
                description="Test restaurant.",
                latitude=Decimal("12.971600"),
                longitude=Decimal("77.594600"),
                delivery_min_minutes=20,
                delivery_max_minutes=40,
                delivery_fee=Decimal("20"),
                minimum_order=Decimal("0"),
                delivery_radius_km=Decimal("10"),
                delivery_available=True,
            ),
            "delhi": Restaurant(
                source_type="synthetic",
                source_dataset="discovery-test",
                source_id="R-DELHI",
                name="Delhi South Kitchen",
                city="Delhi",
                address="4 Sample Road",
                cuisine="South Indian",
                rating=Decimal("4.2"),
                opening_time=time(9, 0),
                closing_time=time(22, 0),
                is_open=True,
                description="Test restaurant.",
                latitude=Decimal("28.613900"),
                longitude=Decimal("77.209000"),
                delivery_min_minutes=20,
                delivery_max_minutes=40,
                delivery_fee=Decimal("20"),
                minimum_order=Decimal("0"),
                delivery_radius_km=Decimal("10"),
                delivery_available=True,
            ),
        }
        session.add_all(restaurants.values())
        session.flush()
        dishes = [
            _dish(restaurants["veg"], "D-VEG", "Veg Bowl", "100", 15, "vegetarian", True),
            _dish(restaurants["veg"], "D-PANEER", "Spicy Paneer Curry", "180", 20, "vegetarian", False),
            _dish(restaurants["veg"], "D-CHICKEN", "Chicken Bowl", "250", 30, "non_vegetarian", False),
            _dish(
                restaurants["veg"],
                "D-UNAVAILABLE",
                "Unavailable Dish",
                "1",
                1,
                "vegetarian",
                True,
                is_available=False,
            ),
            _dish(restaurants["nonveg"], "D-GRILL", "Grilled Chicken", "270", 35, "non_vegetarian", False),
            _dish(restaurants["closed"], "D-JAIN", "Jain Idli", "100", 20, "vegetarian", True),
            _dish(restaurants["delhi"], "D-DELHI-VEG", "Dal Bowl", "120", 15, "vegetarian", False),
        ]
        session.add_all(dishes)
        session.commit()
        restaurant_ids = {
            key: restaurant.id for key, restaurant in restaurants.items()
        }

    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, restaurant_ids
    finally:
        app.dependency_overrides.pop(get_db, None)


def _dish(
    restaurant: Restaurant,
    source_id: str,
    name: str,
    price: str,
    preparation_time: int,
    diet: str,
    jain_friendly: bool,
    *,
    is_available: bool = True,
) -> Dish:
    return Dish(
        restaurant_id=restaurant.id,
        source_type="synthetic",
        source_dataset="discovery-test",
        source_id=source_id,
        name=name,
        portion_size="regular",
        price=Decimal(price),
        cuisine=restaurant.cuisine,
        dietary_classification=diet,
        jain_friendly=jain_friendly,
        egg_classification="egg_free" if diet == "vegetarian" else "contains_egg",
        spice_level="mild",
        allergens=["egg"] if diet == "non_vegetarian" else [],
        preparation_time_minutes=preparation_time,
        description="Test dish.",
        is_available=is_available,
    )


def test_restaurant_search_filters_actual_records(catalog_client) -> None:
    client, restaurant_ids = catalog_client

    response = client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "cuisine": "North Indian",
            "dietary_classification": "vegetarian",
            "maximum_dish_price": 150,
            "minimum_rating": 4.5,
            "is_open": "true",
            "jain_friendly": "true",
        },
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [
        str(restaurant_ids["veg"])
    ]
    assert response.json()[0]["name"] == "Bengaluru Veg Kitchen"

    closed = client.get("/api/restaurants", params={"city": "Bengaluru", "is_open": False})
    assert [item["id"] for item in closed.json()] == [str(restaurant_ids["closed"])]
    assert closed.json()[0]["can_accept_orders"] is False

    cheap_unavailable_only = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "maximum_dish_price": 10},
    )
    assert cheap_unavailable_only.json() == []


def test_restaurant_search_matches_requested_menu_items(catalog_client) -> None:
    client, restaurant_ids = catalog_client

    matching = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "dish_query": "find spicy paneer dishes"},
    )
    assert matching.status_code == 200
    assert [item["id"] for item in matching.json()] == [str(restaurant_ids["veg"])]

    absent = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "dish_query": "fish curry"},
    )
    assert absent.status_code == 200
    assert absent.json() == []

    preferred_restaurant = client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "restaurant_name": "Veg Kitchen",
            "minimum_rating": 4.5,
        },
    )
    assert preferred_restaurant.status_code == 200
    assert [item["id"] for item in preferred_restaurant.json()] == [
        str(restaurant_ids["veg"])
    ]


def test_maximum_eta_filter_uses_destination_and_matching_dish(catalog_client) -> None:
    client, restaurant_ids = catalog_client

    response = client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "dietary_classification": "vegetarian",
            "maximum_delivery_eta_minutes": 15,
            "destination_latitude": 12.9716,
            "destination_longitude": 77.5946,
        },
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [
        str(restaurant_ids["veg"])
    ]
    estimate = response.json()[0]["estimated_delivery"]
    assert estimate["preparation_time_minutes"] == 15
    assert estimate["travel_time_minutes"] == 0
    assert estimate["total_eta_minutes"] == 15
    assert estimate["is_estimate"] is True
    assert "not live" in estimate["method"].lower()


def test_menu_returns_available_dishes_and_closed_restaurant_is_not_orderable(
    catalog_client,
) -> None:
    client, restaurant_ids = catalog_client
    open_menu = client.get(
        f"/api/restaurants/{restaurant_ids['veg']}/menu",
        params={"destination_latitude": 12.9716, "destination_longitude": 77.5946},
    )

    assert open_menu.status_code == 200
    assert open_menu.json()["restaurant"]["can_accept_orders"] is True
    assert {dish["name"] for dish in open_menu.json()["dishes"]} == {
        "Veg Bowl",
        "Chicken Bowl",
        "Spicy Paneer Curry",
    }
    assert all(dish["is_available"] and dish["orderable"] for dish in open_menu.json()["dishes"])
    assert all(
        dish["estimated_delivery"]["total_eta_minutes"]
        == dish["preparation_time_minutes"]
        for dish in open_menu.json()["dishes"]
    )

    closed_menu = client.get(
        f"/api/restaurants/{restaurant_ids['closed']}/menu"
    )
    assert closed_menu.status_code == 200
    assert closed_menu.json()["restaurant"]["can_accept_orders"] is False
    assert closed_menu.json()["dishes"][0]["orderable"] is False


def test_restaurant_detail_and_menu_return_404_for_missing_records(catalog_client) -> None:
    client, _ = catalog_client
    missing_id = UUID("00000000-0000-0000-0000-000000000001")
    assert client.get(f"/api/restaurants/{missing_id}").status_code == 404
    assert client.get(f"/api/restaurants/{missing_id}/menu").status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {"city": "   "},
        {"minimum_rating": 5.1},
        {"destination_latitude": 12},
        {"maximum_delivery_eta_minutes": 30},
        {"destination_latitude": 91, "destination_longitude": 0},
    ],
)
def test_restaurant_search_validates_filters(catalog_client, params: dict[str, object]) -> None:
    client, _ = catalog_client
    assert client.get("/api/restaurants", params=params).status_code == 422


def test_haversine_distance_and_delivery_eta_are_estimates() -> None:
    restaurant = Restaurant(
        source_type="synthetic",
        source_dataset="test",
        source_id="temporary",
        name="Distance check",
        city="Bengaluru",
        address="",
        cuisine="Test",
        rating=Decimal("4.0"),
        opening_time=time(9, 0),
        closing_time=time(22, 0),
        is_open=True,
        description="",
        latitude=Decimal("0"),
        longitude=Decimal("0"),
        delivery_min_minutes=1,
        delivery_max_minutes=2,
        delivery_fee=Decimal("0"),
        delivery_radius_km=Decimal("200"),
        delivery_available=True,
    )
    distance = estimate_delivery_distance_km(
        Decimal("0"), Decimal("0"), Decimal("1"), Decimal("0")
    )
    assert distance == pytest.approx(111.195, abs=0.01)
    estimate = estimate_delivery(restaurant, 15, Decimal("1"), Decimal("0"))
    assert estimate.travel_time_minutes == 267
    assert estimate.total_eta_minutes == 282
