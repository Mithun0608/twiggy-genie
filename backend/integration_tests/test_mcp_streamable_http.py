"""Live TCP integration coverage for the MCP Streamable HTTP endpoint.

Run directly with ``python -m pytest -q -s
backend/integration_tests/test_mcp_streamable_http.py``. The fixture launches
the real Uvicorn application against a temporary SQLite file and synthetic
accounts only. A real MCP Client SDK performs every MCP handshake and tool call.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone, time
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time as monotonic_time
from typing import Any
from uuid import UUID, uuid4
from urllib.request import urlopen

import httpx2
import jwt
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from backend.app.models import Base, Cart, Dish, Order, Restaurant, User, UserProfile


class RunningServer:
    def __init__(self, port: int, log_path: Path):
        import uvicorn

        self.port = port
        self.log_handle = log_path.open("w", encoding="utf-8")
        self.server = uvicorn.Server(
            uvicorn.Config(
                "backend.app.main:app",
                host="127.0.0.1",
                port=port,
                log_level="critical",
                access_log=False,
                log_config=None,
            )
        )
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.wait_until_ready()

    def _run(self) -> None:
        from contextlib import redirect_stderr, redirect_stdout

        with redirect_stdout(self.log_handle), redirect_stderr(self.log_handle):
            self.server.run()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def wait_until_ready(self) -> None:
        deadline = monotonic_time.monotonic() + 15
        while monotonic_time.monotonic() < deadline:
            if not self.thread.is_alive():
                raise RuntimeError("Uvicorn exited before readiness")
            try:
                with urlopen(f"{self.base_url}/health/live", timeout=0.5) as response:
                    if response.status == 200:
                        return
            except Exception:
                monotonic_time.sleep(0.05)
        raise RuntimeError("Uvicorn did not become ready")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=15)
        self.log_handle.close()
        if self.thread.is_alive():
            raise RuntimeError("Uvicorn did not shut down gracefully")


class SyntheticEnvironment(dict[str, Any]):
    def __repr__(self) -> str:
        return "SyntheticEnvironment(<credentials redacted>)"


def _free_loopback_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def mcp_live_environment(tmp_path, monkeypatch):
    jwt_key = secrets.token_urlsafe(48)
    database_path = tmp_path / "mcp-streamable-http.sqlite3"
    database_url = f"sqlite+pysqlite:///{database_path}"
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(engine)

    owner_id, other_id = uuid4(), uuid4()
    owner_address_id = uuid4()
    near_id, distant_id = uuid4(), uuid4()
    dish_ids = {name: uuid4() for name in ("safe", "peanut", "not_jain", "fish", "high")}
    with Session(engine) as session:
        near = Restaurant(
            id=near_id,
            source_type="synthetic",
            source_dataset="stage5-mcp-live",
            source_id="near-kitchen",
            name="Synthetic Near Kitchen",
            city="Bengaluru",
            address="1 Synthetic Road",
            cuisine="Indian",
            rating=Decimal("4.7"),
            opening_time=time(0, 0),
            closing_time=time(23, 59),
            is_open=True,
            description="Synthetic integration restaurant.",
            latitude=Decimal("12.9716"),
            longitude=Decimal("77.5946"),
            delivery_min_minutes=20,
            delivery_max_minutes=40,
            delivery_fee=Decimal("30.00"),
            minimum_order=Decimal("0.00"),
            delivery_radius_km=Decimal("10.00"),
            delivery_available=True,
        )
        distant = Restaurant(
            id=distant_id,
            source_type="synthetic",
            source_dataset="stage5-mcp-live",
            source_id="distant-kitchen",
            name="Synthetic Distant Kitchen",
            city="Bengaluru",
            address="2 Synthetic Road",
            cuisine="Indian",
            rating=Decimal("4.5"),
            opening_time=time(0, 0),
            closing_time=time(23, 59),
            is_open=True,
            description="Synthetic distant restaurant.",
            latitude=Decimal("13.6000"),
            longitude=Decimal("77.5946"),
            delivery_min_minutes=20,
            delivery_max_minutes=40,
            delivery_fee=Decimal("30.00"),
            minimum_order=Decimal("0.00"),
            delivery_radius_km=Decimal("2.00"),
            delivery_available=True,
        )
        dishes = [
            Dish(
                id=dish_ids["safe"], restaurant=near, source_type="synthetic",
                source_dataset="stage5-mcp-live", source_id="safe-veg-bowl",
                name="Synthetic Vegetarian Bowl", portion_size="regular",
                price=Decimal("120.00"), cuisine="Indian",
                dietary_classification="vegetarian", jain_friendly=True,
                egg_classification="egg_free", spice_level="mild", allergens=[],
                allergen_information_complete=True, preparation_time_minutes=20,
                description="Synthetic safe vegetarian item.", is_available=True,
            ),
            Dish(
                id=dish_ids["peanut"], restaurant=near, source_type="synthetic",
                source_dataset="stage5-mcp-live", source_id="peanut-bowl",
                name="Synthetic Peanut Bowl", portion_size="regular",
                price=Decimal("80.00"), cuisine="Indian",
                dietary_classification="vegetarian", jain_friendly=True,
                egg_classification="egg_free", spice_level="mild", allergens=["peanut"],
                allergen_information_complete=True, preparation_time_minutes=20,
                description="Synthetic peanut-containing item.", is_available=True,
            ),
            Dish(
                id=dish_ids["not_jain"], restaurant=near, source_type="synthetic",
                source_dataset="stage5-mcp-live", source_id="ordinary-veg",
                name="Synthetic Ordinary Vegetable Curry", portion_size="regular",
                price=Decimal("150.00"), cuisine="Indian",
                dietary_classification="vegetarian", jain_friendly=False,
                egg_classification="egg_free", spice_level="medium", allergens=["milk"],
                allergen_information_complete=True, preparation_time_minutes=20,
                description="Synthetic milk-containing item.", is_available=True,
            ),
            Dish(
                id=dish_ids["fish"], restaurant=near, source_type="synthetic",
                source_dataset="stage5-mcp-live", source_id="fish-curry",
                name="Synthetic Fish Curry", portion_size="regular",
                price=Decimal("240.00"), cuisine="Indian",
                dietary_classification="non_vegetarian", jain_friendly=False,
                egg_classification="contains_egg", spice_level="medium", allergens=["fish"],
                allergen_information_complete=True, preparation_time_minutes=25,
                description="Synthetic fish item.", is_available=True,
            ),
            Dish(
                id=dish_ids["high"], restaurant=near, source_type="synthetic",
                source_dataset="stage5-mcp-live", source_id="high-value-bowl",
                name="Synthetic High Value Bowl", portion_size="regular",
                price=Decimal("1100.00"), cuisine="Indian",
                dietary_classification="vegetarian", jain_friendly=True,
                egg_classification="egg_free", spice_level="mild", allergens=[],
                allergen_information_complete=True, preparation_time_minutes=20,
                description="Synthetic high-value item.", is_available=True,
            ),
        ]
        address = {
            "id": str(owner_address_id), "label": "Synthetic Home",
            "recipient_name": "Synthetic Test User", "line1": "1 Test Road",
            "line2": None, "city": "Bengaluru", "state": "Karnataka",
            "postal_code": "560001", "country": "India", "phone_number": None,
        }
        owner = User(
            id=owner_id, email="mcp-owner@synthetic.invalid",
            password_hash="synthetic-only-unused-hash",
            profile=UserProfile(
                full_name="Synthetic Owner", default_city="Bengaluru", diet="veg",
                allergens=["peanut"], default_food_budget=Decimal("5000.00"),
                saved_addresses=[address], current_latitude=Decimal("12.9716"),
                current_longitude=Decimal("77.5946"),
            ),
        )
        other = User(
            id=other_id, email="mcp-other@synthetic.invalid",
            password_hash="synthetic-only-unused-hash",
            profile=UserProfile(
                full_name="Synthetic Other", default_city="Bengaluru", diet="nonveg",
                allergens=[], default_food_budget=Decimal("5000.00"), saved_addresses=[],
            ),
        )
        session.add_all([near, distant, *dishes, owner, other])
        session.commit()

    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_key)
    monkeypatch.setenv("ENVIRONMENT", "integration")
    owner_token = jwt.encode(
        {"sub": str(owner_id), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        jwt_key,
        algorithm="HS256",
    )
    other_token = jwt.encode(
        {"sub": str(other_id), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        jwt_key,
        algorithm="HS256",
    )
    expired_token = jwt.encode(
        {"sub": str(owner_id), "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        jwt_key,
        algorithm="HS256",
    )
    state: dict[str, Any] = SyntheticEnvironment({
        "engine": engine,
        "jwt_key": jwt_key,
        "database_url": database_url,
        "owner_token": owner_token,
        "other_token": other_token,
        "expired_token": expired_token,
        "owner_id": owner_id,
        "other_id": other_id,
        "address_id": owner_address_id,
        "near_id": near_id,
        "distant_id": distant_id,
        "dish_ids": dish_ids,
    })
    yield state
    engine.dispose()


@asynccontextmanager
async def _mcp_client(base_url: str, token: str, events: dict[str, list[Any]] | None = None):
    async def on_request(request):
        if request.url.path == "/mcp":
            if events is not None:
                events["methods"].append(request.method)
                sid = request.headers.get("mcp-session-id")
                if sid:
                    events["session_ids"].append(sid)
                if request.method == "POST":
                    try:
                        body = json.loads(request.content)
                        if body.get("method") == "initialize":
                            events["initialize_requests"].append(body)
                        if body.get("method") == "tools/call":
                            events.setdefault("tool_calls", []).append(
                                body.get("params", {}).get("name")
                            )
                    except Exception:
                        pass

    async def on_response(response):
        if response.request.url.path == "/mcp" and events is not None:
            sid = response.headers.get("mcp-session-id")
            if sid:
                events["session_ids"].append(sid)

    async with httpx2.AsyncClient(
        base_url=base_url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
        event_hooks={"request": [on_request], "response": [on_response]},
    ) as http_client:
        async with Client(
            streamable_http_client(base_url + "/mcp", http_client=http_client),
            mode="legacy",
        ) as client:
            yield client, http_client


def _start_server(tmp_path: Path) -> RunningServer:
    return RunningServer(_free_loopback_port(), tmp_path / f"server-{uuid4().hex}.log")


def test_live_mcp_streamable_http_auth_tools_safety_and_restart(mcp_live_environment, tmp_path):
    state = mcp_live_environment
    server = _start_server(tmp_path)
    events: dict[str, list[Any]] = {"methods": [], "session_ids": [], "initialize_requests": []}
    concurrent_events: dict[str, list[Any]] = {
        "methods": [], "session_ids": [], "initialize_requests": []
    }
    owner_token = state["owner_token"]
    other_token = state["other_token"]
    expired_token = state["expired_token"]
    try:
        async def run() -> tuple[str, dict[str, Any]]:
            async with httpx2.AsyncClient(base_url=server.base_url, timeout=5) as anonymous:
                missing = await anonymous.get("/mcp")
                invalid = await anonymous.get("/mcp", headers={"Authorization": "Bearer invalid-token"})
                expired = await anonymous.get("/mcp", headers={"Authorization": f"Bearer {expired_token}"})
                assert missing.status_code == invalid.status_code == expired.status_code == 401
                malformed = await anonymous.post(
                    "/mcp",
                    headers={"Authorization": f"Bearer {owner_token}", "Content-Type": "application/json"},
                    content=b"{",
                )
                assert malformed.status_code < 500
                assert "Traceback" not in malformed.text

            async with _mcp_client(server.base_url, owner_token, events) as (client, http_client):
                listing = await client.list_tools()
                expected = {
                    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
                    "preview_order", "place_order", "track_order", "cancel_order",
                }
                tools = {tool.name: tool for tool in listing.tools}
                assert set(tools) == expected
                assert all(tool.input_schema and tool.output_schema for tool in tools.values())
                assert "restaurant_id" in tools["get_menu"].input_schema.get("required", [])
                assert "dish_id" in tools["add_to_cart"].input_schema.get("required", [])
                assert "confirmation_id" in tools["place_order"].input_schema.get("required", [])
                init = client._session._initialize_result
                assert init is not None
                assert init.protocol_version
                assert init.capabilities.tools is not None
                assert init.server_info.name == "Twiggy Genie"

                unknown_failed = False
                try:
                    unknown_result = await client.call_tool("unknown_synthetic_tool", {})
                    unknown_failed = unknown_result.is_error
                except MCPError:
                    unknown_failed = True
                assert unknown_failed
                invalid_input = await client.call_tool("search_restaurants", {"minimum_rating": 6})
                assert invalid_input.is_error
                invalid_confirmation = await client.call_tool(
                    "place_order", {"confirmation_id": "not-a-uuid"}
                )
                assert invalid_confirmation.is_error

                searched = await client.call_tool(
                    "search_restaurants",
                    {
                        "city": "Bengaluru", "dietary_classification": "vegetarian",
                        "maximum_dish_price": 300, "maximum_delivery_eta_minutes": 45,
                        "destination_latitude": 12.9716, "destination_longitude": 77.5946,
                    },
                )
                assert not searched.is_error
                restaurant_ids = {item["id"] for item in searched.structured_content["restaurants"]}
                assert str(state["near_id"]) in restaurant_ids
                assert str(state["distant_id"]) not in restaurant_ids

                menu = await client.call_tool("get_menu", {"restaurant_id": str(state["near_id"])})
                assert not menu.is_error
                assert {item["id"] for item in menu.structured_content["dishes"]} >= {
                    str(value) for value in state["dish_ids"].values()
                }
                added = await client.call_tool("add_to_cart", {"dish_id": str(state["dish_ids"]["safe"]), "quantity": 1})
                assert not added.is_error
                owner_cart = await client.call_tool("view_cart", {})
                assert len(owner_cart.structured_content["items"]) == 1
                assert owner_cart.structured_content["items"][0]["dish"]["id"] == str(state["dish_ids"]["safe"])

                # The same live MCP session, with a second test identity, sees only that user's cart.
                http_client.headers["Authorization"] = f"Bearer {other_token}"
                other_add = await client.call_tool("add_to_cart", {"dish_id": str(state["dish_ids"]["fish"]), "quantity": 1})
                assert not other_add.is_error
                other_cart = await client.call_tool("view_cart", {})
                assert {item["dish"]["id"] for item in other_cart.structured_content["items"]} == {str(state["dish_ids"]["fish"])}
                http_client.headers["Authorization"] = f"Bearer {owner_token}"
                owner_cart_again = await client.call_tool("view_cart", {})
                assert {item["dish"]["id"] for item in owner_cart_again.structured_content["items"]} == {str(state["dish_ids"]["safe"])}

                # Dietary and allergen checks are enforced by cart/order services.
                peanut_rejected = False
                try:
                    await client.call_tool("add_to_cart", {"dish_id": str(state["dish_ids"]["peanut"])})
                except MCPError as error:
                    peanut_rejected = error.data.get("code") == "CART_POLICY_VIOLATION"
                assert peanut_rejected
                with Session(state["engine"]) as session:
                    owner = session.get(User, state["owner_id"])
                    assert owner is not None and owner.profile is not None
                    owner.profile.diet = "jain"
                    owner.profile.allergens = ["milk"]
                    session.commit()
                jain_rejected = False
                try:
                    await client.call_tool("add_to_cart", {"dish_id": str(state["dish_ids"]["not_jain"])})
                except MCPError as error:
                    jain_rejected = error.data.get("code") == "CART_POLICY_VIOLATION"
                assert jain_rejected
                with Session(state["engine"]) as session:
                    owner = session.get(User, state["owner_id"])
                    assert owner is not None and owner.profile is not None
                    owner.profile.diet = "veg"
                    owner.profile.allergens = ["peanut"]
                    session.commit()

                missing_confirmation_rejected = False
                try:
                    await client.call_tool("place_order", {"confirmation_id": str(uuid4())})
                except MCPError as error:
                    missing_confirmation_rejected = error.data.get("code") == "CONFIRMATION_NOT_FOUND"
                assert missing_confirmation_rejected

                preview = await client.call_tool(
                    "preview_order",
                    {
                        "delivery_address_id": str(state["address_id"]),
                        "destination_latitude": 12.9716, "destination_longitude": 77.5946,
                    },
                )
                assert not preview.is_error
                confirmation_id = preview.structured_content["confirmation_id"]
                placed = await client.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert not placed.is_error and placed.structured_content["status"] == "placed"
                order_id = placed.structured_content["id"]
                consumed_confirmation_rejected = False
                try:
                    await client.call_tool("place_order", {"confirmation_id": confirmation_id})
                except MCPError as error:
                    consumed_confirmation_rejected = error.data.get("code") == "ORDER_POLICY_VIOLATION"
                assert consumed_confirmation_rejected
                tracked = await client.call_tool("track_order", {"order_id": order_id})
                assert tracked.structured_content["status"] == "placed"

                http_client.headers["Authorization"] = f"Bearer {other_token}"
                foreign_track_rejected = foreign_cancel_rejected = False
                for tool_name in ("track_order", "cancel_order"):
                    try:
                        await client.call_tool(tool_name, {"order_id": order_id})
                    except MCPError as error:
                        if tool_name == "track_order":
                            foreign_track_rejected = error.data.get("code") == "ORDER_NOT_FOUND"
                        else:
                            foreign_cancel_rejected = error.data.get("code") == "ORDER_NOT_FOUND"
                assert foreign_track_rejected and foreign_cancel_rejected
                http_client.headers["Authorization"] = f"Bearer {owner_token}"
                cancelled = await client.call_tool("cancel_order", {"order_id": order_id})
                assert cancelled.structured_content["status"] == "cancelled"

                # Value above ₹2,000 requires explicit approval.
                high_added = await client.call_tool("add_to_cart", {"dish_id": str(state["dish_ids"]["high"]), "quantity": 2})
                assert not high_added.is_error and Decimal(high_added.structured_content["total"]) > Decimal("2000")
                high_preview = await client.call_tool(
                    "preview_order",
                    {
                        "delivery_address_id": str(state["address_id"]),
                        "destination_latitude": 12.9716, "destination_longitude": 77.5946,
                    },
                )
                assert high_preview.structured_content["requires_budget_approval"] is True
                high_confirmation = high_preview.structured_content["confirmation_id"]
                no_approval_rejected = False
                try:
                    await client.call_tool("place_order", {"confirmation_id": high_confirmation})
                except MCPError as error:
                    no_approval_rejected = error.data.get("code") == "ORDER_POLICY_VIOLATION"
                assert no_approval_rejected
                high_placed = await client.call_tool(
                    "place_order", {"confirmation_id": high_confirmation, "budget_approved": True}
                )
                assert high_placed.structured_content["status"] == "placed"

                # Two independent live MCP clients race one single-use confirmation.
                concurrent_added = await client.call_tool(
                    "add_to_cart", {"dish_id": str(state["dish_ids"]["safe"]), "quantity": 1}
                )
                assert not concurrent_added.is_error
                concurrent_preview = await client.call_tool(
                    "preview_order",
                    {
                        "delivery_address_id": str(state["address_id"]),
                        "destination_latitude": 12.9716, "destination_longitude": 77.5946,
                    },
                )
                concurrent_confirmation = concurrent_preview.structured_content["confirmation_id"]
                async with _mcp_client(server.base_url, owner_token, concurrent_events) as (second_client, _):
                    duplicate_results = await asyncio.gather(
                        client.call_tool("place_order", {"confirmation_id": concurrent_confirmation}),
                        second_client.call_tool("place_order", {"confirmation_id": concurrent_confirmation}),
                        return_exceptions=True,
                    )
                placed_count = sum(
                    not isinstance(result, BaseException)
                    and not getattr(result, "is_error", True)
                    and result.structured_content.get("status") == "placed"
                    for result in duplicate_results
                )
                assert placed_count == 1
                assert len(duplicate_results) == 2

            assert events["session_ids"]
            assert len(set(events["session_ids"])) == 1
            assert "DELETE" in events["methods"]
            assert events["initialize_requests"]
            protocol_version = events["initialize_requests"][0]["params"]["protocolVersion"]
            assert protocol_version == init.protocol_version
            return protocol_version, tools

        protocol_version, tools = asyncio.run(run())

        # A closed MCP session is not reusable. A fresh SDK session reconnects after restart.
        old_session_id = events["session_ids"][0]
        with httpx2.Client(base_url=server.base_url, timeout=3) as raw:
            ended = raw.get(
                "/mcp",
                headers={"Authorization": f"Bearer {owner_token}", "Mcp-Session-Id": old_session_id},
            )
            assert ended.status_code in {400, 404}
        server.stop()
        restarted = _start_server(tmp_path)
        try:
            async def reconnect():
                async with _mcp_client(restarted.base_url, owner_token) as (client, _):
                    listing = await client.list_tools()
                    assert len(listing.tools) == 8
            asyncio.run(reconnect())
        finally:
            restarted.stop()

        with Session(state["engine"]) as session:
            assert session.scalar(select(func.count(Order.id)).where(Order.user_id == state["owner_id"])) == 3
        assert (
            events.get("tool_calls", []).count("place_order")
            + concurrent_events.get("tool_calls", []).count("place_order")
            == 8
        )
        print(f"LIVE_MCP_PROTOCOL={protocol_version}; LIVE_MCP_TOOLS={len(tools)}; LIVE_MCP_SERVER_RESTART=passed")
    finally:
        server.stop()
        for log_path in tmp_path.glob("server-*.log"):
            log_text = log_path.read_text(encoding="utf-8")
            assert owner_token not in log_text
            assert state["other_token"] not in log_text
            assert state["expired_token"] not in log_text
            assert state["database_url"] not in log_text
