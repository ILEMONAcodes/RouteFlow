from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.couriers.schemas import CourierDocumentResponse, CourierVehicleResponse
from app.modules.deliveries.schemas import DeliveryResponse
from app.modules.pricing.schemas import PriceRuleResponse


class AdminOverview(BaseModel):
    """Ops snapshot. Money definitions (Africa/Lagos day):

    - deliveries_today: requested today.
    - delivered_today / gmv_today_kobo: delivered today; GMV is the sum
      of delivery totals (estimate + service fee, final price if set).
    - revenue_today_kobo: commission + service fees on deliveries
      delivered (settled) today. Commission is the settled
      commission_kobo when present, otherwise the configured commission
      on the estimate excluding service fee. This is platform revenue
      recognised on completion, not cash collected.
    - cod_owed_kobo: sum of negative rider wallet balances (ledger),
      shown as a positive amount riders owe RouteFlow/shops.
    """

    deliveries_today: int
    delivered_today: int
    failed_today: int
    active_by_status: dict[str, int]
    unassigned_waiting: int
    oldest_wait_minutes: int | None
    online_couriers: int
    pending_couriers: int
    pending_documents: int
    pending_payouts: int
    pending_payouts_kobo: int
    cod_owed_kobo: int
    gmv_today_kobo: int
    revenue_today_kobo: int
    generated_at: datetime


class CourierListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # id is the courier profile ID; user_id is the login user ID. Detail
    # and action endpoints accept either, and always return both.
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
    wallet_balance_kobo: int
    owed_kobo: int
    documents_approved: int
    documents_required: int
    documents_pending: int
    missing_documents: list[str]
    vehicle_plate: str | None = None
    vehicle_type: str | None = None
    last_location_update: datetime | None = None
    created_at: datetime


class CourierDetail(CourierListItem):
    email: str | None = None
    license_class: str
    acceptance_rate: float
    cancellation_rate: float
    current_lat: float | None = None
    current_lng: float | None = None
    vehicles: list[CourierVehicleResponse] = []
    documents: list[CourierDocumentResponse] = []


class CourierActionRequest(BaseModel):
    reason: str | None = Field(None, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class DocumentReviewRequest(BaseModel):
    action: str = Field(..., pattern=r"^(approve|reject)$")
    rejection_reason: str | None = Field(None, max_length=500)

    @field_validator("rejection_reason", mode="before")
    @classmethod
    def _strip_reason(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class DeliveryListItem(BaseModel):
    id: str
    status: str
    customer_id: str
    customer_name: str
    customer_phone: str
    courier_id: str | None
    courier_name: str | None
    courier_phone: str | None = None
    receiver_name: str
    receiver_phone: str
    pickup_address: str
    dropoff_address: str
    vehicle_type: str
    package_type: str
    total_kobo: int
    price_final_kobo: int | None
    payment_method: str
    payment_status: str
    who_pays: str
    cod_amount_kobo: int
    requested_at: datetime
    scheduled_for: datetime | None = None
    delivered_at: datetime | None = None


class DeliveryEventItem(BaseModel):
    id: str
    event_type: str
    actor_role: str
    actor_id: str
    metadata: dict[str, Any] | None = None
    created_at: datetime


class AdminDeliveryDetail(DeliveryResponse):
    """Full delivery detail for ops. Pickup/receiver codes stay null:
    DeliveryService redacts them for admin viewers."""

    customer_id: str
    customer_name: str
    customer_phone: str
    events: list[DeliveryEventItem] = []


class AdminCancelRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class IncidentAlertListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    delivery_id: str | None = None
    user_id: str
    user_name: str
    user_phone: str | None = None
    user_role: str
    status: str
    lat: float
    lng: float
    address: str | None
    notes: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime


# Effective price rules (DB rule or flagged placeholder default).
PriceRuleAdminResponse = PriceRuleResponse
