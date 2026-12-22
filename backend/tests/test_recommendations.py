import asyncio
from datetime import datetime, time as clock_time, timedelta, timezone
from decimal import Decimal
from datetime import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.core.config import get_settings
from backend.app.core.security import create_access_token
from backend.app.main import app
from backend.app.models import (
    Base,
    Dish,
    Order,
    OrderItem,
    Restaurant,
    User,
    UserFavoriteDish,
    UserFavoriteRestaurant,
    UserProfile,
    UserRecommendationFeedback,
)
from backend.app.services.recommendations import get_recommendations
from backend.app.services.recommendations import (
    _context_component,
    _cosine,
    _explanation_evidence,
    _history_signals,
    _personal_score,
    meal_period_for_time,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    Base.metadata.drop_all(engine)
    engine.dispose()


def add_user(session: Session, email: str, *, diet: str = "veg", allergens: list[str] | None = None, budget: str = "0") -> User:
    user = User(email=email, password_hash="unused")
    user.profile = UserProfile(default_city="Test City", diet=diet, allergens=allergens or [], default_food_budget=Decimal(budget))
    session.add(user)
    session.flush()
    return user


def add_dish(session: Session, restaurant: Restaurant, name: str, *, price: str = "200", cuisine: str = "Indian", diet: str = "vegetarian", allergens: list[str] | None = None, available: bool = True, complete: bool = True) -> Dish:
    dish = Dish(
        restaurant_id=restaurant.id, source_type="synthetic", source_dataset="recommendation-test",
        source_id=str(uuid4()), name=name, portion_size="regular", price=Decimal(price), cuisine=cuisine,
        dietary_classification=diet, jain_friendly=False,
        egg_classification="egg_free" if diet == "vegetarian" else "contains_egg",
        spice_level="mild", allergens=allergens or [], preparation_time_minutes=20,
        description="Stored catalog description", is_available=available,
        allergen_information_complete=complete,
    )
    session.add(dish)
    session.flush()
    return dish


def add_restaurant(session: Session, *, open_: bool = True, delivers: bool = True) -> Restaurant:
    restaurant = Restaurant(
        source_type="synthetic", source_dataset="recommendation-test", source_id=str(uuid4()),
        name="Test Kitchen", city="Test City", address="1 Example Road", cuisine="Indian",
        rating=Decimal("4.5"), opening_time=time(8), closing_time=time(23), is_open=open_,
        description="Stored restaurant", latitude=Decimal("12"), longitude=Decimal("77"),
        delivery_min_minutes=20, delivery_max_minutes=40, delivery_fee=Decimal("0"),
        minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"), delivery_available=delivers,
    )
    session.add(restaurant)
    session.flush()
    return restaurant


def add_delivered_order(session: Session, user: User, dish: Dish, *, when: datetime, quantity: int = 1) -> None:
    order = Order(
        user_id=user.id, status="delivered", currency="INR", subtotal=dish.price,
        delivery_fee=Decimal("0"), total=dish.price, delivery_address={},
        created_at=when, updated_at=when,
    )
    order.items = [OrderItem(dish_id=dish.id, dish_name=dish.name, quantity=quantity, unit_price=dish.price, line_total=dish.price * quantity)]
    session.add(order)
    session.flush()


def test_new_user_uses_completed_order_popularity_fallback(session: Session) -> None:
    owner = add_user(session, "owner@example.test")
    visitor = add_user(session, "visitor@example.test")
    restaurant = add_restaurant(session)
    popular = add_dish(session, restaurant, "Popular Veg Bowl")
    add_delivered_order(session, owner, popular, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, visitor))
    assert result.source == "popular_suggestion"
    assert result.personalization_available is False
    assert [item.result.dish.name for item in result.recommendations] == ["Popular Veg Bowl"]
    assert "Popular among" in result.recommendations[0].explanation
    assert result.recommendations[0].reason_codes == ["popular_completed_orders"]
    assert result.recommendations[0].explanation_source == "popularity_fallback"


