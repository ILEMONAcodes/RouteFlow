from datetime import datetime

from pydantic import BaseModel, Field


class LocationUpdate(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    heading: float | None = Field(None, ge=0, le=360)
    accuracy: float | None = Field(None, ge=0)


class CourierLocation(BaseModel):
    lat: float
    lng: float
    heading: float | None = None
    accuracy: float | None = None
    updated_at: datetime


class LocationUpdateResponse(BaseModel):
    accepted: bool
    throttled: bool = False
    delivery_id: str | None = None
    location: CourierLocation | None = None
