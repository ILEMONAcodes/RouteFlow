from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class PaymentInitializeRequest(BaseModel):
    delivery_id: UUID
    # Must match the delivery's payment_method when sent; the server
    # amount always comes from the delivery total, never the client.
    payment_method: str | None = Field(None, pattern=r"^(card|transfer)$")
    email: str | None = Field(None, pattern=EMAIL_PATTERN, max_length=255)


class PaymentInitializeResponse(BaseModel):
    authorization_url: str
    reference: str
    access_code: str
    amount_kobo: int
    status: str


class PaymentVerifyResponse(BaseModel):
    id: str
    delivery_id: str | None
    purpose: str
    status: str
    # UI-facing state: unpaid|processing|paid|refund_pending|refunded|
    # failed|cod_due|cod_settled (delivery payments only; remittance
    # mirrors the raw status mapped to processing/paid/failed).
    payment_status: str
    amount_kobo: int
    commission_kobo: int
    net_to_courier_kobo: int
    reference: str
    paid_at: datetime | None


class RemittanceInitializeRequest(BaseModel):
    # Omit to remit everything owed. Validated against the live balance.
    amount_kobo: int | None = Field(None, gt=0)
    email: str | None = Field(None, pattern=EMAIL_PATTERN, max_length=255)


class WalletEntryResponse(BaseModel):
    id: str
    entry_type: str
    label: str
    amount_kobo: int
    balance_after_kobo: int
    reference: str
    description: str
    delivery_id: str | None
    created_at: datetime


class WalletPaymentResponse(BaseModel):
    """A checkout attempt, for the customer's payment history."""

    id: UUID
    delivery_id: UUID | None
    purpose: str
    method: str
    status: str
    payment_status: str
    amount_kobo: int
    reference: str
    created_at: datetime


class WalletResponse(BaseModel):
    balance_kobo: int
    owed_kobo: int
    withdrawable_kobo: int
    debt_limit_kobo: int
    can_work: bool
    entries: list[WalletEntryResponse]
    payments: list[WalletPaymentResponse] = []


class PayoutCreateRequest(BaseModel):
    amount_kobo: int = Field(..., gt=0)
    bank_name: str = Field(..., min_length=2, max_length=100)
    account_number: str = Field(..., pattern=r"^\d{10}$")
    account_name: str = Field(..., min_length=2, max_length=100)

    @field_validator("bank_name", "account_name", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class PayoutResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    courier_id: str
    # Filled for the admin payout list so ops can match rider to bank
    # account without a second lookup.
    courier_name: str | None = None
    courier_phone: str | None = None
    amount_kobo: int
    bank_name: str
    account_number: str
    account_name: str
    status: str
    reference: str
    admin_note: str | None
    created_at: datetime
    reviewed_at: datetime | None

    @field_validator("id", "courier_id", mode="before")
    @classmethod
    def _ids_to_str(cls, value: object) -> object:
        return str(value)


class PayoutReviewRequest(BaseModel):
    note: str | None = Field(None, max_length=500)


class ManualRemittanceRequest(BaseModel):
    # Identify the rider by user ID or by phone number (dashboard form).
    courier_id: UUID | None = None
    courier_phone: str | None = Field(None, max_length=20)
    amount_kobo: int = Field(..., gt=0)
    # Operator receipt reference; replaying it is idempotent.
    reference: str = Field(..., min_length=3, max_length=80)
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _exactly_one_rider(self):
        if bool(self.courier_id) == bool(self.courier_phone):
            raise ValueError("Enter the rider phone number or rider ID.")
        return self


class ManualRemittanceResponse(BaseModel):
    courier_id: str
    amount_kobo: int
    reference: str
    balance_kobo: int
    owed_kobo: int


class AdminPaymentResponse(BaseModel):
    """Payment row for the admin Money view (refund queue)."""

    id: str
    delivery_id: str | None
    user_id: str | None
    customer_name: str | None = None
    customer_phone: str | None = None
    purpose: str
    provider: str
    method: str | None
    status: str
    amount_kobo: int
    reference: str
    refund_reference: str | None
    failure_reason: str | None
    created_at: datetime
    paid_at: datetime | None
    refunded_at: datetime | None
