import csv
import json
from collections.abc import Generator, Iterator
from collections import Counter
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import Base, Dish, Restaurant
from backend.app.repositories.catalog import list_dishes, list_restaurants
from backend.app.services.dataset_importer import import_catalog

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic_development"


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


def _write_catalog_files(directory: Path) -> tuple[Path, Path]:
    restaurant = {
        "source_type": "synthetic",
        "source_dataset": "test-fixture",
        "source_id": "R-TEST-1",
        "name": "Synthetic Test Kitchen",
        "city": "Test City",
        "address": "1 Sample Road",
        "cuisine": "South Indian",
        "rating": "4.5",
        "opening_time": "09:00",
        "closing_time": "22:00",
        "is_open": "true",
        "description": "Synthetic importer test restaurant.",
        "latitude": "12.971600",
        "longitude": "77.594600",
        "delivery_min_minutes": "25",
        "delivery_max_minutes": "45",
        "delivery_fee": "30.00",
        "minimum_order": "100.00",
        "delivery_radius_km": "5.00",
        "delivery_available": "true",
    }
    dishes = [
        {
            "source_type": "synthetic",
            "source_dataset": "test-fixture",
            "source_id": "D-TEST-1",
            "restaurant_source_id": "R-TEST-1",
            "name": "Plain Idli (Regular)",
            "portion_size": "regular",
            "price": "100.00",
            "cuisine": "South Indian",
            "dietary_classification": "vegetarian",
            "jain_friendly": "true",
            "egg_classification": "egg_free",
            "spice_level": "mild",
            "allergens": "[]",
            "preparation_time_minutes": "15",
            "description": "Synthetic test dish.",
            "is_available": "true",
        },
        {
            "source_type": "synthetic",
            "source_dataset": "test-fixture",
            "source_id": "D-TEST-2",
            "restaurant_source_id": "R-TEST-1",
            "name": "Egg Dosa (Regular)",
            "portion_size": "regular",
            "price": "170.00",
            "cuisine": "South Indian",
            "dietary_classification": "non_vegetarian",
            "jain_friendly": "false",
            "egg_classification": "contains_egg",
            "spice_level": "medium",
            "allergens": '["egg"]',
            "preparation_time_minutes": "18",
            "description": "Synthetic test egg dish.",
            "is_available": "true",
        },
    ]
    restaurant_path = directory / "restaurants.csv"
    dish_path = directory / "dishes.csv"
    with restaurant_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(restaurant))
        writer.writeheader()
        writer.writerow(restaurant)
    with dish_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(dishes[0]))
        writer.writeheader()
        writer.writerows(dishes)
    return restaurant_path, dish_path


def test_generated_fixtures_are_labeled_and_consistent() -> None:
    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    intents = json.loads((DATA_DIR / "evaluation_intents.json").read_text(encoding="utf-8"))
    with (DATA_DIR / "restaurants.csv").open(newline="", encoding="utf-8") as file:
        restaurants = list(csv.DictReader(file))
    with (DATA_DIR / "dishes.csv").open(newline="", encoding="utf-8") as file:
        dishes = list(csv.DictReader(file))

    assert manifest["source_type"] == "synthetic"
    assert manifest["official_assignment_data"] is False
    assert (len(restaurants), len(dishes), len(intents)) == (120, 3000, 40)
    assert len({restaurant["city"] for restaurant in restaurants}) == 6
    restaurant_ids = {restaurant["source_id"] for restaurant in restaurants}
    assert all(row["source_type"] == "synthetic" for row in restaurants + dishes)
    assert all(
        row["source_dataset"] == manifest["dataset_name"]
        for row in restaurants + dishes
    )
    assert all(row["restaurant_source_id"] in restaurant_ids for row in dishes)
    assert set(Counter(row["restaurant_source_id"] for row in dishes).values()) == {25}
    assert all(
        intent["source_type"] == "synthetic" and intent["expected_outcome"]
        for intent in intents
    )
    for dish in dishes:
        allergens = json.loads(dish["allergens"])
        if dish["dietary_classification"] == "vegetarian":
            assert dish["egg_classification"] == "egg_free"
            assert "egg" not in allergens
        if dish["egg_classification"] == "contains_egg":
            assert "egg" in allergens
        if dish["jain_friendly"] == "true":
            assert dish["dietary_classification"] == "vegetarian"


