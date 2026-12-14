from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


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