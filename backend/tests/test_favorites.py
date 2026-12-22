from collections.abc import Generator
from datetime import time
from decimal import Decimal
import importlib
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.core.security import create_access_token
from backend.app.core.config import get_settings
from backend.app.main import app
from backend.app.models import (
    Base,
    Dish,
    Restaurant,
    User,
    UserFavoriteDish,
    UserFavoriteRestaurant,
    UserProfile,
)


@pytest.fixture
def engine() -> Generator[Engine, None, None]:
    result = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(result)
    yield result
    Base.metadata.drop_all(result)
    result.dispose()


@pytest.fixture
def favorite_client(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, dict[str, UUID], dict[str, str]], None, None]:
    users: dict[str, UUID] = {}
    targets: dict[str, UUID] = {}
    with Session(engine) as session:
        for key in ("one", "two"):
            user = User(email=f"{key}@favorites.test", password_hash="unused")
            user.profile = UserProfile(default_city="Test City", diet="veg", allergens=[])
            session.add(user)
            session.flush()
            users[key] = user.id
        restaurant = Restaurant(
            source_type="synthetic", source_dataset="favorite-test", source_id="restaurant-1",
            name="Favorite Kitchen", city="Test City", address="1 Test Road", cuisine="Indian",
            rating=Decimal("4.5"), opening_time=time(8), closing_time=time(23), is_open=True,
            description="Test restaurant", latitude=Decimal("12"), longitude=Decimal("77"),
            delivery_min_minutes=20, delivery_max_minutes=40, delivery_fee=Decimal("0"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"), delivery_available=True,
        )
        session.add(restaurant)
        session.flush()
        dish = Dish(
            restaurant_id=restaurant.id, source_type="synthetic", source_dataset="favorite-test",
            source_id="dish-1", name="Favorite Dish", portion_size="regular", price=Decimal("180"),
            cuisine="Indian", dietary_classification="vegetarian", jain_friendly=True,
            egg_classification="egg_free", spice_level="mild", allergens=[],
            preparation_time_minutes=20, description="Test dish", is_available=True,
            allergen_information_complete=True,
        )
        session.add(dish)
        session.commit()
        targets = {"restaurant": restaurant.id, "dish": dish.id}

    def override_get_db() -> Generator[Session, None, None]:
        with Session(engine) as session:
            yield session

    monkeypatch.setenv("JWT_SECRET_KEY", "favorite-test-signing-key-with-sufficient-length")
    get_settings.cache_clear()
    app.dependency_overrides[get_db] = override_get_db
    token_one = create_access_token(str(users["one"]))
    token_two = create_access_token(str(users["two"]))
    client = TestClient(app)
    try:
        yield client, {**users, **targets}, {"one": token_one, "two": token_two}
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_dish_and_restaurant_favorites_are_added_listed_and_removed(favorite_client) -> None:
    client, ids, tokens = favorite_client
    dish_url = f"/api/favorites/dishes/{ids['dish']}"
    restaurant_url = f"/api/favorites/restaurants/{ids['restaurant']}"

    dish_added = client.put(dish_url, headers=auth(tokens["one"]))
    restaurant_added = client.put(restaurant_url, headers=auth(tokens["one"]))
    assert dish_added.status_code == 200
    assert dish_added.json()["dish_name"] == "Favorite Dish"
    assert restaurant_added.status_code == 200
    assert restaurant_added.json()["restaurant_name"] == "Favorite Kitchen"

    listed = client.get("/api/favorites/me", headers=auth(tokens["one"]))
    assert listed.status_code == 200
    assert [row["dish_id"] for row in listed.json()["dishes"]] == [str(ids["dish"])]
    assert [row["restaurant_id"] for row in listed.json()["restaurants"]] == [str(ids["restaurant"])]

    assert client.delete(dish_url, headers=auth(tokens["one"])).status_code == 204
    assert client.delete(dish_url, headers=auth(tokens["one"])).status_code == 204
    assert client.delete(restaurant_url, headers=auth(tokens["one"])).status_code == 204
    assert client.delete(restaurant_url, headers=auth(tokens["one"])).status_code == 204
    assert client.get("/api/favorites/me", headers=auth(tokens["one"])).json() == {"dishes": [], "restaurants": []}


def test_duplicate_put_is_idempotent_and_preserves_created_timestamp(favorite_client) -> None:
    client, ids, tokens = favorite_client
    url = f"/api/favorites/dishes/{ids['dish']}"
    first = client.put(url, headers=auth(tokens["one"]))
    second = client.put(url, headers=auth(tokens["one"]))
    assert first.status_code == second.status_code == 200
    assert first.json()["favorite_id"] == second.json()["favorite_id"]
    assert first.json()["created_at"] == second.json()["created_at"]
    assert len(client.get("/api/favorites/me", headers=auth(tokens["one"])).json()["dishes"]) == 1


@pytest.mark.parametrize("kind", ["dishes", "restaurants"])
def test_unknown_catalog_target_returns_404(favorite_client, kind: str) -> None:
    client, _, tokens = favorite_client
    response = client.put(f"/api/favorites/{kind}/{uuid4()}", headers=auth(tokens["one"]))
    assert response.status_code == 404


def test_favorites_are_isolated_by_authenticated_user(favorite_client) -> None:
    client, ids, tokens = favorite_client
    url = f"/api/favorites/dishes/{ids['dish']}"
    assert client.put(url, headers=auth(tokens["one"])).status_code == 200
    assert client.get("/api/favorites/me", headers=auth(tokens["two"])).json() == {"dishes": [], "restaurants": []}
    assert client.delete(url, headers=auth(tokens["two"])).status_code == 204
    assert len(client.get("/api/favorites/me", headers=auth(tokens["one"])).json()["dishes"]) == 1


def test_favorites_require_authentication(favorite_client) -> None:
    client, ids, _ = favorite_client
    for method, url in (
        ("get", "/api/favorites/me"),
        ("put", f"/api/favorites/dishes/{ids['dish']}"),
        ("delete", f"/api/favorites/dishes/{ids['dish']}"),
        ("put", f"/api/favorites/restaurants/{ids['restaurant']}"),
        ("delete", f"/api/favorites/restaurants/{ids['restaurant']}"),
    ):
        assert getattr(client, method)(url).status_code == 401


def test_database_unique_constraints_reject_duplicate_favorites(engine: Engine) -> None:
    with Session(engine) as session:
        user = User(email="unique@favorites.test", password_hash="unused")
        user.profile = UserProfile(default_city="Test City", diet="veg", allergens=[])
        restaurant = Restaurant(
            source_type="synthetic", source_dataset="favorite-test", source_id="unique-restaurant",
            name="Unique Kitchen", city="Test City", address="1 Test Road", cuisine="Indian",
            rating=Decimal("4.5"), opening_time=time(8), closing_time=time(23), is_open=True,
            description="Test", latitude=Decimal("12"), longitude=Decimal("77"),
            delivery_min_minutes=20, delivery_max_minutes=40, delivery_fee=Decimal("0"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"), delivery_available=True,
        )
        session.add_all([user, restaurant])
        session.flush()
        dish = Dish(
            restaurant_id=restaurant.id, source_type="synthetic", source_dataset="favorite-test",
            source_id="unique-dish", name="Unique Dish", portion_size="regular", price=Decimal("100"),
            cuisine="Indian", dietary_classification="vegetarian", jain_friendly=True,
            egg_classification="egg_free", spice_level="mild", allergens=[], preparation_time_minutes=10,
            description="Test", is_available=True, allergen_information_complete=True,
        )
        session.add(dish)
        session.flush()
        session.add(UserFavoriteDish(user_id=user.id, dish_id=dish.id))
        session.add(UserFavoriteRestaurant(user_id=user.id, restaurant_id=restaurant.id))
        session.commit()
        session.add(UserFavoriteDish(user_id=user.id, dish_id=dish.id))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()

        session.add(UserFavoriteRestaurant(user_id=user.id, restaurant_id=restaurant.id))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()


def test_favorite_migration_upgrade_and_rollback() -> None:
    migration = importlib.import_module("backend.alembic.versions.0015_user_favorites")

    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id CHAR(32) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE dishes (id CHAR(32) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE restaurants (id CHAR(32) PRIMARY KEY)")
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        names = set(inspect(connection).get_table_names())
        assert {"user_favorite_dishes", "user_favorite_restaurants"} <= names
        assert {"uq_user_favorite_dish"} == {
            item["name"] for item in inspect(connection).get_unique_constraints("user_favorite_dishes")
        }
        with Operations.context(context):
            migration.downgrade()
        names = set(inspect(connection).get_table_names())
        assert "user_favorite_dishes" not in names
        assert "user_favorite_restaurants" not in names
    engine.dispose()
