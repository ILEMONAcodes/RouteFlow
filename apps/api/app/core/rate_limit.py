"""IP/user rate limiting for abuse-prone endpoints.

Fixed-window counters in Redis (INCR + EXPIRE) so limits hold across API
instances. When Redis is unavailable the limiter falls back to an
in-process counter — limits then apply per instance, which is weaker but
still blunts a single-source flood; that degradation is deliberate and
documented rather than failing requests closed.

Client IP comes from the socket unless TRUST_PROXY is on, in which case
the first X-Forwarded-For entry is used. Only enable TRUST_PROXY behind a
reverse proxy that overwrites that header; otherwise clients can spoof it
to dodge IP limits.
"""

import base64
import binascii
import json
import re
import threading
import time
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings, get_settings
from app.core.redis import get_redis_client

RATE_LIMITED_MESSAGE = "Too many requests. Wait a bit and try again."
_JWT_PARTS = 3
_MEMORY_KEY_CAP = 10_000


@dataclass(frozen=True)
class RateRule:
    group: str
    limit: int
    window_seconds: int
    identity: str  # "ip" or "ip_user"


def _rules(settings: Settings) -> list[tuple[re.Pattern[str], str, RateRule]]:
    """(path pattern, method, rule) — first match wins."""
    return [
        (
            re.compile(r"^/v1/auth/otp/request$"),
            "POST",
            RateRule("otp_request", settings.rate_limit_otp_request_per_hour, 3600, "ip"),
        ),
        (
            re.compile(r"^/v1/auth/otp/verify$"),
            "POST",
            RateRule("otp_verify", settings.rate_limit_otp_verify_per_hour, 3600, "ip"),
        ),
        (
            re.compile(r"^/v1/pricing/quotes$"),
            "POST",
            RateRule("quote", settings.rate_limit_quote_per_minute, 60, "ip"),
        ),
        (
            re.compile(r"^/v1/payments/(remittance/)?initialize$"),
            "POST",
            RateRule(
                "payment_initialize",
                settings.rate_limit_payment_initialize_per_hour,
                3600,
                "ip_user",
            ),
        ),
        (
            re.compile(r"^/v1/(deliveries/[^/]+/photos|couriers/documents)$"),
            "POST",
            RateRule("upload", settings.rate_limit_upload_per_hour, 3600, "ip_user"),
        ),
        (
            re.compile(r"^/v1/payments/webhooks/paystack$"),
            "POST",
            # Signature-verified already; this only blunts floods and is
            # far above any legitimate Paystack retry volume.
            RateRule("webhook", settings.rate_limit_webhook_per_minute, 60, "ip"),
        ),
        (
            re.compile(r"^/v1/admin/"),
            "*",
            RateRule(
                "admin_mutation",
                settings.rate_limit_admin_mutation_per_minute,
                60,
                "ip_user",
            ),
        ),
    ]


_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return bytes(value).decode("latin-1")
    return None


def client_ip(scope: Scope, trust_proxy: bool) -> str:
    if trust_proxy:
        forwarded = _header(scope, b"x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


def _unverified_user_id(scope: Scope) -> str:
    """JWT subject for rate-limit keying only — never for authorization.

    Combined with the client IP in the key, so forging subjects cannot
    shed the IP part of the limit.
    """
    auth = _header(scope, b"authorization") or ""
    if not auth.lower().startswith("bearer "):
        return "anon"
    parts = auth[7:].strip().split(".")
    if len(parts) != _JWT_PARTS:
        return "anon"
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return "anon"
    subject = claims.get("sub") if isinstance(claims, dict) else None
    return str(subject) if subject else "anon"


class RateLimiter:
    """Fixed-window counter: Redis when available, memory otherwise."""

    def __init__(
        self,
        redis_provider: Callable[[], Any] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._redis_provider = redis_provider or get_redis_client
        self._clock = clock
        self._memory: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    async def check(self, key: str, limit: int, window_seconds: int) -> int | None:
        """Record one hit. Return None if allowed, else Retry-After seconds."""
        now = self._clock()
        bucket = int(now // window_seconds)
        retry_after = max(1, int((bucket + 1) * window_seconds - now) + 1)
        redis = None
        try:
            redis = self._redis_provider()
        except Exception:
            redis = None
        if redis is not None:
            try:
                redis_key = f"ratelimit:{key}:{bucket}"
                count = int(await redis.incr(redis_key))
                if count == 1:
                    await redis.expire(redis_key, window_seconds + 1)
                if count > limit:
                    ttl = await redis.ttl(redis_key)
                    return int(ttl) if ttl and ttl > 0 else retry_after
            except Exception:
                # Redis down mid-request: fall through to the in-process
                # counter rather than failing the request or opening up.
                pass
            else:
                return None
        with self._lock:
            if len(self._memory) > _MEMORY_KEY_CAP:
                self._memory = {
                    k: v for k, v in self._memory.items() if v[0] >= bucket
                }
            window, count = self._memory.get(key, (bucket, 0))
            if window != bucket:
                window, count = bucket, 0
            count += 1
            self._memory[key] = (window, count)
        return retry_after if count > limit else None


class RateLimitMiddleware:
    """ASGI middleware applying the route-group rules above."""

    def __init__(
        self,
        app: ASGIApp,
        settings: Settings | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.app = app
        self.settings = settings or get_settings()
        self.limiter = limiter or RateLimiter()
        self.rules = _rules(self.settings)

    def _rule_for(self, method: str, path: str) -> RateRule | None:
        for pattern, rule_method, rule in self.rules:
            if rule_method == "*":
                if method not in _MUTATING_METHODS:
                    continue
            elif method != rule_method:
                continue
            if pattern.match(path):
                return rule
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", ""))
        rule = self._rule_for(method, path)
        if rule is None:
            await self.app(scope, receive, send)
            return
        ip = client_ip(scope, self.settings.trust_proxy)
        identity = ip
        if rule.identity == "ip_user":
            identity = f"{ip}:{_unverified_user_id(scope)}"
        retry_after = await self.limiter.check(
            f"{rule.group}:{identity}", rule.limit, rule.window_seconds
        )
        if retry_after is None:
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            status_code=429,
            content={
                "code": "rate_limited",
                "message": RATE_LIMITED_MESSAGE,
                "details": {},
            },
            headers={"Retry-After": str(retry_after)},
        )
        await response(scope, receive, send)


class SecurityHeadersMiddleware:
    """Conservative headers for a JSON API.

    HSTS is only sent in production with an https PUBLIC_WEB_URL; TLS
    termination and any stronger policy belong to the reverse proxy.
    """

    _NO_STORE_PREFIXES = ("/v1/auth/", "/v1/payments/", "/v1/admin/")

    def __init__(self, app: ASGIApp, settings: Settings | None = None) -> None:
        self.app = app
        self.settings = settings or get_settings()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))

        async def send_with_headers(message: MutableMapping[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                present = {key.lower() for key, _ in headers}

                def add(name: bytes, value: bytes) -> None:
                    if name not in present:
                        headers.append((name, value))

                add(b"x-content-type-options", b"nosniff")
                add(b"x-frame-options", b"DENY")
                add(b"referrer-policy", b"no-referrer")
                if path.startswith(self._NO_STORE_PREFIXES):
                    add(b"cache-control", b"no-store")
                if (
                    self.settings.environment == "production"
                    and (self.settings.public_web_url or "").startswith("https://")
                ):
                    add(
                        b"strict-transport-security",
                        b"max-age=31536000; includeSubDomains",
                    )
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
