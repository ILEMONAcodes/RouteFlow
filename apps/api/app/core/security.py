from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, ValidationError

from app.core.config import HOSTED_ENVIRONMENTS, Settings, get_settings

settings = get_settings()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/v1/auth/otp/verify", auto_error=False)


class TokenData(BaseModel):
    sub: UUID
    role: str
    exp: datetime
    iat: datetime
    type: str
    jti: str | None = None


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    to_encode.update({"exp": expire, "iat": now, "type": "access", "jti": uuid4().hex})
    return jwt.encode(to_encode, settings.secret_key, algorithm="HS256")


def create_refresh_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(days=settings.refresh_token_expire_days))
    to_encode.update({"exp": expire, "iat": now, "type": "refresh", "jti": uuid4().hex})
    return jwt.encode(to_encode, settings.secret_key, algorithm="HS256")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def decode_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        return TokenData(**payload)
    except (JWTError, ValidationError) as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e


async def get_current_user_token(token: Annotated[str | None, Depends(oauth2_scheme)]) -> TokenData:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_data = decode_token(token)
    if token_data.type != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token_data


def refresh_cookie_attributes(
    cookie_settings: Settings | None = None,
) -> dict[str, bool | str]:
    """SameSite/Secure pair for the refresh cookie.

    SameSite=None is the only way the browser sends the cookie when web
    and API are different sites (staging on two *.onrender.com
    subdomains), and browsers require Secure with it. Hosted
    environments are https-only, so Secure is on there regardless;
    local development over http keeps Secure off unless SameSite=None
    forces it.
    """
    active = cookie_settings or settings
    samesite = active.cookie_samesite
    secure = samesite == "none" or active.environment in HOSTED_ENVIRONMENTS
    return {"secure": secure, "samesite": samesite}


def set_refresh_token_cookie(
    response: Response,
    refresh_token: str,
    cookie_settings: Settings | None = None,
) -> None:
    active = cookie_settings or settings
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        max_age=active.refresh_token_expire_days * 24 * 60 * 60,
        path="/",
        **refresh_cookie_attributes(active),
    )


def clear_refresh_token_cookie(
    response: Response,
    cookie_settings: Settings | None = None,
) -> None:
    # Attributes must match the set cookie or the browser keeps it.
    response.delete_cookie(
        key="refresh_token",
        path="/",
        httponly=True,
        **refresh_cookie_attributes(cookie_settings),
    )


def get_refresh_token_from_cookie(request: Request) -> str | None:
    return request.cookies.get("refresh_token")