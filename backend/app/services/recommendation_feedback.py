from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.models import Dish, UserRecommendationFeedback
from backend.app.schemas.recommendation_feedback import FeedbackAction


class FeedbackDishNotFound(Exception):
    """Raised when feedback targets a dish absent from the catalog."""


def set_recommendation_feedback(
    session: Session,
    user_id: UUID,
    dish_id: UUID,
    action: FeedbackAction,
) -> UserRecommendationFeedback:
    if session.get(Dish, dish_id) is None:
        raise FeedbackDishNotFound

    feedback = session.scalar(
        select(UserRecommendationFeedback).where(
            UserRecommendationFeedback.user_id == user_id,
            UserRecommendationFeedback.dish_id == dish_id,
        )
    )
    if feedback is not None:
        if feedback.action != action:
            feedback.action = action
            feedback.updated_at = datetime.now(timezone.utc)
            session.commit()
        return feedback

    feedback = UserRecommendationFeedback(user_id=user_id, dish_id=dish_id, action=action)
    try:
        # Keep the outer request transaction usable if another request inserts
        # the same user/dish pair between the existence check and the insert.
        with session.begin_nested():
            session.add(feedback)
            session.flush()
    except IntegrityError:
        feedback = session.scalar(
            select(UserRecommendationFeedback).where(
                UserRecommendationFeedback.user_id == user_id,
                UserRecommendationFeedback.dish_id == dish_id,
            )
        )
        if feedback is None:
            raise
        feedback.action = action
        feedback.updated_at = datetime.now(timezone.utc)
    session.commit()
    return feedback


def clear_recommendation_feedback(session: Session, user_id: UUID, dish_id: UUID) -> None:
    if session.get(Dish, dish_id) is None:
        raise FeedbackDishNotFound
    feedback = session.scalar(
        select(UserRecommendationFeedback).where(
            UserRecommendationFeedback.user_id == user_id,
            UserRecommendationFeedback.dish_id == dish_id,
        )
    )
    if feedback is not None:
        session.delete(feedback)
        session.commit()


def list_recommendation_feedback(
    session: Session, user_id: UUID
) -> list[UserRecommendationFeedback]:
    return list(session.scalars(
        select(UserRecommendationFeedback)
        .where(UserRecommendationFeedback.user_id == user_id)
        .options(selectinload(UserRecommendationFeedback.dish))
        .order_by(UserRecommendationFeedback.updated_at.desc(), UserRecommendationFeedback.id)
    ).all())

