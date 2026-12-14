from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from uuid import UUID


class FareRuleCreate(BaseModel):
    category: str = Field(..., pattern=r"^(economy|comfort|premium)$")
    base_kobo: int = Field(..., ge=0)
    per_km_kobo: int = Field(..., ge=0)
    per_min_kobo: int = Field(..., ge=0)
    booking_fee_kobo: int = Field(..., ge=0)
    minimum_kobo: int = Field(..., ge=0)
    rounding_increment_kobo: int = Field(50, ge=1)


class FareRuleUpdate(BaseModel):
    base_kobo: int | None = Field(None, ge=0)
    per_km_kobo: int | None = Field(None, ge=0)
    per_min_kobo: int | None = Field(None, ge=0)
    booking_fee_kobo: int | None = Field(None, ge=0)
    minimum_kobo: int | None = Field(None, ge=0)
    rounding_increment_kobo: int | None = Field(None, ge=1)
    is_active: bool | None = None


class FareRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category: str
    base_kobo: int
    per_km_kobo: int
    per_min_kobo: int
    booking_fee_kobo: int
    minimum_kobo: int
    rounding_increment_kobo: int
    is_active: bool


class QuoteRequest(BaseModel):
    pickup_lat: float = Field(..., ge=-90, le=90)
    pickup_lng: float = Field(..., ge=-180, le=180)
    dropoff_lat: float = Field(..., ge=-90, le=90)
    dropoff_lng: float = Field(..., ge=-180, le=180)


class QuoteResponse(BaseModel):
    distance_km: float
    duration_min: int
    fares: dict[str, int]