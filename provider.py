from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
import random
import string
from typing import Any
import httpx
from config import settings


def _rand_token(length: int = 8) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(random.choice(alphabet) for _ in range(length))


class ProxyProvider(ABC):
    name: str

    @abstractmethod
    async def get_packages(self) -> list[dict[str, Any]]:
        """Return available proxy packages."""

    @abstractmethod
    async def get_package(self, package_id: str) -> dict[str, Any]:
        """Return a single package by ID."""

    @abstractmethod
    async def purchase_package(
        self, package_id: str, quantity: int = 1
    ) -> dict[str, Any]:
        """Purchase a package and return order details + proxy credentials."""


class H143ProxyProvider(ProxyProvider):
    name = "h143"

    PACKAGES = [
        {
            "id": "h143_200mb",
            "label": "⚡ H143 - 200 MB",
            "data_label": "200 MB",
            "price": 7.0,
            "validity_days": 30,
        },
        {
            "id": "h143_500mb",
            "label": "⚡ H143 - 500 MB",
            "data_label": "500 MB",
            "price": 20.0,
            "validity_days": 30,
        },
        {
            "id": "h143_1gb",
            "label": "⚡ H143 - 1 GB",
            "data_label": "1 GB",
            "price": 50.0,
            "validity_days": 30,
        },
        {
            "id": "h143_5gb",
            "label": "⚡ H143 - 5 GB",
            "data_label": "5 GB",
            "price": 115.0,
            "validity_days": 30,
        },
        {
            "id": "h143_10gb",
            "label": "⚡ H143 - 10 GB",
            "data_label": "10 GB",
            "price": 230.0,
            "validity_days": 30,
        },
    ]

    async def get_packages(self) -> list[dict[str, Any]]:
        return self.PACKAGES

    async def get_package(self, package_id: str) -> dict[str, Any]:
        pkg = next((p for p in self.PACKAGES if p["id"] == package_id), None)
        if not pkg:
            raise ValueError(f"Package not found: {package_id}")
        return pkg

    async def purchase_package(
        self, package_id: str, quantity: int = 1
    ) -> dict[str, Any]:
        pkg = await self.get_package(package_id)
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=pkg["validity_days"])
        ).isoformat()
        order_id = f"H143-{_rand_token(6).upper()}"

        proxies = []
        for _ in range(max(1, quantity)):
            ip = f"{random.randint(45, 198)}.{random.randint(10, 240)}.{random.randint(1, 254)}.{random.randint(2, 250)}"
            http_port = random.randint(10000, 49999)
            username = f"h143_{_rand_token(6)}"
            password = _rand_token(10)
            proxies.append(
                {
                    "ip": ip,
                    "http_port": http_port,
                    "username": username,
                    "password": password,
                    "formatted": f"{ip}:{http_port}:{username}:{password}",
                }
            )

        return {
            "provider": self.name,
            "provider_order_id": order_id,
            "package": pkg,
            "expires_at": expires_at,
            "total_price": round(pkg["price"] * quantity, 2),
            "proxies": proxies,
        }


def get_provider() -> ProxyProvider:
    return H143ProxyProvider()


async def fetch_h143_usage(raw_username: str) -> dict[str, Any]:
    """
    Fetch live MB usage stats from h143.xyz/stats.
    Accepts full proxy line (ip:port:user-country-US:pass), user-country-US, or plain username.
    """
    if not settings.h143_api_key:
        raise ValueError("H143_API_KEY is not configured in .env")

    clean = raw_username.strip().splitlines()[0].strip()
    if ":" in clean:
        parts = [p.strip() for p in clean.split(":")]
        if len(parts) >= 3:
            clean = parts[2]
    if "-country-" in clean:
        clean = clean.split("-country-", 1)[0].strip()
    if not clean:
        raise ValueError("Invalid username")

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://h143.xyz/stats",
            params={"api_key": settings.h143_api_key, "username": clean},
        )
        resp.raise_for_status()
        data = resp.json()

    if "mb_purchased" not in data:
        raise ValueError(data.get("error") or data.get("message") or "Username not found")

    return data
