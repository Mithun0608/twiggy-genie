from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

DietPreference = Literal["veg", "nonveg", "jain", "eggetarian"]


class AddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=60)
    recipient_name: str = Field(min_length=1, max_length=160)
    line1: str = Field(min_length=1, max_length=250)
    line2: str | None = Field(default=None, max_length=250)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(min_length=1, max_length=20)
    country: str = Field(default="India", min_length=1, max_length=100)
    phone_number: str | None = Field(default=None, max_length=32)


class AddressRead(AddressInput):
    id: UUID


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str | None = Field(default=None, max_length=160)
    phone_number: str | None = Field(default=None, max_length=32)
    diet: DietPreference = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=50)
    default_food_budget: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    addresses: list[AddressInput] = Field(default_factory=list, max_length=50)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str]) -> list[str]:
        normalized = [allergen.strip().lower() for allergen in allergens]
        if any(not allergen or len(allergen) > 60 for allergen in normalized):
            raise ValueError("allergens must be non-empty strings of at most 60 characters")
        return list(dict.fromkeys(normalized))


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str | None = Field(default=None, max_length=160)
    phone_number: str | None = Field(default=None, max_length=32)
    diet: DietPreference = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=50)
    default_food_budget: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000)
    city: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str]) -> list[str]:
        normalized = [allergen.strip().lower() for allergen in allergens]
        if any(not allergen or len(allergen) > 60 for allergen in normalized):
            raise ValueError("allergens must be non-empty strings of at most 60 characters")
        return list(dict.fromkeys(normalized))


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=8, max_length=128)
    profile: ProfileInput = Field(default_factory=ProfileInput)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=320)
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    diet: DietPreference
    allergens: list[str] = Field(default_factory=list, max_length=50)
    city: str = Field(min_length=1, max_length=100)
    budget: Decimal = Field(ge=0, le=1_000_000)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, allergens: list[str]) -> list[str]:
        normalized = [allergen.strip().lower() for allergen in allergens]
        if any(not allergen or len(allergen) > 60 for allergen in normalized):
            raise ValueError("allergens must be non-empty strings of at most 60 characters")
        return list(dict.fromkeys(normalized))


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    full_name: str | None
    phone_number: str | None
    diet: DietPreference
    allergens: list[str]
    default_food_budget: Decimal
    city: str | None
    addresses: list[AddressRead]


class AccountRead(BaseModel):
    id: UUID
    email: EmailStr
    is_active: bool
    profile: ProfileRead


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
