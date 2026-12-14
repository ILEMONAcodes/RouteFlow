from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from uuid import UUID


class OfferCreate(BaseModel):
    amount_kobo: int = Field(..., ge=0)


class OfferResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    trip_id: str
    driver_id: str
    amount_kobo: int
    status: str
    expires_at: datetime
    created_at: datetime


class OfferAcceptRequest(BaseModel):
    pass