def test_completed_order_history_personalizes_repeat_recency_cuisine_and_price(session: Session) -> None:
    user = add_user(session, "personal@example.test", budget="500")
    restaurant = add_restaurant(session)
    repeat = add_dish(session, restaurant, "Ordered Again", price="250")
    cuisine_match = add_dish(session, restaurant, "Indian Similar", price="240")
    price_mismatch = add_dish(session, restaurant, "Indian Price Mismatch", price="490")
    other_cuisine = add_dish(session, restaurant, "Other Cuisine", price="250", cuisine="Italian")
    add_delivered_order(session, user, repeat, when=datetime.now(timezone.utc) - timedelta(days=1), quantity=3)
    result = asyncio.run(get_recommendations(session, user))
    assert result.source == "personalized"
    assert result.personalization_available is True
    assert result.applied_maximum_price == Decimal("500")
    names = [item.result.dish.name for item in result.recommendations]
    assert names.index("Ordered Again") < names.index("Other Cuisine")
    assert names.index("Indian Similar") < names.index("Other Cuisine")
    assert names.index("Indian Similar") < names.index("Indian Price Mismatch")
    cuisine_item = next(item for item in result.recommendations if item.result.dish.id == cuisine_match.id)
    assert "cuisine_preference" in cuisine_item.reason_codes
    repeated = next(item for item in result.recommendations if item.result.dish.id == repeat.id)
    assert "ordered_repeatedly" in repeated.reason_codes
    assert "You have ordered this dish repeatedly." in repeated.explanation
    assert len(repeated.reason_codes) <= 3
    assert "order" not in repeated.explanation.lower() or "you have ordered" in repeated.explanation.lower()


def test_recency_repeat_and_embedding_signals_raise_personal_score(session: Session) -> None:
    from types import SimpleNamespace

    now = datetime.now(timezone.utc)
    recent = SimpleNamespace(id=uuid4(), cuisine="Indian", price=Decimal("200"), embedding=[1.0, 0.0])
    distant = SimpleNamespace(id=uuid4(), cuisine="Indian", price=Decimal("200"), embedding=[0.0, 1.0])
    recent_score, _ = _personal_score(recent, [(recent, now - timedelta(days=1), 3)], now)
    distant_score, _ = _personal_score(distant, [(distant, now - timedelta(days=300), 1)], now)
    assert recent_score > distant_score
    assert _cosine([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert _cosine([1.0, 0.0], [0.0, 1.0]) == 0.5


def test_repeat_order_explanation_requires_more_than_one_order() -> None:
    from types import SimpleNamespace

    now = datetime.now(timezone.utc)
    dish = SimpleNamespace(id=uuid4(), cuisine="Indian", price=Decimal("200"), embedding=None)
    _, single_order_reason = _personal_score(dish, [(dish, now, 1)], now)
    _, repeated_order_reason = _personal_score(
        dish,
        [(dish, now, 1), (dish, now - timedelta(days=2), 1)],
        now,
    )
    assert "repeat purchases" not in single_order_reason
    assert "repeat purchases" in repeated_order_reason


@pytest.mark.parametrize("diet,expected", [("veg", {"Veg Dish"}), ("nonveg", {"Veg Dish", "Chicken Dish"})])
def test_recommendations_preserve_dietary_restrictions(session: Session, diet: str, expected: set[str]) -> None:
    user = add_user(session, f"{diet}@example.test", diet=diet)
    restaurant = add_restaurant(session)
    veg = add_dish(session, restaurant, "Veg Dish")
    chicken = add_dish(session, restaurant, "Chicken Dish", diet="non_vegetarian")
    add_delivered_order(session, user, veg, when=datetime.now(timezone.utc))
    if diet == "nonveg":
        add_delivered_order(session, user, chicken, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, user))
    assert {item.result.dish.name for item in result.recommendations} == expected


def test_budget_and_allergen_safety_filter_candidates(session: Session) -> None:
    user = add_user(session, "allergy@example.test", diet="nonveg", allergens=["peanuts"], budget="200")
    restaurant = add_restaurant(session)
    add_dish(session, restaurant, "Safe Under Budget", price="180")
    add_dish(session, restaurant, "Peanut Dish", price="150", allergens=["peanuts"])
    add_dish(session, restaurant, "Over Budget", price="220")
    add_dish(session, restaurant, "Unknown Allergens", price="100", complete=False)
    safe = session.scalar(select(Dish).where(Dish.name == "Safe Under Budget"))
    add_delivered_order(session, user, safe, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, user))
    assert [item.result.dish.name for item in result.recommendations] == ["Safe Under Budget"]


