"""Paystack client behind a small interface.

Tests inject a fake client or an httpx MockTransport; production uses
the real API. Without a secret key every operation fails plainly —
RouteFlow never fabricates a checkout URL or a successful payment.
"""

import hashlib
import hmac
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings

PAYSTACK_BASE_URL = "https://api.paystack.co"


class PaymentError(ValueError):
    """Payment rule/provider failure with the HTTP status to return.

    Messages are plain sentences: the frontend shows them directly.
    """

    status_code = 400


class PaymentNotConfiguredError(PaymentError):
    status_code = 503


class PaymentNotFoundError(PaymentError):
    status_code = 404


class PaymentForbiddenError(PaymentError):
    status_code = 403


class PaymentConflictError(PaymentError):
    status_code = 409


class PaymentProviderError(PaymentError):
    status_code = 502


class PaystackClient(Protocol):
    async def initialize(  # noqa: PLR0913 - Paystack checkout fields
        self,
        *,
        email: str,
        amount_kobo: int,
        reference: str,
        callback_url: str,
        channels: list[str],
        metadata: dict[str, Any],
        unavailable_message: str,
    ) -> dict[str, Any]:
        """Return Paystack's data dict (authorization_url, access_code)."""
        ...

    async def verify(self, reference: str) -> dict[str, Any]:
        """Return Paystack's transaction data dict."""
        ...

    async def refund(self, reference: str, amount_kobo: int) -> dict[str, Any]:
        """Request a refund; return Paystack's data dict."""
        ...


class HttpPaystackClient:
    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings or get_settings()
        self.transport = transport

    @property
    def configured(self) -> bool:
        return bool(self.settings.paystack_secret_key)

    def _headers(self, unavailable_message: str) -> dict[str, str]:
        if not self.settings.paystack_secret_key:
            raise PaymentNotConfiguredError(unavailable_message)
        return {
            "Authorization": f"Bearer {self.settings.paystack_secret_key}",
            "Content-Type": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        unavailable_message: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = self._headers(unavailable_message)
        try:
            async with httpx.AsyncClient(
                transport=self.transport, timeout=20.0
            ) as client:
                response = await client.request(
                    method,
                    f"{PAYSTACK_BASE_URL}{path}",
                    headers=headers,
                    json=json_body,
                )
        except httpx.HTTPError as exc:
            raise PaymentProviderError(
                "We could not reach the payment provider. Try again in a moment."
            ) from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise PaymentProviderError(
                "The payment provider sent an unreadable reply. Try again."
            ) from exc
        if not payload.get("status"):
            message = str(payload.get("message") or "Payment provider error")
            raise PaymentProviderError(
                f"The payment provider could not do that. {message}"
            )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise PaymentProviderError(
                "The payment provider sent an incomplete reply. Try again."
            )
        return data

    async def initialize(  # noqa: PLR0913 - Paystack checkout fields
        self,
        *,
        email: str,
        amount_kobo: int,
        reference: str,
        callback_url: str,
        channels: list[str],
        metadata: dict[str, Any],
        unavailable_message: str,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/transaction/initialize",
            unavailable_message=unavailable_message,
            json_body={
                "email": email,
                "amount": amount_kobo,
                "reference": reference,
                "callback_url": callback_url,
                "channels": channels,
                "currency": "NGN",
                "metadata": metadata,
            },
        )

    async def verify(self, reference: str) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/transaction/verify/{reference}",
            unavailable_message=(
                "Card payment is not ready yet, so we cannot confirm this "
                "payment. Contact support if you were charged."
            ),
        )

    async def refund(self, reference: str, amount_kobo: int) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/refund",
            unavailable_message=(
                "Card payment is not ready yet, so the refund needs manual "
                "processing by support."
            ),
            json_body={"transaction": reference, "amount": amount_kobo},
        )


def verify_webhook_signature(
    raw_body: bytes, signature: str | None, settings: Settings
) -> bool:
    """Paystack signs the RAW body with HMAC-SHA512 keyed by the secret key.

    ``PAYSTACK_WEBHOOK_SECRET`` is only an operator override. With no
    secret configured the webhook is rejected, never accepted.
    """
    secret = settings.paystack_webhook_secret or settings.paystack_secret_key
    if not secret:
        raise PaymentNotConfiguredError(
            "Payment webhooks are not configured on this server."
        )
    if not signature:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)
