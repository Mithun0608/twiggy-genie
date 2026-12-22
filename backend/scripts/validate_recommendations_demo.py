"""Validate recommendations against real catalog copies and synthetic isolated history.

The configured PostgreSQL connection is read-only for catalog export. All demo
users and orders are created in a temporary SQLite database that is removed on
exit. No source user, order, cart, or catalog row is modified.
"""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.database import get_engine
from backend.app.core.database import get_db
from backend.app.core.security import create_access_token, hash_password
from backend.app.main import app
from backend.app.models import Base, Dish, Order, OrderItem, Restaurant, User, UserProfile
from backend.app.services.restaurant_discovery import discover_menu_items
from backend.app.services.recommendations import _history_signals


def row_values(row: object, model: type) -> dict[str, object]:
    values = {column.key: getattr(row, column.key) for column in model.__table__.columns}
    if model is Dish and values.get("embedding") is not None:
        values["embedding"] = list(values["embedding"])
    return values


def insert_delivered_order(session: Session, user: User, dish: Dish, *, days_ago: int, quantity: int = 1) -> None:
    order_time = datetime.now(timezone.utc) - timedelta(days=days_ago)
    order = Order(
        user_id=user.id,
        status="delivered",
        currency="INR",
        subtotal=dish.price * quantity,
        delivery_fee=0,
        total=dish.price * quantity,
        delivery_address={"label": "Synthetic demo address"},
        customer_note="Synthetic recommendation validation order",
        created_at=order_time,
        updated_at=order_time,
    )
    order.items = [
        OrderItem(
            dish_id=dish.id,
            dish_name=dish.name,
            quantity=quantity,
            unit_price=dish.price,
            line_total=dish.price * quantity,
        )
    ]
    session.add(order)
    session.flush()


def response_summary(body: dict[str, object]) -> dict[str, object]:
    recommendations = body.get("recommendations", [])
    return {
        "source": body.get("source"),
        "personalization_available": body.get("personalization_available"),
        "applied_maximum_price": body.get("applied_maximum_price"),
        "count": len(recommendations),
        "results": [
            {
                "dish_id": item["result"]["dish"]["id"],
                "dish": item["result"]["dish"]["name"],
                "price": item["result"]["dish"]["price"],
                "cuisine": item["result"]["dish"]["cuisine"],
                "dietary_classification": item["result"]["dish"]["dietary_classification"],
                "jain_friendly": item["result"]["dish"]["jain_friendly"],
                "allergens": item["result"]["dish"]["allergens"],
                "allergen_information_complete": item["result"]["dish"]["allergen_information_complete"],
                "image_verified": item["result"]["dish"]["image_verified"],
                "is_available": item["result"]["dish"]["is_available"],
                "orderable": item["result"]["dish"]["orderable"],
                "restaurant_orderable": item["result"]["restaurant"]["can_accept_orders"],
                "restaurant": item["result"]["restaurant"]["name"],
                "source": item["source"],
                "explanation": item["explanation"],
            }
            for item in recommendations
        ],
    }


