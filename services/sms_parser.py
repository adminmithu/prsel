import re
from typing import Optional


def parse_bd_payment_sms(sender: str, text: str) -> Optional[dict]:
    """
    Parse incoming bKash / Nagad received-money SMS into:
    {"method": "bkash"|"nagad", "amount": float, "trx_id": str, "sender_number": str}
    Returns None if not a valid received-money SMS.
    """
    if not text:
        return None

    low_sender = (sender or "").lower()
    low_text = text.lower()

    if "rocket" in low_sender or "dbbl" in low_sender or "16216" in low_sender or "rocket" in low_text or "dbbl" in low_text:
        method = "rocket"
    elif "nagad" in low_sender or "txnid" in low_text or "nagad" in low_text:
        method = "nagad"
    elif "bkash" in low_sender or "trxid" in low_text or "received tk" in low_text:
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
