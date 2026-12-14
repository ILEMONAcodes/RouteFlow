from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime
from uuid import UUID
from decimal import Decimal


class TripCreate(BaseModel):
    pickup_lat: float = Field(..., ge=-90, le=90)
    pickup_lng: float = Field(..., ge=-180, le=180)
    pickup_address: str = Field(..., min_length=1, max_length=500)
    dropoff_lat: float = Field(..., ge=-90, le=90)
    dropoff_lng: float = Field(..., ge=-180, le=180)
    dropoff_address: str = Field(..., min_length=1, max_length=500)
    payment_method: str = Field(..., pattern=r"^(cash|card)$")
    is_offer_mode: bool = False
    rider_offer_kobo: int | None = Field(None, ge=0)


class TripResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    payment_method: str
    is_offer_mode: bool
    pickup_lat: float
    pickup_lng: float
    pickup_address: str
    dropoff_lat: float
    dropoff_lng: float
    dropoff_address: str
    distance_km: float | None
    duration_min: int | None
    fare_estimate_kobo: int
    fare_final_kobo: int | None
    commission_kobo: int | None
    booking_fee_kobo: int
    rider_offer_kobo: int | None
    driver_counter_kobo: int | None
    trip_pin: str | None
    requested_at: datetime
    offered_at: datetime | None
    accepted_at: datetime | None
    arrived_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    expires_at: datetime | None
    cancellation_reason: str | None
    cancelled_by_role: str | None
    driver: dict | None = None
    vehicle: dict | None = None


class TripStatusUpdate(BaseModel):
    pass


class CancelTripRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class PinVerifyRequest(BaseModel):
    pin: str = Field(..., pattern=r"^\d{4}$")