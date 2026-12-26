import json
from datetime import time
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SourceType = Literal["official", "synthetic"]
DietaryClassification = Literal["vegetarian", "eggetarian", "non_vegetarian"]
EggClassification = Literal["egg_free", "contains_egg"]
SpiceLevel = Literal["mild", "medium", "hot"]


class ImportRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_type: SourceType | None = None
    source_dataset: str | None = Field(default=None, min_length=1, max_length=120)
    source_id: str = Field(min_length=1, max_length=120)


class RestaurantImportRecord(ImportRecord):
    name: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=500)
    cuisine: str = Field(min_length=1, max_length=100)
    image_url: str | None = Field(default=None, max_length=1000)
    rating: Decimal = Field(ge=0, le=5)
    opening_time: time
    closing_time: time
    is_open: bool
    description: str = Field(min_length=1, max_length=1000)
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)
    delivery_min_minutes: int = Field(gt=0)
    delivery_max_minutes: int = Field(gt=0)
    delivery_fee: Decimal = Field(ge=0)
    minimum_order: Decimal = Field(ge=0)
    delivery_radius_km: Decimal = Field(gt=0)
    delivery_available: bool

    @model_validator(mode="after")
    def validate_delivery_window(self) -> "RestaurantImportRecord":
        if self.delivery_max_minutes < self.delivery_min_minutes:
            raise ValueError("delivery_max_minutes must not be less than delivery_min_minutes")
        return self


