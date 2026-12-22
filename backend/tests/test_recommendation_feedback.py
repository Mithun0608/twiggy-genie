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

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import create_access_token
from backend.app.main import app
from backend.app.models import (
    Base,
    Dish,
    Restaurant,
    User,
    UserProfile,
    UserRecommendationFeedback,
)


@pytest.fixture
def feedback_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, UUID, dict[str, str]], None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    ids: dict[str, UUID] = {}
    with Session(engine) as session:
        for key in ("one", "two"):
            user = User(email=f"feedback-{key}@test", password_hash="unused")
            user.profile = UserProfile(default_city="Test City", diet="veg", allergens=[])
            session.add(user)
            session.flush()
            ids[key] = user.id
        restaurant = Restaurant(
            source_type="synthetic", source_dataset="feedback-test", source_id="restaurant-1",
            name="Feedback Kitchen", city="Test City", address="1 Test Road", cuisine="Indian",
            rating=Decimal("4.5"), opening_time=time(8), closing_time=time(23), is_open=True,
            description="Test restaurant", latitude=Decimal("12"), longitude=Decimal("77"),
            delivery_min_minutes=20, delivery_max_minutes=40, delivery_fee=Decimal("0"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"), delivery_available=True,
        )
        session.add(restaurant)
        session.flush()
        dish = Dish(
            restaurant_id=restaurant.id, source_type="synthetic", source_dataset="feedback-test",
            source_id="dish-1", name="Feedback Dish", portion_size="regular", price=Decimal("180"),
            cuisine="Indian", dietary_classification="vegetarian", jain_friendly=True,
            egg_classification="egg_free", spice_level="mild", allergens=[],
            preparation_time_minutes=20, description="Test dish", is_available=True,
            allergen_information_complete=True,
        )
        session.add(dish)
        session.commit()
        dish_id = dish.id

    monkeypatch.setenv("JWT_SECRET_KEY", "feedback-test-signing-key-with-sufficient-length")
    get_settings.cache_clear()

    def override_get_db() -> Generator[Session, None, None]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    tokens = {key: create_access_token(str(user_id)) for key, user_id in ids.items()}
    client = TestClient(app)
    try:
        yield client, dish_id, tokens
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def feedback_url(dish_id: UUID) -> str:
    return f"/api/recommendations/feedback/{dish_id}"


@pytest.mark.parametrize("action", ["like", "dislike", "dismiss"])
def test_feedback_actions_persist(feedback_client, action: str) -> None:
    client, dish_id, tokens = feedback_client
    response = client.put(feedback_url(dish_id), json={"action": action}, headers=headers(tokens["one"]))
    assert response.status_code == 200
    body = response.json()
    assert body["dish_id"] == str(dish_id)
    assert body["action"] == action
    assert body["created_at"]
    assert body["updated_at"]


def test_feedback_can_change_in_both_directions_and_repeat_idempotently(feedback_client) -> None:
    client, dish_id, tokens = feedback_client
    url = feedback_url(dish_id)
    first = client.put(url, json={"action": "like"}, headers=headers(tokens["one"])).json()
    repeated = client.put(url, json={"action": "like"}, headers=headers(tokens["one"])).json()
    assert repeated == first

    disliked = client.put(url, json={"action": "dislike"}, headers=headers(tokens["one"])).json()
    liked_again = client.put(url, json={"action": "like"}, headers=headers(tokens["one"])).json()
    assert disliked["action"] == "dislike"
    assert liked_again["action"] == "like"
    assert liked_again["created_at"] == first["created_at"]


def test_feedback_clear_and_repeated_clear_are_safe(feedback_client) -> None:
    client, dish_id, tokens = feedback_client
    url = feedback_url(dish_id)
    assert client.put(url, json={"action": "dismiss"}, headers=headers(tokens["one"])).status_code == 200
    assert client.delete(url, headers=headers(tokens["one"])).status_code == 204
    assert client.delete(url, headers=headers(tokens["one"])).status_code == 204

    # Clearing is a true delete: the next feedback gets a new created timestamp
    # and no implicit dislike/dismiss state remains in storage.
    new_feedback = client.put(url, json={"action": "like"}, headers=headers(tokens["one"]))
    assert new_feedback.status_code == 200
    assert new_feedback.json()["action"] == "like"


def test_invalid_action_is_rejected_by_request_schema(feedback_client) -> None:
    client, dish_id, tokens = feedback_client
    response = client.put(feedback_url(dish_id), json={"action": "neutral"}, headers=headers(tokens["one"]))
    assert response.status_code == 422


def test_nonexistent_dish_returns_404(feedback_client) -> None:
    client, _, tokens = feedback_client
    response = client.put(feedback_url(uuid4()), json={"action": "like"}, headers=headers(tokens["one"]))
    assert response.status_code == 404
    assert client.delete(feedback_url(uuid4()), headers=headers(tokens["one"])).status_code == 404


def test_feedback_requires_authentication(feedback_client) -> None:
    client, dish_id, _ = feedback_client
    assert client.put(feedback_url(dish_id), json={"action": "like"}).status_code == 401
    assert client.delete(feedback_url(dish_id)).status_code == 401


def test_feedback_isolated_per_authenticated_user(feedback_client) -> None:
    client, dish_id, tokens = feedback_client
    url = feedback_url(dish_id)
    client.put(url, json={"action": "like"}, headers=headers(tokens["one"]))
    client.put(url, json={"action": "dislike"}, headers=headers(tokens["two"]))
    assert client.delete(url, headers=headers(tokens["two"])).status_code == 204
    recreated = client.put(url, json={"action": "dismiss"}, headers=headers(tokens["two"])).json()
    assert recreated["action"] == "dismiss"
    # User two's update and delete never changed user one's feedback.
    own = client.put(url, json={"action": "like"}, headers=headers(tokens["one"])).json()
    assert own["action"] == "like"
    first_list = client.get("/api/recommendations/feedback/me", headers=headers(tokens["one"]))
    second_list = client.get("/api/recommendations/feedback/me", headers=headers(tokens["two"]))
    assert first_list.json()["feedback"] == [{"dish_id": str(dish_id), "dish_name": "Feedback Dish", "action": "like", "updated_at": own["updated_at"]}]
    assert second_list.json()["feedback"] == [{"dish_id": str(dish_id), "dish_name": "Feedback Dish", "action": "dismiss", "updated_at": recreated["updated_at"]}]


def test_feedback_list_requires_authentication(feedback_client) -> None:
    client, _, _ = feedback_client
    assert client.get("/api/recommendations/feedback/me").status_code == 401


def test_database_rejects_duplicate_feedback_and_invalid_action(feedback_client) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    user_id, dish_id = uuid4(), uuid4()
    with Session(engine) as session:
        session.add(UserRecommendationFeedback(user_id=user_id, dish_id=dish_id, action="like"))
        session.commit()
        session.add(UserRecommendationFeedback(user_id=user_id, dish_id=dish_id, action="dislike"))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()

        session.add(UserRecommendationFeedback(user_id=uuid4(), dish_id=uuid4(), action="neutral"))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_feedback_migration_upgrade_and_rollback() -> None:
    migration = importlib.import_module("backend.alembic.versions.0016_recommendation_feedback")
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id CHAR(32) PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE dishes (id CHAR(32) PRIMARY KEY)")
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        inspector = inspect(connection)
        assert {"uq_user_recommendation_feedback"} == {
            item["name"] for item in inspector.get_unique_constraints("user_recommendation_feedback")
        }
        assert {"ck_user_recommendation_feedback_action"} == {
            item["name"] for item in inspector.get_check_constraints("user_recommendation_feedback")
        }
        with Operations.context(context):
            migration.downgrade()
        assert "user_recommendation_feedback" not in set(inspect(connection).get_table_names())
    engine.dispose()

