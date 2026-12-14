from typing import Any, Optional
import httpx
from config import settings

BASE_URL = "https://getsmsweb.com/developer_api"

_otp_markup_percent: float = 25.0
_otp_min_profit: float = 5.0
_proxy_markup_percent: float = 0.0


def set_otp_pricing(markup_percent: float, min_profit: float) -> None:
    global _otp_markup_percent, _otp_min_profit
    _otp_markup_percent = float(markup_percent)
    _otp_min_profit = float(min_profit)


def get_otp_pricing() -> tuple[float, float]:
    return _otp_markup_percent, _otp_min_profit


def set_proxy_markup(percent: float) -> None:
    global _proxy_markup_percent
    _proxy_markup_percent = float(percent)


def get_proxy_markup() -> float:
    return _proxy_markup_percent


def apply_proxy_markup(cost_bdt: float) -> float:
    return round(float(cost_bdt) * (1.0 + _proxy_markup_percent / 100.0), 2)


def apply_otp_markup(cost_bdt: float) -> float:
    cost = float(cost_bdt)
    pct_profit = cost * (_otp_markup_percent / 100.0)
    profit = max(pct_profit, _otp_min_profit)
    return round(cost + profit, 2)


async def _call(action: str, extra_params: Optional[dict[str, Any]] = None) -> Any:
    if not settings.getsmsweb_api_key:
        raise RuntimeError("GETSMSWEB_API_KEY is not configured in .env")
    params: dict[str, Any] = {
        "api_key": settings.getsmsweb_api_key,
        "action": action,
    }
    if extra_params:
        params.update(extra_params)

    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.get(BASE_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    if isinstance(data, dict) and data.get("status") in (False, "error", "failed"):
        raise RuntimeError(data.get("message") or data.get("error") or f"GetSmsWeb error ({action})")
    return data


async def get_balance() -> dict[str, Any]:
    data = await _call("get_balance")
    if isinstance(data, dict):
        return data
    return {"balance": data}


async def get_services() -> list[dict[str, Any]]:
    data = await _call("get_services")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("services", "data", "items", "result"):
            val = data.get(key)
            if isinstance(val, list):
                return val
    return []


async def buy_global_number(service_id: str) -> dict[str, Any]:
    if not settings.getsmsweb_buy_action:
        raise RuntimeError(
            "GETSMSWEB_BUY_ACTION is not configured yet. Set it from your GetSmsWeb API docs."
        )
    data = await _call(settings.getsmsweb_buy_action, {"service_id": service_id})
    return data if isinstance(data, dict) else {"raw": data}


async def check_otp_status(order_ref: str) -> dict[str, Any]:
    if not settings.getsmsweb_status_action:
        raise RuntimeError(
            "GETSMSWEB_STATUS_ACTION is not configured yet. Set it from your GetSmsWeb API docs."
        )
    data = await _call(settings.getsmsweb_status_action, {"id": order_ref, "order_id": order_ref})
    return data if isinstance(data, dict) else {"raw": data}


async def cancel_number(order_ref: str) -> dict[str, Any]:
    if not settings.getsmsweb_cancel_action:
        raise RuntimeError(
            "GETSMSWEB_CANCEL_ACTION is not configured yet. Set it from your GetSmsWeb API docs."
        )
    data = await _call(settings.getsmsweb_cancel_action, {"id": order_ref, "order_id": order_ref})
    return data if isinstance(data, dict) else {"raw": data}
