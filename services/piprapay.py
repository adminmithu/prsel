import logging
from typing import Any, Optional
import httpx

from config import settings

logger = logging.getLogger("pro_proxya_seller.piprapay")


def _headers() -> dict[str, str]:
    return {
        "accept": "application/json",
        "content-type": "application/json",
        "mh-piprapay-api-key": settings.piprapay_api_key,
    }


def _extract_pp_id(data: dict[str, Any]) -> str:
    for key in ("pp_id", "payment_id", "invoice_id", "id"):
        val = data.get(key)
        if val:
            return str(val)
    nested = data.get("data")
    if isinstance(nested, dict):
        for key in ("pp_id", "payment_id", "invoice_id", "id"):
            val = nested.get(key)
            if val:
                return str(val)
    return ""


def _extract_pay_url(data: dict[str, Any]) -> str:
    for key in ("pp_url", "payment_url", "checkout_url", "url", "redirect_url"):
        val = data.get(key)
        if isinstance(val, str) and val.startswith("http"):
            return val
    nested = data.get("data")
    if isinstance(nested, dict):
        for key in ("pp_url", "payment_url", "checkout_url", "url", "redirect_url"):
            val = nested.get(key)
            if isinstance(val, str) and val.startswith("http"):
                return val
    return ""


async def create_charge(
    *,
    full_name: str,
    email_mobile: str,
    amount: float,
    metadata: dict[str, Any],
    redirect_url: str,
    cancel_url: str,
    webhook_url: str,
    currency: str = "BDT",
) -> dict[str, Any]:
    if not settings.piprapay_api_key:
        raise RuntimeError("PIPRAPAY_API_KEY is not configured.")

    amt_str = f"{amount:.2f}".rstrip("0").rstrip(".")
    payload = {
        "full_name": (full_name or "Telegram User")[:80],
        "email_mobile": (email_mobile or "user@telegram.org")[:100],
        "amount": amt_str,
        "metadata": metadata,
        "redirect_url": redirect_url,
        "return_type": "GET",
        "cancel_url": cancel_url,
        "webhook_url": webhook_url,
        "currency": currency,
    }

    url = f"{settings.piprapay_base_url}/api/create-charge"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=payload, headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    if isinstance(data, dict) and data.get("status") is False:
        raise RuntimeError(data.get("message") or "PipraPay create-charge failed")

    pay_url = _extract_pay_url(data if isinstance(data, dict) else {})
    pp_id = _extract_pp_id(data if isinstance(data, dict) else {})
    if not pay_url:
        raise RuntimeError(f"PipraPay did not return a payment URL: {data}")

    return {
        "pp_id": pp_id,
        "pay_url": pay_url,
        "raw": data,
    }


async def verify_payment(pp_id: str) -> Optional[dict[str, Any]]:
    if not settings.piprapay_api_key:
        raise RuntimeError("PIPRAPAY_API_KEY is not configured.")

    url = f"{settings.piprapay_base_url}/api/verify-payments"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json={"pp_id": str(pp_id)}, headers=_headers())
        resp.raise_for_status()
        data = resp.json()

    if not isinstance(data, dict):
        return None
    # Some PipraPay versions wrap the payload inside `data`
    if isinstance(data.get("data"), dict) and "status" not in data:
        return data["data"]
    return data
