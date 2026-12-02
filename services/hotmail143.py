from typing import Any, Optional
from urllib.parse import parse_qs, urlparse
import uuid
import httpx
from config import settings

BASE_URL = "https://hotmail143.com/api/v1"
_runtime_markup_percent: float = settings.mail_markup_percent


def set_runtime_markup(percent: float) -> None:
    global _runtime_markup_percent
    _runtime_markup_percent = float(percent)


def get_runtime_markup() -> float:
    return _runtime_markup_percent


def apply_reseller_markup(cost_bdt: float) -> float:
    """Apply configured reseller profit markup (%) on top of Hotmail143 price."""
    return round(float(cost_bdt) * (1.0 + _runtime_markup_percent / 100.0), 2)


def _headers(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    headers: dict[str, str] = {"Accept": "application/json"}
    if settings.hotmail143_api_key:
        headers["Authorization"] = f"Bearer {settings.hotmail143_api_key}"
    if extra:
        headers.update(extra)
    return headers


async def _request(
    method: str,
    path: str,
    params: Optional[dict[str, Any]] = None,
    json_body: Optional[dict[str, Any]] = None,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    url = f"{BASE_URL}{path}"
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.request(
            method,
            url,
            headers=_headers(extra_headers),
            params=params,
            json=json_body,
        )
    data = resp.json()
    if not resp.is_success or not data.get("success", False):
        err = data.get("error") or {}
        msg = err.get("message") or data.get("message") or f"HTTP {resp.status_code}"
        raise RuntimeError(msg)
    return data


async def list_categories() -> list[dict[str, Any]]:
    res = await _request("GET", "/categories")
    return res.get("data", [])


async def list_products(
    category_slug: Optional[str] = None,
    query: Optional[str] = None,
    page: int = 1,
    per_page: int = 10,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "in_stock": "true",
        "page": page,
        "per_page": per_page,
    }
    if category_slug:
        params["category"] = category_slug
    if query:
        params["q"] = query
    res = await _request("GET", "/products", params=params)
    return {
        "items": res.get("data", []),
        "meta": res.get("meta", {}),
    }


async def get_product(product_id: str | int) -> dict[str, Any]:
    res = await _request("GET", f"/products/{product_id}")
    return res.get("data", {})


async def get_reseller_balance() -> dict[str, Any]:
    if not settings.hotmail143_api_key:
        raise RuntimeError("HOTMAIL143_API_KEY is not set in .env")
    res = await _request("GET", "/balance")
    return res.get("data", {})


async def place_order(product_id: int, quantity: int) -> dict[str, Any]:
    if not settings.hotmail143_api_key:
        raise RuntimeError("HOTMAIL143_API_KEY is not set in .env")
    idem_key = f"bot-{uuid.uuid4()}"
    res = await _request(
        "POST",
        "/orders",
        json_body={"product_id": int(product_id), "quantity": int(quantity)},
        extra_headers={"Idempotency-Key": idem_key},
    )
    return res.get("data", {})


async def lookup_otp_by_email(email: str, refresh: bool = True) -> dict[str, Any]:
    if not settings.hotmail143_api_key:
        raise RuntimeError("HOTMAIL143_API_KEY is not set in .env")
    res = await _request(
        "GET",
        "/otp-orders/lookup",
        params={"email": email.strip(), "refresh": "true" if refresh else "false"},
    )
    return res.get("data", {})


async def fetch_code_by_link_or_uid(link_or_uid: str) -> dict[str, Any]:
    raw = link_or_uid.strip()
    if "----" in raw:
        raw = raw.split("----", 1)[1].strip()
    uid = raw
    if raw.startswith("http"):
        parsed = urlparse(raw)
        qs = parse_qs(parsed.query)
        uid = qs.get("uid", [parsed.path.rstrip("/").split("/")[-1]])[0]

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{BASE_URL}/code/fetch", params={"uid": uid})
        resp.raise_for_status()
        return resp.json()
