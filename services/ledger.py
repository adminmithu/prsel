from datetime import datetime, timezone
from pathlib import Path
from config import settings
import database as db

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


def _ensure_logs_dir() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def get_today_log_path() -> Path:
    _ensure_logs_dir()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = LOGS_DIR / f"sales_{today}.txt"
    if not path.exists():
        header = (
            "======================================================================\n"
            f"PRO PROXYA SELLER — DAILY SALES & PROFIT LEDGER ({today})\n"
            "======================================================================\n"
        )
        path.write_text(header, encoding="utf-8")
    return path


def append_log_line(line: str) -> Path:
    path = get_today_log_path()
    now_t = datetime.now(timezone.utc).strftime("%H:%M:%S")
    with path.open("a", encoding="utf-8") as f:
        f.write(f"[{now_t}] {line}\n")
    return path


async def build_date_report_txt(
    start_date: str, end_date: str
) -> tuple[str, bytes, dict]:
    """Build a complete .txt accounting report for start_date..end_date (YYYY-MM-DD)."""
    data = await db.get_ledger_rows(start_date, end_date)
    all_stats = await db.get_admin_stats()
    sym = settings.currency_symbol

    acc_orders = data["account_orders"]
    deposits = data["deposits"]

    total_cost = sum(float(o["cost_total"]) for o in acc_orders)
    total_sell = sum(float(o["sell_total"]) for o in acc_orders)
    total_profit = sum(float(o["profit"]) for o in acc_orders)
    total_dep = sum(float(d["amount"]) for d in deposits)

    lines = [
        "======================================================================",
        f"PRO PROXYA SELLER — ACCOUNTING REPORT ({start_date} to {end_date})",
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "======================================================================",
        "",
        "--- ORDERS ---",
    ]
    if not acc_orders:
        lines.append("(No orders in this period)")
    for o in acc_orders:
        ts = str(o["created_at"])[:19].replace("T", " ")
        lines.append(
            f"[{ts}] ORDER #{o['id']} | User: {o['user_id']} | "
            f"{o['product_title']} ({o['quantity']}x) | "
            f"Cost: {sym}{o['cost_total']:.2f} | Sell: {sym}{o['sell_total']:.2f} | "
            f"Profit: +{sym}{o['profit']:.2f} | {o['status']}"
        )

    lines.extend(["", "--- APPROVED DEPOSITS ---"])
    if not deposits:
        lines.append("(No approved deposits in this period)")
    for d in deposits:
        ts = str(d["created_at"])[:19].replace("T", " ")
        lines.append(
            f"[{ts}] DEPOSIT #{d['id']} | User: {d['user_id']} | "
            f"{str(d['method']).upper()} | +{sym}{d['amount']:.2f} | TrxID: {d['trx_id']}"
        )

    lines.extend(
        [
            "",
            "----------------------------------------------------------------------",
            f"PERIOD SUMMARY ({start_date} to {end_date}):",
            f"  Orders Count:     {len(acc_orders)}",
            f"  Approved Deposit: {sym}{total_dep:.2f}",
            f"  Total Cost:       {sym}{total_cost:.2f}",
            f"  Total Sell:       {sym}{total_sell:.2f}",
            f"  NET PROFIT:       +{sym}{total_profit:.2f}",
            "----------------------------------------------------------------------",
            "ALL-TIME TOTALS:",
            f"  Total Users:      {all_stats['users_count']}",
            f"  Total Mail Sales: {all_stats['account_orders_count']} ({sym}{all_stats['account_orders_revenue']:.2f})",
            f"  All-Time Profit:  +{sym}{all_stats['account_orders_profit']:.2f}",
            f"  Total Deposits:   {sym}{all_stats['approved_deposits_total']:.2f}",
            "======================================================================",
        ]
    )

    filename = f"report_{start_date}_to_{end_date}.txt"
    content = "\n".join(lines).encode("utf-8")
    summary = {
        "orders": len(acc_orders),
        "deposits": total_dep,
        "cost": total_cost,
        "sell": total_sell,
        "profit": total_profit,
    }
    return filename, content, summary