def test_unicode_budget_query_is_preserved_and_limits_results(monkeypatch, session: Session) -> None:
    user = add_user(session, "unicode-budget@example.test", diet="nonveg", budget="500")
    restaurant = add_restaurant(session)
    affordable = add_dish(session, restaurant, "Within Unicode Budget", price="250", diet="non_vegetarian")
    add_dish(session, restaurant, "Beyond Unicode Budget", price="350", diet="non_vegetarian")
    add_delivered_order(session, user, affordable, when=datetime.now(timezone.utc))

    async def no_llm(_query: str):
        return None

    monkeypatch.setattr("backend.app.services.recommendations.extract_search_intent", no_llm)
    result = asyncio.run(get_recommendations(session, user, query="Show me food under ₹300."))
    assert result.applied_maximum_price == Decimal("300")
    assert {item.result.dish.name for item in result.recommendations} == {"Within Unicode Budget"}


def test_unavailable_closed_and_undeliverable_catalog_records_are_excluded(session: Session) -> None:
    user = add_user(session, "eligibility@example.test", diet="nonveg")
    open_restaurant = add_restaurant(session)
    closed_restaurant = add_restaurant(session, open_=False)
    no_delivery = add_restaurant(session, delivers=False)
    add_dish(session, open_restaurant, "Available", diet="non_vegetarian")
    add_dish(session, open_restaurant, "Unavailable", diet="non_vegetarian", available=False)
    add_dish(session, closed_restaurant, "Closed Restaurant Dish", diet="non_vegetarian")
    add_dish(session, no_delivery, "No Delivery Dish", diet="non_vegetarian")
    available = session.scalar(select(Dish).where(Dish.name == "Available"))
    add_delivered_order(session, user, available, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, user))
    assert [item.result.dish.name for item in result.recommendations] == ["Available"]


def test_delivery_radius_is_applied_when_user_location_is_known(session: Session) -> None:
    user = add_user(session, "outside-radius@example.test", diet="nonveg")
    user.profile.current_latitude = Decimal("0")
    user.profile.current_longitude = Decimal("0")
    restaurant = add_restaurant(session)
    dish = add_dish(session, restaurant, "Too Far", diet="non_vegetarian")
    add_delivered_order(session, user, dish, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, user))
    assert result.source == "personalized"
    assert result.recommendations == []


