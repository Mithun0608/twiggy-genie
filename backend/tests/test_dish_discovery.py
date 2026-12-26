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


def test_restaurant_discovery_and_allergen_safety_regression() -> None:
    from backend.app.schemas.search_intent import SearchIntent
    from backend.app.services.restaurant_discovery import (
        discover_restaurants_by_query,
        parse_discovery_query,
    )

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        user = User(email="regression@example.test", password_hash="unused")
        user.profile = UserProfile(
            default_city="Bengaluru",
            diet="nonveg",
            allergens=[],
            current_latitude=Decimal("12.97"),
            current_longitude=Decimal("77.59"),
        )
        r_high = Restaurant(
            source_type="synthetic", source_dataset="reg-test", source_id="R-HIGH",
            name="Top Kitchen", city="Bengaluru", address="1 Road",
            cuisine="North Indian", rating=Decimal("4.6"), opening_time=time(9, 0),
            closing_time=time(22, 0), is_open=True, description="Top",
            latitude=Decimal("12.97"), longitude=Decimal("77.59"),
            delivery_min_minutes=20, delivery_max_minutes=30, delivery_fee=Decimal("20"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"),
            delivery_available=True,
        )
        r_low = Restaurant(
            source_type="synthetic", source_dataset="reg-test", source_id="R-LOW",
            name="Low Kitchen", city="Bengaluru", address="2 Road",
            cuisine="North Indian", rating=Decimal("3.8"), opening_time=time(9, 0),
            closing_time=time(22, 0), is_open=True, description="Low",
            latitude=Decimal("12.97"), longitude=Decimal("77.59"),
            delivery_min_minutes=20, delivery_max_minutes=30, delivery_fee=Decimal("20"),
            minimum_order=Decimal("0"), delivery_radius_km=Decimal("10"),
            delivery_available=True,
        )
        session.add_all([user, r_high, r_low])
        session.flush()
        session.add_all([
            Dish(
                restaurant_id=r_high.id, source_type="synthetic",
                source_dataset="reg-test", source_id="D-SAFE", name="Chicken Biryani",
                portion_size="regular", price=Decimal("280"), cuisine="North Indian",
                dietary_classification="non_vegetarian", jain_friendly=False,
                egg_classification="egg_free", spice_level="hot", allergens=[],
                allergen_information_complete=True, preparation_time_minutes=15,
                description="Safe dish", is_available=True,
            ),
            Dish(
                restaurant_id=r_high.id, source_type="synthetic",
                source_dataset="reg-test", source_id="D-PEANUT", name="Peanut Biryani",
                portion_size="regular", price=Decimal("220"), cuisine="North Indian",
                dietary_classification="vegetarian", jain_friendly=True,
                egg_classification="egg_free", spice_level="mild", allergens=["peanuts"],
                allergen_information_complete=True, preparation_time_minutes=15,
                description="Contains peanuts", is_available=True,
            ),
            Dish(
                restaurant_id=r_high.id, source_type="synthetic",
                source_dataset="reg-test", source_id="D-UNKNOWN", name="Unknown Allergen Rice",
                portion_size="regular", price=Decimal("180"), cuisine="North Indian",
                dietary_classification="vegetarian", jain_friendly=False,
                egg_classification="egg_free", spice_level="mild", allergens=[],
                allergen_information_complete=False, preparation_time_minutes=15,
                description="Incomplete allergens", is_available=True,
            ),
            Dish(
                restaurant_id=r_low.id, source_type="synthetic",
                source_dataset="reg-test", source_id="D-LOW", name="Dal Bowl",
                portion_size="regular", price=Decimal("150"), cuisine="North Indian",
                dietary_classification="vegetarian", jain_friendly=True,
                egg_classification="egg_free", spice_level="mild", allergens=[],
                allergen_information_complete=True, preparation_time_minutes=15,
                description="Simple dal", is_available=True,
            ),
        ])
        session.commit()

        best_rest = discover_restaurants_by_query(session, user, "give me best restorent")
        assert [r.name for r in best_rest.results] == ["Top Kitchen", "Low Kitchen"]

        rated = discover_restaurants_by_query(session, user, "restaurants rated above 4")
        assert [r.name for r in rated.results] == ["Top Kitchen"]

        # Misclassified dish in intent.cuisine must not turn into a failing cuisine filter.
        biryani = discover_menu_items(
            session, user, "give me a biryani under 300",
            intent=SearchIntent(cuisine="biryani", maximum_price=Decimal("300")),
        )
        assert [item.dish.name for item in biryani.results] == ["Peanut Biryani", "Chicken Biryani"]

        # Missing allergen metadata must not be treated as safe when an allergen exclusion is active.
        no_peanuts = discover_menu_items(session, user, "food without peanuts")
        names = {item.dish.name for item in no_peanuts.results}
        assert "Chicken Biryani" in names
        assert "Dal Bowl" in names
        assert "Peanut Biryani" not in names
        assert "Unknown Allergen Rice" not in names

        parsed_eta = parse_discovery_query("food arriving within 30 minutes")
        assert parsed_eta.maximum_delivery_minutes == 30
        assert parsed_eta.maximum_price is None
    Base.metadata.drop_all(engine)
    engine.dispose()
