from decimal import Decimal
import logging
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_db
from backend.app.core.config import get_settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.core.observability import log_event
from backend.app.models import User
from backend.app.schemas.recommendations import RecommendationRead
from backend.app.schemas.recommendation_feedback import (
    RecommendationFeedbackEntry,
    RecommendationFeedbackInput,
    RecommendationFeedbackList,
    RecommendationFeedbackRead,
)
from backend.app.services.recommendation_feedback import (
    FeedbackDishNotFound,
    clear_recommendation_feedback,
    list_recommendation_feedback,
    set_recommendation_feedback,
)
from backend.app.services.recommendations import get_recommendations

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])
logger = logging.getLogger(__name__)


@router.get("/feedback/me", response_model=RecommendationFeedbackList)
def get_my_recommendation_feedback(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> RecommendationFeedbackList:
    rows = list_recommendation_feedback(session, user.id)
    return RecommendationFeedbackList(
        feedback=[
            RecommendationFeedbackEntry(
                dish_id=row.dish_id,
                dish_name=row.dish.name,
                action=row.action,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
    )


@router.get("/me", response_model=RecommendationRead)
async def read_my_recommendations(
    request: Request,
    query: str | None = Query(default=None, max_length=200),
    maximum_price: Decimal | None = Query(default=None, ge=0, le=1_000_000),
    limit: int = Query(default=10, ge=1, le=30),
    include_components: bool = Query(default=False),
    local_time: time | None = Query(default=None),
    timezone_name: str | None = Query(default=None, min_length=1, max_length=64),
    latitude: Decimal | None = Query(default=None, ge=-90, le=90),
    longitude: Decimal | None = Query(default=None, ge=-180, le=180),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> RecommendationRead:
    rate_limiter.check(request, "recommendations", get_settings().rate_limit_search_per_minute)
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Latitude and longitude must be supplied together")
    if timezone_name:
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise HTTPException(status_code=422, detail="Unknown IANA timezone") from None
    try:
        return await get_recommendations(
            session,
            user,
            query=query,
            maximum_price=maximum_price,
            limit=limit,
            include_components=include_components and get_settings().environment.casefold() in {"development", "dev", "test"},
            local_time=local_time,
            timezone_name=timezone_name,
            location_latitude=latitude,
            location_longitude=longitude,
        )
    except Exception as error:
        log_event(logger, logging.WARNING, "recommendations_request_failed", component="recommendations",
                  category="database" if isinstance(error, SQLAlchemyError) else "other",
                  outcome="failure")
        raise HTTPException(status_code=503, detail="Recommendations are temporarily unavailable") from None


@router.put("/feedback/{dish_id}", response_model=RecommendationFeedbackRead)
def put_recommendation_feedback(
    dish_id: UUID,
    request: RecommendationFeedbackInput,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> RecommendationFeedbackRead:
    try:
        feedback = set_recommendation_feedback(session, user.id, dish_id, request.action)
    except FeedbackDishNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found") from None
    return RecommendationFeedbackRead(
        dish_id=feedback.dish_id,
        action=feedback.action,
        created_at=feedback.created_at,
        updated_at=feedback.updated_at,
    )


@router.delete("/feedback/{dish_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recommendation_feedback(
    dish_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    try:
        clear_recommendation_feedback(session, user.id, dish_id)
    except FeedbackDishNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
