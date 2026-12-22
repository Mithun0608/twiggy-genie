from datetime import time
from decimal import Decimal
from uuid import uuid4

from backend.app.schemas.catalog import DishRead, RestaurantRead


def restaurant_payload(**updates: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": uuid4(), "source_type": "official", "source_dataset": "catalog",
        "source_id": "R1", "name": "Test Restaurant", "city": "Bengaluru",
        "address": "1 Test Road", "cuisine": "Indian", "image_url": "https://example.test/restaurant.jpg",
        "rating": Decimal("4.5"), "opening_time": time(9), "closing_time": time(22),
        "is_open": True, "description": "Test", "latitude": Decimal("12.9"),
        "longitude": Decimal("77.5"), "delivery_min_minutes": 20,
        "delivery_max_minutes": 40, "delivery_fee": Decimal("20"),
        "minimum_order": Decimal("0"), "delivery_radius_km": Decimal("10"),
        "delivery_available": True,
    }
    payload.update(updates)
    return payload


def test_unverified_restaurant_image_is_not_returned() -> None:
    result = RestaurantRead(**restaurant_payload(
        image_source="synthetic", image_dataset_id="generic-stock-photo",
    ))
    assert result.image_url is None
    assert result.image_verified is False


def test_verified_restaurant_image_requires_provenance() -> None:
    result = RestaurantRead(**restaurant_payload(
        image_source="restaurant-official", image_dataset_id="restaurant:R1:photo1",
        image_verified=True,
    ))
    assert result.image_url == "https://example.test/restaurant.jpg"


def test_unproven_dish_image_is_not_returned_but_category_image_is_allowed() -> None:
    common: dict[str, object] = {
        "id": uuid4(), "restaurant_id": uuid4(), "source_type": "synthetic",
        "source_dataset": "catalog", "source_id": "D1", "name": "Chicken Biryani",
        "portion_size": "regular", "price": Decimal("250"), "cuisine": "Indian",
        "image_url": "https://example.test/food.jpg", "dietary_classification": "non_vegetarian",
        "jain_friendly": False, "egg_classification": "contains_egg", "spice_level": "medium",
        "allergens": [], "preparation_time_minutes": 20, "description": "Test",
        "is_available": True, "allergen_information_complete": True,
    }
    assert DishRead(**common).image_url is None
    category_result = DishRead(**{
        **common, "image_source": "hf:indian-foods", "image_category": "biryani",
        "image_license": "CC0-1.0", "image_dataset_id": "hf:indian-foods@revision:biryani:hash",
    })
    assert category_result.image_url == "https://example.test/food.jpg"
    assert category_result.image_verified is False
