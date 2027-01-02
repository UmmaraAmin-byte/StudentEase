"""Payments through Safepay Express Checkout. Card numbers never reach this server.

The requests follow Safepay's own Python library, github.com/getsafepay/safepay-python.
"""

import hashlib
import hmac
import json
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from app.config import get_settings

HOSTS = {
    # For the API, and for the page where the student pays
    "sandbox": ("https://sandbox.api.getsafepay.com", "https://sandbox.api.getsafepay.com"),
    "production": ("https://api.getsafepay.com", "https://getsafepay.com"),
}
PAID = "TRACKER_ENDED"


class PaymentUnavailable(Exception):
    pass


def is_configured() -> bool:
    return bool(get_settings().safepay_api_key)


def _hosts() -> tuple[str, str]:
    settings = get_settings()
    if settings.safepay_url:
        return settings.safepay_url, settings.safepay_url
    return HOSTS[settings.safepay_environment]


def _call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    settings = get_settings()
    try:
        response = httpx.request(
            method,
            _hosts()[0] + path,
            json=body,
            headers={"X-SFPY-MERCHANT-SECRET": settings.safepay_secret_key.get_secret_value()},
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["data"]
    except httpx.HTTPStatusError as error:
        raise PaymentUnavailable(f"status {error.response.status_code}") from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        raise PaymentUnavailable(type(error).__name__) from None


def start(amount: int, order: str) -> str:
    """Returns Safepay's name for the payment. `amount` is in paisa."""
    found = _call(
        "POST",
        "/order/payments/v3/",
        {
            "merchant_api_key": get_settings().safepay_api_key,
            "intent": "CYBERSOURCE",
            "mode": "payment",
            "currency": "PKR",
            "amount": amount,
            "metadata": {"order_id": order, "source": "examready"},
        },
    )
    try:
        return str(found["tracker"]["token"])
    except (KeyError, TypeError) as error:
        raise PaymentUnavailable(type(error).__name__) from None


def page(tracker: str, back: str, cancel: str) -> str:
    """The address of Safepay's payment page. It works for an hour."""
    settings = get_settings()
    values = {
        "tbt": _call("POST", "/client/passport/v1/token"),
        "tracker": tracker,
        "environment": settings.safepay_environment,
        "source": "hosted",
        "redirect_url": back,
        "cancel_url": cancel,
    }
    return f"{_hosts()[1]}/embedded/?{urlencode(values)}"


def check_keys() -> None:
    """Raises PaymentUnavailable if Safepay cannot be reached or does not accept the secret key."""
    _call("POST", "/client/passport/v1/token")


def is_paid(tracker: str) -> bool:
    found = _call("GET", f"/reporter/api/v1/payments/{quote(tracker, safe='')}")
    try:
        return bool(found["tracker"]["state"] == PAID)
    except (KeyError, TypeError) as error:
        raise PaymentUnavailable(type(error).__name__) from None


def read_event(body: bytes, signature: str) -> dict[str, Any] | None:
    """The event, or None if Safepay did not sign it."""
    key = get_settings().safepay_webhook_secret.get_secret_value().encode()
    if not key:
        return None
    try:
        event = json.loads(body)
        # Safepay may sign the text as sent or its compact form.
        compact = json.dumps(event, separators=(",", ":")).encode()
    except ValueError:
        return None
    for text in (body, compact):
        expected = hmac.new(key, text, hashlib.sha512).hexdigest()
        if hmac.compare_digest(expected.encode(), signature.strip().lower().encode()):
            return event if isinstance(event, dict) else None
    return None
