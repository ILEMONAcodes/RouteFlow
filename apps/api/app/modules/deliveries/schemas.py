from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.live.schemas import CourierLocation


class DeliveryCreate(BaseModel):
    pickup_lat: float = Field(..., ge=-90, le=90)
    pickup_lng: float = Field(..., ge=-180, le=180)
    pickup_address: str = Field(..., min_length=1, max_length=500)
    dropoff_lat: float = Field(..., ge=-90, le=90)
    dropoff_lng: float = Field(..., ge=-180, le=180)
    dropoff_address: str = Field(..., min_length=1, max_length=500)
    vehicle_type: str = Field("bike", pattern=r"^(bike|car|van)$")
    speed: str = Field("standard", pattern=r"^(standard|express|scheduled)$")
    scheduled_for: datetime | None = None
    package_type: str = Field(
        "small_parcel", pattern=r"^(document|small_parcel|pharmacy|box|other)$"
    )
    quantity: int = Field(1, ge=1, le=100)
    fragile: bool = False
    receiver_name: str = Field(..., min_length=1, max_length=100)
    receiver_phone: str = Field(..., min_length=7, max_length=20)
    gate_instruction: str | None = Field(None, max_length=500)
    who_pays: str = Field("sender", pattern=r"^(sender|receiver)$")
    payment_method: str = Field(
        "cash_on_delivery", pattern=r"^(cash|card|transfer|cash_on_delivery)$"
    )
    # Goods cash to collect from the receiver for the sender/shop.
    # Cash-on-delivery only; separate from the delivery fee total.
    cod_amount_kobo: int = Field(0, ge=0, le=200_000_000)


class DeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    vehicle_type: str
    speed: str
    scheduled_for: datetime | None
    package_type: str
    quantity: int
    fragile: bool
    receiver_name: str
    receiver_phone: str
    gate_instruction: str | None
    pickup_photo_url: str | None
    proof_photo_url: str | None
    who_pays: str
    payment_method: str
    pickup_lat: float
    pickup_lng: float
    pickup_address: str
    dropoff_lat: float
    dropoff_lng: float
    dropoff_address: str
    distance_km: float | None
    duration_min: int | None
    price_estimate_kobo: int
    # What the customer pays in total: estimate + service fee, and the final
    # price once delivered. The UI must never re-derive money.
    total_kobo: int
    price_final_kobo: int | None
    commission_kobo: int | None
    service_fee_kobo: int
    cod_amount_kobo: int
    # Total cash the rider handles on COD: fee total + goods cash.
    cash_to_collect_kobo: int
    # unpaid|processing|paid|refund_pending|refunded|failed|cod_due|cod_settled
    payment_status: str
    # Rider earning (total - commission); only for courier/admin viewers.
    courier_earning_kobo: int | None = None
    pickup_code: str | None
    receiver_code: str | None
    requested_at: datetime
    assigned_at: datetime | None
    arrived_pickup_at: datetime | None
    picked_up_at: datetime | None
    in_transit_at: datetime | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    failed_at: datetime | None
    expires_at: datetime | None
    cancellation_reason: str | None
    failure_reason: str | None
    cancelled_by_role: str | None
    courier: dict | None = None
    vehicle: dict | None = None
    # Latest rider position, only while the delivery is active
    # (assigned..in_transit) and only for the customer, the assigned
    # rider, or an admin. Null when no fresh position is known.
    courier_location: CourierLocation | None = None


class CancelDeliveryRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class FailDeliveryRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class CodeVerifyRequest(BaseModel):
    code: str = Field(..., pattern=r"^\d{4}$")


class DeliverRequest(BaseModel):
    # No proof_photo_url: a client-supplied URL is never trusted. The
    # rider uploads the delivery photo via POST /deliveries/{id}/photos
    # first, and completion checks that uploaded photo exists.
    receiver_code: str = Field(..., pattern=r"^\d{4}$")


class AvailableDeliveryResponse(BaseModel):
    """What a rider sees before accepting.

    Deliberately excludes the receiver phone, gate instruction, and both
    codes. Full details (except codes, which riders never receive) come
    back from accept.
    """

    id: str
    pickup_address: str
    dropoff_address: str
    package_type: str
    quantity: int
    fragile: bool
    vehicle_type: str
    speed: str
    scheduled_for: datetime | None
    distance_km: float | None
    duration_min: int | None
    total_kobo: int
    cod_amount_kobo: int
    cash_to_collect_kobo: int
    payment_status: str
    who_pays: str
    payment_method: str
    receiver_first_name: str
    requested_at: datetime
    expires_at: datetime | None
