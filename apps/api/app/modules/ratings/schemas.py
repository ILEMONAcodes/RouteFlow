from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RatingCreate(BaseModel):
    score: int = Field(..., ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)
    tags: list[str] = Field(default_factory=list)


class RatingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    delivery_id: str
    rater_id: str
    ratee_id: str
    rater_role: str
    ratee_role: str
    score: int
    comment: str | None
    tags: list[str]
    created_at: datetime