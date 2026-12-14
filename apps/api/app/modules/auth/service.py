import random
import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    verify_password,
    get_password_hash,
    set_refresh_token_cookie,
    clear_refresh_token_cookie,
)
from app.models import User, UserRole, OTPCode
from app.modules.auth.schemas import OTPRequest, OTPVerify, TokenResponse, UserProfile


settings = get_settings()

OTP_TTL_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_LENGTH = 6


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def request_otp(self, data: OTPRequest) -> None:
        phone = self._normalize_phone(data.phone)
        role = UserRole(data.role)

        await self._cleanup_expired_otps(phone)

        existing = await self.db.execute(
            select(OTPCode).where(OTPCode.phone == phone).order_by(OTPCode.created_at.desc())
        )
        recent_otp = existing.scalars().first()
        if recent_otp and recent_otp.expires_at > datetime.now(timezone.utc):
            raise ValueError("OTP already sent. Please wait before requesting another.")

        code = self._generate_otp()
        code_hash = self._hash_otp(code)

        otp = OTPCode(
            phone=phone,
            code_hash=code_hash,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=OTP_TTL_MINUTES),
        )
        self.db.add(otp)
        await self.db.flush()

        await self._send_sms(phone, code)

    async def verify_otp(self, data: OTPVerify, response: __import__("fastapi").Response) -> TokenResponse:
        phone = self._normalize_phone(data.phone)
        role = UserRole(data.role)

        result = await self.db.execute(
            select(OTPCode)
            .where(OTPCode.phone == phone)
            .order_by(OTPCode.created_at.desc())
        )
        otp = result.scalars().first()

        if not otp:
            raise ValueError("No OTP found for this phone number")

        if otp.attempts >= OTP_MAX_ATTEMPTS:
            raise ValueError("Too many attempts. Please request a new OTP.")

        if otp.expires_at < datetime.now(timezone.utc):
            raise ValueError("OTP has expired. Please request a new one.")

        if not self._verify_otp(data.code, otp.code_hash):
            otp.attempts += 1
            await self.db.flush()
            raise ValueError(f"Invalid OTP. {OTP_MAX_ATTEMPTS - otp.attempts} attempts remaining.")

        user = await self._get_or_create_user(phone, role)
        await self.db.delete(otp)

        access_token = create_access_token({"sub": str(user.id), "role": user.role.value})
        refresh_token = create_refresh_token({"sub": str(user.id), "role": user.role.value})
        set_refresh_token_cookie(response, refresh_token)

        return TokenResponse(
            access_token=access_token,
            expires_in=settings.access_token_expire_minutes * 60,
            user_id=str(user.id),
            role=user.role.value,
            is_new_user=not user.is_verified,
        )

    async def refresh_token(self, refresh_token: str, response: __import__("fastapi").Response) -> TokenResponse:
        from app.core.security import decode_token
        token_data = decode_token(refresh_token)

        if token_data.type != "refresh":
            raise ValueError("Invalid token type")

        user = await self.db.get(User, token_data.sub)
        if not user or not user.is_active:
            raise ValueError("User not found or inactive")

        access_token = create_access_token({"sub": str(user.id), "role": user.role.value})
        new_refresh_token = create_refresh_token({"sub": str(user.id), "role": user.role.value})
        set_refresh_token_cookie(response, new_refresh_token)

        return TokenResponse(
            access_token=access_token,
            expires_in=settings.access_token_expire_minutes * 60,
            user_id=str(user.id),
            role=user.role.value,
            is_new_user=False,
        )

    async def logout(self, response: __import__("fastapi").Response) -> None:
        clear_refresh_token_cookie(response)

    async def get_profile(self, user_id: UUID) -> UserProfile:
        user = await self.db.get(User, user_id)
        if not user:
            raise ValueError("User not found")
        return UserProfile(
            id=str(user.id),
            phone=user.phone,
            email=user.email,
            full_name=user.full_name,
            role=user.role.value,
            is_verified=user.is_verified,
            created_at=user.created_at.isoformat(),
        )

    def _normalize_phone(self, phone: str) -> str:
        phone = phone.strip()
        if phone.startswith("+"):
            phone = phone[1:]
        if phone.startswith("234"):
            return f"+{phone}"
        return f"+234{phone}"

    def _generate_otp(self) -> str:
        return "".join(str(random.randint(0, 9)) for _ in range(OTP_LENGTH))

    def _hash_otp(self, code: str) -> str:
        return hashlib.sha256(code.encode()).hexdigest()

    def _verify_otp(self, code: str, code_hash: str) -> bool:
        return self._hash_otp(code) == code_hash

    async def _cleanup_expired_otps(self, phone: str) -> None:
        from sqlalchemy import delete
        await self.db.execute(
            delete(OTPCode).where(
                OTPCode.phone == phone,
                OTPCode.expires_at < datetime.now(timezone.utc),
            )
        )

    async def _send_sms(self, phone: str, code: str) -> None:
        if settings.termii_api_key:
            import httpx
            async with httpx.AsyncClient() as client:
                await client.post(
                    "https://api.ng.termii.com/api/sms/send",
                    json={
                        "api_key": settings.termii_api_key,
                        "to": phone.replace("+", ""),
                        "from": settings.termii_sender_id,
                        "sms": f"Your {settings.app_name} verification code is {code}. Valid for 5 minutes.",
                        "type": "plain",
                        "channel": "generic",
                    },
                    timeout=10.0,
                )
        else:
            print(f"[DEV] OTP for {phone}: {code}")

    async def _get_or_create_user(self, phone: str, role: UserRole) -> User:
        result = await self.db.execute(select(User).where(User.phone == phone))
        user = result.scalars().first()

        if user:
            if user.role != role:
                raise ValueError(f"This phone is registered as a {user.role.value}. Please use the correct app.")
            return user

        user = User(
            phone=phone,
            full_name="",
            role=role,
            is_verified=True,
        )
        self.db.add(user)
        await self.db.flush()
        return user