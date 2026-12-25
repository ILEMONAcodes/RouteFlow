import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CourierVehicleCreate(BaseModel):
    plate_number: str = Field(..., pattern=r"^[A-Z]{3}[0-9]{3}[A-Z]{1,2}$")

    @field_validator("plate_number", mode="before")
    @classmethod
    def _normalize_plate(cls, value: object) -> object:
        # Accept ABC-123XY / abc 123xy as typed on the plate itself.
        if isinstance(value, str):
            return re.sub(r"[\s-]", "", value).upper()
        return value
    make: str = Field(..., min_length=1, max_length=50)
    model: str = Field(..., min_length=1, max_length=50)
    year: int = Field(..., ge=2000, le=2030)
    color: str = Field(..., min_length=1, max_length=30)
    vehicle_type: str = Field(..., pattern=r"^(bike|car|van)$")


class CourierVehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str

    @field_validator("id", mode="before")
    @classmethod
    def _id_to_str(cls, value: object) -> object:
        return str(value)
    plate_number: str
    make: str
    model: str
    year: int
    color: str
    vehicle_type: str
    is_active: bool


class CourierDocumentUpload(BaseModel):
    document_type: str = Field(..., pattern=r"^(operating_permit|courier_id|riding_license|vehicle_insurance|vehicle_inspection|profile_photo|vehicle_photo|other)$")
    file_path: str
    expiry_date: date | None = None


class CourierDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str

    @field_validator("id", mode="before")
    @classmethod
    def _id_to_str(cls, value: object) -> object:
        return str(value)
    document_type: str
    status: str
    file_path: str
    expiry_date: date | None
    rejection_reason: str | None
    reviewed_at: datetime | None


class CourierOnboardingRequest(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=100)
    license_number: str = Field(..., min_length=1, max_length=50)
    license_expiry: date
    license_class: str = Field(..., min_length=1, max_length=10)
    vehicle: CourierVehicleCreate


class CourierProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    status: str
    license_number: str
    license_expiry: date
    license_class: str
    rating: float
    total_deliveries: int
    acceptance_rate: float
    cancellation_rate: float
    is_online: bool
    current_lat: float | None
    current_lng: float | None
    vehicles: list[CourierVehicleResponse]
    documents: list[CourierDocumentResponse]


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