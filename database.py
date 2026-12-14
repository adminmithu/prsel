import json
from datetime import datetime, timezone
from typing import Any, Optional
import aiosqlite
from config import settings


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


async def init_db() -> None:
    async with aiosqlite.connect(settings.db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                balance REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                method TEXT NOT NULL,
                amount REAL NOT NULL,
                sender_number TEXT NOT NULL,
                trx_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                admin_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                proxy_type TEXT NOT NULL,
                country TEXT NOT NULL,
                period_days INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                total_price REAL NOT NULL,
                proxies_json TEXT NOT NULL,
                provider_order_id TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS account_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                upstream_order_id INTEGER,
                product_id INTEGER NOT NULL,
                product_title TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                cost_total REAL NOT NULL,
                sell_total REAL NOT NULL,
                profit REAL NOT NULL,
                accounts_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'completed',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS otp_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                upstream_order_id TEXT NOT NULL,
                service_id TEXT NOT NULL,
                service_name TEXT NOT NULL,
                country TEXT,
                phone_number TEXT NOT NULL,
                otp_code TEXT,
                cost_price REAL NOT NULL,
                sell_price REAL NOT NULL,
                profit REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id)
            )
            """
        )
        try:
            await db.execute(
                "ALTER TABLE users ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0"
            )
        except Exception:
            pass
        try:
            await db.execute(
                "ALTER TABLE deposits ADD COLUMN pp_id TEXT"
            )
        except Exception:
            pass
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_deposits_pp_id ON deposits (pp_id)"
        )
        await db.commit()


async def upsert_user(
    telegram_id: int, username: Optional[str], full_name: str
) -> dict[str, Any]:
    now = _utcnow()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, balance, created_at)
            VALUES (?, ?, ?, 0.0, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
            """,
            (telegram_id, username, full_name, now),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else {}