def test_import_is_idempotent_and_catalog_can_be_retrieved(
    tmp_path: Path, db_engine: Engine
) -> None:
    restaurant_path, dish_path = _write_catalog_files(tmp_path)
    with Session(db_engine, expire_on_commit=False) as session:
        first = import_catalog(
            session,
            restaurant_path,
            dish_path,
            source_type="synthetic",
            dataset_name="test-fixture",
        )
        second = import_catalog(
            session,
            restaurant_path,
            dish_path,
            source_type="synthetic",
            dataset_name="test-fixture",
        )

        assert first.restaurants_inserted == 1
        assert first.dishes_inserted == 2
        assert second.restaurants_updated == 1
        assert second.dishes_updated == 2
        assert session.scalar(select(func.count()).select_from(Restaurant)) == 1
        assert session.scalar(select(func.count()).select_from(Dish)) == 2

        restaurants = list_restaurants(session, city="Test City", cuisine="South Indian")
        dishes = list_dishes(
            session,
            restaurant_city="Test City",
            dietary_classification="vegetarian",
            jain_friendly=True,
            maximum_price=150,
        )
        assert restaurants[0].name == "Synthetic Test Kitchen"
        assert dishes[0].name == "Plain Idli (Regular)"
        assert dishes[0].allergen_information_complete is True
        assert dishes[0].restaurant_id == restaurants[0].id
        assert isinstance(restaurants[0].id, UUID)


def test_import_marks_missing_allergen_data_incomplete(
    tmp_path: Path, db_engine: Engine
) -> None:
    restaurant_path, dish_csv_path = _write_catalog_files(tmp_path)
    with dish_csv_path.open(encoding="utf-8") as file:
        dish_records = list(csv.DictReader(file))
    dish_records[0].pop("allergens")
    dish_records.append(
        {
            **dish_records[0],
            "source_id": "D-TEST-3",
            "name": "Blank Allergen Field",
            "allergens": " ",
        }
    )
    dish_records.append(
        {
            **dish_records[0],
            "source_id": "D-TEST-4",
            "name": "Explicit Empty Allergen List",
            "allergens": "[]",
        }
    )
    dish_json_path = tmp_path / "dishes.json"
    dish_json_path.write_text(json.dumps({"dishes": dish_records}), encoding="utf-8")

    with Session(db_engine, expire_on_commit=False) as session:
        import_catalog(
            session,
            restaurant_path,
            dish_json_path,
            source_type="synthetic",
            dataset_name="test-fixture",
        )
        dishes = {
            dish.source_id: dish
            for dish in session.scalars(select(Dish)).all()
        }

    assert dishes["D-TEST-1"].allergen_information_complete is False
    assert dishes["D-TEST-2"].allergen_information_complete is True
    assert dishes["D-TEST-3"].allergen_information_complete is False
    assert dishes["D-TEST-4"].allergen_information_complete is True


