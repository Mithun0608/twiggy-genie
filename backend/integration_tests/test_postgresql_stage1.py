"""Real PostgreSQL integration tests; never point these at a development DB.

Run explicitly with TWIGGY_POSTGRES_TEST_URL set to the isolated
twiggy_genie_integration_test database. The module refuses other databases.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import time
from decimal import Decimal
import json
import math
import os
import platform
import secrets
import statistics
from threading import Barrier
import time as monotonic_time
from uuid import uuid4

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

_raw_test_url = os.environ.get("TWIGGY_POSTGRES_TEST_URL")
if not _raw_test_url:
    pytest.skip(
        "PostgreSQL integration tests require TWIGGY_POSTGRES_TEST_URL",
        allow_module_level=True,
    )

_test_url = make_url(_raw_test_url)
if (
    not _test_url.drivername.startswith("postgresql")
    or
    _test_url.database != "twiggy_genie_integration_test"
    or _test_url.username != "twiggy_integration_test"
    or _test_url.host not in {"localhost", "127.0.0.1", "::1"}
):
    raise RuntimeError(
        "Refusing PostgreSQL integration tests: URL must target the dedicated local integration database."
    )

os.environ["DATABASE_URL"] = _raw_test_url
os.environ["ENVIRONMENT"] = "integration"
os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)

from backend.alembic.version_table import VERSION_COLUMN_LENGTH, make_version_table  # noqa: E402
from backend.app.api.auth import _register_user, get_current_user  # noqa: E402
from backend.app.core.config import Settings, get_settings  # noqa: E402
from backend.app.core.database import create_database_engine  # noqa: E402
from backend.app.core.deployment_checks import check_database_ready, expected_migration_heads  # noqa: E402
from backend.app.models import (  # noqa: E402
    Cart,
    Dish,
    Restaurant,
    User,
    UserFavoriteDish,
    UserRecommendationFeedback,
    UserProfile,
)
from backend.app.schemas.auth import AddressInput, ProfileInput  # noqa: E402
from backend.app.services.cart import add_cart_item, cart_read, update_cart_item  # noqa: E402
from backend.app.services.favorites import add_dish_favorite, list_favorites  # noqa: E402
from backend.app.services.hybrid_search import (  # noqa: E402
    _keyword_candidates,
    _vector_candidates,
    retrieve_hybrid_candidates,
)
from backend.app.services.orders import (  # noqa: E402
    OrderPolicyViolation,
    cancel_user_order,
    get_user_order,
    list_user_orders,
    place_order,
    preview_order,
)
from backend.app.services.recommendation_feedback import (  # noqa: E402
    list_recommendation_feedback,
    set_recommendation_feedback,
)
from backend.app.services.recommendations import get_recommendations  # noqa: E402
from backend.app.services.restaurant_discovery import discover_menu_items  # noqa: E402
from backend.app.core.security import create_access_token, verify_password  # noqa: E402

get_settings.cache_clear()


@pytest.fixture(scope="module")
def pg_engine():
    settings = Settings(
        environment="integration",
        database_url=_raw_test_url,
        database_pool_size=4,
        database_max_overflow=2,
        database_pool_timeout_seconds=1,
        database_pool_recycle_seconds=1800,
        database_connect_timeout_seconds=3,
    )
    engine = create_database_engine(settings)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT current_database()")).scalar_one() == "twiggy_genie_integration_test"
        check_database_ready(engine, expected_migration_heads())
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def session(pg_engine):
    """Use an outer transaction so service-level commits remain rollbackable."""
    connection = pg_engine.connect()
    outer_transaction = connection.begin()
    db_session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield db_session
    finally:
        db_session.close()
        if outer_transaction.is_active:
            outer_transaction.rollback()
        connection.close()


def _seed_user(session: Session, *, budget: Decimal = Decimal("150.00")) -> User:
    suffix = uuid4().hex
    profile = ProfileInput(
        full_name="Integration Test User",
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        default_food_budget=budget,
        addresses=[
            AddressInput(
                label="Test home",
                recipient_name="Integration Test User",
                line1="Synthetic Test Road 1",
                city="Bengaluru",
                state="Karnataka",
                postal_code="560001",
            )
        ],
    )
    user = _register_user(
        session,
        f"pg-integration-{suffix}@example.invalid",
        "Integration-only-password-2026!",
        profile,
    )
    return user


def _seed_restaurant(session: Session, *, suffix: str | None = None, latitude: str = "12.9716") -> Restaurant:
    identity = suffix or uuid4().hex
    restaurant = Restaurant(
        source_type="synthetic",
        source_dataset=f"phase5-integration-{identity}",
        source_id=identity,
        name=f"Integration Kitchen {identity[:8]}",
        city="Bengaluru",
        address="Synthetic Test Road 1",
        cuisine="Indian",
        rating=Decimal("4.8"),
        opening_time=time(0, 0),
        closing_time=time(23, 59),
        is_open=True,
        description="Synthetic PostgreSQL integration restaurant.",
        latitude=Decimal(latitude),
        longitude=Decimal("77.5946"),
        delivery_min_minutes=20,
        delivery_max_minutes=40,
        delivery_fee=Decimal("25.00"),
        minimum_order=Decimal("0.00"),
        delivery_radius_km=Decimal("20.00"),
        delivery_available=True,
    )
    session.add(restaurant)
    session.flush()
    return restaurant


def _seed_dish(
    session: Session,
    restaurant: Restaurant,
    *,
    name: str,
    source_id: str,
    price: str,
    dietary: str = "vegetarian",
    allergens: list[str] | None = None,
    vector: list[float] | None = None,
) -> Dish:
    dish = Dish(
        restaurant_id=restaurant.id,
        source_type="synthetic",
        source_dataset=restaurant.source_dataset,
        source_id=source_id,
        name=name,
        portion_size="regular",
        price=Decimal(price),
        cuisine="Indian",
        dietary_classification=dietary,
        jain_friendly=dietary == "vegetarian",
        egg_classification="egg_free",
        spice_level="mild",
        allergens=allergens or [],
        allergen_information_complete=True,
        preparation_time_minutes=20,
        description=f"Synthetic integration search description for {name}.",
        is_available=True,
        embedding=vector,
        embedding_model="pg-integration-fixture" if vector is not None else None,
        embedding_content_hash=uuid4().hex if vector is not None else None,
    )
    session.add(dish)
    session.flush()
    return dish


def _percentile_ms(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(percentile * len(ordered)) - 1)], 3)


def test_postgresql_schema_extension_constraints_and_migration(pg_engine):
    check_database_ready(pg_engine, expected_migration_heads())
    with pytest.raises(RuntimeError, match="revision does not match"):
        check_database_ready(pg_engine, {"0015_user_favorites"})
    with pg_engine.connect() as connection:
        version = connection.execute(text("SELECT current_setting('server_version')")).scalar_one()
        vector_version = connection.execute(
            text("SELECT extversion FROM pg_extension WHERE extname='vector'")
        ).scalar_one()
        vector_type = connection.execute(
            text(
                "SELECT format_type(a.atttypid, a.atttypmod) "
                "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relname='dishes' AND a.attname='embedding'"
            )
        ).scalar_one()
        revision_length = connection.execute(
            text(
                "SELECT character_maximum_length FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='alembic_version' "
                "AND column_name='version_num'"
            )
        ).scalar_one()
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        indexes = dict(
            connection.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname='public' AND tablename='dishes'"
                )
            ).all()
        )
        constraints = connection.execute(
            text(
                "SELECT count(*) FROM information_schema.table_constraints "
                "WHERE table_schema='public' AND table_name='dishes' "
                "AND constraint_type IN ('CHECK','FOREIGN KEY','UNIQUE','PRIMARY KEY')"
            )
        ).scalar_one()

    version_parts = version.split(maxsplit=1)[0].split(".")
    assert version_parts[0].isdigit() and int(version_parts[0]) >= 15
    vector_version_parts = tuple(int(part) for part in vector_version.split("."))
    assert vector_version_parts >= (0, 8, 7), vector_version
    assert vector_type == "vector(384)"
    assert revision_length == VERSION_COLUMN_LENGTH == 128
    assert revision == "0016_recommendation_feedback"
    assert "USING hnsw" in indexes["ix_dishes_embedding_hnsw"]
    assert "vector_cosine_ops" in indexes["ix_dishes_embedding_hnsw"]
    assert "USING gin" in indexes["ix_dishes_search_fts"]
    assert constraints >= 10


def test_postgresql_pool_reuse_timeout_recycle_pre_ping_and_rollback(pg_engine):
    config = Settings(
        environment="integration",
        database_url=_raw_test_url,
        database_pool_size=1,
        database_max_overflow=0,
        database_pool_timeout_seconds=0.15,
        database_pool_recycle_seconds=60,
        database_connect_timeout_seconds=2,
    )
    engine = create_database_engine(config)
    killer_engine = create_engine(_raw_test_url, pool_size=1, max_overflow=0, pool_pre_ping=True)
    try:
        assert engine.pool.size() == 1
        assert engine.pool._max_overflow == 0
        assert engine.pool._timeout == pytest.approx(0.15)
        assert engine.pool._recycle == 60
        assert engine.pool._pre_ping is True

        with engine.connect() as connection:
            original_pid = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
            with pytest.raises(PoolTimeout):
                engine.connect()
        assert engine.pool.checkedout() == 0
        with engine.connect() as connection:
            assert connection.execute(text("SELECT pg_backend_pid()")).scalar_one() == original_pid

        # Preserve the validated app setting above and shorten only this test
        # pool so the recycle path can be exercised without waiting a minute.
        engine.pool._recycle = 1
        with engine.connect() as stale_connection:
            stale_pid = stale_connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
        with killer_engine.connect() as killer:
            assert killer.execute(
                text("SELECT pg_terminate_backend(:pid)"), {"pid": stale_pid}
            ).scalar_one() is True
        with engine.connect() as recovered:
            assert recovered.execute(text("SELECT 1")).scalar_one() == 1
            assert recovered.execute(text("SELECT pg_backend_pid()")).scalar_one() != stale_pid

        with engine.connect() as connection:
            recycled_from = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
        monotonic_time.sleep(1.1)
        with engine.connect() as connection:
            recycled_to = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
        assert recycled_to != recycled_from

        with engine.begin() as connection:
            with pytest.raises(Exception):
                connection.execute(text("SELECT 1 / 0"))
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1

        session = Session(engine)
        assert session.execute(text("SELECT 1")).scalar_one() == 1
        session.close()
        assert engine.pool.checkedout() == 0
    finally:
        killer_engine.dispose()
        engine.dispose()


def test_postgresql_synthetic_auth_crud_search_recommendation_and_order_safety(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    user = _seed_user(session)
    password = "Integration-only-password-2026!"
    assert verify_password(password, user.password_hash)
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=create_access_token(str(user.id)),
    )
    assert get_current_user(credentials=credentials, session=session).id == user.id

    restaurant = _seed_restaurant(session)
    safe_vector = [0.0] * 384
    safe_vector[0] = 0.8
    safe_vector[1] = 0.6
    nearest_vector = [0.0] * 384
    nearest_vector[0] = 1.0
    safe = _seed_dish(
        session,
        restaurant,
        name="Integration Lemon Rice",
        source_id="safe-lemon-rice",
        price="110.00",
        vector=safe_vector,
    )
    dietary_violation = _seed_dish(
        session,
        restaurant,
        name="Integration Chicken Rice",
        source_id="nonveg-chicken-rice",
        price="90.00",
        dietary="non_vegetarian",
        vector=nearest_vector,
    )
    allergen_violation = _seed_dish(
        session,
        restaurant,
        name="Integration Peanut Rice",
        source_id="peanut-rice",
        price="95.00",
        allergens=["peanut"],
        vector=nearest_vector,
    )
    over_budget = _seed_dish(
        session,
        restaurant,
        name="Integration Premium Rice",
        source_id="premium-rice",
        price="250.00",
        vector=safe_vector,
    )
    distant_restaurant = _seed_restaurant(
        session,
        suffix=f"distant-{uuid4().hex}",
        latitude="13.6000",
    )
    distant_dish = _seed_dish(
        session,
        distant_restaurant,
        name="Integration Distant Rice",
        source_id="distant-rice",
        price="100.00",
        vector=safe_vector,
    )

    keyword_ids = _keyword_candidates(session, "Lemon Rice", None, 20)
    assert safe.id in keyword_ids

    import backend.app.services.hybrid_search as hybrid_search

    monkeypatch.setattr(hybrid_search, "encode_texts", lambda _queries: [nearest_vector])
    semantic_ids = _vector_candidates(session, "rice", 20)
    assert dietary_violation.id in semantic_ids
    ids, mode, _scores, _, _ = retrieve_hybrid_candidates(
        session,
        "Integration Lemon Rice",
        None,
        request_id="postgres-integration",
    )
    assert mode == "hybrid"
    assert dietary_violation.id in ids
    result = discover_menu_items(
        session,
        user,
        "recommend dishes under 150",
        candidate_dish_ids={
            safe.id,
            dietary_violation.id,
            allergen_violation.id,
            over_budget.id,
            distant_dish.id,
        },
        location_override=(Decimal("12.9716"), Decimal("77.5946")),
    )
    assert [item.dish.id for item in result.results] == [safe.id]
    assert result.dietary_filter == "vegetarian"
    assert result.maximum_price == Decimal("150")
    recommendation = asyncio.run(get_recommendations(session, user, maximum_price=Decimal("150")))
    assert all(item.dish.price <= Decimal("150") for item in recommendation.recommendations)
    assert all(item.dish.dietary_classification == "vegetarian" for item in recommendation.recommendations)
    assert all("peanut" not in item.dish.allergens for item in recommendation.recommendations)

    favorite = add_dish_favorite(session, user.id, safe.id)
    assert add_dish_favorite(session, user.id, safe.id).id == favorite.id
    favorite_dishes, _ = list_favorites(session, user.id)
    assert [item.dish_id for item in favorite_dishes] == [safe.id]
    feedback = set_recommendation_feedback(session, user.id, safe.id, "like")
    assert set_recommendation_feedback(session, user.id, safe.id, "dismiss").id == feedback.id
    assert list_recommendation_feedback(session, user.id)[0].action == "dismiss"

    item = add_cart_item(session, user, safe.id, 1)
    assert item is not None
    updated_item = update_cart_item(session, user, item.id, 2)
    assert updated_item is not None and updated_item.quantity == 2
    cart = cart_read(session, user)
    assert cart.total == Decimal("245.00")
    address_id = user.profile.saved_addresses[0]["id"]
    preview = preview_order(
        session,
        user,
        delivery_address_id=address_id,
        destination_latitude=Decimal("12.9716"),
        destination_longitude=Decimal("77.5946"),
    )
    order = place_order(
        session,
        user,
        confirmation_id=preview.confirmation_id,
        budget_approved=False,
    )
    assert order.status == "placed"
    with pytest.raises(OrderPolicyViolation):
        place_order(
            session,
            user,
            confirmation_id=preview.confirmation_id,
            budget_approved=False,
        )
    assert len(list_user_orders(session, user.id)) == 1
    other_user = _seed_user(session)
    assert list_user_orders(session, other_user.id) == []
    tracked = get_user_order(session, user.id, order.id)
    assert tracked is not None and tracked.status == "placed"
    cancelled = cancel_user_order(session, user.id, order.id)
    assert cancelled.status == "cancelled"
    assert len(list_user_orders(session, user.id)) == 1

    # Verify that an invalid FK write rolls back its savepoint and leaves the
    # enclosing transaction/session usable.
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(UserFavoriteDish(user_id=uuid4(), dish_id=safe.id))
            session.flush()
    assert session.scalar(select(User.id).where(User.id == user.id)) == user.id

    # User deletion cascades through synthetic account-scoped preferences.
    cascade_user = _seed_user(session)
    add_dish_favorite(session, cascade_user.id, safe.id)
    set_recommendation_feedback(session, cascade_user.id, safe.id, "like")
    cascade_user_id = cascade_user.id
    session.delete(cascade_user)
    session.flush()
    assert session.scalar(
        select(UserFavoriteDish.id).where(UserFavoriteDish.user_id == cascade_user_id)
    ) is None
    assert session.scalar(
        select(UserRecommendationFeedback.id).where(
            UserRecommendationFeedback.user_id == cascade_user_id
        )
    ) is None


def test_postgresql_concurrent_order_confirmation_is_single_use(pg_engine):
    user_id = None
    restaurant_id = None
    confirmation_id = None
    with Session(pg_engine, expire_on_commit=False) as setup_session:
        user = _seed_user(setup_session)
        user_id = user.id
        restaurant = _seed_restaurant(setup_session)
        restaurant_id = restaurant.id
        dish = _seed_dish(
            setup_session,
            restaurant,
            name="Integration Concurrent Order Rice",
            source_id="concurrent-order-rice",
            price="100.00",
        )
        setup_session.commit()
        add_cart_item(setup_session, user, dish.id, 1)
        preview = preview_order(
            setup_session,
            user,
            delivery_address_id=user.profile.saved_addresses[0]["id"],
            destination_latitude=Decimal("12.9716"),
            destination_longitude=Decimal("77.5946"),
        )
        confirmation_id = preview.confirmation_id

    barrier = Barrier(2)

    def attempt_placement() -> tuple[str, str | None]:
        with Session(pg_engine, expire_on_commit=False) as worker_session:
            worker = worker_session.get(User, user_id)
            assert worker is not None
            barrier.wait(timeout=5)
            try:
                order = place_order(
                    worker_session,
                    worker,
                    confirmation_id=confirmation_id,
                    budget_approved=False,
                )
                return "placed", str(order.id)
            except OrderPolicyViolation:
                return "rejected", None

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _index: attempt_placement(), range(2)))
        assert [result for result, _ in outcomes].count("placed") == 1
        assert [result for result, _ in outcomes].count("rejected") == 1
        with Session(pg_engine) as verify_session:
            assert len(list_user_orders(verify_session, user_id)) == 1
    finally:
        with pg_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM confirmations WHERE user_id=:user_id"),
                {"user_id": user_id},
            )
            connection.execute(
                text("DELETE FROM orders WHERE user_id=:user_id"),
                {"user_id": user_id},
            )
            connection.execute(
                text("DELETE FROM carts WHERE user_id=:user_id"),
                {"user_id": user_id},
            )
            connection.execute(text("DELETE FROM users WHERE id=:user_id"), {"user_id": user_id})
            connection.execute(
                text("DELETE FROM restaurants WHERE id=:restaurant_id"),
                {"restaurant_id": restaurant_id},
            )
def test_postgresql_synthetic_performance_benchmark(pg_engine):
    dataset_tag = f"phase5-benchmark-{uuid4().hex}"
    dataset_source = f"phase5-integration-{dataset_tag}"
    with Session(pg_engine, expire_on_commit=False) as write_session:
        user = _seed_user(write_session)
        restaurant = _seed_restaurant(write_session, suffix=dataset_tag)
        for index in range(100):
            _seed_dish(
                write_session,
                restaurant,
                name=f"Integration Lemon Rice {index:03d}",
                source_id=f"benchmark-{index:03d}",
                price="110.00",
            )
        write_session.commit()
        user_id = user.id

    try:
        with Session(pg_engine, expire_on_commit=False) as read_session:
            user = read_session.get(User, user_id)
            assert user is not None
            acquisition: list[float] = []
            basic_query: list[float] = []
            keyword_search: list[float] = []
            recommendation: list[float] = []
            for _ in range(25):
                started = monotonic_time.perf_counter()
                connection = pg_engine.connect()
                acquisition.append((monotonic_time.perf_counter() - started) * 1000)
                try:
                    started = monotonic_time.perf_counter()
                    row_count = connection.execute(
                        text("SELECT count(*) FROM dishes WHERE source_dataset=:tag"),
                        {"tag": dataset_source},
                    ).scalar_one()
                    assert row_count == 100
                    basic_query.append((monotonic_time.perf_counter() - started) * 1000)
                finally:
                    connection.close()
                started = monotonic_time.perf_counter()
                _keyword_candidates(read_session, "Integration Lemon Rice", None, 60)
                keyword_search.append((monotonic_time.perf_counter() - started) * 1000)
                started = monotonic_time.perf_counter()
                asyncio.run(get_recommendations(read_session, user, maximum_price=Decimal("150")))
                recommendation.append((monotonic_time.perf_counter() - started) * 1000)

            def concurrent_select(_index: int) -> float:
                started = monotonic_time.perf_counter()
                with pg_engine.connect() as connection:
                    row_count = connection.execute(
                        text("SELECT count(*) FROM dishes WHERE source_dataset=:tag"),
                        {"tag": dataset_source},
                    ).scalar_one()
                    assert row_count == 100
                return (monotonic_time.perf_counter() - started) * 1000

            with ThreadPoolExecutor(max_workers=4) as executor:
                concurrent = list(executor.map(concurrent_select, range(40)))

        with pg_engine.connect() as connection:
            server_version = connection.execute(
                text("SELECT current_setting('server_version')")
            ).scalar_one()

        result = {
            "database": f"PostgreSQL {server_version}",
            "dataset_rows": 100,
            "concurrency": 4,
            "concurrent_operations": len(concurrent),
            "pool_size": pg_engine.pool.size(),
            "pool_max_overflow": pg_engine.pool._max_overflow,
            "query_latency_ms": {
                "average": round(statistics.mean(basic_query), 3),
                "median": round(statistics.median(basic_query), 3),
                "p95": _percentile_ms(basic_query, 0.95),
            },
            "connection_acquisition_ms": {
                "average": round(statistics.mean(acquisition), 3),
                "median": round(statistics.median(acquisition), 3),
                "p95": _percentile_ms(acquisition, 0.95),
            },
            "keyword_search_ms": {
                "average": round(statistics.mean(keyword_search), 3),
                "median": round(statistics.median(keyword_search), 3),
                "p95": _percentile_ms(keyword_search, 0.95),
            },
            "recommendation_ms": {
                "average": round(statistics.mean(recommendation), 3),
                "median": round(statistics.median(recommendation), 3),
                "p95": _percentile_ms(recommendation, 0.95),
            },
            "concurrent_select_ms": {
                "average": round(statistics.mean(concurrent), 3),
                "median": round(statistics.median(concurrent), 3),
                "p95": _percentile_ms(concurrent, 0.95),
            },
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
        }
        print("POSTGRES_INTEGRATION_BENCHMARK=" + json.dumps(result, sort_keys=True))
    finally:
        with pg_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM users WHERE id=:user_id"), {"user_id": user_id}
            )
            connection.execute(
                text("DELETE FROM dishes WHERE source_dataset=:tag"),
                {"tag": dataset_source},
            )
            connection.execute(
                text("DELETE FROM restaurants WHERE source_dataset=:tag"),
                {"tag": dataset_source},
            )
