from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class IncidentReportRequest(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    address: str | None = Field(None, max_length=500)
    notes: str | None = Field(None, max_length=1000)
    delivery_id: str | None = None


class IncidentAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    delivery_id: str | None
    user_id: str
    user_role: str
    status: str
    lat: float
    lng: float
    address: str | None
    notes: str | None
    created_at: datetime
    resolved_at: datetime | None


class ShareDeliveryRequest(BaseModel):
    delivery_id: str


class ShareDeliveryResponse(BaseModel):
    share_url: str
    expires_at: datetime