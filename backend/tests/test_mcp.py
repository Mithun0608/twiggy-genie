import asyncio
from collections.abc import Iterator
from datetime import time
from decimal import Decimal
from uuid import UUID, uuid4

import httpx2
import pytest
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import get_settings
from backend.app.core.security import create_access_token, hash_password
from backend.app.main import app
from backend.app.mcp_server import auth as mcp_auth
from backend.app.mcp_server import server as mcp_tools
from backend.app.models import Base, Confirmation, Dish, Restaurant, User, UserProfile


@pytest.fixture
def mcp_environment(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Engine, dict[str, str], dict[str, str], UUID, UUID, UUID]]:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'mcp.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "mcp-test-signing-key-with-sufficient-length")
    get_settings.cache_clear()
    monkeypatch.setattr(mcp_auth, "get_mcp_session_factory", lambda: factory)
    monkeypatch.setattr(mcp_tools, "get_mcp_session_factory", lambda: factory)

    address_id = uuid4()
    with Session(engine) as session:
        restaurant = Restaurant(
            source_type="synthetic",
            source_dataset="mcp-test",
            source_id="R-MCP",
            name="MCP Kitchen",
            city="Bengaluru",
            address="1 MCP Road",
            cuisine="Indian",
            rating=Decimal("4.5"),
            opening_time=time(0, 0),
            closing_time=time(23, 59),
            is_open=True,
            description="MCP integration-test restaurant.",
            latitude=Decimal("12.971600"),
            longitude=Decimal("77.594600"),
            delivery_min_minutes=20,
            delivery_max_minutes=40,
            delivery_fee=Decimal("30.00"),
            minimum_order=Decimal("0.00"),
            delivery_radius_km=Decimal("10.00"),
            delivery_available=True,
        )
        dish = Dish(
            restaurant=restaurant,
            source_type="synthetic",
            source_dataset="mcp-test",
            source_id="D-MCP",
            name="MCP Vegetable Bowl",
            portion_size="regular",
            price=Decimal("120.00"),
            cuisine="Indian",
            dietary_classification="vegetarian",
            jain_friendly=True,
            egg_classification="egg_free",
            spice_level="mild",
            allergens=[],
            allergen_information_complete=True,
            preparation_time_minutes=20,
            description="MCP integration-test dish.",
            is_available=True,
        )
        users = []
        for email in ("mcp-owner@example.com", "mcp-other@example.com"):
            user = User(email=email, password_hash=hash_password("test-password-123"))
            user.profile = UserProfile(
                default_city="Bengaluru",
                diet="veg",
                allergens=[],
                default_food_budget=Decimal("500.00"),
                saved_addresses=[
                    {
                        "id": str(address_id),
                        "label": "Home",
                        "recipient_name": "MCP User",
                        "line1": "1 Home Road",
                        "line2": None,
                        "city": "Bengaluru",
                        "state": "Karnataka",
                        "postal_code": "560001",
                        "country": "India",
                        "phone_number": None,
                    }
                ],
            )
            users.append(user)
        session.add_all([restaurant, dish, *users])
        session.commit()
        owner_id, other_id = users[0].id, users[1].id
        restaurant_id, dish_id = restaurant.id, dish.id

    tokens = (
        create_access_token(str(owner_id)),
        create_access_token(str(other_id)),
    )
    try:
        yield (
            engine,
            {"Authorization": f"Bearer {tokens[0]}"},
            {"Authorization": f"Bearer {tokens[1]}"},
            address_id,
            restaurant_id,
            dish_id,
        )
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        engine.dispose()


