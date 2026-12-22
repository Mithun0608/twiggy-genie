from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.models.base import Base


FeedbackAction = Literal["like", "dislike", "dismiss"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRecommendationFeedback(Base):
    __tablename__ = "user_recommendation_feedback"
    __table_args__ = (
        UniqueConstraint("user_id", "dish_id", name="uq_user_recommendation_feedback"),
        CheckConstraint(
            "action IN ('like', 'dislike', 'dismiss')",
            name="ck_user_recommendation_feedback_action",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=utcnow
    )

    user = relationship("User")
    dish = relationship("Dish")
