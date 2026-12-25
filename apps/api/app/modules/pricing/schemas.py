
from pydantic import BaseModel, ConfigDict, Field


class PriceRuleCreate(BaseModel):
    vehicle_type: str = Field(..., pattern=r"^(bike|car|van)$")
    base_kobo: int = Field(..., ge=0)
    per_km_kobo: int = Field(..., ge=0)
    per_min_kobo: int = Field(..., ge=0)
    service_fee_kobo: int = Field(..., ge=0)
    minimum_kobo: int = Field(..., ge=0)
    rounding_increment_kobo: int = Field(50, ge=1)


class PriceRuleUpdate(BaseModel):
    base_kobo: int | None = Field(None, ge=0)
    per_km_kobo: int | None = Field(None, ge=0)
    per_min_kobo: int | None = Field(None, ge=0)
    service_fee_kobo: int | None = Field(None, ge=0)
    minimum_kobo: int | None = Field(None, ge=0)
    rounding_increment_kobo: int | None = Field(None, ge=1)
    is_active: bool | None = None


class PriceRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    vehicle_type: str
    base_kobo: int
    per_km_kobo: int
    per_min_kobo: int
    service_fee_kobo: int
    minimum_kobo: int
    rounding_increment_kobo: int
    is_active: bool


class QuoteRequest(BaseModel):
    pickup_lat: float = Field(..., ge=-90, le=90)
    pickup_lng: float = Field(..., ge=-180, le=180)
    dropoff_lat: float = Field(..., ge=-90, le=90)
    dropoff_lng: float = Field(..., ge=-180, le=180)
    vehicle_type: str = Field("bike", pattern=r"^(bike|car|van)$")
    speed: str = Field("standard", pattern=r"^(standard|express|scheduled)$")


class QuoteResponse(BaseModel):
    distance_km: float
    duration_min: int
    vehicle_type: str
    speed: str
    selected_price_kobo: int
    prices: dict[str, int]