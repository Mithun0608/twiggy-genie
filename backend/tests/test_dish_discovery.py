from decimal import Decimal
from datetime import time

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.models import Base, Dish, Restaurant, User, UserProfile
from backend.app.services.restaurant_discovery import discover_menu_items


def test_discovery_applies_dish_query_price_spice_and_profile_diet() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        user = User(email="search@example.test", password_hash="unused")
        user.profile = UserProfile(default_city="Bengaluru", diet="veg", allergens=[])
        restaurant = Restaurant(
            source_type="synthetic", source_dataset="search-test", source_id="R1",
            name="Search Kitchen", city="Bengaluru", address="1 Test Road",
            cuisine="Indian", rating=Decimal("4.5"), opening_time=time(9, 0),
            closing_time=time(22, 0), is_open=True, description="Test kitchen",
            latitude=Decimal("12.97"), longitude=Decimal("77.59"),
            delivery_min_minutes=20, delivery_max_minutes=40, delivery_fee=Decimal("20"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"),
            delivery_available=True,
        )
        session.add_all([user, restaurant])
        session.flush()
        for source_id, name, price, spice, diet in [
            ("D1", "Spicy Paneer Biryani", "250", "hot", "vegetarian"),
            ("D2", "Mild Paneer Biryani", "200", "mild", "vegetarian"),
            ("D3", "Spicy Chicken Biryani", "240", "hot", "non_vegetarian"),
            ("D4", "Spicy Paneer Biryani Large", "350", "hot", "vegetarian"),
        ]:
            session.add(Dish(
                restaurant_id=restaurant.id, source_type="synthetic",
                source_dataset="search-test", source_id=source_id, name=name,
                portion_size="regular", price=Decimal(price), cuisine="Indian",
                dietary_classification=diet, jain_friendly=False,
                egg_classification="egg_free" if diet == "vegetarian" else "contains_egg",
                spice_level=spice, allergens=[], preparation_time_minutes=20,
                description="Test dish", is_available=True,
            ))
        session.commit()
        result = discover_menu_items(session, user, "Something spicy under ₹300")
        assert result.maximum_price == Decimal("300")
        assert result.spice_filter == "spicy"
        assert [item.dish.name for item in result.results] == ["Spicy Paneer Biryani"]
        exact = discover_menu_items(session, user, "paneer biryani under ₹300")
        assert [item.dish.name for item in exact.results] == ["Mild Paneer Biryani", "Spicy Paneer Biryani"]
        high_rating = discover_menu_items(session, user, "paneer biryani rated above 4.6")
        assert high_rating.minimum_rating == Decimal("4.6")
        assert high_rating.results == []
        eta = discover_menu_items(session, user, "paneer biryani under 30 minutes")
        assert eta.maximum_price is None
        assert eta.maximum_delivery_minutes == 30
        assert eta.needs_location is True
        assert eta.results == []
    Base.metadata.drop_all(engine)
    engine.dispose()
