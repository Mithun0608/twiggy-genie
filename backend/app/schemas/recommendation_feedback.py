from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


FeedbackAction = Literal["like", "dislike", "dismiss"]


class RecommendationFeedbackInput(BaseModel):
    action: FeedbackAction


class RecommendationFeedbackRead(BaseModel):
    dish_id: UUID
    action: FeedbackAction
    created_at: datetime
    updated_at: datetime


class RecommendationFeedbackEntry(BaseModel):
    dish_id: UUID
    dish_name: str
    action: FeedbackAction
    updated_at: datetime


class RecommendationFeedbackList(BaseModel):
    feedback: list[RecommendationFeedbackEntry]