async def get_user(telegram_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def add_balance(telegram_id: int, amount: float) -> Optional[float]:
    async with aiosqlite.connect(settings.db_path) as db:
        await db.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE telegram_id = ?",
            (amount, telegram_id),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT balance FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        row = await cursor.fetchone()
        return float(row[0]) if row else None


async def deduct_balance_if_sufficient(telegram_id: int, amount: float) -> bool:
    async with aiosqlite.connect(settings.db_path) as db:
        cursor = await db.execute(
            """
            UPDATE users
            SET balance = ROUND(balance - ?, 2)
            WHERE telegram_id = ? AND balance >= ?
            """,
            (amount, telegram_id, amount),
        )
        await db.commit()
        return cursor.rowcount > 0


async def create_deposit(
    user_id: int, method: str, amount: float, sender_number: str, trx_id: str
) -> dict[str, Any]:
    now = _utcnow()
    clean_trx = trx_id.strip().upper()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        dup = await db.execute(
            "SELECT id FROM deposits WHERE UPPER(trx_id) = ? AND status IN ('pending', 'approved')",
            (clean_trx,),
        )
        if await dup.fetchone():
            raise ValueError("This Transaction ID has already been submitted.")

        cursor = await db.execute(
            """
            INSERT INTO deposits (user_id, method, amount, sender_number, trx_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (user_id, method.lower(), amount, sender_number.strip(), clean_trx, now, now),
        )
        await db.commit()
        row_cur = await db.execute("SELECT * FROM deposits WHERE id = ?", (cursor.lastrowid,))
        row = await row_cur.fetchone()
        return dict(row) if row else {}


async def update_deposit_status(
    deposit_id: int, new_status: str, admin_note: str = ""
) -> Optional[dict[str, Any]]:
    now = _utcnow()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            UPDATE deposits
            SET status = ?, admin_note = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (new_status, admin_note, now, deposit_id),
        )
        if cursor.rowcount == 0:
            await db.commit()
            return None

        row_cur = await db.execute("SELECT * FROM deposits WHERE id = ?", (deposit_id,))
        deposit = await row_cur.fetchone()
        if deposit and new_status == "approved":
            await db.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE telegram_id = ?",
                (deposit["amount"], deposit["user_id"]),
            )
        await db.commit()
        return dict(deposit) if deposit else None


async def get_user_deposits(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM deposits WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def get_pending_deposits(limit: int = 10) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT d.*, u.username, u.full_name
            FROM deposits d
            LEFT JOIN users u ON d.user_id = u.telegram_id
            WHERE d.status = 'pending'
            ORDER BY d.id ASC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def create_order(
    user_id: int,
    provider: str,
    proxy_type: str,
    country: str,
    period_days: int,
    quantity: int,
    total_price: float,
    proxies: list[dict[str, Any]],
    provider_order_id: str,
    expires_at: str,
) -> dict[str, Any]:
    now = _utcnow()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            INSERT INTO orders (
                user_id, provider, proxy_type, country, period_days, quantity,
                total_price, proxies_json, provider_order_id, status, expires_at, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                user_id,
                provider,
                proxy_type,
                country,
                period_days,
                quantity,
                total_price,
                json.dumps(proxies),
                provider_order_id,
                expires_at,
                now,
            ),
        )
        await db.commit()
        row_cur = await db.execute("SELECT * FROM orders WHERE id = ?", (cursor.lastrowid,))
        row = await row_cur.fetchone()
        return _format_order(dict(row)) if row else {}


async def get_user_orders(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [_format_order(dict(r)) for r in rows]


async def get_admin_stats() -> dict[str, Any]:
    async with aiosqlite.connect(settings.db_path) as db:
        users_count = (await (await db.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        orders_row = await (
            await db.execute("SELECT COUNT(*), COALESCE(SUM(total_price), 0) FROM orders")
        ).fetchone()
        pending_row = await (
            await db.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM deposits WHERE status = 'pending'"
            )
        ).fetchone()
        approved_total = (
            await (
                await db.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM deposits WHERE status = 'approved'"
                )
            ).fetchone()
        )[0]
        acc_row = await (
            await db.execute(
                "SELECT COUNT(*), COALESCE(SUM(sell_total), 0), COALESCE(SUM(profit), 0) FROM account_orders"
            )
        ).fetchone()

        return {
            "users_count": users_count,
            "orders_count": orders_row[0],
            "orders_revenue": round(float(orders_row[1]), 2),
            "account_orders_count": acc_row[0],
            "account_orders_revenue": round(float(acc_row[1]), 2),
            "account_orders_profit": round(float(acc_row[2]), 2),
            "pending_deposits_count": pending_row[0],
            "pending_deposits_amount": round(float(pending_row[1]), 2),
            "approved_deposits_total": round(float(approved_total), 2),
        }


async def create_account_order(
    user_id: int,
    upstream_order_id: int,
    product_id: int,
    product_title: str,
    quantity: int,
    cost_total: float,
    sell_total: float,
    accounts: list[str],
    status: str,
) -> dict[str, Any]:
    now = _utcnow()
    profit = round(sell_total - cost_total, 2)
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            INSERT INTO account_orders (
                user_id, upstream_order_id, product_id, product_title, quantity,
                cost_total, sell_total, profit, accounts_json, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                upstream_order_id,
                product_id,
                product_title,
                quantity,
                cost_total,
                sell_total,
                profit,
                json.dumps(accounts),
                status,
                now,
            ),
        )
        await db.commit()
        row_cur = await db.execute(
            "SELECT * FROM account_orders WHERE id = ?", (cursor.lastrowid,)
        )
        row = await row_cur.fetchone()
        return _format_account_order(dict(row)) if row else {}


async def get_user_account_orders(
    user_id: int, limit: int = 8
) -> list[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM account_orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [_format_account_order(dict(r)) for r in rows]


async def get_user_proxy_account_orders(
    user_id: int, limit: int = 5
) -> list[dict[str, Any]]:
    """Return account_orders that are proxy purchases (contain 4-part ip:port:user:pass or 'proxy' in title)."""
    all_orders = await get_user_account_orders(user_id, limit=25)
    proxies = []
    for o in all_orders:
        first = str(o["accounts"][0]) if o.get("accounts") else ""
        if "proxy" in str(o.get("product_title", "")).lower() or len(first.split(":")) == 4:
            proxies.append(o)
        if len(proxies) >= limit:
            break
    return proxies


async def create_piprapay_deposit(
    user_id: int, amount: float, pp_id: str = ""
) -> dict[str, Any]:
    now = _utcnow()
    clean_pp = str(pp_id or "").strip()
    trx_placeholder = clean_pp or f"PP-PENDING-{int(datetime.now(timezone.utc).timestamp())}"
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            INSERT INTO deposits (
                user_id, method, amount, sender_number, trx_id, pp_id, status, created_at, updated_at
            )
            VALUES (?, 'piprapay', ?, 'PipraPay', ?, ?, 'pending', ?, ?)
            """,
            (user_id, round(float(amount), 2), trx_placeholder, clean_pp or None, now, now),
        )
        await db.commit()
        row_cur = await db.execute("SELECT * FROM deposits WHERE id = ?", (cursor.lastrowid,))
        row = await row_cur.fetchone()
        return dict(row) if row else {}


async def attach_piprapay_id(deposit_id: int, pp_id: str) -> None:
    now = _utcnow()
    clean_pp = str(pp_id).strip()
    if not clean_pp:
        return
    async with aiosqlite.connect(settings.db_path) as db:
        await db.execute(
            """
            UPDATE deposits
            SET pp_id = ?, trx_id = ?, updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (clean_pp, clean_pp, now, deposit_id),
        )
        await db.commit()


async def get_deposit_by_pp_id(pp_id: str) -> Optional[dict[str, Any]]:
    clean_pp = str(pp_id).strip()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM deposits WHERE pp_id = ? OR trx_id = ? ORDER BY id DESC LIMIT 1",
            (clean_pp, clean_pp),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def complete_piprapay_deposit(
    *,
    pp_id: str,
    deposit_id: Optional[int] = None,
    user_id: Optional[int] = None,
    amount: float,
    method: str = "piprapay",
    sender_number: str = "",
    trx_id: str = "",
    admin_note: str = "Auto-verified via PipraPay",
) -> tuple[Optional[dict[str, Any]], bool]:
    """
    Idempotently mark a PipraPay deposit as approved and credit user balance.
    Returns (deposit_dict, newly_approved).
    """
    now = _utcnow()
    clean_pp = str(pp_id).strip()
    clean_trx = (trx_id or clean_pp).strip().upper()
    clean_method = (method or "piprapay").strip().lower()
    clean_sender = (sender_number or "PipraPay").strip()
    credit_amount = round(float(amount), 2)

    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        dep = None
        if deposit_id:
            cur = await db.execute("SELECT * FROM deposits WHERE id = ?", (int(deposit_id),))
            dep = await cur.fetchone()
        if not dep and clean_pp:
            cur = await db.execute(
                "SELECT * FROM deposits WHERE pp_id = ? OR trx_id = ? ORDER BY id DESC LIMIT 1",
                (clean_pp, clean_pp),
            )
            dep = await cur.fetchone()

        if dep:
            if dep["status"] == "approved":
                return dict(dep), False
            if dep["status"] != "pending":
                return dict(dep), False

            upd = await db.execute(
                """
                UPDATE deposits
                SET status = 'approved',
                    method = ?,
                    amount = ?,
                    sender_number = ?,
                    trx_id = ?,
                    pp_id = COALESCE(pp_id, ?),
                    admin_note = ?,
                    updated_at = ?
                WHERE id = ? AND status = 'pending'
                """,
                (
                    clean_method,
                    credit_amount,
                    clean_sender,
                    clean_trx,
                    clean_pp or None,
                    admin_note,
                    now,
                    dep["id"],
                ),
            )
            if upd.rowcount == 0:
                await db.commit()
                cur2 = await db.execute("SELECT * FROM deposits WHERE id = ?", (dep["id"],))
                row2 = await cur2.fetchone()
                return (dict(row2) if row2 else None), False

            await db.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE telegram_id = ?",
                (credit_amount, dep["user_id"]),
            )
            await db.commit()
            cur2 = await db.execute("SELECT * FROM deposits WHERE id = ?", (dep["id"],))
            row2 = await cur2.fetchone()
            return (dict(row2) if row2 else None), True

        if not user_id:
            return None, False

        ins = await db.execute(
            """
            INSERT INTO deposits (
                user_id, method, amount, sender_number, trx_id, pp_id, status, admin_note, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'approved', ?, ?, ?)
            """,
            (
                int(user_id),
                clean_method,
                credit_amount,
                clean_sender,
                clean_trx,
                clean_pp or None,
                admin_note,
                now,
                now,
            ),
        )
        await db.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE telegram_id = ?",
            (credit_amount, int(user_id)),
        )
        await db.commit()
        cur2 = await db.execute("SELECT * FROM deposits WHERE id = ?", (ins.lastrowid,))
        row2 = await cur2.fetchone()
        return (dict(row2) if row2 else None), True


async def get_all_user_ids() -> list[int]:
    async with aiosqlite.connect(settings.db_path) as db:
        cursor = await db.execute("SELECT telegram_id FROM users")
        rows = await cursor.fetchall()
        return [int(r[0]) for r in rows]


async def get_setting(key: str, default: str) -> str:
    async with aiosqlite.connect(settings.db_path) as db:
        cursor = await db.execute(
            "SELECT value FROM bot_settings WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        return str(row[0]) if row else default


async def set_setting(key: str, value: str) -> None:
    async with aiosqlite.connect(settings.db_path) as db:
        await db.execute(
            """
            INSERT INTO bot_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        await db.commit()


async def set_user_banned(telegram_id: int, banned: bool) -> None:
    async with aiosqlite.connect(settings.db_path) as db:
        await db.execute(
            "UPDATE users SET is_banned = ? WHERE telegram_id = ?",
            (1 if banned else 0, telegram_id),
        )
        await db.commit()


async def get_user_summary(telegram_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        u_cur = await db.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        )
        user = await u_cur.fetchone()
        if not user:
            return None

        px_count = (
            await (
                await db.execute(
                    "SELECT COUNT(*) FROM orders WHERE user_id = ?", (telegram_id,)
                )
            ).fetchone()
        )[0]
        acc_row = await (
            await db.execute(
                "SELECT COUNT(*), COALESCE(SUM(sell_total), 0) FROM account_orders WHERE user_id = ?",
                (telegram_id,),
            )
        ).fetchone()
        dep_total = (
            await (
                await db.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM deposits WHERE user_id = ? AND status = 'approved'",
                    (telegram_id,),
                )
            ).fetchone()
        )[0]

        res = dict(user)
        res["proxy_orders"] = px_count
        res["account_orders"] = acc_row[0]
        res["account_spent"] = round(float(acc_row[1]), 2)
        res["total_deposited"] = round(float(dep_total), 2)
        return res


async def get_ledger_rows(start_date: str, end_date: str) -> dict[str, Any]:
    """Fetch orders and deposits between YYYY-MM-DD dates (inclusive)."""
    start_iso = f"{start_date}T00:00:00"
    end_iso = f"{end_date}T23:59:59.999999"
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        acc_cur = await db.execute(
            """
            SELECT * FROM account_orders
            WHERE created_at >= ? AND created_at <= ?
            ORDER BY id ASC
            """,
            (start_iso, end_iso),
        )
        account_orders = [dict(r) for r in await acc_cur.fetchall()]

        dep_cur = await db.execute(
            """
            SELECT * FROM deposits
            WHERE created_at >= ? AND created_at <= ? AND status = 'approved'
            ORDER BY id ASC
            """,
            (start_iso, end_iso),
        )
        deposits = [dict(r) for r in await dep_cur.fetchall()]

        return {
            "account_orders": account_orders,
            "deposits": deposits,
        }


def _format_account_order(row: dict[str, Any]) -> dict[str, Any]:
    try:
        row["accounts"] = json.loads(row.pop("accounts_json", "[]"))
    except json.JSONDecodeError:
        row["accounts"] = []
    return row


def _format_order(row: dict[str, Any]) -> dict[str, Any]:
    try:
        row["proxies"] = json.loads(row.pop("proxies_json", "[]"))
    except json.JSONDecodeError:
        row["proxies"] = []
    return row


async def create_otp_order(
    *,
    user_id: int,
    upstream_order_id: str,
    service_id: str,
    service_name: str,
    country: str,
    phone_number: str,
    cost_price: float,
    sell_price: float,
) -> dict[str, Any]:
    now = _utcnow()
    profit = round(float(sell_price) - float(cost_price), 2)
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            INSERT INTO otp_orders (
                user_id, upstream_order_id, service_id, service_name, country,
                phone_number, cost_price, sell_price, profit, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?)
            """,
            (
                user_id,
                str(upstream_order_id),
                str(service_id),
                service_name,
                country,
                phone_number,
                round(float(cost_price), 2),
                round(float(sell_price), 2),
                profit,
                now,
                now,
            ),
        )
        await db.commit()
        row_cur = await db.execute("SELECT * FROM otp_orders WHERE id = ?", (cur.lastrowid,))
        row = await row_cur.fetchone()
        return dict(row) if row else {}


async def get_otp_order(order_id: int) -> Optional[dict[str, Any]]:
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM otp_orders WHERE id = ?", (order_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def update_otp_order_code(order_id: int, otp_code: str) -> Optional[dict[str, Any]]:
    now = _utcnow()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            "UPDATE otp_orders SET otp_code = ?, status = 'completed', updated_at = ? WHERE id = ?",
            (otp_code, now, order_id),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM otp_orders WHERE id = ?", (order_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def cancel_and_refund_otp_order(order_id: int) -> tuple[Optional[dict[str, Any]], bool]:
    now = _utcnow()
    async with aiosqlite.connect(settings.db_path) as db:
        db.row_factory = aiosqlite.Row
        upd = await db.execute(
            "UPDATE otp_orders SET status = 'cancelled', updated_at = ? WHERE id = ? AND status = 'waiting'",
            (now, order_id),
        )
        if upd.rowcount == 0:
            await db.commit()
            cur = await db.execute("SELECT * FROM otp_orders WHERE id = ?", (order_id,))
            row = await cur.fetchone()
            return (dict(row) if row else None), False

        cur = await db.execute("SELECT * FROM otp_orders WHERE id = ?", (order_id,))
        order = await cur.fetchone()
        if order:
            await db.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE telegram_id = ?",
                (order["sell_price"], order["user_id"]),
            )
        await db.commit()
        return (dict(order) if order else None), True
