from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime, date
from uuid import UUID


class VehicleCreate(BaseModel):
    plate_number: str = Field(..., pattern=r"^[A-Z]{3}[0-9]{3}[A-Z]{1,2}$")
    make: str = Field(..., min_length=1, max_length=50)
    model: str = Field(..., min_length=1, max_length=50)
    year: int = Field(..., ge=2000, le=2030)
    color: str = Field(..., min_length=1, max_length=30)
    category: str = Field(..., pattern=r"^(economy|comfort|premium)$")


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    plate_number: str
    make: str
    model: str
    year: int
    color: str
    category: str
    is_active: bool


class DriverDocumentUpload(BaseModel):
    document_type: str = Field(..., pattern=r"^(hackney_permit|ehailing_plate|drivers_license|vehicle_insurance|vehicle_inspection|profile_photo|vehicle_photo|other)$")
    file_path: str
    expiry_date: date | None = None


class DriverDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_type: str
    status: str
    file_path: str
    expiry_date: date | None
    rejection_reason: str | None
    reviewed_at: datetime | None


class DriverOnboardingRequest(BaseModel):
    license_number: str = Field(..., min_length=1, max_length=50)
    license_expiry: date
    license_class: str = Field(..., min_length=1, max_length=10)
    vehicle: VehicleCreate


class DriverProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    status: str
    license_number: str
    license_expiry: date
    license_class: str
    rating: float
    total_trips: int
    acceptance_rate: float
    cancellation_rate: float
    is_online: bool
    current_lat: float | None
    current_lng: float | None
    vehicles: list[VehicleResponse]
    documents: list[DriverDocumentResponse]


class AvailabilityUpdate(BaseModel):
    is_online: bool
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    heading: float | None = Field(None, ge=0, le=360)
    speed_kmh: float | None = Field(None, ge=0)


class EarningsResponse(BaseModel):
    today_kobo: int
    this_week_kobo: int
    this_month_kobo: int
    pending_payout_kobo: int
    debt_kobo: int