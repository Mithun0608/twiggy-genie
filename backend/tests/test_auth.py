from collections.abc import Generator, Iterator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import verify_password
from backend.app.main import app
from backend.app.models import Base, User, UserProfile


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


@pytest.fixture
def client(db_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-signing-key-with-sufficient-length")
    get_settings.cache_clear()

    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
        get_settings.cache_clear()


def _signup(client: TestClient, email: str) -> tuple[str, dict[str, object]]:
    response = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "valid-password-123",
            "profile": {
                "diet": "veg",
                "allergens": [" peanuts ", "peanuts"],
                "default_food_budget": 500,
                "city": "Bengaluru",
            },
        },
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def test_signup_login_and_profile_never_expose_password_hash(
    client: TestClient, db_engine: Engine
) -> None:
    response = client.post(
        "/api/auth/signup",
        json={
            "email": " Person@Example.com ",
            "password": "valid-password-123",
            "profile": {
                "diet": "eggetarian",
                "allergens": ["egg"],
                "default_food_budget": 700,
                "city": "Bengaluru",
            },
        },
    )

    assert response.status_code == 201
    token = response.json()["access_token"]
    profile_response = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert profile_response.status_code == 200
    account = profile_response.json()
    assert account["email"] == "person@example.com"
    assert account["profile"]["diet"] == "eggetarian"
    assert account["profile"]["allergens"] == ["egg"]
    assert account["profile"]["city"] == "Bengaluru"
    assert "password_hash" not in account
    assert "password" not in account

    login = client.post(
        "/api/auth/login",
        json={"email": "PERSON@example.com", "password": "valid-password-123"},
    )
    assert login.status_code == 200
    assert client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    ).status_code == 200
    assert client.post(
        "/api/auth/login",
        json={"email": "person@example.com", "password": "wrong-password"},
    ).status_code == 401

    with Session(db_engine) as session:
        user = session.scalar(select(User).where(User.email == "person@example.com"))
        assert user is not None
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password("valid-password-123", user.password_hash)
        assert not verify_password("wrong-password", user.password_hash)
        assert not verify_password("any-password", "not-an-argon2-hash")


def test_profiles_and_addresses_are_isolated_by_authenticated_user(client: TestClient) -> None:
    _, first_headers = _signup(client, "first@example.com")
    _, second_headers = _signup(client, "second@example.com")

    first_address = client.post(
        "/api/users/me/addresses",
        headers=first_headers,
        json={
            "label": "Home",
            "recipient_name": "First User",
            "line1": "1 Sample Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
        },
    )
    assert first_address.status_code == 201
    address_id = first_address.json()["id"]

    assert client.get("/api/users/me/addresses", headers=second_headers).json() == []
    assert client.put(
        f"/api/users/me/addresses/{address_id}",
        headers=second_headers,
        json={
            "label": "Stolen",
            "recipient_name": "Other User",
            "line1": "2 Sample Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560002",
        },
    ).status_code == 404
    assert client.delete(
        f"/api/users/me/addresses/{address_id}", headers=second_headers
    ).status_code == 404

    owner_update = client.put(
        f"/api/users/me/addresses/{address_id}",
        headers=first_headers,
        json={
            "label": "Office",
            "recipient_name": "First User",
            "line1": "3 Sample Road",
            "city": "Mysuru",
            "state": "Karnataka",
            "postal_code": "570001",
        },
    )
    assert owner_update.status_code == 200
    assert owner_update.json()["city"] == "Mysuru"

    patched = client.patch(
        "/api/users/me",
        headers=first_headers,
        json={"diet": "jain", "allergens": ["tree nuts"], "default_food_budget": 900},
    )
    assert patched.status_code == 200
    assert patched.json()["profile"]["diet"] == "jain"
    assert patched.json()["profile"]["allergens"] == ["tree nuts"]
    second_profile = client.get("/api/users/me", headers=second_headers).json()["profile"]
    assert second_profile["diet"] == "veg"
    assert second_profile["allergens"] == ["peanuts"]

    assert client.delete(
        f"/api/users/me/addresses/{address_id}", headers=first_headers
    ).status_code == 204
    assert client.get("/api/users/me/addresses", headers=first_headers).json() == []


def test_profile_identity_cannot_be_selected_by_request_data(client: TestClient) -> None:
    _, first_headers = _signup(client, "identity-first@example.com")
    _, second_headers = _signup(client, "identity-second@example.com")
    first_before = client.get("/api/users/me", headers=first_headers).json()
    second_before = client.get("/api/users/me", headers=second_headers).json()

    # /me resolves identity exclusively from the bearer token, even if a caller
    # tries to supply another user's ID as a query parameter.
    response = client.get(
        f"/api/users/me?user_id={second_before['id']}", headers=first_headers
    )
    assert response.status_code == 200
    assert response.json()["id"] == first_before["id"]
    assert response.json()["email"] == "identity-first@example.com"

    # Profile updates reject identity fields instead of allowing reassignment.
    spoofed_update = client.patch(
        "/api/users/me",
        headers=first_headers,
        json={"user_id": second_before["id"], "diet": "nonveg"},
    )
    assert spoofed_update.status_code == 422
    assert client.get("/api/users/me", headers=second_headers).json() == second_before


def test_eval_token_creates_fresh_user_and_persists_profile(
    client: TestClient, db_engine: Engine
) -> None:
    payload = {
        "diet": "veg",
        "allergens": ["peanuts"],
        "city": "Bengaluru",
        "budget": 500,
    }

    first = client.post("/api/eval/token", json=payload)
    second = client.post("/api/eval/token", json=payload)

    assert first.status_code == second.status_code == 200
    assert list(first.json()) == ["token"]
    assert first.json()["token"] != second.json()["token"]
    first_profile = client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {first.json()['token']}"}
    ).json()["profile"]
    assert first_profile["diet"] == "veg"
    assert first_profile["allergens"] == ["peanuts"]
    assert first_profile["city"] == "Bengaluru"
    assert float(first_profile["default_food_budget"]) == 500

    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 2
        profiles = list(session.scalars(select(UserProfile)))
        assert len(profiles) == 2
        assert all(profile.default_city == "Bengaluru" for profile in profiles)


@pytest.mark.parametrize("diet", ["veg", "nonveg", "jain", "eggetarian"])
def test_eval_token_accepts_supported_diet_values(client: TestClient, diet: str) -> None:
    response = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert response.status_code == 200
    assert client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {response.json()['token']}"}
    ).json()["profile"]["diet"] == diet


@pytest.mark.parametrize(
    "payload",
    [
        {"diet": "unknown", "allergens": [], "city": "Bengaluru", "budget": 500},
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": -1},
        {"diet": "veg", "allergens": [], "city": "", "budget": 500},
        {"diet": "veg", "allergens": ["  "], "city": "Bengaluru", "budget": 500},
    ],
)
def test_eval_token_rejects_invalid_input_without_creating_user(
    client: TestClient, db_engine: Engine, payload: dict[str, object]
) -> None:
    response = client.post("/api/eval/token", json=payload)
    assert response.status_code == 422
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_profile_requires_valid_bearer_token(client: TestClient) -> None:
    assert client.get("/api/users/me").status_code == 401
    assert client.get(
        "/api/users/me", headers={"Authorization": "Bearer invalid-token"}
    ).status_code == 401
