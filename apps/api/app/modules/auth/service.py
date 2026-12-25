import contextlib
import hashlib
import hmac
import math
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    clear_refresh_token_cookie,
    create_access_token,
    create_refresh_token,
    decode_token,
    set_refresh_token_cookie,
)
from app.models import OTPCode, User, UserRole
from app.modules.auth.phone import normalize_phone
from app.modules.auth.schemas import OTPRequest, OTPVerify, TokenResponse, UserProfile
from app.modules.auth.sms import SEND_FAILED_MESSAGE, SmsSender, SmsSendError, get_sms_sender

settings = get_settings()

OTP_TTL_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_LENGTH = 6
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_REQUESTS_PER_HOUR = 5

_ROLE_LABELS = {
    UserRole.CUSTOMER: "customer",
    UserRole.COURIER: "rider",
    UserRole.ADMIN: "admin",
}


class AuthError(ValueError):
    """Auth failure with an HTTP status; message is safe to show the user."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class AuthService:
    def __init__(
        self,
        db: AsyncSession,
        sms_sender: SmsSender | None = None,
        redis_client: Any = None,
    ) -> None:
        self.db = db
        self.sms_sender = sms_sender or get_sms_sender(settings)
        self._redis_client = redis_client

    async def request_otp(self, data: OTPRequest) -> None:
        phone = normalize_phone(data.phone)
        role = UserRole(data.role)
        now = datetime.now(UTC)

        existing_user = await self._get_user_by_phone(phone)
        # Admin sign-in is existing-admin only. For a missing, non-admin,
        # or inactive phone, return the same generic success as a real
        # request but send no SMS and create no usable OTP, so this
        # endpoint cannot be used to discover admin numbers. The reverse
        # (admin phone asking for a customer/rider code) is generic too.
        if role == UserRole.ADMIN and not (
            existing_user
            and existing_user.role == UserRole.ADMIN
            and existing_user.is_active
        ):
            return
        if (
            existing_user
            and existing_user.role == UserRole.ADMIN
            and role != UserRole.ADMIN
        ):
            return
        if existing_user and existing_user.role != role:
            label = _ROLE_LABELS[existing_user.role]
            raise AuthError(
                f"This phone is registered as a {label}. Please sign in as a {label}."
            )
        if existing_user and not existing_user.is_active:
            raise AuthError("This account is not active. Please contact support.", 403)

        otps = await self._otps_for_phone(phone)
        # Rows older than a day only exist for the hourly cap; drop them.
        for otp in otps:
            if _aware(otp.created_at) < now - timedelta(days=1):
                await self.db.delete(otp)
        otps = [o for o in otps if _aware(o.created_at) >= now - timedelta(days=1)]

        recent = [o for o in otps if _aware(o.created_at) >= now - timedelta(hours=1)]
        if len(recent) >= OTP_MAX_REQUESTS_PER_HOUR:
            raise AuthError(
                "Too many codes requested for this number. Please wait an hour and try again.",
                429,
            )
        if otps:
            latest_age = (now - _aware(otps[0].created_at)).total_seconds()
            if latest_age < OTP_RESEND_COOLDOWN_SECONDS:
                wait = math.ceil(OTP_RESEND_COOLDOWN_SECONDS - latest_age)
                raise AuthError(
                    f"A code was just sent. Please wait {wait} seconds before asking for another.",
                    429,
                )

        code = self._generate_otp()
        otp = OTPCode(
            phone=phone,
            code_hash=self._hash_otp(phone, code),
            attempts=0,
            expires_at=now + timedelta(minutes=OTP_TTL_MINUTES),
            created_at=now,
        )
        self.db.add(otp)
        await self.db.flush()

        try:
            await self.sms_sender.send_otp(phone, code)
        except SmsSendError:
            # Do not leave a usable code behind when the SMS never arrived.
            await self.db.delete(otp)
            await self.db.flush()
            raise
        except Exception as exc:
            await self.db.delete(otp)
            await self.db.flush()
            raise AuthError(SEND_FAILED_MESSAGE, 502) from exc

    async def verify_otp(self, data: OTPVerify, response: Response) -> TokenResponse:
        phone = normalize_phone(data.phone)
        role = UserRole(data.role)
        now = datetime.now(UTC)

        # Never let a customer/rider code (or no code at all) become an
        # admin session, and never reveal which case it was. The code, if
        # one exists for the real role, is left untouched.
        existing_user = await self._get_user_by_phone(phone)
        admin_mismatch = role == UserRole.ADMIN and not (
            existing_user
            and existing_user.role == UserRole.ADMIN
            and existing_user.is_active
        )
        admin_as_other = (
            existing_user is not None
            and existing_user.role == UserRole.ADMIN
            and role != UserRole.ADMIN
        )
        if admin_mismatch or admin_as_other:
            raise AuthError(
                "That code is not correct or has expired. Request a new code."
            )

        otps = await self._otps_for_phone(phone)
        if not otps:
            raise AuthError("No code found for this number. Please request a new code.")
        otp = otps[0]

        if otp.attempts >= OTP_MAX_ATTEMPTS:
            raise AuthError("Too many wrong tries. Please request a new code.", 429)
        if _aware(otp.expires_at) < now:
            raise AuthError("That code has expired. Please request a new one.")

        if not hmac.compare_digest(self._hash_otp(phone, data.code), otp.code_hash):
            otp.attempts += 1
            await self.db.flush()
            remaining = OTP_MAX_ATTEMPTS - otp.attempts
            if remaining <= 0:
                raise AuthError("Too many wrong tries. Please request a new code.", 429)
            raise AuthError(
                f"That code is not correct. {remaining} "
                f"{'try' if remaining == 1 else 'tries'} left."
            )

        user, is_new_user = await self._get_or_create_user(phone, role)
        # Single-use: every outstanding code for this phone dies on success.
        for outstanding in otps:
            await self.db.delete(outstanding)
        await self.db.flush()

        return self._issue_tokens(user, is_new_user, response)

    async def refresh_token(self, refresh_token: str, response: Response) -> TokenResponse:
        try:
            token_data = decode_token(refresh_token)
        except HTTPException as exc:
            raise AuthError("Your session has expired. Please sign in again.", 401) from exc
        if token_data.type != "refresh":
            raise AuthError("Your session has expired. Please sign in again.", 401)
        if await self._is_revoked(token_data.jti):
            raise AuthError("Your session has expired. Please sign in again.", 401)

        user = await self.db.get(User, token_data.sub)
        if not user or not user.is_active:
            raise AuthError("Your session has expired. Please sign in again.", 401)

        # Rotation: the presented refresh token cannot be used again
        # (enforced when Redis is available; see _revoke).
        await self._revoke(token_data.jti, token_data.exp)
        return self._issue_tokens(user, False, response)

    async def logout(self, response: Response, refresh_token: str | None = None) -> None:
        if refresh_token:
            try:
                token_data = decode_token(refresh_token)
            except HTTPException:
                token_data = None
            if token_data is not None and token_data.type == "refresh":
                await self._revoke(token_data.jti, token_data.exp)
        clear_refresh_token_cookie(response)

    async def get_profile(self, user_id: UUID) -> UserProfile:
        user = await self.db.get(User, user_id)
        if not user:
            raise AuthError("User not found", 404)
        return UserProfile(
            id=str(user.id),
            phone=user.phone,
            email=user.email,
            full_name=user.full_name,
            role=user.role.value,
            is_verified=user.is_verified,
            created_at=user.created_at.isoformat(),
        )

    def _issue_tokens(self, user: User, is_new_user: bool, response: Response) -> TokenResponse:
        claims = {"sub": str(user.id), "role": user.role.value}
        access_token = create_access_token(claims)
        refresh_token = create_refresh_token(claims)
        set_refresh_token_cookie(response, refresh_token)
        return TokenResponse(
            access_token=access_token,
            expires_in=settings.access_token_expire_minutes * 60,
            user_id=str(user.id),
            role=user.role.value,
            is_new_user=is_new_user,
        )

    async def _otps_for_phone(self, phone: str) -> list[OTPCode]:
        result = await self.db.execute(
            select(OTPCode).where(OTPCode.phone == phone).order_by(OTPCode.created_at.desc())
        )
        otps = list(result.scalars().all())
        otps.sort(key=lambda o: _aware(o.created_at), reverse=True)
        return otps

    async def _get_user_by_phone(self, phone: str) -> User | None:
        result = await self.db.execute(select(User).where(User.phone == phone))
        return result.scalars().first()

    async def _get_or_create_user(self, phone: str, role: UserRole) -> tuple[User, bool]:
        user = await self._get_user_by_phone(phone)
        if user:
            if UserRole.ADMIN in (role, user.role):
                if user.role != role or not user.is_active:
                    raise AuthError(
                        "That code is not correct or has expired. "
                        "Request a new code."
                    )
                return user, False
            if user.role != role:
                label = _ROLE_LABELS[user.role]
                raise AuthError(
                    f"This phone is registered as a {label}. Please sign in as a {label}."
                )
            if not user.is_active:
                raise AuthError("This account is not active. Please contact support.", 403)
            return user, False

        if role == UserRole.ADMIN:
            # Belt and braces: OTP can never create an admin account.
            raise AuthError(
                "That code is not correct or has expired. Request a new code."
            )
        user = User(phone=phone, full_name="", role=role, is_active=True, is_verified=True)
        self.db.add(user)
        await self.db.flush()
        return user, True

    def _generate_otp(self) -> str:
        return "".join(secrets.choice("0123456789") for _ in range(OTP_LENGTH))

    def _hash_otp(self, phone: str, code: str) -> str:
        # Keyed with the server secret and bound to the phone, so a leaked
        # otp_codes table cannot be brute-forced offline per code.
        return hmac.new(
            settings.secret_key.encode(),
            f"{phone}:{code}".encode(),
            hashlib.sha256,
        ).hexdigest()

    def _redis(self) -> Any:
        if self._redis_client is not None:
            return self._redis_client
        from app.core.redis import get_redis_client

        return get_redis_client()

    async def _revoke(self, jti: str | None, expires_at: datetime) -> None:
        # Best effort: without Redis there is no server-side denylist, so a
        # rotated/logged-out refresh token stays valid until it expires.
        # That limit is documented in the README; do not claim otherwise.
        if not jti:
            return
        redis = self._redis()
        if redis is None:
            return
        ttl = max(1, int((_aware(expires_at) - datetime.now(UTC)).total_seconds()))
        with contextlib.suppress(Exception):
            await redis.set(f"auth:revoked-refresh:{jti}", "1", ex=ttl)

    async def _is_revoked(self, jti: str | None) -> bool:
        if not jti:
            return False
        redis = self._redis()
        if redis is None:
            return False
        try:
            return bool(await redis.exists(f"auth:revoked-refresh:{jti}"))
        except Exception:
            return False
