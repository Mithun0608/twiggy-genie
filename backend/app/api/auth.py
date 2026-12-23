import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.config import get_settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from backend.app.models import User, UserProfile
from backend.app.schemas.auth import (
    AccountRead,
    AddressInput,
    AddressRead,
    EvalTokenRequest,
    LoginRequest,
    ProfileInput,
    ProfileRead,
    ProfileUpdate,
    SignupRequest,
    TokenResponse,
)

router = APIRouter(prefix="/api")
bearer_scheme = HTTPBearer(auto_error=False)


def _address_payload(address: AddressInput) -> dict[str, str]:
    return {"id": str(uuid4()), **address.model_dump()}


def _create_profile(profile: ProfileInput) -> UserProfile:
    return UserProfile(
        full_name=profile.full_name,
        phone_number=profile.phone_number,
        default_city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        default_food_budget=profile.default_food_budget,
        saved_addresses=[_address_payload(address) for address in profile.addresses],
    )


def _account_read(user: User) -> AccountRead:
    profile = user.profile
    if profile is None:
        raise RuntimeError("User profile is missing")
    return AccountRead(
        id=user.id,
        email=user.email,
        is_active=user.is_active,
        profile=ProfileRead(
            full_name=profile.full_name,
            phone_number=profile.phone_number,
            diet=profile.diet,
            allergens=profile.allergens,
            default_food_budget=profile.default_food_budget,
            city=profile.default_city,
            addresses=profile.saved_addresses,
        ),
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(payload["sub"])
    except (PyJWTError, KeyError, TypeError, ValueError):
        raise unauthorized from None

    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def _register_user(
    session: Session,
    email: str,
    password: str,
    profile: ProfileInput,
) -> User:
    normalized_email = email.strip().lower()
    existing_user = session.scalar(select(User).where(User.email == normalized_email))
    if existing_user is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(email=normalized_email, password_hash=hash_password(password))
    user.profile = _create_profile(profile)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to create account with the supplied email",
        ) from None
    session.refresh(user)
    return user


@router.post("/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(request: SignupRequest, http_request: Request, session: Session = Depends(get_db)) -> TokenResponse:
    rate_limiter.check(http_request, "signup", get_settings().rate_limit_signup_per_minute)
    user = _register_user(session, str(request.email), request.password, request.profile)
    return TokenResponse(access_token=create_access_token(str(user.id)))


@router.post("/auth/login", response_model=TokenResponse)
def login(request: LoginRequest, http_request: Request, session: Session = Depends(get_db)) -> TokenResponse:
    rate_limiter.check(http_request, "login", get_settings().rate_limit_login_per_minute)
    email = str(request.email).strip().lower()
    user = session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(request.password, user.password_hash) or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(str(user.id)))


@router.post("/eval/token", status_code=status.HTTP_200_OK)
def create_eval_token(request: EvalTokenRequest, http_request: Request, session: Session = Depends(get_db)) -> dict[str, str]:
    rate_limiter.check(http_request, "eval_token", get_settings().rate_limit_eval_token_per_minute)
    profile = ProfileInput(
        diet=request.diet,
        allergens=request.allergens,
        city=request.city,
        default_food_budget=request.budget,
    )
    unique_email = f"eval-{uuid4()}@twiggy-genie.com"
    user = _register_user(
        session,
        unique_email,
        secrets.token_urlsafe(32),
        profile,
    )
    return {"token": create_access_token(str(user.id))}


@router.get("/users/me", response_model=AccountRead)
def read_my_account(user: User = Depends(get_current_user)) -> AccountRead:
    return _account_read(user)


@router.patch("/users/me", response_model=AccountRead)
def update_my_profile(
    changes: ProfileUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AccountRead:
    if user.profile is None:
        user.profile = UserProfile()
    profile = user.profile
    fields: dict[str, object] = {
        "full_name": "full_name",
        "phone_number": "phone_number",
        "diet": "diet",
        "allergens": "allergens",
        "default_food_budget": "default_food_budget",
        "city": "default_city",
    }
    for request_field, model_field in fields.items():
        if request_field in changes.model_fields_set:
            setattr(profile, model_field, getattr(changes, request_field))
    session.commit()
    session.refresh(user)
    return _account_read(user)


@router.get("/users/me/addresses", response_model=list[AddressRead])
def list_my_addresses(user: User = Depends(get_current_user)) -> list[AddressRead]:
    if user.profile is None:
        return []
    return [AddressRead.model_validate(address) for address in user.profile.saved_addresses]


@router.post(
    "/users/me/addresses",
    response_model=AddressRead,
    status_code=status.HTTP_201_CREATED,
)
def add_my_address(
    address: AddressInput,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AddressRead:
    if user.profile is None:
        user.profile = UserProfile()
    if len(user.profile.saved_addresses) >= 50:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Address limit reached")
    new_address = _address_payload(address)
    user.profile.saved_addresses = [*user.profile.saved_addresses, new_address]
    session.commit()
    return AddressRead.model_validate(new_address)


@router.put("/users/me/addresses/{address_id}", response_model=AddressRead)
def update_my_address(
    address_id: UUID,
    address: AddressInput,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AddressRead:
    current_addresses = user.profile.saved_addresses if user.profile is not None else []
    for index, current in enumerate(current_addresses):
        if current.get("id") == str(address_id):
            updated = {"id": str(address_id), **address.model_dump()}
            current_addresses[index] = updated
            user.profile.saved_addresses = list(current_addresses)
            session.commit()
            return AddressRead.model_validate(updated)
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found")


@router.delete("/users/me/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_address(
    address_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    current_addresses = user.profile.saved_addresses if user.profile is not None else []
    remaining = [address for address in current_addresses if address.get("id") != str(address_id)]
    if len(remaining) == len(current_addresses):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Address not found")
    user.profile.saved_addresses = remaining
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