def main() -> None:
    source_engine = get_engine()
    with source_engine.connect() as source_connection:
        source_transaction = source_connection.begin()
        source_connection.execute(text("SET TRANSACTION READ ONLY"))
        source_database = source_connection.execute(text("select current_database()")).scalar_one()
        with Session(bind=source_connection) as source_session:
            all_restaurants = list(source_session.scalars(select(Restaurant)).all())
            restaurant_by_id = {restaurant.id: restaurant for restaurant in all_restaurants}
            city_counts = Counter(
                restaurant.city
                for restaurant in all_restaurants
                if restaurant.is_open and restaurant.delivery_available
            )
            if not city_counts:
                raise RuntimeError("No real catalog city has currently open, delivery-enabled restaurants")
            demo_city = city_counts.most_common(1)[0][0]
            demo_restaurants = [restaurant for restaurant in all_restaurants if restaurant.city == demo_city]
            demo_restaurant_ids = {restaurant.id for restaurant in demo_restaurants}
            source_dishes = list(
                source_session.scalars(
                    select(Dish).where(Dish.restaurant_id.in_(demo_restaurant_ids))
                ).all()
            )
            catalog_values = (
                [row_values(restaurant, Restaurant) for restaurant in demo_restaurants],
                [row_values(dish, Dish) for dish in source_dishes],
            )
            source_catalog_counts = {
                "restaurants": len(demo_restaurants),
                "dishes": len(source_dishes),
                "restaurant_source_types": dict(Counter(restaurant.source_type for restaurant in demo_restaurants)),
                "dish_source_types": dict(Counter(dish.source_type for dish in source_dishes)),
                "embedded_dishes": sum(dish.embedding is not None for dish in source_dishes),
                "unavailable_dishes": sum(not dish.is_available for dish in source_dishes),
                "closed_restaurants": sum(not restaurant.is_open for restaurant in demo_restaurants),
                "delivery_disabled_restaurants": sum(not restaurant.delivery_available for restaurant in demo_restaurants),
            }
        source_transaction.rollback()

    with tempfile.TemporaryDirectory(prefix="twiggy-recommendations-demo-") as temporary_directory:
        sqlite_path = Path(temporary_directory) / "isolated_recommendations.sqlite"
        demo_engine = create_engine(
            f"sqlite+pysqlite:///{sqlite_path}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(demo_engine, "connect")
        def enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(demo_engine)
        demo_session_factory = sessionmaker(bind=demo_engine, autoflush=False, expire_on_commit=False)
        with demo_session_factory() as session:
            session.add_all([Restaurant(**row) for row in catalog_values[0]])
            session.flush()
            session.add_all([Dish(**row) for row in catalog_values[1]])
            session.commit()

            city_restaurants = list(session.scalars(select(Restaurant).where(Restaurant.city == demo_city)).all())
            city_dishes = list(session.scalars(select(Dish).join(Restaurant).where(Restaurant.city == demo_city)).all())
            restaurant_map = {restaurant.id: restaurant for restaurant in city_restaurants}

            def make_user(label: str, diet: str = "nonveg", allergens: list[str] | None = None, budget: str = "0") -> User:
                user = User(
                    email=f"synthetic-stage2-{label.lower()}@example.invalid",
                    password_hash=hash_password(uuid4().hex),
                )
                user.profile = UserProfile(
                    full_name=f"Synthetic Demo User {label}",
                    default_city=demo_city,
                    diet=diet,
                    allergens=allergens or [],
                    default_food_budget=budget,
                )
                session.add(user)
                session.flush()
                return user

            users = {
                "A": make_user("A"),
                "B": make_user("B"),
                "C": make_user("C", budget="500"),
                "D": make_user("D", diet="veg"),
                "E": make_user("E", diet="jain"),
                "F": make_user("F", allergens=["peanuts"]),
                "G": make_user("G"),
                "H": make_user("H"),
            }
            session.commit()

            def discovery_candidates(user: User) -> list[Dish]:
                result = discover_menu_items(session, user, "recommend dishes")
                ids = [item.dish.id for item in result.results]
                return [dish for dish in session.scalars(select(Dish).where(Dish.id.in_(ids))).all()]

            candidates_a = discovery_candidates(users["A"])
            if not candidates_a:
                raise RuntimeError(f"No eligible real catalog candidates in {demo_city}")
            a_repeat_dish = candidates_a[0]
            available_cuisines: dict[str, Dish] = {}
            for dish in candidates_a:
                available_cuisines.setdefault(dish.cuisine.casefold(), dish)
            b_dishes = [dish for dish in available_cuisines.values() if dish.id != a_repeat_dish.id][:3]
            if len(b_dishes) < 2:
                raise RuntimeError("The copied city does not provide two actual cuisines for User B")
            if len({dish.cuisine.casefold() for dish in b_dishes}) < 2:
                raise RuntimeError("User B needs actual dishes from at least two cuisines")
            price_order = sorted(candidates_a, key=lambda dish: dish.price)
            c_dishes = [price_order[index] for index in sorted({len(price_order) // 2, min(len(price_order) // 2 + 1, len(price_order) - 1), max(0, len(price_order) // 2 - 1)})]
            if not c_dishes:
                raise RuntimeError("No actual catalog dishes available for User C")
            c_prices = [dish.price for dish in c_dishes]
            if max(c_prices) - min(c_prices) > Decimal("50"):
                raise RuntimeError("Could not select a sufficiently consistent real catalog price pattern for User C")
            d_dish = next((dish for dish in city_dishes if dish.dietary_classification == "vegetarian" and dish.is_available and restaurant_map[dish.restaurant_id].is_open), None)
            e_dish = next((dish for dish in city_dishes if dish.jain_friendly and dish.is_available and restaurant_map[dish.restaurant_id].is_open), None)
            f_candidates = discovery_candidates(users["F"])
            f_dish = f_candidates[0] if f_candidates else None
            if d_dish is None or e_dish is None or f_dish is None:
                raise RuntimeError("The copied real catalog lacks a safe vegetarian, Jain, or peanut-safe order candidate")

            closed_dish_ids = {
                dish.id for dish in city_dishes
                if dish.is_available and not restaurant_map[dish.restaurant_id].is_open
            }
            unavailable_dish_ids = {dish.id for dish in city_dishes if not dish.is_available}
            peanut_dish_ids = {
                dish.id for dish in city_dishes
                if dish.allergen_information_complete and "peanuts" in [str(value).casefold() for value in (dish.allergens or [])]
            }
            has_missing_embedding = any(dish.embedding is None for dish in city_dishes)

            def authenticated_get(client: TestClient, user: User, *, maximum_price: int | None = None):
                token = create_access_token(str(user.id))
                params = {} if maximum_price is None else {"maximum_price": maximum_price}
                return client.get(
                    "/api/recommendations/me",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )

            def add_user_orders(label: str, dishes: list[Dish], repeat: int = 1, quantity: int = 1) -> None:
                for index in range(repeat):
                    insert_delivered_order(session, users[label], dishes[index % len(dishes)], days_ago=index + 1, quantity=quantity)

            report_scenarios: list[dict[str, object]] = []
            app.dependency_overrides.clear()

            def override_db():
                with demo_session_factory() as request_session:
                    yield request_session

            app.dependency_overrides[get_db] = override_db
            try:
                with TestClient(app) as client:
                    unauthenticated = client.get("/api/recommendations/me")
                    assert unauthenticated.status_code == 401

                    no_popularity = authenticated_get(client, users["G"])
                    assert no_popularity.status_code == 200
                    no_popularity_body = no_popularity.json()
                    assert no_popularity_body["recommendations"] == []
                    assert no_popularity_body["source"] == "popular_suggestion"
                    report_scenarios.append({
                        "scenario": "no delivered orders and no aggregate popularity",
                        "user": "G",
                        "status_code": no_popularity.status_code,
                        "result": response_summary(no_popularity_body),
                    })

                    add_user_orders("A", [a_repeat_dish], repeat=3)
                    add_user_orders("B", b_dishes, repeat=len(b_dishes))
                    add_user_orders("C", c_dishes, repeat=3)
                    add_user_orders("D", [d_dish])
                    add_user_orders("E", [e_dish])
                    add_user_orders("F", [f_dish])
                    session.commit()

                    test_cases = [
                        ("repeated dish history", "A", None),
                        ("different cuisine history", "B", None),
                        ("consistent price history", "C", None),
                        ("vegetarian restriction", "D", None),
                        ("Jain restriction", "E", None),
                        ("peanut allergy restriction", "F", None),
                        ("no personal history with aggregate popularity", "G", None),
                        ("no personal history with aggregate popularity", "H", None),
                        ("maximum price filter", "C", 200),
                    ]
                    bodies: dict[str, dict[str, object]] = {}
                    for scenario, label, maximum_price in test_cases:
                        response = authenticated_get(client, users[label], maximum_price=maximum_price)
                        assert response.status_code == 200, (scenario, response.status_code, response.text)
                        body = response.json()
                        bodies[f"{label}:{maximum_price}"] = body
                        assert "order_history" not in body and "orders" not in body
                        report_scenarios.append({
                            "scenario": scenario,
                            "user": label,
                            "status_code": response.status_code,
                            "result": response_summary(body),
                        })

                    assert bodies["A:None"]["source"] == "personalized"
                    assert bodies["A:None"]["recommendations"][0]["result"]["dish"]["id"] == str(a_repeat_dish.id)
                    assert bodies["B:None"]["source"] == "personalized"
                    b_cuisines = {dish.cuisine.casefold() for dish in b_dishes}
                    assert bodies["B:None"]["recommendations"][0]["result"]["dish"]["cuisine"].casefold() in b_cuisines
                    assert bodies["C:None"]["source"] == "personalized"
                    c_top_price = Decimal(str(bodies["C:None"]["recommendations"][0]["result"]["dish"]["price"]))
                    assert min(c_prices) - Decimal("50") <= c_top_price <= max(c_prices) + Decimal("50")
                    assert bodies["G:None"]["source"] == "popular_suggestion"
                    assert bodies["H:None"]["source"] == "popular_suggestion"
                    assert all(item["result"]["dish"]["dietary_classification"] == "vegetarian" for item in bodies["D:None"]["recommendations"])
                    assert all(item["result"]["dish"]["jain_friendly"] for item in bodies["E:None"]["recommendations"])
                    assert all("peanuts" not in [value.casefold() for value in item["result"]["dish"]["allergens"]] for item in bodies["F:None"]["recommendations"])
                    assert all(float(item["result"]["dish"]["price"]) <= 200 for item in bodies["C:200"]["recommendations"])
                    assert all(item["result"]["dish"]["id"] not in closed_dish_ids | unavailable_dish_ids for body in bodies.values() for item in body["recommendations"])
                    b_private_history = _history_signals(session, users["B"])
                    assert all(dish.id != a_repeat_dish.id for dish, _, _ in b_private_history)

                    users["G"].profile.current_latitude = 0
                    users["G"].profile.current_longitude = 0
                    session.commit()
                    outside = authenticated_get(client, users["G"])
                    assert outside.status_code == 200
                    outside_body = outside.json()
                    assert outside_body["recommendations"] == []
                    report_scenarios.append({
                        "scenario": "outside restaurant delivery radius",
                        "user": "G",
                        "status_code": outside.status_code,
                        "result": response_summary(outside_body),
                    })

                    api_latency_ms: list[float] = []
                    api_errors = 0
                    history_query_ms: list[float] = []
                    eligibility_query_ms: list[float] = []
                    for _ in range(100):
                        started = time.perf_counter()
                        response = authenticated_get(client, users["A"])
                        api_latency_ms.append((time.perf_counter() - started) * 1000)
                        api_errors += int(response.status_code >= 400)
                        started = time.perf_counter()
                        _history_signals(session, users["A"])
                        history_query_ms.append((time.perf_counter() - started) * 1000)
                        started = time.perf_counter()
                        discover_menu_items(session, users["A"], "recommend dishes")
                        eligibility_query_ms.append((time.perf_counter() - started) * 1000)

                    def timing_summary(values: list[float]) -> dict[str, float | int]:
                        ordered = sorted(values)
                        return {
                            "samples": len(ordered),
                            "average_ms": round(statistics.mean(ordered), 3),
                            "median_ms": round(statistics.median(ordered), 3),
                            "p95_ms": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], 3),
                            "p99_ms": round(ordered[min(len(ordered) - 1, int(0.99 * len(ordered)))], 3) if len(ordered) >= 100 else None,
                        }

                    recommendation_latency = {
                        "environment": "temporary isolated SQLite demo database; sequential warm requests",
                        "api": timing_summary(api_latency_ms),
                        "api_error_rate": api_errors / len(api_latency_ms),
                        "history_query": timing_summary(history_query_ms),
                        "catalog_eligibility_queries": timing_summary(eligibility_query_ms),
                        "note": "Local in-process TestClient timings; not comparable to production PostgreSQL network/API latency.",
                    }

            finally:
                app.dependency_overrides.clear()

            demo_order_count = session.scalar(select(text("count(*)")).select_from(Order))
            delivered_count = session.scalar(select(text("count(*)")).select_from(Order).where(Order.status == "delivered"))
            report = {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "environment": {
                    "source_database": source_database,
                    "demo_database": "temporary isolated SQLite copy (deleted after run)",
                    "synthetic_data_note": "All demo accounts and orders are synthetic; catalog rows are copied unchanged and retain their source_type.",
                    "demo_city": demo_city,
                    "demo_accounts": 8,
                    "catalog_rows_copied_from_source": source_catalog_counts,
                    "source_database_writes": 0,
                },
                "demo_orders": {"total": demo_order_count, "delivered": delivered_count},
                "synthetic_user_scenarios": {
                    "A": {"profile": "nonveg", "delivered_orders": 3, "repeated_dish": a_repeat_dish.name},
                    "B": {"profile": "nonveg", "delivered_orders": len(b_dishes), "cuisines": sorted({dish.cuisine for dish in b_dishes})},
                    "C": {"profile": "nonveg", "delivered_orders": len(c_dishes), "ordered_prices": [str(value) for value in c_prices], "budget": "500"},
                    "D": {"profile": "veg", "delivered_orders": 1},
                    "E": {"profile": "jain", "delivered_orders": 1},
                    "F": {"profile": "peanut allergy", "allergens": ["peanuts"], "delivered_orders": 1},
                    "G": {"profile": "nonveg", "delivered_orders": 0},
                    "H": {"profile": "nonveg", "delivered_orders": 0},
                },
                "scenario_results": report_scenarios,
                "recommendation_latency_benchmark": recommendation_latency,
                "data_availability": {
                    "source_missing_embeddings": source_catalog_counts["dishes"] - source_catalog_counts["embedded_dishes"],
                    "missing_embedding_in_demo_copy": has_missing_embedding,
                    "closed_dish_count_in_demo_city": len(closed_dish_ids),
                    "unavailable_dish_count_in_demo_city": len(unavailable_dish_ids),
                    "peanut_tagged_dish_count_in_demo_city": len(peanut_dish_ids),
                    "recommendation_response_exposes_order_history": False,
                    "unauthenticated_status_code": unauthenticated.status_code,
                },
            }
            report_path = Path("backend/reports/recommendation_demo_validation.json")
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(json.dumps({
                "report": str(report_path),
                "source_database": source_database,
                "demo_database": report["environment"]["demo_database"],
                "demo_orders": report["demo_orders"],
                "scenarios": [
                    {"scenario": item["scenario"], "user": item["user"], "status_code": item["status_code"], "source": item["result"]["source"], "count": item["result"]["count"]}
                    for item in report_scenarios
                ],
                "unauthenticated_status_code": unauthenticated.status_code,
                "source_database_writes": 0,
            }, indent=2, ensure_ascii=False))
        demo_engine.dispose()


if __name__ == "__main__":
    main()
