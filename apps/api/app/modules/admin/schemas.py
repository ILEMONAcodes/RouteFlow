from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CourierListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    full_name: str
    phone: str
    status: str
    license_number: str
    license_expiry: date
    rating: float
    total_deliveries: int
    is_online: bool
    created_at: datetime


class DocumentReviewRequest(BaseModel):
    action: str = Field(..., pattern=r"^(approve|reject)$")
    rejection_reason: str | None = None


class DeliveryListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    customer_name: str
    courier_name: str | None
    pickup_address: str
    dropoff_address: str
    price_final_kobo: int | None
    requested_at: datetime


class PayoutRequest(BaseModel):
    courier_id: str
    amount_kobo: int = Field(..., gt=0)
    reference: str


class PayoutResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    courier_id: str
    amount_kobo: int
    reference: str
    status: str
    created_at: datetime


class IncidentAlertListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    user_name: str
    user_role: str
    status: str
    lat: float
    lng: float
    address: str | None
    created_at: datetime


class PriceRuleAdminResponse(BaseModel):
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