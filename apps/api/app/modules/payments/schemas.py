from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PaymentInitializeRequest(BaseModel):
    delivery_id: str
    payment_method: str = Field(..., pattern=r"^(card)$")
    email: str = Field(..., pattern=r"^[^@]+@[^@]+\.[^@]+$")


class PaymentInitializeResponse(BaseModel):
    authorization_url: str
    reference: str
    access_code: str


class PaymentVerifyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    delivery_id: str
    status: str
    amount_kobo: int
    commission_kobo: int
    net_to_courier_kobo: int
    paid_at: datetime | None


class WebhookEvent(BaseModel):
    event: str
    data: dict