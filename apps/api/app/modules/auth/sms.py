from typing import Protocol

import httpx

from app.core.config import DEV_CONVENIENCE_ENVIRONMENTS

SEND_FAILED_MESSAGE = "We could not send the code. Try again."
_HTTP_ERROR_STATUS = 400


class SmsSendError(ValueError):
    """SMS could not be sent; message is safe to show the user."""


class SmsSender(Protocol):
    async def send_otp(self, phone: str, code: str) -> None:
        """Send the code, or raise SmsSendError. Never log the code."""
        ...


class TermiiSmsSender:
    def __init__(
        self,
        api_key: str,
        sender_id: str,
        app_name: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._sender_id = sender_id
        self._app_name = app_name
        self._transport = transport

    async def send_otp(self, phone: str, code: str) -> None:
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
                response = await client.post(
                    "https://api.ng.termii.com/api/sms/send",
                    json={
                        "api_key": self._api_key,
                        "to": phone.replace("+", ""),
                        "from": self._sender_id,
                        "sms": (
                            f"Your {self._app_name} verification code is {code}. "
                            "Valid for 5 minutes."
                        ),
                        "type": "plain",
                        "channel": "generic",
                    },
                )
        except httpx.HTTPError as exc:
            raise SmsSendError(SEND_FAILED_MESSAGE) from exc

        if response.status_code >= _HTTP_ERROR_STATUS:
            raise SmsSendError(SEND_FAILED_MESSAGE)
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            status_code = body.get("code")
            if status_code is not None and str(status_code).lower() not in ("ok", "success"):
                raise SmsSendError(SEND_FAILED_MESSAGE)


class DevSmsSender:
    """Development/staging only: prints the code so sign-in can be
    tested without an SMS provider. Never used in production — anyone
    with API log access can read these codes, so staging is test data
    only until Termii keys are configured."""

    async def send_otp(self, phone: str, code: str) -> None:
        print(f"[DEV] OTP for {phone}: {code}")  # noqa: T201


class UnconfiguredSmsSender:
    """Production without an SMS provider must fail, never print codes."""

    async def send_otp(self, phone: str, code: str) -> None:
        raise SmsSendError(SEND_FAILED_MESSAGE)


def get_sms_sender(settings) -> SmsSender:
    if settings.termii_api_key:
        return TermiiSmsSender(
            api_key=settings.termii_api_key,
            sender_id=settings.termii_sender_id,
            app_name=settings.app_name,
        )
    if settings.environment in DEV_CONVENIENCE_ENVIRONMENTS:
        return DevSmsSender()
    return UnconfiguredSmsSender()