def test_restaurant_and_dish_read_endpoints_use_database_dependency(
    tmp_path: Path, db_engine
) -> None:
    restaurant_path, dish_path = _write_catalog_files(tmp_path)
    with Session(db_engine) as session:
        import_catalog(
            session,
            restaurant_path,
            dish_path,
            source_type="synthetic",
            dataset_name="test-fixture",
        )

    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        restaurant_response = client.get("/restaurants", params={"city": "Test City"})
        dish_response = client.get(
            "/dishes",
            params={
                "restaurant_city": "Test City",
                "dietary_classification": "vegetarian",
                "jain_friendly": "true",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert restaurant_response.status_code == 200
    assert restaurant_response.json()[0]["source_type"] == "synthetic"
    assert dish_response.status_code == 200
    assert dish_response.json()[0]["name"] == "Plain Idli (Regular)"
    assert dish_response.json()[0]["allergens"] == []


def test_import_rejects_inconsistent_dietary_labels(
    tmp_path: Path, db_engine: Engine
) -> None:
    restaurant_path, dish_path = _write_catalog_files(tmp_path)
    with dish_path.open(encoding="utf-8") as file:
        contents = list(csv.DictReader(file))
    contents[0]["egg_classification"] = "contains_egg"
    with dish_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(contents[0]))
        writer.writeheader()
        writer.writerows(contents)

    with Session(db_engine) as session, pytest.raises(ValueError, match="vegetarian dishes"):
        import_catalog(
            session,
            restaurant_path,
            dish_path,
            source_type="synthetic",
            dataset_name="test-fixture",
        )
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Restaurant)) == 0
        assert session.scalar(select(func.count()).select_from(Dish)) == 0


def test_json_import_uses_and_preserves_explicit_source_labels(
    tmp_path: Path, db_engine: Engine
) -> None:
    restaurant_csv, dish_csv = _write_catalog_files(tmp_path)
    with restaurant_csv.open(encoding="utf-8") as file:
        restaurant_rows = list(csv.DictReader(file))
    with dish_csv.open(encoding="utf-8") as file:
        dish_rows = list(csv.DictReader(file))
    for row in restaurant_rows + dish_rows:
        row.pop("source_type")
        row.pop("source_dataset")
    restaurant_json = tmp_path / "restaurants.json"
    dish_json = tmp_path / "dishes.json"
    restaurant_json.write_text(json.dumps({"restaurants": restaurant_rows}), encoding="utf-8")
    dish_json.write_text(json.dumps({"dishes": dish_rows}), encoding="utf-8")

    with Session(db_engine, expire_on_commit=False) as session:
        summary = import_catalog(
            session,
            restaurant_json,
            dish_json,
            source_type="synthetic",
            dataset_name="test-fixture",
        )
        imported = session.scalar(select(Restaurant))

    assert summary.restaurants_inserted == 1
    assert summary.dishes_inserted == 2
    assert imported is not None
    assert imported.source_type == "synthetic"
    assert imported.source_dataset == "test-fixture"


def test_import_rejects_source_label_mismatch(tmp_path: Path, db_engine: Engine) -> None:
    restaurant_path, dish_path = _write_catalog_files(tmp_path)
    with Session(db_engine) as session, pytest.raises(ValueError, match="does not match"):
        import_catalog(
            session,
            restaurant_path,
            dish_path,
            source_type="official",
            dataset_name="test-fixture",
        )
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(Restaurant)) == 0


def test_full_synthetic_dataset_imports_with_relationships_and_retrieval(
    db_engine: Engine,
) -> None:
    with Session(db_engine, expire_on_commit=False) as session:
        summary = import_catalog(
            session,
            DATA_DIR / "restaurants.csv",
            DATA_DIR / "dishes.csv",
            source_type="synthetic",
            dataset_name="twiggy-synthetic-development-v1",
        )
        restaurants = list_restaurants(session, city="Chennai", limit=100)
        dishes = list_dishes(
            session,
            restaurant_city="Chennai",
            dietary_classification="vegetarian",
            jain_friendly=True,
            limit=100,
        )

    assert summary.restaurants_inserted == 120
    assert summary.dishes_inserted == 3000
    assert len(restaurants) == 20
    assert dishes
    assert all(dish.restaurant_id in {restaurant.id for restaurant in restaurants} for dish in dishes)
    assert all(dish.source_type == "synthetic" for dish in dishes)