class DishImportRecord(ImportRecord):
    restaurant_source_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    portion_size: str = Field(default="regular", min_length=1, max_length=32)
    price: Decimal = Field(ge=0)
    cuisine: str = Field(min_length=1, max_length=100)
    image_url: str | None = Field(default=None, max_length=1000)
    dietary_classification: DietaryClassification
    jain_friendly: bool
    egg_classification: EggClassification
    spice_level: SpiceLevel
    allergens: list[str] = Field(default_factory=list)
    allergen_information_complete: bool = Field(default=False, exclude=True)
    preparation_time_minutes: int = Field(gt=0)
    description: str = Field(min_length=1, max_length=1000)
    is_available: bool

    @model_validator(mode="before")
    @classmethod
    def determine_allergen_information_completeness(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        record = dict(value)
        allergen_data = record.get("allergens")
        if isinstance(allergen_data, str):
            has_allergen_data = bool(allergen_data.strip())
        else:
            has_allergen_data = allergen_data is not None
        record["allergen_information_complete"] = (
            "allergens" in record and has_allergen_data
        )
        return record

    @field_validator("allergens", mode="before")
    @classmethod
    def parse_allergens(cls, value: object) -> list[str]:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            try:
                decoded = json.loads(value)
            except json.JSONDecodeError:
                decoded = [item.strip() for item in value.split(",") if item.strip()]
            value = decoded
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValueError("allergens must be a list of strings or a JSON array")
        return sorted({item.strip().lower() for item in value if item.strip()})

    @model_validator(mode="after")
    def validate_dietary_classification(self) -> "DishImportRecord":
        has_egg_allergen = "egg" in self.allergens
        if self.dietary_classification == "vegetarian" and (
            self.egg_classification != "egg_free" or has_egg_allergen
        ):
            raise ValueError("vegetarian dishes must be egg-free and must not list egg as an allergen")
        if self.dietary_classification == "eggetarian" and self.egg_classification != "contains_egg":
            raise ValueError("eggetarian dishes must be explicitly classified as containing egg")
        if self.egg_classification == "contains_egg" and not has_egg_allergen:
            raise ValueError("dishes classified as containing egg must list egg as an allergen")
        if self.egg_classification == "egg_free" and has_egg_allergen:
            raise ValueError("egg-free dishes must not list egg as an allergen")
        if self.jain_friendly and self.dietary_classification != "vegetarian":
            raise ValueError("Jain-friendly dishes must be vegetarian")
        return self


class RestaurantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_type: SourceType
    source_dataset: str
    source_id: str
    name: str
    city: str
    address: str
    cuisine: str
    image_url: str | None = None
    image_source: str | None = None
    image_category: str | None = None
    image_license: str | None = None
    image_verified: bool = False
    image_dataset_id: str | None = None
    rating: Decimal
    # These are local wall-clock values serialized as HH:MM:SS without an
    # offset. RFC 3339's `time` format requires an offset, so omit that format
    # in the JSON Schema that MCP clients use to validate returned values.
    opening_time: time = Field(json_schema_extra=lambda schema: schema.pop("format", None))
    closing_time: time = Field(json_schema_extra=lambda schema: schema.pop("format", None))
    is_open: bool
    description: str
    latitude: Decimal
    longitude: Decimal
    delivery_min_minutes: int
    delivery_max_minutes: int
    delivery_fee: Decimal
    minimum_order: Decimal
    delivery_radius_km: Decimal
    delivery_available: bool

    @model_validator(mode="after")
    def require_verified_restaurant_image(self) -> "RestaurantRead":
        if self.image_url and not (self.image_verified and self.image_source and self.image_dataset_id):
            self.image_url = None
        return self

class DishRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    restaurant_id: UUID
    source_type: SourceType
    source_dataset: str
    source_id: str
    name: str
    portion_size: str
    price: Decimal
    cuisine: str
    image_url: str | None = None
    image_source: str | None = None
    image_category: str | None = None
    image_license: str | None = None
    image_verified: bool = False
    image_dataset_id: str | None = None
    dietary_classification: DietaryClassification
    jain_friendly: bool
    egg_classification: EggClassification
    spice_level: SpiceLevel
    allergens: list[str]
    preparation_time_minutes: int
    description: str
    is_available: bool
    allergen_information_complete: bool

    @model_validator(mode="after")
    def require_image_provenance(self) -> "DishRead":
        has_provenance = bool(self.image_source and self.image_category and self.image_license and self.image_dataset_id)
        if self.image_url and not has_provenance:
            self.image_url = None
        return self

    @field_validator("image_category", mode="before")
    @classmethod
    def mark_synthetic_image_category(cls, value: object, info: object) -> object:
        fields = getattr(info, "data", {})
        if value is None and fields.get("source_type") == "synthetic" and not fields.get("image_url"):
            return "category-placeholder"
        return value


class DeliveryEstimate(BaseModel):
    distance_km: float = Field(ge=0)
    preparation_time_minutes: int = Field(ge=0)
    travel_time_minutes: int = Field(ge=0)
    total_eta_minutes: int = Field(ge=0)
    is_estimate: Literal[True]
    method: str


class RestaurantAvailabilityRead(RestaurantRead):
    can_accept_orders: bool


class RestaurantSearchRead(RestaurantAvailabilityRead):
    estimated_delivery: DeliveryEstimate | None


class MenuDishRead(DishRead):
    estimated_delivery: DeliveryEstimate | None
    orderable: bool


class RestaurantMenuRead(BaseModel):
    restaurant: RestaurantAvailabilityRead
    dishes: list[MenuDishRead]


class DishDiscoveryItem(BaseModel):
    restaurant: RestaurantAvailabilityRead
    dish: MenuDishRead
    relevance_score: float | None = None
    keyword_match: bool | None = None
    semantic_match: bool | None = None
    match_explanation: str | None = None


class DishDiscoveryRead(BaseModel):
    query: str
    maximum_price: Decimal | None = None
    spice_filter: Literal["spicy", "mild"] | None = None
    dietary_filter: DietaryClassification | None = None
    cuisine_filter: str | None = None
    minimum_rating: Decimal | None = None
    maximum_delivery_minutes: int | None = None
    needs_location: bool = False
    explanation: str | None = None
    conflict: str | None = None
    search_mode: Literal["keyword", "semantic", "hybrid"] | None = None
    results: list[DishDiscoveryItem]


class RestaurantDiscoveryRead(BaseModel):
    query: str
    city_filter: str | None = None
    cuisine_filter: str | None = None
    minimum_rating: Decimal | None = None
    maximum_delivery_minutes: int | None = None
    needs_location: bool = False
    explanation: str | None = None
    results: list[RestaurantSearchRead]
