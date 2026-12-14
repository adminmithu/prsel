import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _parse_int_list(raw: str) -> list[int]:
    result: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            result.append(int(part))
    return result


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: list[int]
    db_path: str
    provider_mode: str
    proxy_seller_api_key: str
    h143_api_key: str
    hotmail143_api_key: str
    mail_markup_percent: float
    currency_symbol: str
    usd_to_bdt_rate: float
    markup_percent: float
    min_deposit: float
    support_username: str
    web_port: int
    bot_public_url: str
    piprapay_base_url: str
    piprapay_api_key: str
    getsmsweb_api_key: str
    getsmsweb_buy_action: str
    getsmsweb_status_action: str
    getsmsweb_cancel_action: str


settings = Settings(
    bot_token=os.getenv("BOT_TOKEN", ""),
    admin_ids=_parse_int_list(os.getenv("ADMIN_IDS", "")),
    db_path=os.getenv("DB_PATH", "proxyseller.db"),
    provider_mode=os.getenv("PROVIDER_MODE", "mock").lower(),
    proxy_seller_api_key=os.getenv("PROXY_SELLER_API_KEY", ""),
    h143_api_key=os.getenv("H143_API_KEY", ""),
    hotmail143_api_key=os.getenv("HOTMAIL143_API_KEY", ""),
    mail_markup_percent=float(os.getenv("MAIL_MARKUP_PERCENT", "25.0")),
    currency_symbol=os.getenv("CURRENCY_SYMBOL", "৳"),
    usd_to_bdt_rate=float(os.getenv("USD_TO_BDT_RATE", "125.0")),
    markup_percent=float(os.getenv("MARKUP_PERCENT", "25.0")),
    min_deposit=float(os.getenv("MIN_DEPOSIT", "100")),
    support_username=os.getenv("SUPPORT_USERNAME", "ProPROXYASellerSupport").lstrip("@"),
    web_port=int(
        os.getenv("PORT")
        or os.getenv("WEB_PORT")
        or os.getenv("SMS_WEBHOOK_PORT", "8080")
    ),
    bot_public_url=(
        os.getenv("BOT_PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL", "")
    ).rstrip("/"),
    piprapay_base_url=os.getenv(
        "PIPRAPAY_BASE_URL", "https://sandbox.piprapay.com"
    ).rstrip("/"),
    piprapay_api_key=os.getenv("PIPRAPAY_API_KEY", ""),
    getsmsweb_api_key=os.getenv("GETSMSWEB_API_KEY", ""),
    getsmsweb_buy_action=os.getenv("GETSMSWEB_BUY_ACTION", ""),
    getsmsweb_status_action=os.getenv("GETSMSWEB_STATUS_ACTION", ""),
    getsmsweb_cancel_action=os.getenv("GETSMSWEB_CANCEL_ACTION", ""),
)
