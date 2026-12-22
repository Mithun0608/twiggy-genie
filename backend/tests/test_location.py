from collections.abc import Generator
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.api import location as location_api
from backend.app.core.database import get_db
from backend.app.main import app
from backend.app.models import Base
from backend.app.services.location import readable_address


@pytest.fixture
def location_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setenv("JWT_SECRET_KEY", "test-location-signing-key-123456")
    from backend.app.core.config import get_settings
    get_settings.cache_clear()

    def database() -> Generator[Session, None, None]:
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = database
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def _token(client: TestClient, email: str) -> str:
    response = client.post("/api/auth/signup", json={
        "email": email, "password": "valid-password-123",
        "profile": {"diet": "veg", "allergens": [], "default_food_budget": 500, "city": "Bengaluru"},
    })
    assert response.status_code == 201
    return response.json()["access_token"]


def test_detect_location_validates_saves_and_is_user_specific(location_client: TestClient) -> None:
    first = _token(location_client, f"{uuid4()}@example.com")
    second = _token(location_client, f"{uuid4()}@example.com")
    response = location_client.post("/api/location/detect", headers={"Authorization": f"Bearer {first}"},
                                    json={"latitude": 43.65, "longitude": -79.38, "accuracy_m": 15})
    assert response.status_code == 200
    current = location_client.get("/api/location/current", headers={"Authorization": f"Bearer {first}"}).json()["location"]
    assert float(current["latitude"]) == pytest.approx(43.65)
    assert location_client.get("/api/location/current", headers={"Authorization": f"Bearer {second}"}).json()["location"] is None
    invalid = location_client.post("/api/location/detect", headers={"Authorization": f"Bearer {first}"},
                                   json={"latitude": 91, "longitude": 0})
    assert invalid.status_code == 422


def test_reverse_geocode_success_and_failure_keeps_coordinates(location_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token(location_client, f"{uuid4()}@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    location_client.post("/api/location/detect", headers=headers, json={"latitude": 43.65, "longitude": -79.38})

    async def success(_lat: Decimal, _lon: Decimal):
        return {"label": "Downtown, Toronto, Ontario, M5V", "area": "Downtown", "city": "Toronto", "state": "Ontario", "postal_code": "M5V"}

    monkeypatch.setattr(location_api, "reverse_geocode", success)
    result = location_client.post("/api/location/reverse-geocode", headers=headers,
                                  json={"latitude": 43.65, "longitude": -79.38}).json()
    assert result["found"] is True
    assert result["location"]["city"] == "Toronto"

    async def failure(_lat: Decimal, _lon: Decimal):
        return None

    monkeypatch.setattr(location_api, "reverse_geocode", failure)
    result = location_client.post("/api/location/reverse-geocode", headers=headers,
                                  json={"latitude": 43.65, "longitude": -79.38}).json()
    assert result["found"] is False
    assert result["location"]["latitude"] == "43.650000"


def test_reverse_geocoder_does_not_invent_missing_addresses() -> None:
    assert readable_address({"address": {}}) is None
    address = readable_address({"address": {"neighbourhood": "Old Town", "city": "Toronto"}})
    assert address and address["label"] == "Old Town, Toronto"


def test_manual_address_lookup_saves_selected_location(location_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    token = _token(location_client, f"{uuid4()}@example.com")
    async def lookup(_address: str):
        return {"latitude": Decimal("43.65"), "longitude": Decimal("-79.38"),
                "address": {"label": "Toronto, Ontario", "city": "Toronto", "state": "Ontario", "postal_code": None}}
    monkeypatch.setattr(location_api, "forward_geocode", lookup)
    result = location_client.post("/api/location/lookup", headers={"Authorization": f"Bearer {token}"},
                                  json={"address": "Downtown Toronto"})
    assert result.status_code == 200
    assert result.json()["location"]["city"] == "Toronto"
    assert float(result.json()["location"]["longitude"]) == pytest.approx(-79.38)