def test_streamable_http_mcp_tools_auth_and_shared_workflow(mcp_environment) -> None:
    engine, owner_headers, other_headers, address_id, restaurant_id, dish_id = (
        mcp_environment
    )

    async def run_workflow() -> None:
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://testserver",
            ) as unauthenticated_http:
                missing = await unauthenticated_http.get("/mcp")
                invalid = await unauthenticated_http.get(
                    "/mcp",
                    headers={"Authorization": "Bearer invalid-token"},
                )
                assert missing.status_code == 401
                assert missing.json()["error"]["code"] == "UNAUTHENTICATED"
                assert invalid.status_code == 401

            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://testserver",
                headers=owner_headers,
            ) as http_client:
                async with Client(
                    streamable_http_client(
                        "http://testserver/mcp",
                        http_client=http_client,
                    )
                ) as client:
                    tools = await client.list_tools()
                    assert {tool.name for tool in tools.tools} == {
                        "search_restaurants",
                        "get_menu",
                        "add_to_cart",
                        "view_cart",
                        "preview_order",
                        "place_order",
                        "track_order",
                        "cancel_order",
                    }
                    assert all(
                        tool.input_schema and tool.output_schema
                        for tool in tools.tools
                    )

                    invalid_input = await client.call_tool(
                        "search_restaurants",
                        {"minimum_rating": 6},
                    )
                    assert invalid_input.is_error is True

                    search = await client.call_tool(
                        "search_restaurants",
                        {"city": "Bengaluru"},
                    )
                    assert search.is_error is False
                    assert search.structured_content["restaurants"][0]["id"] == str(
                        restaurant_id
                    )

                    menu = await client.call_tool(
                        "get_menu",
                        {"restaurant_id": str(restaurant_id)},
                    )
                    assert menu.is_error is False
                    assert menu.structured_content["dishes"][0]["id"] == str(dish_id)

                    added = await client.call_tool(
                        "add_to_cart",
                        {"dish_id": str(dish_id), "quantity": 2},
                    )
                    assert added.is_error is False
                    assert added.structured_content["items"][0]["quantity"] == 2
                    viewed = await client.call_tool("view_cart", {})
                    assert viewed.structured_content["total"] == "270.00"

                    preview = await client.call_tool(
                        "preview_order",
                        {
                            "delivery_address_id": str(address_id),
                            "destination_latitude": 12.9716,
                            "destination_longitude": 77.5946,
                        },
                    )
                    assert preview.is_error is False
                    confirmation_id = preview.structured_content["confirmation_id"]
                    assert UUID(confirmation_id)
                    placed = await client.call_tool(
                        "place_order",
                        {"confirmation_id": confirmation_id},
                    )
                    assert placed.is_error is False
                    order_id = placed.structured_content["id"]
                    assert placed.structured_content["status"] == "placed"

                    with pytest.raises(MCPError) as repeated:
                        await client.call_tool(
                            "place_order",
                            {"confirmation_id": confirmation_id},
                        )
                    assert repeated.value.data["code"] == "ORDER_POLICY_VIOLATION"

                    tracked = await client.call_tool(
                        "track_order",
                        {"order_id": order_id},
                    )
                    assert tracked.structured_content["status"] == "placed"

                    async with httpx2.AsyncClient(
                        transport=httpx2.ASGITransport(app=app),
                        base_url="http://testserver",
                        headers=other_headers,
                    ) as other_http:
                        async with Client(
                            streamable_http_client(
                                "http://testserver/mcp",
                                http_client=other_http,
                            )
                        ) as other_client:
                            with pytest.raises(MCPError) as foreign:
                                await other_client.call_tool(
                                    "track_order",
                                    {"order_id": order_id},
                                )
                            assert foreign.value.data["code"] == "ORDER_NOT_FOUND"
                            with pytest.raises(MCPError) as foreign_cancel:
                                await other_client.call_tool(
                                    "cancel_order",
                                    {"order_id": order_id},
                                )
                            assert (
                                foreign_cancel.value.data["code"]
                                == "ORDER_NOT_FOUND"
                            )

                    cancelled = await client.call_tool(
                        "cancel_order",
                        {"order_id": order_id},
                    )
                    assert cancelled.structured_content["status"] == "cancelled"

                    added_again = await client.call_tool(
                        "add_to_cart",
                        {"dish_id": str(dish_id)},
                    )
                    assert added_again.is_error is False
                    expiring_preview = await client.call_tool(
                        "preview_order",
                        {
                            "delivery_address_id": str(address_id),
                            "destination_latitude": 12.9716,
                            "destination_longitude": 77.5946,
                        },
                    )
                    expiring_confirmation_id = expiring_preview.structured_content[
                        "confirmation_id"
                    ]
                    with Session(engine) as session:
                        confirmation = session.get(
                            Confirmation,
                            UUID(expiring_confirmation_id),
                        )
                        assert confirmation is not None
                        confirmation.expires_at = confirmation.expires_at.replace(
                            year=2000
                        )
                        session.commit()
                    with pytest.raises(MCPError) as expired:
                        await client.call_tool(
                            "place_order",
                            {"confirmation_id": expiring_confirmation_id},
                        )
                    assert expired.value.data["code"] == "ORDER_POLICY_VIOLATION"

    asyncio.run(run_workflow())
