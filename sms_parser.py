import re
from typing import Optional


_OFFICIAL_BKASH = {"bkash"}
_OFFICIAL_NAGAD = {"nagad"}
_OFFICIAL_ROCKET = {"16216", "rocket", "dbbl"}


def parse_bd_payment_sms(sender: str, text: str) -> Optional[dict]:
    """
    Parse incoming bKash / Nagad / Rocket received-money SMS into:
    {"method": "bkash"|"nagad"|"rocket", "amount": float, "trx_id": str, "sender_number": str}
    Rejects personal phone numbers so scammers cannot spoof payment SMS.
    """
    if not text or not sender:
        return None

    clean_sender = sender.strip().lower()
    low_text = text.lower()

    if clean_sender in _OFFICIAL_ROCKET:
        method = "rocket"
    elif clean_sender in _OFFICIAL_NAGAD:
        method = "nagad"
    elif clean_sender in _OFFICIAL_BKASH:
        method = "bkash"
    else:
        return None

    # Ignore cash-out / send-money / payment-out SMS
    if "you have sent" in low_text or "cash out" in low_text or "paid tk" in low_text:
        return None

    amt_match = re.search(
        r"(?:received|amount[:\s]*|tk\.?\s*)([\d,]+(?:\.\d{1,2})?)",
        text,
        flags=re.IGNORECASE,
    )
    # Prefer explicit "Tk <amount>" if present
    tk_match = re.search(
        r"Tk\.?\s*([\d,]+(?:\.\d{1,2})?)", text, flags=re.IGNORECASE
    )
    raw_amt = (tk_match or amt_match).group(1) if (tk_match or amt_match) else None
    if not raw_amt:
        return None
    amount = float(raw_amt.replace(",", ""))

    trx_match = re.search(
        r"(?:TrxID|TxnID|Trx\s*ID|Txn\s*ID)[:\s]*([A-Za-z0-9]{6,20})",
        text,
        flags=re.IGNORECASE,
    )
    if not trx_match:
        return None
    trx_id = trx_match.group(1).upper()

    phone_match = re.search(r"(?:\+?88)?(01[3-9]\d{8})", text)
    sender_number = phone_match.group(1) if phone_match else ""

    return {
        "method": method,
        "amount": amount,
        "trx_id": trx_id,
        "sender_number": sender_number,
    }
