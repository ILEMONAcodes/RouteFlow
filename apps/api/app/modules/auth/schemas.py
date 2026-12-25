from pydantic import BaseModel, Field
from pydantic.config import ConfigDict


class OTPRequest(BaseModel):
    phone: str = Field(..., pattern=r"^\+?234\d{10}$")
    role: str = Field(..., pattern=r"^(customer|courier)$")


class OTPVerify(BaseModel):
    phone: str = Field(..., pattern=r"^\+?234\d{10}$")
    code: str = Field(..., pattern=r"^\d{6}$")
    role: str = Field(..., pattern=r"^(customer|courier)$")


class TokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    role: str
    is_new_user: bool


class RefreshRequest(BaseModel):
    pass


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str
    email: str | None
    full_name: str
    role: str
    is_verified: bool
    created_at: str