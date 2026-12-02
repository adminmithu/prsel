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
    bkash_number: str
    bkash_type: str
    nagad_number: str
    nagad_type: str
    rocket_number: str
    rocket_type: str
    min_deposit: float
    support_username: str
    sms_webhook_port: int
    sms_webhook_secret: str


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
    bkash_number=os.getenv("BKASH_NUMBER", "017XXXXXXXX"),
    bkash_type=os.getenv("BKASH_TYPE", "Personal (Send Money)"),
    nagad_number=os.getenv("NAGAD_NUMBER", "018XXXXXXXX"),
    nagad_type=os.getenv("NAGAD_TYPE", "Personal (Send Money)"),
    rocket_number=os.getenv("ROCKET_NUMBER", "019XXXXXXXXX"),
    rocket_type=os.getenv("ROCKET_TYPE", "Personal (Send Money)"),
    min_deposit=float(os.getenv("MIN_DEPOSIT", "100")),
    support_username=os.getenv("SUPPORT_USERNAME", "ProPROXYASellerSupport").lstrip("@"),
    sms_webhook_port=int(os.getenv("PORT") or os.getenv("SMS_WEBHOOK_PORT", "8080")),
    sms_webhook_secret=os.getenv("SMS_WEBHOOK_SECRET", "pro_proxya_sms_2026"),
)
