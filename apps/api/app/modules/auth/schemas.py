from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.auth.phone import normalize_phone

# Admin is deliberately absent: admins are created by an operator script,
# never by self-registering through OTP.
AuthRole = Literal["customer", "courier"]


class OTPRequest(BaseModel):
    phone: str
    role: AuthRole

    @field_validator("phone")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_phone(value)


class OTPVerify(BaseModel):
    phone: str
    code: str = Field(..., pattern=r"^\d{6}$")
    role: AuthRole

    @field_validator("phone")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_phone(value)


class TokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    role: str
    is_new_user: bool


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str
    email: str | None
    full_name: str
    role: str
    is_verified: bool
    created_at: str
