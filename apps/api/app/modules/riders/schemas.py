from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from uuid import UUID


class RiderProfileUpdate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=100)
    email: str | None = Field(None, pattern=r"^[^@]+@[^@]+\.[^@]+$")


class RiderProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str
    email: str | None
    full_name: str
    role: str
    is_verified: bool
    created_at: datetime


class SavedPlaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    address: str = Field(..., min_length=1, max_length=500)
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    place_type: str = Field(..., pattern=r"^(home|work|favorite|recent)$")


class SavedPlaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    address: str
    lat: float
    lng: float
    place_type: str
    created_at: datetime


class TripHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    pickup_address: str
    dropoff_address: str
    fare_final_kobo: int | None
    distance_km: float | None
    duration_min: int | None
    requested_at: datetime
    completed_at: datetime | None