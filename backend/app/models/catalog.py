from datetime import datetime, time, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    Numeric,
    String,
    Time,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.ext.compiler import compiles
from pgvector.sqlalchemy import Vector

from backend.app.models.base import Base


@compiles(Vector, "sqlite")
def _compile_vector_for_sqlite(element, compiler, **kw):
    # SQLite is used by unit tests that do not read or write vector values.
    return "BLOB"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("source_type IN ('official', 'synthetic')", name="ck_restaurant_source_type"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_restaurant_rating_range"),
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_restaurant_latitude_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_restaurant_longitude_range"),
        CheckConstraint("delivery_min_minutes > 0", name="ck_restaurant_delivery_min_positive"),
        CheckConstraint(
            "delivery_max_minutes >= delivery_min_minutes",
            name="ck_restaurant_delivery_time_order",
        ),
        CheckConstraint("delivery_fee >= 0", name="ck_restaurant_delivery_fee_nonnegative"),
        CheckConstraint("minimum_order >= 0", name="ck_restaurant_minimum_order_nonnegative"),
        CheckConstraint("delivery_radius_km > 0", name="ck_restaurant_delivery_radius_positive"),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
        Index("ix_restaurants_city_open", "city", "is_open"),
        Index("ix_restaurants_rating_city", "rating", "city"),
        Index("ix_restaurants_source_identity", "source_type", "source_dataset", "source_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_type: Mapped[str] = mapped_column(String(16))
    source_dataset: Mapped[str] = mapped_column(String(120))
    source_id: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(200), index=True)
    city: Mapped[str] = mapped_column(String(100), index=True)
    address: Mapped[str] = mapped_column(String(500))
    cuisine: Mapped[str] = mapped_column(String(100), index=True)
    image_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    image_source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    image_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_license: Mapped[str | None] = mapped_column(String(80), nullable=True)
    image_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    image_dataset_id: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    opening_time: Mapped[time] = mapped_column(Time)
    closing_time: Mapped[time] = mapped_column(Time)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    description: Mapped[str] = mapped_column(String(1000))
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    delivery_min_minutes: Mapped[int] = mapped_column()
    delivery_max_minutes: Mapped[int] = mapped_column()
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    minimum_order: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal("0"))
    delivery_radius_km: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("5"))
    delivery_available: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan"
    )


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("source_type IN ('official', 'synthetic')", name="ck_dish_source_type"),
        CheckConstraint("price >= 0", name="ck_dish_price_nonnegative"),
        CheckConstraint(
            "dietary_classification IN ('vegetarian', 'eggetarian', 'non_vegetarian')",
            name="ck_dish_dietary_classification",
        ),
        CheckConstraint(
            "egg_classification IN ('egg_free', 'contains_egg')",
            name="ck_dish_egg_classification",
        ),
        CheckConstraint("spice_level IN ('mild', 'medium', 'hot')", name="ck_dish_spice_level"),
        CheckConstraint("preparation_time_minutes > 0", name="ck_dish_prep_time_positive"),
        CheckConstraint(
            "dietary_classification != 'vegetarian' OR egg_classification = 'egg_free'",
            name="ck_vegetarian_dish_is_egg_free",
        ),
        CheckConstraint(
            "dietary_classification != 'eggetarian' OR egg_classification = 'contains_egg'",
            name="ck_eggetarian_dish_contains_egg",
        ),
        CheckConstraint(
            "jain_friendly = false OR dietary_classification = 'vegetarian'",
            name="ck_jain_dish_is_vegetarian",
        ),
        Index("ix_dishes_restaurant_availability", "restaurant_id", "is_available"),
        Index("ix_dishes_cuisine_diet", "cuisine", "dietary_classification"),
        Index("ix_dishes_vegetarian_jain", "dietary_classification", "jain_friendly"),
        Index("ix_dishes_price_available", "price", "is_available"),
        Index("ix_dishes_source_identity", "source_type", "source_dataset", "source_id", unique=True),
        Index("ix_dishes_embedding_hnsw", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    restaurant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(16))
    source_dataset: Mapped[str] = mapped_column(String(120))
    source_id: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(200), index=True)
    portion_size: Mapped[str] = mapped_column(String(32), default="regular")
    price: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    cuisine: Mapped[str] = mapped_column(String(100), index=True)
    image_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    image_source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    image_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_license: Mapped[str | None] = mapped_column(String(80), nullable=True)
    image_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    image_dataset_id: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    dietary_classification: Mapped[str] = mapped_column(String(20), index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    egg_classification: Mapped[str] = mapped_column(String(16))
    spice_level: Mapped[str] = mapped_column(String(16), index=True)
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    preparation_time_minutes: Mapped[int] = mapped_column()
    description: Mapped[str] = mapped_column(String(1000))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    allergen_information_complete: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")
    cart_items: Mapped[list["CartItem"]] = relationship(back_populates="dish")
    order_items: Mapped[list["OrderItem"]] = relationship(back_populates="dish")