def test_user_history_is_isolated_and_missing_embeddings_are_supported(session: Session) -> None:
    first = add_user(session, "first@example.test", diet="nonveg")
    second = add_user(session, "second@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    first_dish = add_dish(session, restaurant, "First User History", diet="non_vegetarian")
    second_dish = add_dish(session, restaurant, "Second User Candidate", diet="non_vegetarian")
    add_delivered_order(session, first, first_dish, when=datetime.now(timezone.utc))
    add_delivered_order(session, second, second_dish, when=datetime.now(timezone.utc))
    result = asyncio.run(get_recommendations(session, second))
    assert result.source == "personalized"
    assert all("first@example.test" not in item.explanation for item in result.recommendations)
    assert all(dish.id != first_dish.id for dish, _, _ in _history_signals(session, second))
    assert second_dish.embedding is None
    assert all("similar_to_ordered_dish" not in item.reason_codes for item in result.recommendations)
    assert all("@example.test" not in item.explanation for item in result.recommendations)
    assert all("quantity" not in item.explanation.casefold() for item in result.recommendations)


def test_favorite_dish_influences_ranking_and_exposes_optional_components(session: Session) -> None:
    user = add_user(session, "favorite-dish-ranking@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    favorite = add_dish(session, restaurant, "Saved Choice", diet="non_vegetarian")
    other = add_dish(session, restaurant, "Other Choice", diet="non_vegetarian")
    session.add(UserFavoriteDish(user_id=user.id, dish_id=favorite.id))
    session.flush()

    result = asyncio.run(get_recommendations(session, user, include_components=True))
    assert result.source == "personalized"
    assert result.recommendations[0].result.dish.id == favorite.id
    assert result.recommendations[0].ranking_components
    assert result.recommendations[0].ranking_components["favorites"] > 0
    assert "favorite_dish" in result.recommendations[0].reason_codes
    assert all(item.result.dish.id != other.id or item.ranking_components["favorites"] == 0 for item in result.recommendations)


def test_favorite_restaurant_and_its_cuisine_influence_ranking(session: Session) -> None:
    user = add_user(session, "favorite-restaurant-ranking@example.test", diet="nonveg")
    preferred = add_restaurant(session)
    other = add_restaurant(session)
    preferred.cuisine = "Thai"
    favorite_restaurant_dish = add_dish(session, preferred, "Saved Restaurant Dish", diet="non_vegetarian", cuisine="Thai")
    other_dish = add_dish(session, other, "Other Restaurant Dish", diet="non_vegetarian", cuisine="Indian")
    session.add(UserFavoriteRestaurant(user_id=user.id, restaurant_id=preferred.id))
    session.flush()

    result = asyncio.run(get_recommendations(session, user, include_components=True))
    assert result.recommendations[0].result.dish.id == favorite_restaurant_dish.id
    assert "favorite_restaurant" in result.recommendations[0].reason_codes
    row = next(item for item in result.recommendations if item.result.dish.id == other_dish.id)
    assert row.ranking_components["favorites"] == 0


def test_positive_feedback_ranks_liked_dish_and_excludes_dismissed_dish(session: Session) -> None:
    user = add_user(session, "feedback-ranking@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    liked = add_dish(session, restaurant, "Liked Dish", diet="non_vegetarian")
    disliked = add_dish(session, restaurant, "Disliked Dish", diet="non_vegetarian")
    dismissed = add_dish(session, restaurant, "Dismissed Dish", diet="non_vegetarian")
    session.add_all([
        UserRecommendationFeedback(user_id=user.id, dish_id=liked.id, action="like"),
        UserRecommendationFeedback(user_id=user.id, dish_id=disliked.id, action="dislike"),
        UserRecommendationFeedback(user_id=user.id, dish_id=dismissed.id, action="dismiss"),
    ])
    session.flush()

    result = asyncio.run(get_recommendations(session, user, include_components=True))
    ids = [item.result.dish.id for item in result.recommendations]
    assert ids[0] == liked.id
    assert "liked_dish" in result.recommendations[0].reason_codes
    assert dismissed.id not in ids
    dislike_row = next(item for item in result.recommendations if item.result.dish.id == disliked.id)
    assert dislike_row.ranking_components["feedback"] == 0


def test_missing_feedback_is_neutral_and_sparse_signals_work(session: Session) -> None:
    user = add_user(session, "sparse-feedback@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    candidate = add_dish(session, restaurant, "Unrated Candidate", diet="non_vegetarian")
    liked = add_dish(session, restaurant, "Liked Candidate", diet="non_vegetarian")
    session.add(UserRecommendationFeedback(user_id=user.id, dish_id=liked.id, action="like"))
    session.flush()

    result = asyncio.run(get_recommendations(session, user, include_components=True))
    missing_feedback = next(item for item in result.recommendations if item.result.dish.id == candidate.id)
    assert missing_feedback.ranking_components["feedback"] == 0.5
    assert result.personalization_available is True


def test_liked_dish_embedding_similarity_is_a_separate_component() -> None:
    from types import SimpleNamespace
    from backend.app.services.recommendations import _advanced_components

    now = datetime.now(timezone.utc)
    liked = SimpleNamespace(id=uuid4(), restaurant_id=uuid4(), cuisine="Indian", price=Decimal("200"), embedding=[1.0, 0.0])
    similar = SimpleNamespace(id=uuid4(), restaurant_id=uuid4(), cuisine="Italian", price=Decimal("400"), embedding=[0.99, 0.01])
    unrelated = SimpleNamespace(id=uuid4(), restaurant_id=uuid4(), cuisine="Italian", price=Decimal("400"), embedding=[0.0, 1.0])
    similar_components = _advanced_components(similar, [], set(), set(), set(), {liked.id: "like"}, [liked], now)
    unrelated_components = _advanced_components(unrelated, [], set(), set(), set(), {liked.id: "like"}, [liked], now)
    assert similar_components["semantic"] > unrelated_components["semantic"]
    candidate = SimpleNamespace(
        id=uuid4(), restaurant_id=uuid4(), cuisine="Indian", price=Decimal("200"),
        embedding=[0.99, 0.01], name="Similar Candidate", description="Stored catalog text",
    )
    explanation, codes, source = _explanation_evidence(
        candidate,
        SimpleNamespace(
            restaurant=SimpleNamespace(can_accept_orders=False),
            dish=SimpleNamespace(estimated_delivery=None),
        ),
        history=[], favorite_dish_ids=set(), favorite_restaurant_ids=set(),
        feedback={liked.id: "like"}, liked_sources=[liked], components=similar_components,
        meal_period=None, maximum_price=None,
    )
    assert "similar_to_liked_dish" in codes
    assert "Similar to a dish you liked." in explanation
    assert source == "personalized"


def test_one_order_does_not_claim_repeat_signal() -> None:
    from types import SimpleNamespace
    from backend.app.services.recommendations import _advanced_components

    now = datetime.now(timezone.utc)
    dish = SimpleNamespace(id=uuid4(), restaurant_id=uuid4(), cuisine="Indian", price=Decimal("200"), embedding=None)
    components = _advanced_components(dish, [(dish, now, 1)], set(), set(), set(), {}, [], now)
    assert components["order_history"] < 0.75


def test_user_favorites_and_feedback_are_isolated(session: Session) -> None:
    first = add_user(session, "signal-owner@example.test", diet="nonveg")
    second = add_user(session, "signal-other@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    first_saved = add_dish(session, restaurant, "First Saved", diet="non_vegetarian")
    second_saved = add_dish(session, restaurant, "Second Saved", diet="non_vegetarian")
    session.add_all([
        UserFavoriteDish(user_id=first.id, dish_id=first_saved.id),
        UserFavoriteDish(user_id=second.id, dish_id=second_saved.id),
        UserRecommendationFeedback(user_id=first.id, dish_id=first_saved.id, action="like"),
    ])
    session.flush()

    result = asyncio.run(get_recommendations(session, second, include_components=True))
    assert result.recommendations[0].result.dish.id == second_saved.id
    assert all(item.result.dish.id != first_saved.id or item.ranking_components["favorites"] == 0 for item in result.recommendations)


def test_dismiss_and_favorite_signals_do_not_bypass_safety_filters(session: Session) -> None:
    user = add_user(session, "safe-signal-ranking@example.test", diet="veg", allergens=["peanuts"], budget="200")
    restaurant = add_restaurant(session)
    safe = add_dish(session, restaurant, "Safe Favourite", price="180")
    unsafe = add_dish(session, restaurant, "Peanut Dish", price="150", allergens=["peanuts"])
    over_budget = add_dish(session, restaurant, "Over Budget Dish", price="220")
    unavailable_restaurant = add_restaurant(session, open_=False)
    closed = add_dish(session, unavailable_restaurant, "Closed Dish", price="100")
    session.add_all([
        UserFavoriteDish(user_id=user.id, dish_id=unsafe.id),
        UserFavoriteDish(user_id=user.id, dish_id=over_budget.id),
        UserFavoriteRestaurant(user_id=user.id, restaurant_id=unavailable_restaurant.id),
        UserRecommendationFeedback(user_id=user.id, dish_id=closed.id, action="like"),
    ])
    session.flush()

    result = asyncio.run(get_recommendations(session, user))
    assert [item.result.dish.id for item in result.recommendations] == [safe.id]


def test_meal_period_boundaries_are_configurable_and_cover_midnight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECOMMENDATION_MEAL_BREAKFAST_START", "06:00")
    monkeypatch.setenv("RECOMMENDATION_MEAL_LUNCH_START", "11:30")
    monkeypatch.setenv("RECOMMENDATION_MEAL_EVENING_SNACKS_START", "16:00")
    monkeypatch.setenv("RECOMMENDATION_MEAL_DINNER_START", "19:30")
    monkeypatch.setenv("RECOMMENDATION_MEAL_LATE_NIGHT_START", "23:00")
    get_settings.cache_clear()
    try:
        assert meal_period_for_time(clock_time(5, 59)) == "late_night"
        assert meal_period_for_time(clock_time(6, 0)) == "breakfast"
        assert meal_period_for_time(clock_time(11, 29)) == "breakfast"
        assert meal_period_for_time(clock_time(11, 30)) == "lunch"
        assert meal_period_for_time(clock_time(16, 0)) == "evening_snacks"
        assert meal_period_for_time(clock_time(19, 30)) == "dinner"
        assert meal_period_for_time(clock_time(23, 0)) == "late_night"
    finally:
        get_settings.cache_clear()


def test_meal_context_uses_only_explicit_catalog_text_and_missing_category_is_neutral(session: Session) -> None:
    user = add_user(session, "meal-tags@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    breakfast = add_dish(session, restaurant, "Breakfast Bowl", diet="non_vegetarian")
    breakfast.description = "Listed for breakfast service"
    unlabeled = add_dish(session, restaurant, "Masala Dosa", diet="non_vegetarian")
    assert _context_component(breakfast, meal_period="breakfast", distance_km=None, delivery_radius_km=None) == 1
    assert _context_component(breakfast, meal_period="dinner", distance_km=None, delivery_radius_km=None) == 0
    assert _context_component(unlabeled, meal_period="breakfast", distance_km=None, delivery_radius_km=None) is None


def test_meal_period_ranks_only_explicitly_tagged_catalog_items(session: Session) -> None:
    user = add_user(session, "breakfast-context@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    breakfast = add_dish(session, restaurant, "Morning Menu Bowl", diet="non_vegetarian")
    breakfast.description = "Explicitly tagged breakfast menu item"
    dinner = add_dish(session, restaurant, "Evening Menu Curry", diet="non_vegetarian")
    dinner.description = "Explicitly tagged dinner menu item"
    neutral = add_dish(session, restaurant, "Untyped Dish", diet="non_vegetarian")
    session.flush()

    result = asyncio.run(get_recommendations(session, user, local_time=clock_time(7), include_components=True))
    assert result.source == "personalized"
    assert result.recommendations[0].result.dish.id == breakfast.id
    assert "meal_period_match" in result.recommendations[0].reason_codes
    assert next(item for item in result.recommendations if item.result.dish.id == dinner.id).ranking_components["context"] == 0
    assert all(item.result.dish.id != neutral.id or "context" not in item.ranking_components for item in result.recommendations)


def test_explicit_delivery_location_is_validated_and_enforced(session: Session) -> None:
    user = add_user(session, "explicit-location@example.test", diet="nonveg")
    restaurant = add_restaurant(session)
    dish = add_dish(session, restaurant, "Nearby Dish", diet="non_vegetarian")
    inside = asyncio.run(get_recommendations(
        session, user, location_latitude=Decimal("12"), location_longitude=Decimal("77"), include_components=True
    ))
    assert [item.result.dish.id for item in inside.recommendations] == [dish.id]
    assert inside.recommendations[0].ranking_components["context"] == 1

    outside = asyncio.run(get_recommendations(
        session, user, location_latitude=Decimal("0"), location_longitude=Decimal("0")
    ))
    assert outside.recommendations == []
    with pytest.raises(ValueError, match="Both location coordinates"):
        asyncio.run(get_recommendations(session, user, location_latitude=Decimal("12")))


def test_saved_location_and_budget_context_remain_user_scoped(session: Session) -> None:
    located = add_user(session, "located-context@example.test", diet="nonveg", budget="180")
    unlocated = add_user(session, "unlocated-context@example.test", diet="nonveg", budget="300")
    located.profile.current_latitude = Decimal("12")
    located.profile.current_longitude = Decimal("77")
    restaurant = add_restaurant(session)
    affordable = add_dish(session, restaurant, "Affordable Nearby", price="170", diet="non_vegetarian")
    add_dish(session, restaurant, "Over Budget Nearby", price="220", diet="non_vegetarian")
    located_result = asyncio.run(get_recommendations(session, located, include_components=True))
    unlocated_result = asyncio.run(get_recommendations(session, unlocated, maximum_price=Decimal("160")))
    assert [item.result.dish.id for item in located_result.recommendations] == [affordable.id]
    assert located_result.recommendations[0].result.dish.estimated_delivery is not None
    assert "budget_fit" in located_result.recommendations[0].reason_codes
    assert "delivery_eligible" in located_result.recommendations[0].reason_codes
    assert "within_delivery_radius" in located_result.recommendations[0].reason_codes
    assert unlocated_result.recommendations == []


def test_authenticated_endpoint_returns_user_scoped_recommendations(session: Session) -> None:
    user = add_user(session, "api@example.test")
    restaurant = add_restaurant(session)
    add_dish(session, restaurant, "Endpoint Dish")
    app.dependency_overrides[get_db] = lambda: session
    try:
        client = TestClient(app)
        assert client.get("/api/recommendations/me").status_code == 401
        token = create_access_token(str(user.id))
        response = client.get("/api/recommendations/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        body = response.json()
        assert body == {
            "recommendations": [],
            "source": "popular_suggestion",
            "applied_maximum_price": None,
            "personalization_available": False,
        }
    finally:
        app.dependency_overrides.clear()


def test_recommendation_service_failure_propagates_for_http_error_handling(monkeypatch, session: Session) -> None:
    user = add_user(session, "failure@example.test")

    def fail(*args, **kwargs):
        raise RuntimeError("controlled database failure")

    monkeypatch.setattr("backend.app.services.recommendations.discover_menu_items", fail)
    with pytest.raises(RuntimeError, match="controlled database failure"):
        asyncio.run(get_recommendations(session, user))
