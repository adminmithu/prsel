import asyncio
from datetime import datetime, timedelta, timezone
import html
import json
import logging
import traceback
from typing import Any, Optional

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)

from config import settings
import database as db
import keyboards as kb
from services import hotmail143, ledger
from services.provider import fetch_h143_usage, get_provider
from services import piprapay

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pro_proxya_seller")

router = Router()
_maintenance_mode: bool = False
_bot_instance: Optional[Bot] = None
_bot_username: str = ""
_disabled_groups: set[str] = set()
_disabled_otp: set[str] = set()


async def _alert_admins(bot: Bot, text: str) -> None:
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception as exc:
            logger.error("Failed to alert admin %s: %s", admin_id, exc)


async def _send_accounting_backup(bot: Bot, reason: str = "Manual Backup") -> None:
    if not settings.admin_ids:
        return
    stats = await db.get_admin_stats()
    sym = settings.currency_symbol
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    caption = (
        f"📒 <b>ACCOUNTING &amp; DB BACKUP</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>Reason:</b> {html.escape(reason)}\n"
        f"🕒 <b>Time:</b> {now_str}\n\n"
        f"<blockquote>👥 <b>Users:</b> {stats['users_count']}\n"
        f"📧 <b>Mail Sales:</b> {stats['account_orders_count']} ({sym}{stats['account_orders_revenue']:.2f})\n"
        f"📈 <b>Net Profit:</b> <b>{sym}{stats['account_orders_profit']:.2f}</b>\n"
        f"✅ <b>Approved Deposits:</b> {sym}{stats['approved_deposits_total']:.2f}\n"
        f"⏳ <b>Pending Deposits:</b> {stats['pending_deposits_count']} ({sym}{stats['pending_deposits_amount']:.2f})</blockquote>"
    )
    for admin_id in settings.admin_ids:
        try:
            doc = FSInputFile(settings.db_path, filename="proxyseller_backup.db")
            await bot.send_document(admin_id, doc, caption=caption)
        except Exception:
            await _alert_admins(bot, caption)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        fname, txt_bytes, _ = await ledger.build_date_report_txt(today, today)
        for admin_id in settings.admin_ids:
            try:
                await bot.send_document(
                    admin_id,
                    BufferedInputFile(txt_bytes, filename=fname),
                    caption=f"📄 <b>Daily .txt Ledger ({today})</b>",
                )
            except Exception:
                pass
    except Exception:
        pass


async def _send_today_log_on_problem(bot: Bot, caption: str) -> None:
    await _alert_admins(bot, caption)
    log_path = ledger.get_today_log_path()
    for admin_id in settings.admin_ids:
        try:
            await bot.send_document(
                admin_id,
                FSInputFile(str(log_path), filename=log_path.name),
                caption="📎 <b>Today's Real-Time Sales Log</b>",
            )
        except Exception:
            pass


async def _daily_24h_report_loop(bot: Bot) -> None:
    while True:
        await asyncio.sleep(86400)
        try:
            end_d = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            start_d = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(
                "%Y-%m-%d"
            )
            fname, txt_bytes, summary = await ledger.build_date_report_txt(
                start_d, end_d
            )
            sym = settings.currency_symbol
            cap = (
                f"🕛 <b>24-HOUR AUTO ACCOUNTING REPORT</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📅 <b>Period:</b> {start_d} → {end_d}\n"
                f"📦 <b>Orders:</b> {summary['orders']} | 💳 <b>Sell:</b> {sym}{summary['sell']:.2f}\n"
                f"📈 <b>Net Profit:</b> <b>+{sym}{summary['profit']:.2f}</b>\n"
                f"💰 <b>Deposits:</b> {sym}{summary['deposits']:.2f}"
            )
            for admin_id in settings.admin_ids:
                try:
                    await bot.send_document(
                        admin_id,
                        BufferedInputFile(txt_bytes, filename=fname),
                        caption=cap,
                    )
                except Exception:
                    pass
        except Exception as exc:
            logger.error("24h report error: %s", exc)


@router.errors()
async def on_bot_error(event: ErrorEvent, bot: Bot) -> None:
    tb = "".join(
        traceback.format_exception(
            type(event.exception), event.exception, event.exception.__traceback__
        )
    )
    short_tb = html.escape(tb[-1200:])
    logger.exception("Unhandled bot error: %s", event.exception)
    await _send_today_log_on_problem(
        bot,
        f"🚨 <b>BOT ERROR / CRASH ALERT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"❗ <b>Error:</b> <code>{html.escape(str(event.exception))}</code>\n\n"
        f"<pre>{short_tb}</pre>",
    )


@router.message.outer_middleware()
async def _guard_message_middleware(handler: Any, event: Message, data: dict[str, Any]) -> Any:
    uid = event.from_user.id if event.from_user else 0
    if not _is_admin(uid):
        if _maintenance_mode:
            await event.answer(
                "🔧 <b>Maintenance Mode</b>\n\n"
                "বটটি বর্তমানে আপডেট/মেইনটেন্যান্সে আছে। অনুগ্রহ করে কিছুক্ষণ পর আবার চেষ্টা করুন।"
            )
            return None
        user = await db.get_user(uid)
        if user and user.get("is_banned"):
            await event.answer("🚫 Your account has been suspended by Admin.")
            return None
    return await handler(event, data)


@router.callback_query.outer_middleware()
async def _guard_callback_middleware(
    handler: Any, event: CallbackQuery, data: dict[str, Any]
) -> Any:
    uid = event.from_user.id if event.from_user else 0
    if not _is_admin(uid):
        if _maintenance_mode:
            await event.answer("🔧 Bot is under maintenance. Try again later.", show_alert=True)
            return None
        user = await db.get_user(uid)
        if user and user.get("is_banned"):
            await event.answer("🚫 Your account is suspended.", show_alert=True)
            return None
    return await handler(event, data)


class DepositStates(StatesGroup):
    waiting_amount = State()


class UsageStates(StatesGroup):
    waiting_username = State()


class OtpStates(StatesGroup):
    waiting_target = State()


class AdminStates(StatesGroup):
    waiting_bal_user = State()
    waiting_bal_amount = State()
    waiting_cut_user = State()
    waiting_cut_amount = State()
    waiting_find_user = State()
    waiting_broadcast = State()
    waiting_markup = State()


def _is_admin(user_id: int) -> bool:
    return user_id in settings.admin_ids


async def _ensure_user(message: Message) -> dict[str, Any]:
    u = message.from_user
    return await db.upsert_user(
        telegram_id=u.id,
        username=u.username,
        full_name=u.full_name,
    )


async def _notify_admins_deposit(
    bot: Bot, deposit: dict[str, Any], user: dict[str, Any]
) -> None:
    if not settings.admin_ids:
        logger.warning("ADMIN_IDS is empty! Deposit #%s waiting in DB.", deposit["id"])
        return

    username = f"@{user['username']}" if user.get("username") else "No username"
    full_name = html.escape(user.get("full_name") or "User")
    sym = settings.currency_symbol
    text = (
        f"💳 <b>New Deposit Request #{deposit['id']}</b>\n\n"
        f"👤 <b>User:</b> {full_name} ({username})\n"
        f"🆔 <b>User ID:</b> <code>{deposit['user_id']}</code>\n"
        f"🏦 <b>Method:</b> {deposit['method'].upper()}\n"
        f"💵 <b>Amount:</b> {sym}{deposit['amount']:.2f}\n"
        f"📱 <b>Sender:</b> <code>{html.escape(deposit['sender_number'])}</code>\n"
        f"🧾 <b>TrxID:</b> <code>{html.escape(deposit['trx_id'])}</code>"
    )
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=text,
                reply_markup=kb.deposit_admin_kb(deposit["id"]),
            )
        except Exception as exc:
            logger.error("Failed to notify admin %s: %s", admin_id, exc)


# ── BASIC COMMANDS & CANCEL ───────────────────────────────────────────


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = await _ensure_user(message)
    sym = settings.currency_symbol
    await message.answer(
        f"👋 Welcome to <b>Pro PROXYA Seller</b>, <b>{html.escape(message.from_user.full_name)}</b>!\n\n"
        f"🌐 High-speed <b>Proxy, VPN, Gmail, Edu Mail &amp; Outlook Accounts</b> with instant delivery.\n"
        f"💳 Easy deposit via <b>bKash, Nagad &amp; Rocket</b>.\n\n"
        f"🆔 <b>Your ID:</b> <code>{user['telegram_id']}</code> | 💰 <b>Balance:</b> <b>{sym}{user['balance']:.2f}</b>\n\n"
        f"👇 Use the menu below to get started:",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )


@router.message(Command("myid"))
async def cmd_myid(message: Message) -> None:
    await message.answer(
        f"🆔 Your Telegram ID: <code>{message.from_user.id}</code>"
    )


@router.message(F.text == "❌ Cancel")
async def msg_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Cancelled. Back to main menu.",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )


# ── REPLY KEYBOARD MENU HANDLERS ──────────────────────────────────────


@router.message(F.text == "💳 Wallet")
async def msg_wallet(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = await _ensure_user(message)
    sym = settings.currency_symbol
    await message.answer(
        f"👛 <b>Your Wallet</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Name:</b> {html.escape(user['full_name'])}\n"
        f"🆔 <b>User ID:</b> <code>{user['telegram_id']}</code>\n"
        f"💰 <b>Balance:</b> <b>{sym}{user['balance']:.2f}</b>\n\n"
        f"👇 Select a payment method to add money:",
        reply_markup=kb.wallet_kb(),
    )


async def _render_orders_tab(user_id: int, tab: str) -> tuple[str, Any]:
    if tab == "accounts":
        orders = await db.get_user_account_orders(user_id, limit=5)
        if not orders:
            return (
                "📧 <b>YOUR PURCHASED ACCOUNTS</b>\n\nNo account orders yet.",
                kb.orders_tabs_kb("accounts"),
            )
        blocks = ["📧 <b>YOUR PURCHASED ACCOUNTS</b>\n━━━━━━━━━━━━━━━━━━━━━━"]
        for o in orders:
            lines = "\n".join(_format_account_line(a) for a in o["accounts"][:5])
            if len(o["accounts"]) > 5:
                lines += f"\n<i>...+{len(o['accounts']) - 5} more</i>"
            blocks.append(
                f"<blockquote>🔹 <b>Order #{o['id']}</b> · {html.escape(o['product_title'])} ({o['quantity']}x)\n"
                f"{lines}</blockquote>"
            )
        return "\n".join(blocks), kb.orders_tabs_kb("accounts")

    if tab == "deposits":
        deposits = await db.get_user_deposits(user_id, limit=8)
        if not deposits:
            return (
                "📜 <b>DEPOSIT HISTORY</b>\n\nNo deposit requests yet.",
                kb.orders_tabs_kb("deposits"),
            )
        sym = settings.currency_symbol
        icons = {"pending": "⏳", "approved": "✅", "rejected": "❌"}
        lines = ["📜 <b>DEPOSIT HISTORY</b>\n━━━━━━━━━━━━━━━━━━━━━━"]
        for d in deposits:
            ico = icons.get(d["status"], "•")
            lines.append(
                f"{ico} <b>#{d['id']}</b> {d['method'].upper()} · {sym}{d['amount']:.2f} "
                f"| <code>{html.escape(d['trx_id'])}</code> — <b>{d['status'].upper()}</b>"
            )
        return "\n".join(lines), kb.orders_tabs_kb("deposits")

    # Default: proxies tab (pulls proxy orders from account_orders + legacy orders)
    proxy_acc_orders = await db.get_user_proxy_account_orders(user_id, limit=5)
    legacy_orders = await db.get_user_orders(user_id, limit=5)
    if not proxy_acc_orders and not legacy_orders:
        return (
            "🌐 <b>YOUR ACTIVE PROXIES</b>\n\nNo proxy orders yet. Tap <b>🛍️ Shop</b> to buy!",
            kb.my_proxies_kb([]),
        )

    blocks = ["🌐 <b>YOUR ACTIVE PROXIES</b>\n━━━━━━━━━━━━━━━━━━━━━━"]
    usage_targets: list[dict[str, Any]] = []
    for o in proxy_acc_orders:
        first_line = str(o["accounts"][0]) if o.get("accounts") else ""
        blocks.append(
            f"🔹 <b>Order #{o['id']}</b> · <b>{html.escape(o['product_title'])}</b> ({o['quantity']}x)\n"
            f"{_format_account_line(first_line)}"
        )
        usage_targets.append({"id": o["id"], "source": "acc"})
    for o in legacy_orders:
        exp = o["expires_at"][:10]
        px = o["proxies"][0] if o["proxies"] else {}
        blocks.append(
            f"<blockquote>🔹 <b>Order #{o['id']}</b> · {html.escape(o['proxy_type'])} ({html.escape(o['country'])})\n"
            f"⏳ <b>Expires:</b> {exp}\n"
            f"📋 <code>{html.escape(px.get('formatted', ''))}</code></blockquote>"
        )
        usage_targets.append({"id": o["id"], "source": "legacy"})

    return "\n".join(blocks), kb.my_proxies_kb(usage_targets)


@router.message(F.text == "📦 Orders")
async def msg_orders(message: Message) -> None:
    text, markup = await _render_orders_tab(message.from_user.id, "proxies")
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("ord_tab:"))
async def cb_ord_tab(callback: CallbackQuery) -> None:
    tab = callback.data.split(":", 1)[1]
    text, markup = await _render_orders_tab(callback.from_user.id, tab)
    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except Exception:
        pass
    await callback.answer()


def _format_mb(mb: float) -> str:
    if mb >= 1024:
        return f"{mb:.0f} MB ({mb / 1024:.2f} GB)"
    return f"{mb:.0f} MB"


def _format_usage_card(data: dict[str, Any]) -> str:
    purchased = float(data.get("mb_purchased", 0))
    used = float(data.get("mb_used", 0))
    remaining = float(data.get("mb_remaining", 0))
    used_pct = float(data.get("mb_used_percentage", 0))
    rem_pct = float(data.get("mb_remaining_percentage", 0))
    username = html.escape(str(data.get("username", "")))

    filled = max(0, min(10, round(rem_pct / 10)))
    bar = "🟩" * filled + "⬜" * (10 - filled)
    status_emoji = "✅ ডাটা চালু আছে" if remaining > 0 else "❌ ডাটা শেষ হয়ে গেছে"

    return (
        f"📊 <b>LIVE PROXY DATA USAGE</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Username:</b> <code>{username}</code>\n"
        f"📡 <b>স্ট্যাটাস:</b> {status_emoji}\n\n"
        f"<blockquote>📦 <b>মোট ডাটা:</b> {_format_mb(purchased)}\n"
        f"🔥 <b>ব্যবহৃত (Used):</b> {_format_mb(used)} ({used_pct:.1f}%)\n"
        f"💧 <b>বাকি আছে (Remaining):</b> <b>{_format_mb(remaining)} ({rem_pct:.1f}%)</b></blockquote>\n\n"
        f"🔋 <b>Remaining Bar:</b>\n{bar} <b>{rem_pct:.0f}%</b>"
    )


_USAGE_GUIDE_BN = (
    "📊 <b>প্রক্সি ডাটা / MB চেকার</b>\n"
    "━━━━━━━━━━━━━━━━━━━━━━\n"
    "<blockquote><b>কীভাবে চেক করবেন:</b>\n"
    "১️⃣ আপনার প্রক্সির <b>Username</b> টি কপি করে এখানে পাঠান।\n"
    "📌 উদাহরণ: <code>qwb1uso89xg354thwolt</code>\n\n"
    "২️⃣ ইউজারনেমের শেষে <code>-country-US</code> বা অন্য কোনো দেশের নাম থাকলে সেটিসহ দিলেও অটোমেটিক কাজ করবে!</blockquote>\n\n"
    "👇 এখন আপনার <b>Username</b> লিখুন বা পেস্ট করুন:"
)


@router.message(F.text == "📊 MB Check")
async def msg_check_usage(message: Message, state: FSMContext) -> None:
    await state.set_state(UsageStates.waiting_username)
    await message.answer(_USAGE_GUIDE_BN, reply_markup=kb.cancel_kb())


@router.callback_query(F.data == "usage_manual")
async def cb_usage_manual(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(UsageStates.waiting_username)
    await callback.message.answer(_USAGE_GUIDE_BN, reply_markup=kb.cancel_kb())
    await callback.answer()


@router.message(UsageStates.waiting_username)
async def fsm_usage_username(message: Message, state: FSMContext) -> None:
    raw_user = (message.text or "").strip()
    try:
        data = await fetch_h143_usage(raw_user)
    except Exception as exc:
        await message.answer(
            f"❌ <b>ডাটা চেক করা যায়নি:</b> {html.escape(str(exc))}\n\n"
            f"সঠিক Username দিয়ে আবার চেষ্টা করুন অথবা <b>❌ Cancel</b> চাপুন।"
        )
        return

    await state.clear()
    await message.answer(
        _format_usage_card(data),
        reply_markup=kb.usage_result_kb(data["username"]),
    )
    await message.answer(
        "👇 মেইন মেনু:",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )


@router.callback_query(F.data.startswith("usage_order:"))
async def cb_usage_order(callback: CallbackQuery) -> None:
    order_id = int(callback.data.split(":", 1)[1])
    username = ""

    # Check account_orders first (Hotmail143 proxy orders)
    acc_orders = await db.get_user_account_orders(callback.from_user.id, limit=25)
    acc_match = next((o for o in acc_orders if o["id"] == order_id), None)
    if acc_match and acc_match.get("accounts"):
        username = str(acc_match["accounts"][0])
    else:
        orders = await db.get_user_orders(callback.from_user.id, limit=20)
        order = next((o for o in orders if o["id"] == order_id), None)
        if order and order.get("proxies"):
            username = order["proxies"][0].get("username", "")

    if not username:
        await callback.answer("Order not found.", show_alert=True)
        return

    await callback.answer("Checking live usage...")
    try:
        data = await fetch_h143_usage(username)
    except Exception as exc:
        await callback.message.answer(
            f"❌ <b>Order #{order_id} এর ডাটা পাওয়া যায়নি:</b> {html.escape(str(exc))}"
        )
        return

    await callback.message.answer(
        _format_usage_card(data),
        reply_markup=kb.usage_result_kb(data["username"]),
    )


@router.callback_query(F.data.startswith("usage_recheck:"))
async def cb_usage_recheck(callback: CallbackQuery) -> None:
    username = callback.data.split(":", 1)[1]
    await callback.answer("Refreshing...")
    try:
        data = await fetch_h143_usage(username)
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)
        return

    try:
        await callback.message.edit_text(
            _format_usage_card(data),
            reply_markup=kb.usage_result_kb(data["username"]),
        )
    except Exception:
        pass


@router.message(F.text == "📜 History")
async def msg_history(message: Message) -> None:
    deposits = await db.get_user_deposits(message.from_user.id, limit=10)
    if not deposits:
        await message.answer("📜 No deposit history yet.")
        return

    sym = settings.currency_symbol
    icons = {"pending": "⏳", "approved": "✅", "rejected": "❌"}
    lines = ["📜 <b>Recent Deposit History:</b>\n"]
    for d in deposits:
        ico = icons.get(d["status"], "•")
        lines.append(
            f"{ico} <b>#{d['id']}</b> {d['method'].upper()} · {sym}{d['amount']:.2f} "
            f"| <code>{html.escape(d['trx_id'])}</code> — <b>{d['status'].upper()}</b>"
        )
    await message.answer("\n".join(lines))


@router.message(F.text == "💬 Support")
async def msg_support(message: Message) -> None:
    await message.answer(
        f"💬 <b>Pro PROXYA Seller Support</b>\n\n"
        f"Need help with an order or deposit?\n"
        f"📩 Contact: @{settings.support_username}\n"
        f"🆔 Include your User ID: <code>{message.from_user.id}</code>"
    )


@router.message(F.text == "📖 How to Use")
async def msg_how_to_use(message: Message) -> None:
    await message.answer(
        "📖 <b>Pro PROXYA Seller — ব্যবহারের নিয়ম</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "<blockquote>1️⃣ <b>টাকা অ্যাড করুন:</b> <code>💳 Wallet</code> → bKash/Nagad/Rocket বেছে নিয়ে টাকা পাঠিয়ে TrxID দিন (সাথে সাথে অটো অ্যাড হবে)।\n\n"
        "2️⃣ <b>প্রোডাক্ট কিনুন:</b> <code>🛍️ Shop</code> থেকে ক্যাটাগরি বেছে নিন অথবা <code>🔍 Search Any Product</code> দিয়ে সার্চ করে ➕/➖ দিয়ে কিনুন।\n\n"
        "3️⃣ <b>ডাটা চেক:</b> <code>📊 MB Check</code>-এ আপনার প্রক্সির Username দিয়ে বাকি MB/GB দেখুন।\n\n"
        "4️⃣ <b>OTP কোড:</b> <code>🔐 OTP</code>-তে Email বা Read Link দিয়ে ভেরিফিকেশন কোড দেখুন।</blockquote>"
    )


@router.message(F.text == "💬 Support")
async def msg_support(message: Message) -> None:
    await message.answer(
        f"💬 <b>Pro PROXYA Seller Support</b>\n\n"
        f"Need help with an order or deposit?\n"
        f"📩 Contact: @{settings.support_username}\n"
        f"🆔 Include your User ID: <code>{message.from_user.id}</code>"
    )


@router.message(F.text == "📖 How to Use")
async def msg_how_to_use(message: Message) -> None:
    await message.answer(
        "📖 <b>Pro PROXYA Seller — ব্যবহারের নিয়ম</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "<blockquote>1️⃣ <b>টাকা অ্যাড করুন:</b> <code>💳 Wallet</code> → bKash/Nagad/Rocket বেছে নিয়ে টাকা পাঠিয়ে TrxID দিন (সাথে সাথে অটো অ্যাড হবে)।\n\n"
        "2️⃣ <b>প্রোডাক্ট কিনুন:</b> <code>🛍️ Shop</code> থেকে ক্যাটাগরি বেছে নিন অথবা <code>🔍 Search Any Product</code> দিয়ে সার্চ করে ➕/➖ দিয়ে কিনুন।\n\n"
        "3️⃣ <b>ডাটা চেক:</b> <code>📊 MB Check</code>-এ আপনার প্রক্সির Username দিয়ে বাকি MB/GB দেখুন।\n\n"
        "4️⃣ <b>OTP কোড:</b> <code>🔐 OTP</code>-তে Email বা Read Link দিয়ে ভেরিফিকেশন কোড দেখুন।</blockquote>"
    )


def _format_account_line(raw: str) -> str:
    """Format an account or proxy line with separate click-to-copy code blocks."""
    line = raw.strip()
    if "----" in line:
        parts = [p.strip() for p in line.split("----", 1)]
        return f"📧 <code>{html.escape(parts[0])}</code> | 🔗 <code>{html.escape(parts[1])}</code>"
    if "|" in line:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2:
            extra = " | ".join(f"<code>{html.escape(x)}</code>" for x in parts[2:])
            base = f"📧 <code>{html.escape(parts[0])}</code> | 🔑 <code>{html.escape(parts[1])}</code>"
            return f"{base} | {extra}" if extra else base
    if ":" in line:
        parts = [x.strip() for x in line.split(":")]
        if len(parts) == 4:
            return (
                f"<blockquote>🌐 <b>IP   :</b> <code>{html.escape(parts[0])}</code>\n"
                f"🔌 <b>Port :</b> <code>{html.escape(parts[1])}</code>\n"
                f"👤 <b>User :</b> <code>{html.escape(parts[2])}</code>\n"
                f"🔑 <b>Pass :</b> <code>{html.escape(parts[3])}</code></blockquote>\n"
                f"📋 <code>{html.escape(line)}</code>"
            )
        if len(parts) == 2:
            return f"📧 <code>{html.escape(parts[0])}</code> | 🔑 <code>{html.escape(parts[1])}</code>"
    return f"<code>{html.escape(line)}</code>"


@router.message(F.text == "📧 Buy Mail / Accounts")
async def msg_buy_mail(message: Message) -> None:
    await _ensure_user(message)
    try:
        categories = await hotmail143.list_categories()
    except Exception as exc:
        await message.answer(f"❌ Could not load categories: {html.escape(str(exc))}")
        return

    if not categories:
        await message.answer("📭 No categories available right now.")
        return

    await message.answer(
        "📧 <b>Pro PROXYA Seller — Mail &amp; Accounts</b>\n\nSelect a category:",
        reply_markup=kb.mail_categories_kb(categories),
    )


@router.callback_query(F.data == "mail_back_cats")
async def cb_mail_back_cats(callback: CallbackQuery) -> None:
    try:
        categories = await hotmail143.list_categories()
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)
        return

    await callback.message.edit_text(
        "📧 <b>Pro PROXYA Seller — Mail &amp; Accounts</b>\n\nSelect a category:",
        reply_markup=kb.mail_categories_kb(categories),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mail_cat:"))
async def cb_mail_cat(callback: CallbackQuery) -> None:
    _, slug, raw_page = callback.data.split(":", 2)
    page = int(raw_page)
    try:
        res = await hotmail143.list_products(category_slug=slug, page=page, per_page=8)
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)
        return

    items = res["items"]
    if not items:
        await callback.answer("No in-stock products in this category.", show_alert=True)
        return

    await callback.message.edit_text(
        f"📁 <b>Category:</b> {html.escape(slug.upper())}\n\nSelect a product:",
        reply_markup=kb.mail_products_kb(
            items,
            slug,
            res["meta"],
            hotmail143.apply_reseller_markup,
            settings.currency_symbol,
        ),
    )
    await callback.answer()


async def _build_mail_product_card(
    product_id: int, user_id: int, quantity: Optional[int] = None
) -> tuple[str, Any]:
    prod = await hotmail143.get_product(product_id)
    packs = prod.get("packs")
    max_qty = int(prod.get("max_quantity") or 100)

    if quantity is None:
        if packs:
            avail = [int(pk["quantity"]) for pk in packs if pk.get("available")]
            quantity = avail[0] if avail else int(packs[0]["quantity"])
        else:
            quantity = 1

    cost_unit = float(prod.get("your_price", prod.get("price", 0)))
    sell_unit = hotmail143.apply_reseller_markup(cost_unit)
    sell_total = round(sell_unit * quantity, 2)

    user = await db.get_user(user_id)
    balance = user["balance"] if user else 0.0
    has_balance = balance >= sell_total
    sym = settings.currency_symbol

    status_line = (
        "✅ <i>Ready for instant delivery</i>"
        if has_balance
        else f"⚠️ <i>Insufficient balance — Need {sym}{sell_total - balance:.2f} more</i>"
    )

    text = (
        f"📧 <b>{html.escape(str(prod.get('title', 'Product')))}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<blockquote>📦 <b>In Stock:</b> {prod.get('stock', 0)} pcs\n"
        f"⚡ <b>Delivery:</b> {str(prod.get('delivery', 'instant')).title()}\n"
        f"💵 <b>Unit Price:</b> {sym}{sell_unit:.2f}</blockquote>\n\n"
        f"🔢 <b>Quantity:</b> {quantity}x\n"
        f"💳 <b>Total Price:</b> <b>{sym}{sell_total:.2f}</b>\n"
        f"💰 <b>Your Balance:</b> <code>{sym}{balance:.2f}</code>\n"
        f"{status_line}"
    )
    markup = kb.mail_confirm_kb(product_id, quantity, max_qty, packs, has_balance)
    return text, markup


@router.callback_query(F.data.startswith("mail_prod:"))
async def cb_mail_prod(callback: CallbackQuery) -> None:
    product_id = int(callback.data.split(":", 1)[1])
    try:
        text, markup = await _build_mail_product_card(product_id, callback.from_user.id)
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)
        return

    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@router.callback_query(F.data.startswith("mail_qty:"))
async def cb_mail_qty(callback: CallbackQuery) -> None:
    _, raw_pid, raw_qty = callback.data.split(":", 2)
    product_id = int(raw_pid)
    quantity = max(1, int(raw_qty))
    try:
        text, markup = await _build_mail_product_card(
            product_id, callback.from_user.id, quantity
        )
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)
        return

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except Exception:
        pass
    await callback.answer(f"Quantity: {quantity}")


@router.callback_query(F.data.startswith("mail_buy:"))
async def cb_mail_buy(callback: CallbackQuery) -> None:
    _, raw_pid, raw_qty = callback.data.split(":", 2)
    product_id = int(raw_pid)
    quantity = int(raw_qty)
    user_id = callback.from_user.id

    await callback.answer("Placing order...")
    try:
        prod = await hotmail143.get_product(product_id)
    except Exception as exc:
        await callback.message.edit_text(f"❌ Error: {html.escape(str(exc))}")
        return

    cost_unit = float(prod.get("your_price", prod.get("price", 0)))
    cost_total = round(cost_unit * quantity, 2)
    sell_unit = hotmail143.apply_reseller_markup(cost_unit)
    sell_total = round(sell_unit * quantity, 2)

    deducted = await db.deduct_balance_if_sufficient(user_id, sell_total)
    if not deducted:
        await callback.message.edit_text(
            "⚠️ Insufficient balance! Please deposit first via <b>💳 Add Money</b>.",
            reply_markup=kb.wallet_kb(),
        )
        return

    try:
        upstream = await hotmail143.place_order(product_id, quantity)
    except Exception as exc:
        await db.add_balance(user_id, sell_total)
        await callback.message.edit_text(
            f"❌ Order failed (your balance was refunded): {html.escape(str(exc))}"
        )
        ledger.append_log_line(
            f"FAILED | User: {user_id} | Product: {prod.get('title', product_id)} ({quantity}x) | Refunded: {settings.currency_symbol}{sell_total:.2f} | Reason: {exc}"
        )
        await _send_today_log_on_problem(
            callback.bot,
            f"⚠️ <b>FAILED ORDER ALERT (Refunded)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>User ID:</b> <code>{user_id}</code>\n"
            f"📧 <b>Product:</b> {html.escape(str(prod.get('title', product_id)))} ({quantity}x)\n"
            f"❗ <b>Reason:</b> <code>{html.escape(str(exc))}</code>",
        )
        return

    accounts = upstream.get("accounts", [])
    actual_cost = float(upstream.get("total", cost_total))
    order = await db.create_account_order(
        user_id=user_id,
        upstream_order_id=int(upstream.get("id", 0)),
        product_id=product_id,
        product_title=str(prod.get("title", "Account")),
        quantity=quantity,
        cost_total=actual_cost,
        sell_total=sell_total,
        accounts=accounts,
        status=str(upstream.get("status", "completed")),
    )
    ledger.append_log_line(
        f"ORDER #{order['id']} | User: {user_id} | {order['product_title']} ({quantity}x) | "
        f"Cost: {settings.currency_symbol}{actual_cost:.2f} | Sell: {settings.currency_symbol}{sell_total:.2f} | "
        f"Profit: +{settings.currency_symbol}{order['profit']:.2f} | {order['status']}"
    )

    sym = settings.currency_symbol
    updated_user = await db.get_user(user_id)
    new_bal = updated_user["balance"] if updated_user else 0.0

    acc_preview = "\n".join(_format_account_line(a) for a in accounts[:15])
    if len(accounts) > 15:
        acc_preview += f"\n<i>...and {len(accounts) - 15} more</i>"

    await callback.message.edit_text(
        f"🎉 <b>MAIL ORDER CONFIRMED — #{order['id']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Product:</b> <b>{html.escape(order['product_title'])}</b>\n"
        f"<blockquote>🔢 <b>Quantity:</b> {quantity}x | <b>Status:</b> {order['status']}</blockquote>\n"
        f"💳 <b>Paid:</b> {sym}{sell_total:.2f} | 💰 <b>Balance:</b> {sym}{new_bal:.2f}\n\n"
        f"🔑 <b>DELIVERED CREDENTIALS:</b>\n{acc_preview}",
        reply_markup=kb.order_success_kb(product_id),
    )
    if len(accounts) > 5:
        txt_bytes = "\n".join(accounts).encode("utf-8")
        doc = BufferedInputFile(txt_bytes, filename=f"order_{order['id']}.txt")
        await callback.message.answer_document(
            doc, caption=f"📄 Full {len(accounts)} accounts for Order #{order['id']}"
        )


@router.message(F.text == "📬 My Accounts")
async def msg_my_accounts(message: Message) -> None:
    orders = await db.get_user_account_orders(message.from_user.id, limit=5)
    if not orders:
        await message.answer(
            "📬 You haven't purchased any mail/accounts yet.\nTap <b>📧 Buy Mail / Accounts</b> to order!"
        )
        return

    blocks = ["📬 <b>YOUR PURCHASED ACCOUNTS</b>\n━━━━━━━━━━━━━━━━━━━━━━"]
    for o in orders:
        lines = "\n".join(f"<code>{html.escape(a)}</code>" for a in o["accounts"][:5])
        if len(o["accounts"]) > 5:
            lines += f"\n<i>...+{len(o['accounts']) - 5} more</i>"
        blocks.append(
            f"<blockquote>🔹 <b>Order #{o['id']}</b> · {html.escape(o['product_title'])} ({o['quantity']}x)\n"
            f"{lines}</blockquote>"
        )
    await message.answer("\n".join(blocks))


# ── OTP / VERIFICATION CODE READER ────────────────────────────────────

_OTP_GUIDE_BN = (
    "🔐 <b>OTP / ভেরিফিকেশন কোড রিডার</b>\n"
    "━━━━━━━━━━━━━━━━━━━━━━\n"
    "<blockquote><b>কীভাবে কোড চেক করবেন:</b>\n"
    "১️⃣ আপনার কেনা <b>Email Address</b> (যেমন <code>user@gmail.com</code>) পাঠান,\n"
    "অথবা\n"
    "২️⃣ Gmail OTP-এর <b>Read Link / UID</b> (<code>----</code> এর পরের অংশ) পেস্ট করুন।</blockquote>\n\n"
    "👇 এখন আপনার Email বা Read Link পাঠান:"
)


async def _fetch_otp_display(raw_target: str) -> str:
    cleaned = raw_target.strip()
    if "@" in cleaned and "----" not in cleaned and not cleaned.startswith("http"):
        data = await hotmail143.lookup_otp_by_email(cleaned, refresh=True)
        status = str(data.get("status", "waiting")).upper()
        code = data.get("code")
        email = html.escape(str(data.get("email", cleaned)))
        code_line = (
            f"🔑 <b>OTP Code:</b> <code>{html.escape(str(code))}</code>"
            if code
            else "⏳ <i>Code not received yet. Tap Refresh in a few seconds.</i>"
        )
        return (
            f"🔐 <b>OTP RESULT</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📧 <b>Email:</b> <code>{email}</code>\n"
            f"📡 <b>Status:</b> {status}\n"
            f"{code_line}"
        )

    res = await hotmail143.fetch_code_by_link_or_uid(cleaned)
    c_num = res.get("code")
    if c_num == 0 and res.get("data", {}).get("code"):
        otp_val = html.escape(str(res["data"]["code"]))
        return (
            f"🔐 <b>OTP CODE RECEIVED</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔑 <b>Code:</b> <code>{otp_val}</code>"
        )
    if c_num == 601:
        return "⏳ <b>অপেক্ষা করুন...</b> কোড এখনো আসেনি। ৫-১০ সেকেন্ড পর <b>🔄 Refresh Code</b> চাপুন।"
    return f"⚠️ <b>Status ({c_num}):</b> {html.escape(str(res.get('message', 'No code available')))}"


@router.message(F.text == "🔐 OTP")
async def msg_get_otp(message: Message, state: FSMContext) -> None:
    await state.set_state(OtpStates.waiting_target)
    await message.answer(_OTP_GUIDE_BN, reply_markup=kb.cancel_kb())


@router.callback_query(F.data == "otp_another")
async def cb_otp_another(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(OtpStates.waiting_target)
    await callback.message.answer(_OTP_GUIDE_BN, reply_markup=kb.cancel_kb())
    await callback.answer()


@router.message(OtpStates.waiting_target)
async def fsm_otp_target(message: Message, state: FSMContext) -> None:
    target = (message.text or "").strip()
    try:
        text = await _fetch_otp_display(target)
    except Exception as exc:
        await message.answer(
            f"❌ <b>কোড আনা যায়নি:</b> {html.escape(str(exc))}\n\nসঠিক Email বা Link দিয়ে আবার চেষ্টা করুন অথবা <b>❌ Cancel</b> চাপুন।"
        )
        return

    await state.clear()
    await message.answer(text, reply_markup=kb.otp_refresh_kb(target))
    await message.answer(
        "👇 মেইন মেনু:",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )


@router.callback_query(F.data.startswith("otp_refresh:"))
async def cb_otp_refresh(callback: CallbackQuery) -> None:
    target = callback.data.split(":", 1)[1]
    await callback.answer("Checking...")
    try:
        text = await _fetch_otp_display(target)
        await callback.message.edit_text(text, reply_markup=kb.otp_refresh_kb(target))
    except Exception as exc:
        await callback.answer(f"Error: {exc}", show_alert=True)


# ── BUY PROXY INLINE FLOW ─────────────────────────────────────────────


def _categorize_group(cat_name: str) -> str:
    n = cat_name.lower()
    if "proxy" in n:
        return "proxy"
    if "vpn" in n:
        return "vpn"
    if "edu" in n:
        return "edu"
    if "gmail" in n:
        return "gmail"
    if "hotmail" in n or "outlook" in n or "gmx" in n or "mail" in n:
        return "outlook"
    return "other"


_GROUP_TITLES = {
    "proxy": "🌐 Proxy Packages & Store",
    "vpn": "🛡️ VPN Accounts",
    "gmail": "📧 Gmail & Gmail OTP",
    "edu": "🎓 Edu Mail Accounts",
    "outlook": "📨 Hotmail, Outlook & Mail",
    "other": "📱 Social & Other Accounts",
}


@router.message(F.text == "🛍️ Shop")
async def msg_shop(message: Message) -> None:
    await _ensure_user(message)
    await message.answer(
        "🛍️ <b>PRO PROXYA SELLER — STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 রিয়েল-টাইম সার্চ করতে <b>Search Any Product</b> চাপুন অথবা নিচের ক্যাটাগরি বেছে নিন:",
        reply_markup=kb.shop_home_kb(_disabled_groups),
    )


@router.callback_query(F.data == "shop_home")
async def cb_shop_home(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "🛍️ <b>PRO PROXYA SELLER — STORE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 রিয়েল-টাইম সার্চ করতে <b>Search Any Product</b> চাপুন অথবা নিচের ক্যাটাগরি বেছে নিন:",
        reply_markup=kb.shop_home_kb(_disabled_groups),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("shop_grp:"))
async def cb_shop_group(callback: CallbackQuery) -> None:
    group_key = callback.data.split(":", 1)[1]
    if group_key in _disabled_groups:
        await callback.answer("⛔ This product category is currently disabled by Admin.", show_alert=True)
        return
    if group_key == "otp":
        await _render_otp_services_page(callback, page=1)
        return
    try:
        categories = await hotmail143.list_categories()
    except Exception:
        categories = []

    matched = [c for c in categories if _categorize_group(c["name"]) == group_key]
    if not matched:
        await callback.answer("No products in this category right now.", show_alert=True)
        return

    title = _GROUP_TITLES.get(group_key, "🛍️ Category")
    await callback.message.edit_text(
        f"<b>{title}</b>\n━━━━━━━━━━━━━━━━━━━━━━\nSelect a sub-category:",
        reply_markup=kb.shop_group_kb(matched),
    )
    await callback.answer()




async def _render_otp_services_page(callback: CallbackQuery, page: int = 1) -> None:
    if "otp" in _disabled_groups:
        await callback.answer("⛔ Virtual OTP is currently disabled by Admin.", show_alert=True)
        return
    if not settings.getsmsweb_api_key:
        await callback.answer(
            "⚠️ GETSMSWEB_API_KEY is not configured yet.", show_alert=True
        )
        return
    try:
        raw_services = await getsmsweb.get_services()
    except Exception as exc:
        await callback.answer(f"❌ GetSmsWeb error: {exc}", show_alert=True)
        return

    services = [
        s
        for s in raw_services
        if str(s.get("id") or s.get("service_id") or "") not in _disabled_otp
    ]
    if not services:
        await callback.message.edit_text(
            "📲 <b>Virtual OTP Numbers (GetSmsWeb)</b>\n\nNo active services available right now.",
            reply_markup=kb.shop_home_kb(_disabled_groups),
        )
        await callback.answer()
        return

    per_page = 8
    total_pages = max(1, (len(services) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    slice_items = services[(page - 1) * per_page : page * per_page]

    await callback.message.edit_text(
        f"📲 <b>Virtual OTP Numbers (GetSmsWeb)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📄 Page <b>{page}/{total_pages}</b> ({len(services)} services)\n"
        f"👇 Select a service to buy a virtual number:",
        reply_markup=kb.otp_services_kb(
            slice_items,
            page=page,
            total_pages=total_pages,
            price_fn=getsmsweb.apply_otp_markup,
            currency_symbol=settings.currency_symbol,
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("gs_page:"))
async def cb_gs_page(callback: CallbackQuery) -> None:
    page = int(callback.data.split(":", 1)[1])
    await _render_otp_services_page(callback, page=page)


@router.callback_query(F.data.startswith("gs_prod:"))
async def cb_gs_prod(callback: CallbackQuery) -> None:
    sid = callback.data.split(":", 1)[1]
    if "otp" in _disabled_groups or sid in _disabled_otp:
        await callback.answer("⛔ This service is currently disabled by Admin.", show_alert=True)
        return
    try:
        services = await getsmsweb.get_services()
    except Exception as exc:
        await callback.answer(f"❌ Error: {exc}", show_alert=True)
        return

    svc = next(
        (s for s in services if str(s.get("id") or s.get("service_id") or "") == sid),
        None,
    )
    if not svc:
        await callback.answer("Service not found.", show_alert=True)
        return

    name = str(svc.get("name") or svc.get("service_name") or "Service")
    country = str(svc.get("country") or svc.get("country_name") or "Global")
    cost = float(svc.get("price") or svc.get("cost") or 0)
    sell = getsmsweb.apply_otp_markup(cost)
    stock = svc.get("stock") or svc.get("count") or "Available"

    user = await db.get_user(callback.from_user.id)
    bal = user["balance"] if user else 0.0
    has_bal = bal >= sell
    sym = settings.currency_symbol

    await callback.message.edit_text(
        f"📲 <b>{html.escape(name)} ({html.escape(country)})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>Price:</b> <b>{sym}{sell:.2f}</b>\n"
        f"📦 <b>Stock:</b> {html.escape(str(stock))}\n"
        f"💰 <b>Your Balance:</b> <code>{sym}{bal:.2f}</code>\n\n"
        f"{'✅ Ready to buy!' if has_bal else f'⚠️ Need {sym}{sell - bal:.2f} more'}",
        reply_markup=kb.otp_confirm_kb(sid, has_bal),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("gs_buy:"))
async def cb_gs_buy(callback: CallbackQuery) -> None:
    sid = callback.data.split(":", 1)[1]
    if "otp" in _disabled_groups or sid in _disabled_otp:
        await callback.answer("⛔ This service is currently disabled.", show_alert=True)
        return
    if not settings.getsmsweb_buy_action:
        await callback.answer(
            "⚠️ GETSMSWEB_BUY_ACTION is not set yet. Configure it in .env from your GetSmsWeb API docs.",
            show_alert=True,
        )
        return

    try:
        services = await getsmsweb.get_services()
    except Exception as exc:
        await callback.answer(f"❌ Error: {exc}", show_alert=True)
        return

    svc = next(
        (s for s in services if str(s.get("id") or s.get("service_id") or "") == sid),
        None,
    )
    if not svc:
        await callback.answer("Service not found.", show_alert=True)
        return

    name = str(svc.get("name") or svc.get("service_name") or "Service")
    country = str(svc.get("country") or svc.get("country_name") or "Global")
    cost = float(svc.get("price") or svc.get("cost") or 0)
    sell = getsmsweb.apply_otp_markup(cost)

    user_id = callback.from_user.id
    if not await db.deduct_balance_if_sufficient(user_id, sell):
        await callback.message.edit_text(
            "⚠️ Insufficient balance! Please deposit first via <b>💳 Add Money</b>.",
            reply_markup=kb.wallet_kb(),
        )
        return

    try:
        res = await getsmsweb.buy_global_number(sid)
    except Exception as exc:
        await db.add_balance(user_id, sell)
        await callback.message.edit_text(
            f"❌ Number purchase failed (balance refunded): <code>{html.escape(str(exc))}</code>"
        )
        return

    phone = str(res.get("number") or res.get("phone") or res.get("phone_number") or "Unknown")
    up_id = str(res.get("id") or res.get("order_id") or res.get("activation_id") or "")
    order = await db.create_otp_order(
        user_id=user_id,
        upstream_order_id=up_id,
        service_id=sid,
        service_name=name,
        country=country,
        phone_number=phone,
        cost_price=cost,
        sell_price=sell,
    )
    sym = settings.currency_symbol
    await callback.message.edit_text(
        f"📲 <b>VIRTUAL NUMBER ACTIVATED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷️ <b>Service:</b> {html.escape(name)} ({html.escape(country)})\n"
        f"📞 <b>Number:</b> <code>{html.escape(phone)}</code>\n"
        f"💵 <b>Paid:</b> {sym}{sell:.2f}\n\n"
        f"⏳ Request OTP in the app, then tap <b>🔄 Check OTP Code</b> below.",
        reply_markup=kb.otp_order_kb(order["id"]),
    )
    await callback.answer("Number purchased!")


@router.callback_query(F.data.startswith("gs_check:"))
async def cb_gs_check(callback: CallbackQuery) -> None:
    order_id = int(callback.data.split(":", 1)[1])
    order = await db.get_otp_order(order_id)
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("Order not found.", show_alert=True)
        return
    if order["status"] == "completed" and order.get("otp_code"):
        await callback.answer(f"✅ OTP: {order['otp_code']}", show_alert=True)
        return
    if order["status"] != "waiting":
        await callback.answer(f"Order is {order['status']}.", show_alert=True)
        return

    try:
        res = await getsmsweb.check_otp_status(order["upstream_order_id"])
    except Exception as exc:
        await callback.answer(f"❌ Error: {exc}", show_alert=True)
        return

    code = str(res.get("code") or res.get("otp") or res.get("sms") or "").strip()
    if not code:
        await callback.answer("⏳ Waiting for SMS/OTP... Try again in a few seconds.", show_alert=True)
        return

    await db.update_otp_order_code(order_id, code)
    await callback.message.edit_text(
        f"✅ <b>OTP RECEIVED!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷️ <b>Service:</b> {html.escape(order['service_name'])}\n"
        f"📞 <b>Number:</b> <code>{html.escape(order['phone_number'])}</code>\n"
        f"🔐 <b>OTP Code:</b> <code>{html.escape(code)}</code>",
    )
    await callback.answer("OTP received!")


@router.callback_query(F.data.startswith("gs_cancel:"))
async def cb_gs_cancel(callback: CallbackQuery) -> None:
    order_id = int(callback.data.split(":", 1)[1])
    order = await db.get_otp_order(order_id)
    if not order or order["user_id"] != callback.from_user.id:
        await callback.answer("Order not found.", show_alert=True)
        return
    if order["status"] != "waiting":
        await callback.answer(f"Cannot cancel ({order['status']}).", show_alert=True)
        return

    try:
        await getsmsweb.cancel_number(order["upstream_order_id"])
    except Exception as exc:
        await callback.answer(f"❌ Cancel failed: {exc}", show_alert=True)
        return

    refunded_order, ok = await db.cancel_and_refund_otp_order(order_id)
    if ok and refunded_order:
        sym = settings.currency_symbol
        await callback.message.edit_text(
            f"🔄 <b>ORDER CANCELLED &amp; REFUNDED</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📞 <b>Number:</b> <code>{html.escape(refunded_order['phone_number'])}</code>\n"
            f"💰 <b>Refunded:</b> <b>{sym}{refunded_order['sell_price']:.2f}</b> added back to your wallet."
        )
        await callback.answer("Refunded!")
    else:
        await callback.answer("Already processed.", show_alert=True)


@router.inline_query()
async def inline_product_search(inline_query: InlineQuery) -> None:
    q = (inline_query.query or "").strip()
    sym = settings.currency_symbol
    results: list[InlineQueryResultArticle] = []

    try:
        res = await hotmail143.list_products(query=q or None, page=1, per_page=20)
        for p in res.get("items", []):
            cost = float(p.get("your_price", p.get("price", 0)))
            sell = hotmail143.apply_reseller_markup(cost)
            stock = p.get("stock", 0)
            title = str(p.get("title", "Product"))
            results.append(
                InlineQueryResultArticle(
                    id=f"mail_{p['id']}",
                    title=f"{title} — {sym}{sell:.2f}",
                    description=f"📦 {stock} in stock • Instant Delivery",
                    input_message_content=InputTextMessageContent(
                        message_text=(
                            f"📧 <b>{html.escape(title)}</b>\n"
                            f"📦 Stock: {stock} pcs | 💳 Price: <b>{sym}{sell:.2f}</b>\n\n"
                            f"👇 Quantity সেট করতে ও কিনতে নিচের বাটনে চাপুন:"
                        )
                    ),
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text="🛒 Buy Now (➕ / ➖ Qty)",
                                    callback_data=f"mail_prod:{p['id']}",
                                    style="success",
                                )
                            ]
                        ]
                    ),
                )
            )
    except Exception:
        pass

    await inline_query.answer(results[:25], cache_time=5, is_personal=True)


@router.message(F.text == "🛒 Buy Proxy")
async def msg_buy_proxy(message: Message) -> None:
    await _ensure_user(message)
    provider = get_provider()
    packages = await provider.get_packages()
    await message.answer(
        "🛒 <b>H143 Proxy Packages</b>\n\nSelect a package to buy:",
        reply_markup=kb.proxy_packages_kb([{**p, "price": getsmsweb.apply_proxy_markup(float(p["price"]))} for p in packages], settings.currency_symbol),
    )


@router.callback_query(F.data == "buy_back_pkgs")
async def cb_buy_back_pkgs(callback: CallbackQuery) -> None:
    provider = get_provider()
    packages = await provider.get_packages()
    await callback.message.edit_text(
        "🛒 <b>H143 Proxy Packages</b>\n\nSelect a package to buy:",
        reply_markup=kb.proxy_packages_kb([{**p, "price": getsmsweb.apply_proxy_markup(float(p["price"]))} for p in packages], settings.currency_symbol),
    )
    await callback.answer()


async def _build_package_card(
    package_id: str, user_id: int, quantity: int = 1
) -> tuple[str, Any]:
    provider = get_provider()
    pkg = await provider.get_package(package_id)
    user = await db.get_user(user_id)
    balance = user["balance"] if user else 0.0
    unit_price = getsmsweb.apply_proxy_markup(float(pkg["price"]))
    total_price = round(unit_price * quantity, 2)
    has_balance = balance >= total_price
    sym = settings.currency_symbol

    status_line = (
        "✅ <i>Ready for instant activation</i>"
        if has_balance
        else f"⚠️ <i>Insufficient balance — Need {sym}{total_price - balance:.2f} more</i>"
    )

    text = (
        f"⚡ <b>PRO PROXYA SELLER — PACKAGE DETAILS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<blockquote>📦 <b>Package:</b> {pkg['label']}\n"
        f"📊 <b>Data Quota:</b> {pkg['data_label']} High-Speed\n"
        f"⏳ <b>Validity:</b> {pkg['validity_days']} Days\n"
        f"⚡ <b>Uptime:</b> 99.9%\n"
        f"🌍 <b>Locations:</b> 195+ Countries\n"
        f"💎 <b>IPs:</b> 90M+ Premium\n"
        f"🔌 <b>Support:</b> HTTP/SOCKS5\n"
        f"🔄 <b>Rotation:</b> Smart IP Rotation\n"
        f"📶 <b>Best for:</b> Data / WIFI Users</blockquote>\n\n"
        f"💵 <b>Unit Price:</b> {sym}{unit_price:.2f}  ×  <b>{quantity}</b>\n"
        f"💳 <b>Total Price:</b> <b>{sym}{total_price:.2f}</b>\n"
        f"💰 <b>Your Balance:</b> <code>{sym}{balance:.2f}</code>\n"
        f"{status_line}"
    )
    markup = kb.confirm_package_kb(package_id, quantity, has_balance)
    return text, markup


@router.callback_query(F.data.startswith("buy_pkg:"))
async def cb_buy_pkg(callback: CallbackQuery) -> None:
    package_id = callback.data.split(":", 1)[1]
    try:
        text, markup = await _build_package_card(package_id, callback.from_user.id, 1)
    except ValueError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()


@router.callback_query(F.data.startswith("qty_step:"))
async def cb_qty_step(callback: CallbackQuery) -> None:
    _, package_id, raw_qty = callback.data.split(":", 2)
    quantity = max(1, min(50, int(raw_qty)))
    try:
        text, markup = await _build_package_card(
            package_id, callback.from_user.id, quantity
        )
    except ValueError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    try:
        await callback.message.edit_text(text, reply_markup=markup)
    except Exception:
        pass
    await callback.answer(f"Quantity: {quantity}")


@router.callback_query(F.data.startswith("qty_info:"))
async def cb_qty_info(callback: CallbackQuery) -> None:
    qty = callback.data.split(":", 1)[1]
    await callback.answer(f"Selected Quantity: {qty}")


@router.callback_query(F.data.startswith("buy_confirm:"))
async def cb_buy_confirm(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    package_id = parts[1]
    quantity = int(parts[2]) if len(parts) > 2 else 1
    user_id = callback.from_user.id

    await callback.answer("Processing your order...")
    provider = get_provider()
    try:
        pkg = await provider.get_package(package_id)
    except ValueError as exc:
        await callback.message.edit_text(f"❌ {exc}")
        return

    total_price = round(getsmsweb.apply_proxy_markup(float(pkg["price"])) * quantity, 2)
    deducted = await db.deduct_balance_if_sufficient(user_id, total_price)
    if not deducted:
        await callback.message.edit_text(
            "⚠️ Insufficient balance! Please deposit first via <b>💳 Add Money</b>.",
            reply_markup=kb.wallet_kb(),
        )
        return

    try:
        result = await provider.purchase_package(package_id, quantity)
    except Exception as exc:
        await db.add_balance(user_id, total_price)
        await callback.message.edit_text(
            f"❌ Order failed (your balance was refunded): {html.escape(str(exc))}"
        )
        return

    order = await db.create_order(
        user_id=user_id,
        provider=result["provider"],
        proxy_type=pkg["label"],
        country=pkg["data_label"],
        period_days=pkg["validity_days"],
        quantity=quantity,
        total_price=total_price,
        proxies=result["proxies"],
        provider_order_id=result["provider_order_id"],
        expires_at=result["expires_at"],
    )

    sym = settings.currency_symbol
    updated_user = await db.get_user(user_id)
    new_bal = updated_user["balance"] if updated_user else 0.0
    exp_date = order["expires_at"][:10]

    if len(order["proxies"]) == 1:
        px = order["proxies"][0]
        creds_block = (
            f"🔑 <b>PROXY CREDENTIALS</b>\n"
            f"<blockquote>🌐 <b>Host / IP:</b> <code>{html.escape(str(px['ip']))}</code>\n"
            f"🔌 <b>Port:</b> <code>{html.escape(str(px['http_port']))}</code>\n"
            f"👤 <b>Username:</b> <code>{html.escape(str(px['username']))}</code>\n"
            f"🔐 <b>Password:</b> <code>{html.escape(str(px['password']))}</code></blockquote>\n\n"
            f"📋 <b>One-Tap Copy (IP:Port:User:Pass):</b>\n"
            f"<code>{html.escape(px['formatted'])}</code>"
        )
    else:
        proxy_lines = "\n".join(
            f"<code>{html.escape(px['formatted'])}</code>" for px in order["proxies"]
        )
        creds_block = f"🔑 <b>YOUR PROXIES ({quantity}x):</b>\n{proxy_lines}"

    await callback.message.edit_text(
        f"🎉 <b>ORDER CONFIRMED — #{order['id']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Package:</b> {pkg['label']} × {quantity}\n"
        f"📊 <b>Data Quota:</b> {pkg['data_label']} each\n"
        f"⏳ <b>Expires:</b> {exp_date}\n"
        f"💳 <b>Paid:</b> {sym}{total_price:.2f}  |  💰 <b>Balance:</b> {sym}{new_bal:.2f}\n\n"
        f"{creds_block}"
    )


@router.callback_query(F.data == "buy_close")
async def cb_buy_close(callback: CallbackQuery) -> None:
    await callback.message.delete()
    await callback.answer()


# ── DEPOSIT (ADD MONEY) FLOW ──────────────────────────────────────────


async def _notify_piprapay_success(
    bot: Bot, deposit: dict[str, Any]
) -> None:
    user_id = int(deposit["user_id"])
    sym = settings.currency_symbol
    trx_id = str(deposit.get("trx_id") or deposit.get("pp_id") or "")
    method = str(deposit.get("method") or "piprapay").title()
    amount = float(deposit["amount"])

    ledger.append_log_line(
        f"DEPOSIT #{deposit['id']} | User: {user_id} | {method.upper()} | +{sym}{amount:.2f} | TrxID: {trx_id} | PIPRAPAY-AUTO"
    )
    updated = await db.get_user(user_id)
    new_bal = updated["balance"] if updated else amount

    try:
        await bot.send_message(
            user_id,
            f"✅ <b>DEPOSIT SUCCESSFUL (PipraPay)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<blockquote>💵 <b>Amount Added:</b> <b>{sym}{amount:.2f}</b>\n"
            f"🏦 <b>Method:</b> {html.escape(method)}  •  <b>Status:</b> Verified ✓\n"
            f"🧾 <b>TrxID:</b> <code>{html.escape(trx_id)}</code>\n"
            f"🆔 <b>Receipt:</b> <code>#{deposit['id']}</code></blockquote>\n\n"
            f"💰 <b>Wallet Balance:</b> <b>{sym}{new_bal:.2f}</b>\n"
            f"🛍️ <i>Funds are ready — tap Shop to order!</i>",
            reply_markup=kb.deposit_success_kb(),
        )
    except Exception as exc:
        logger.error("Failed to notify user %s on PipraPay success: %s", user_id, exc)

    user_name = html.escape((updated or {}).get("full_name") or f"User {user_id}")
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                admin_id,
                f"⚡ <b>PipraPay Deposit Verified #{deposit['id']}</b>\n"
                f"👤 {user_name} (<code>{user_id}</code>)\n"
                f"🏦 {html.escape(method.upper())} | 💵 {sym}{amount:.2f} | 🧾 <code>{html.escape(trx_id)}</code>",
            )
        except Exception:
            pass


async def _finalize_piprapay_payment(
    pp_id: str, deposit_id: Optional[int] = None
) -> tuple[Optional[dict[str, Any]], bool, str]:
    clean_pp = str(pp_id or "").strip()
    if not clean_pp:
        return None, False, "missing_pp_id"

    verified = await piprapay.verify_payment(clean_pp)
    if not verified:
        return None, False, "verify_failed"

    status_val = str(verified.get("status") or "").strip().lower()
    if status_val not in ("completed", "paid", "success"):
        return None, False, status_val or "pending"

    meta = verified.get("metadata") if isinstance(verified.get("metadata"), dict) else {}
    meta_dep_id = deposit_id or meta.get("deposit_id")
    meta_user_id = meta.get("user_id")

    amount = float(verified.get("amount") or verified.get("total") or 0)
    if amount <= 0:
        existing = await db.get_deposit_by_pp_id(clean_pp)
        if existing:
            amount = float(existing["amount"])

    method = str(verified.get("payment_method") or "piprapay")
    sender_number = str(verified.get("sender_number") or verified.get("customer_email_mobile") or "PipraPay")
    trx_id = str(verified.get("transaction_id") or clean_pp)

    deposit, newly_approved = await db.complete_piprapay_deposit(
        pp_id=clean_pp,
        deposit_id=int(meta_dep_id) if meta_dep_id else None,
        user_id=int(meta_user_id) if meta_user_id else None,
        amount=amount,
        method=method,
        sender_number=sender_number,
        trx_id=trx_id,
    )
    if newly_approved and deposit and _bot_instance is not None:
        await _notify_piprapay_success(_bot_instance, deposit)
    return deposit, newly_approved, "completed"


@router.message(F.text == "💳 Add Money")
async def msg_add_money(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _ensure_user(message)
    await state.set_state(DepositStates.waiting_amount)
    await message.answer(
        f"💳 <b>Add Money via PipraPay</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ Instant auto-verify with <b>bKash, Nagad, Rocket &amp; Upay</b>.\n"
        f"💵 Minimum deposit: <b>{settings.currency_symbol}{settings.min_deposit:.0f}</b>\n\n"
        f"👇 Enter the <b>amount</b> you want to deposit:",
        reply_markup=kb.cancel_kb(),
    )


@router.callback_query(F.data == "open_deposit")
async def cb_open_deposit(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(DepositStates.waiting_amount)
    await callback.message.answer(
        f"💳 <b>Add Money via PipraPay</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ Instant auto-verify with <b>bKash, Nagad, Rocket &amp; Upay</b>.\n"
        f"💵 Minimum deposit: <b>{settings.currency_symbol}{settings.min_deposit:.0f}</b>\n\n"
        f"👇 Enter the <b>amount</b> you want to deposit:",
        reply_markup=kb.cancel_kb(),
    )
    await callback.answer()


@router.message(DepositStates.waiting_amount)
async def fsm_dep_amount(message: Message, state: FSMContext) -> None:
    try:
        amount = round(float((message.text or "").strip()), 2)
    except ValueError:
        await message.answer("⚠️ Please enter a valid numeric amount (e.g. 500):")
        return

    if amount < settings.min_deposit:
        await message.answer(
            f"⚠️ Minimum deposit is {settings.currency_symbol}{settings.min_deposit:.0f}. Enter amount again:"
        )
        return

    if not settings.piprapay_api_key:
        await state.clear()
        await message.answer(
            "⚠️ PipraPay API Key is not configured yet. Please contact Admin.",
            reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
        )
        return

    user = await _ensure_user(message)
    deposit = await db.create_piprapay_deposit(user_id=user["telegram_id"], amount=amount)

    base = settings.bot_public_url or "https://example.com"
    redirect_url = f"{base}/pay/success"
    cancel_url = f"{base}/pay/cancel"
    webhook_url = f"{base}/api/piprapay-webhook"
    email_mobile = f"@{user['username']}" if user.get("username") else f"tg_{user['telegram_id']}@telegram.org"

    try:
        charge = await piprapay.create_charge(
            full_name=user.get("full_name") or f"User {user['telegram_id']}",
            email_mobile=email_mobile,
            amount=amount,
            metadata={
                "user_id": str(user["telegram_id"]),
                "deposit_id": str(deposit["id"]),
            },
            redirect_url=redirect_url,
            cancel_url=cancel_url,
            webhook_url=webhook_url,
            currency="BDT",
        )
    except Exception as exc:
        logger.error("PipraPay create_charge failed: %s", exc)
        await db.update_deposit_status(deposit["id"], "rejected", admin_note=f"Create charge error: {exc}")
        await state.clear()
        await message.answer(
            f"❌ Payment link তৈরি করা যায়নি: <code>{html.escape(str(exc))}</code>",
            reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
        )
        return

    pp_id = charge.get("pp_id") or ""
    pay_url = charge["pay_url"]
    if pp_id:
        await db.attach_piprapay_id(deposit["id"], pp_id)

    await state.clear()
    sym = settings.currency_symbol
    await message.answer(
        "💳 পেমেন্ট লিংক তৈরি হয়েছে!",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )
    await message.answer(
        f"🧾 <b>PipraPay Checkout</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Deposit ID:</b> <code>#{deposit['id']}</code>\n"
        f"💵 <b>Amount:</b> <b>{sym}{amount:.2f}</b>\n\n"
        f"1️⃣ Tap <b>Pay Now</b> below to open checkout.\n"
        f"2️⃣ Complete payment via <b>bKash, Nagad, Rocket or Upay</b>.\n"
        f"3️⃣ Your balance will be added automatically once verified!",
        reply_markup=kb.piprapay_checkout_kb(pay_url, pp_id=pp_id, deposit_id=deposit["id"]),
    )


@router.callback_query(F.data.startswith("pp_check:"))
async def cb_pp_check(callback: CallbackQuery) -> None:
    pp_id = callback.data.split(":", 1)[1]
    try:
        deposit, newly_approved, status_str = await _finalize_piprapay_payment(pp_id)
    except Exception as exc:
        await callback.answer(f"❌ Verification error: {exc}", show_alert=True)
        return

    if status_str == "completed" and deposit:
        if newly_approved:
            await callback.answer("✅ Payment verified! Balance added.", show_alert=True)
        else:
            await callback.answer("✅ This payment was already verified and credited!", show_alert=True)
        try:
            await callback.message.edit_reply_markup(reply_markup=kb.deposit_success_kb())
        except Exception:
            pass
    else:
        await callback.answer(
            f"⏳ Payment status: {status_str}. Please complete payment first.",
            show_alert=True,
        )


@router.callback_query(F.data.startswith("pp_check_dep:"))
async def cb_pp_check_dep(callback: CallbackQuery) -> None:
    dep_id = int(callback.data.split(":", 1)[1])
    dep = await db.get_user_deposits(callback.from_user.id, limit=20)
    matched = next((d for d in dep if int(d["id"]) == dep_id), None)
    if not matched:
        await callback.answer("Deposit not found.", show_alert=True)
        return
    if matched["status"] == "approved":
        await callback.answer("✅ Already approved and credited!", show_alert=True)
        return
    pp_id = matched.get("pp_id") or ""
    if not pp_id:
        await callback.answer("⏳ Waiting for PipraPay webhook confirmation.", show_alert=True)
        return
    try:
        deposit, _, status_str = await _finalize_piprapay_payment(pp_id, deposit_id=dep_id)
        if status_str == "completed" and deposit:
            await callback.answer("✅ Payment verified! Balance added.", show_alert=True)
        else:
            await callback.answer(f"⏳ Payment status: {status_str}", show_alert=True)
    except Exception as exc:
        await callback.answer(f"❌ Error: {exc}", show_alert=True)


# ── ADMIN PANEL & APPROVAL ────────────────────────────────────────────


async def _admin_stats_text() -> str:
    stats = await db.get_admin_stats()
    sym = settings.currency_symbol
    hm_bal_line = "Not configured"
    if settings.hotmail143_api_key:
        try:
            hm = await hotmail143.get_reseller_balance()
            hm_bal_line = f"{sym}{float(hm.get('balance', 0)):.2f}"
        except Exception as exc:
            hm_bal_line = f"Error ({exc})"

    return (
        "🛠️ <b>Pro PROXYA Seller — Admin Panel</b>\n\n"
        f"👥 <b>Total Users:</b> {stats['users_count']}\n"
        f"🌐 <b>Proxy Orders:</b> {stats['orders_count']} ({sym}{stats['orders_revenue']:.2f})\n"
        f"📧 <b>Mail Orders:</b> {stats['account_orders_count']} ({sym}{stats['account_orders_revenue']:.2f})\n"
        f"📈 <b>Net Mail Profit:</b> <b>{sym}{stats['account_orders_profit']:.2f}</b> ({hotmail143.get_runtime_markup():.0f}% markup)\n"
        f"🏦 <b>Hotmail143 Balance:</b> {hm_bal_line}\n"
        f"✅ <b>Approved Deposits:</b> {sym}{stats['approved_deposits_total']:.2f}\n"
        f"⏳ <b>Pending Deposits:</b> {stats['pending_deposits_count']} ({sym}{stats['pending_deposits_amount']:.2f})"
    )


@router.message(Command("admin"))
@router.message(F.text == "🛠️ Admin Panel")
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    if not _is_admin(message.from_user.id):
        await message.answer(
            f"⛔ Admin only.\nYour ID is <code>{message.from_user.id}</code> (add to ADMIN_IDS in .env)."
        )
        return
    await message.answer(
        await _admin_stats_text(), reply_markup=kb.admin_menu_kb(_maintenance_mode)
    )


@router.message(F.text.in_({"🔧 Maintenance: OFF", "Maintenance: ON"}))
async def msg_admin_maintenance(message: Message) -> None:
    global _maintenance_mode
    if not _is_admin(message.from_user.id):
        return
    _maintenance_mode = not _maintenance_mode
    await db.set_setting("maintenance_mode", "1" if _maintenance_mode else "0")
    status_txt = "ON 🔧 (Only admins can use the bot)" if _maintenance_mode else "OFF (Bot is live for everyone)"
    await message.answer(
        f"Maintenance Mode is now <b>{status_txt}</b>",
        reply_markup=kb.admin_menu_kb(_maintenance_mode),
    )


@router.message(F.text == "🔄 Reload Bot")
async def msg_admin_reload(message: Message) -> None:
    global _maintenance_mode
    if not _is_admin(message.from_user.id):
        return
    saved_markup = await db.get_setting(
        "mail_markup_percent", str(settings.mail_markup_percent)
    )
    hotmail143.set_runtime_markup(float(saved_markup))
    saved_proxy_mk = await db.get_setting("proxy_markup_percent", "0.0")
    getsmsweb.set_proxy_markup(float(saved_proxy_mk))
    saved_otp_mk = await db.get_setting("otp_markup_percent", "25.0")
    saved_otp_min = await db.get_setting("otp_min_profit", "5.0")
    getsmsweb.set_otp_pricing(float(saved_otp_mk), float(saved_otp_min))
    try:
        _disabled_groups.clear()
        _disabled_groups.update(json.loads(await db.get_setting("disabled_groups", "[]")))
    except Exception:
        pass
    try:
        _disabled_otp.clear()
        _disabled_otp.update(json.loads(await db.get_setting("disabled_otp", "[]")))
    except Exception:
        pass
    _maintenance_mode = (await db.get_setting("maintenance_mode", "0")) == "1"
    api_status = "OK"
    try:
        hm = await hotmail143.get_reseller_balance()
        api_status = f"OK ({settings.currency_symbol}{float(hm.get('balance', 0)):.2f})"
    except Exception as exc:
        api_status = f"Error: {exc}"

    await message.answer(
        f"🔄 <b>Bot Reloaded!</b>\n"
        f"💲 Markup: <b>{hotmail143.get_runtime_markup():.1f}%</b>\n"
        f"🔧 Maintenance: <b>{'ON' if _maintenance_mode else 'OFF'}</b>\n"
        f"🌐 Hotmail143 API: <code>{html.escape(api_status)}</code>",
        reply_markup=kb.admin_menu_kb(_maintenance_mode),
    )


@router.message(F.text == "📤 Backup & Report")
async def msg_admin_backup(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer("⏳ Preparing accounting report & database backup...")
    await _send_accounting_backup(bot, reason="Admin Requested Backup")


@router.message(F.text == "⬅️ Back to User Menu")
async def msg_admin_back(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "🏠 Back to User Menu",
        reply_markup=kb.main_menu_kb(_is_admin(message.from_user.id)),
    )


@router.message(F.text == "📊 Admin Stats")
async def msg_admin_stats(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    await message.answer(
        await _admin_stats_text(), reply_markup=kb.admin_menu_kb(_maintenance_mode)
    )


@router.message(F.text == "⏳ Pending Deposits")
async def msg_admin_pending(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    pending = await db.get_pending_deposits(limit=10)
    if not pending:
        await message.answer("✅ No pending deposits right now!")
        return

    sym = settings.currency_symbol
    for dep in pending:
        username = f"@{dep['username']}" if dep.get("username") else "No username"
        await message.answer(
            f"⏳ <b>Pending Deposit #{dep['id']}</b>\n"
            f"👤 {html.escape(dep.get('full_name') or 'User')} ({username}) [<code>{dep['user_id']}</code>]\n"
            f"🏦 {dep['method'].upper()} | 💵 {sym}{dep['amount']:.2f}\n"
            f"📱 <code>{html.escape(dep['sender_number'])}</code> | 🧾 <code>{html.escape(dep['trx_id'])}</code>",
            reply_markup=kb.deposit_admin_kb(dep["id"]),
        )


@router.message(F.text == "🏦 Reseller Balance")
async def msg_admin_reseller_bal(message: Message) -> None:
    if not _is_admin(message.from_user.id):
        return
    try:
        hm = await hotmail143.get_reseller_balance()
        sym = settings.currency_symbol
        await message.answer(
            f"🏦 <b>Hotmail143 Reseller Wallet</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 <b>Balance:</b> <b>{sym}{float(hm.get('balance', 0)):.2f}</b>\n"
            f"🪙 <b>Coins:</b> {hm.get('coins', 0)}"
        )
    except Exception as exc:
        await message.answer(f"❌ Error: {html.escape(str(exc))}")


@router.message(F.text == "➕ Add Balance")
async def msg_admin_add_bal(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.waiting_bal_user)
    await message.answer(
        "➕ Enter the user's <b>Telegram ID</b> (e.g. <code>123456789</code>):",
        reply_markup=kb.cancel_kb(),
    )


@router.message(AdminStates.waiting_bal_user)
async def fsm_admin_bal_user(message: Message, state: FSMContext) -> None:
    try:
        target_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Invalid Telegram ID. Enter numbers only:")
        return

    user = await db.get_user(target_id)
    if not user:
        await message.answer("⚠️ User not found (they must /start the bot first). Try another ID or ❌ Cancel:")
        return

    await state.update_data(target_id=target_id)
    await state.set_state(AdminStates.waiting_bal_amount)
    await message.answer(
        f"💵 User found: <b>{html.escape(user['full_name'])}</b>\n"
        f"Enter <b>Amount</b> to add (e.g. <code>500</code>):"
    )


@router.message(AdminStates.waiting_bal_amount)
async def fsm_admin_bal_amount(
    message: Message, state: FSMContext, bot: Bot
) -> None:
    try:
        amount = float((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Enter a valid numeric amount:")
        return

    data = await state.get_data()
    target_id = int(data["target_id"])
    await state.clear()

    new_bal = await db.add_balance(target_id, amount)
    sym = settings.currency_symbol
    await message.answer(
        f"✅ Credited <b>{sym}{amount:.2f}</b> to <code>{target_id}</code>.\n"
        f"New Balance: <b>{sym}{new_bal:.2f}</b>",
        reply_markup=kb.admin_menu_kb(),
    )
    try:
        await bot.send_message(
            target_id,
            f"💰 Admin credited <b>{sym}{amount:.2f}</b> to your wallet.\n"
            f"New balance: <b>{sym}{new_bal:.2f}</b>",
        )
    except Exception:
        pass


@router.message(F.text == "📢 Broadcast")
async def msg_admin_broadcast(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.waiting_broadcast)
    await message.answer(
        "📢 Send the <b>announcement message</b> to broadcast to all users:",
        reply_markup=kb.cancel_kb(),
    )


@router.message(AdminStates.waiting_broadcast)
async def fsm_admin_broadcast(
    message: Message, state: FSMContext, bot: Bot
) -> None:
    text = (message.text or "").strip()
    if not text:
        await message.answer("⚠️ Please send text to broadcast:")
        return

    await state.clear()
    user_ids = await db.get_all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await bot.send_message(uid, f"📢 <b>Announcement</b>\n\n{html.escape(text)}")
            sent += 1
        except Exception:
            failed += 1

    await message.answer(
        f"✅ Broadcast complete!\n📤 Sent: <b>{sent}</b> | ❌ Failed: <b>{failed}</b>",
        reply_markup=kb.admin_menu_kb(),
    )


@router.message(F.text == "➖ Cut Balance")
async def msg_admin_cut_bal(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.waiting_cut_user)
    await message.answer(
        "➖ Enter the user's <b>Telegram ID</b> to deduct balance:",
        reply_markup=kb.cancel_kb(),
    )


@router.message(AdminStates.waiting_cut_user)
async def fsm_admin_cut_user(message: Message, state: FSMContext) -> None:
    try:
        target_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Invalid Telegram ID. Enter numbers only:")
        return

    user = await db.get_user(target_id)
    if not user:
        await message.answer("⚠️ User not found. Try another ID or ❌ Cancel:")
        return

    await state.update_data(target_id=target_id)
    await state.set_state(AdminStates.waiting_cut_amount)
    await message.answer(
        f"👤 <b>{html.escape(user['full_name'])}</b> (Balance: {settings.currency_symbol}{user['balance']:.2f})\n"
        f"Enter <b>Amount</b> to deduct:"
    )


@router.message(AdminStates.waiting_cut_amount)
async def fsm_admin_cut_amount(message: Message, state: FSMContext) -> None:
    try:
        amount = abs(float((message.text or "").strip()))
    except ValueError:
        await message.answer("⚠️ Enter a valid numeric amount:")
        return

    data = await state.get_data()
    target_id = int(data["target_id"])
    await state.clear()

    new_bal = await db.add_balance(target_id, -amount)
    sym = settings.currency_symbol
    await message.answer(
        f"✅ Deducted <b>{sym}{amount:.2f}</b> from <code>{target_id}</code>.\n"
        f"New Balance: <b>{sym}{new_bal:.2f}</b>",
        reply_markup=kb.admin_menu_kb(),
    )


@router.message(F.text == "🔍 Find User")
async def msg_admin_find_user(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.set_state(AdminStates.waiting_find_user)
    await message.answer(
        "🔍 Enter the user's <b>Telegram ID</b>:",
        reply_markup=kb.cancel_kb(),
    )


@router.message(AdminStates.waiting_find_user)
async def fsm_admin_find_user(message: Message, state: FSMContext) -> None:
    try:
        target_id = int((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Invalid Telegram ID. Enter numbers only:")
        return

    await state.clear()
    info = await db.get_user_summary(target_id)
    if not info:
        await message.answer("❌ User not found.", reply_markup=kb.admin_menu_kb())
        return

    sym = settings.currency_symbol
    banned = bool(info.get("is_banned", 0))
    status = "🚫 BANNED" if banned else "✅ ACTIVE"
    uname = f"@{info['username']}" if info.get("username") else "None"
    await message.answer(
        f"👤 <b>USER PROFILE</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>ID:</b> <code>{info['telegram_id']}</code>\n"
        f"📛 <b>Name:</b> {html.escape(info.get('full_name') or 'User')} ({uname})\n"
        f"📡 <b>Status:</b> {status}\n"
        f"💰 <b>Balance:</b> <b>{sym}{info['balance']:.2f}</b>\n"
        f"💳 <b>Total Deposited:</b> {sym}{info['total_deposited']:.2f}\n"
        f"📧 <b>Mail Orders:</b> {info['account_orders']} ({sym}{info['account_spent']:.2f})\n"
        f"🌐 <b>Proxy Orders:</b> {info['proxy_orders']}",
        reply_markup=kb.admin_menu_kb(),
    )
    await message.answer(
        "⚙️ User Moderation:",
        reply_markup=kb.user_ban_kb(target_id, banned),
    )


@router.callback_query(F.data.startswith("adm_ban:"))
async def cb_admin_ban(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    _, raw_id, raw_flag = callback.data.split(":", 2)
    target_id = int(raw_id)
    banned = raw_flag == "1"
    await db.set_user_banned(target_id, banned)
    await callback.message.edit_reply_markup(
        reply_markup=kb.user_ban_kb(target_id, banned)
    )
    await callback.answer("User banned!" if banned else "User unbanned!")


def _profit_dashboard_text() -> str:
    otp_pct, otp_min = getsmsweb.get_otp_pricing()
    sym = settings.currency_symbol
    return (
        f"💲 <b>PROFIT &amp; MARKUP SETTINGS</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Mail &amp; Accounts (Hotmail143):</b> <b>{hotmail143.get_runtime_markup():.1f}%</b> <i>(Default: {settings.mail_markup_percent:.1f}%)</i>\n"
        f"🌐 <b>Proxy Packages:</b> <b>{getsmsweb.get_proxy_markup():.1f}%</b> <i>(Default: 0.0%)</i>\n"
        f"📲 <b>Virtual OTP (GetSmsWeb):</b> <b>{otp_pct:.1f}%</b> <i>(Default: 25.0%)</i>\n"
        f"💵 <b>OTP Minimum Profit:</b> <b>{sym}{otp_min:.2f}</b> <i>(Default: {sym}5.00)</i>\n\n"
        f"👇 Select a category below to customize or reset to default:"
    )


@router.message(F.text.in_({"💲 Profit & Markup", "💲 Set Markup %"}))
async def msg_admin_markup(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer(
        _profit_dashboard_text(),
        reply_markup=kb.admin_markup_kb(),
    )


@router.callback_query(F.data.startswith("adm_mk:"))
async def cb_adm_mk(callback: CallbackQuery, state: FSMContext) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    target = callback.data.split(":", 1)[1]
    if target == "reset":
        hotmail143.set_runtime_markup(settings.mail_markup_percent)
        getsmsweb.set_proxy_markup(0.0)
        getsmsweb.set_otp_pricing(25.0, 5.0)
        await db.set_setting("mail_markup_percent", str(settings.mail_markup_percent))
        await db.set_setting("proxy_markup_percent", "0.0")
        await db.set_setting("otp_markup_percent", "25.0")
        await db.set_setting("otp_min_profit", "5.0")
        await callback.message.edit_text(
            _profit_dashboard_text(),
            reply_markup=kb.admin_markup_kb(),
        )
        await callback.answer("🔄 All markups reset to default!")
        return

    labels = {
        "mail": "📧 Mail & Accounts Markup % (e.g. 25)",
        "proxy": "🌐 Proxy Markup % (e.g. 15)",
        "otp": "📲 Virtual OTP Markup % (e.g. 30)",
        "otp_min": f"💵 Virtual OTP Minimum Fixed Profit in {settings.currency_symbol} (e.g. 5)",
    }
    await state.update_data(markup_target=target)
    await state.set_state(AdminStates.waiting_markup)
    await callback.message.answer(
        f"✏️ Enter new value for <b>{labels.get(target, target)}</b>:",
        reply_markup=kb.cancel_kb(),
    )
    await callback.answer()


@router.message(AdminStates.waiting_markup)
async def fsm_admin_markup(message: Message, state: FSMContext) -> None:
    try:
        val = float((message.text or "").strip())
    except ValueError:
        await message.answer("⚠️ Enter a valid number (e.g. 25):")
        return
    if val < 0 or val > 500:
        await message.answer("⚠️ Enter a value between 0 and 500:")
        return

    data = await state.get_data()
    target = data.get("markup_target", "mail")
    await state.clear()

    if target == "proxy":
        getsmsweb.set_proxy_markup(val)
        await db.set_setting("proxy_markup_percent", str(val))
    elif target == "otp":
        _, cur_min = getsmsweb.get_otp_pricing()
        getsmsweb.set_otp_pricing(val, cur_min)
        await db.set_setting("otp_markup_percent", str(val))
    elif target == "otp_min":
        cur_pct, _ = getsmsweb.get_otp_pricing()
        getsmsweb.set_otp_pricing(cur_pct, val)
        await db.set_setting("otp_min_profit", str(val))
    else:
        hotmail143.set_runtime_markup(val)
        await db.set_setting("mail_markup_percent", str(val))

    await message.answer(
        f"✅ Updated successfully!\n\n{_profit_dashboard_text()}",
        reply_markup=kb.admin_menu_kb(),
    )


@router.message(F.text == "🔀 Product ON/OFF")
async def msg_admin_product_toggle(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer(
        "🔀 <b>PRODUCT &amp; CATEGORY VISIBILITY</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Tap any category below to turn it <b>ON</b> or <b>OFF</b> for users:",
        reply_markup=kb.admin_product_toggle_kb(_disabled_groups),
    )


@router.callback_query(F.data == "adm_tog_back")
async def cb_adm_tog_back(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    await callback.message.edit_text(
        "🔀 <b>PRODUCT &amp; CATEGORY VISIBILITY</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Tap any category below to turn it <b>ON</b> or <b>OFF</b> for users:",
        reply_markup=kb.admin_product_toggle_kb(_disabled_groups),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_tog_grp:"))
async def cb_adm_tog_grp(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    key = callback.data.split(":", 1)[1]
    if key in _disabled_groups:
        _disabled_groups.remove(key)
        status = "ON ✅"
    else:
        _disabled_groups.add(key)
        status = "OFF ⛔"
    await db.set_setting("disabled_groups", json.dumps(sorted(_disabled_groups)))
    await callback.message.edit_reply_markup(
        reply_markup=kb.admin_product_toggle_kb(_disabled_groups)
    )
    await callback.answer(f"{key.upper()} is now {status}")


@router.callback_query(F.data.startswith("adm_tog_otp_list:"))
async def cb_adm_tog_otp_list(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    if not settings.getsmsweb_api_key:
        await callback.answer("⚠️ GETSMSWEB_API_KEY is not configured yet.", show_alert=True)
        return
    page = int(callback.data.split(":", 1)[1])
    try:
        services = await getsmsweb.get_services()
    except Exception as exc:
        await callback.answer(f"❌ GetSmsWeb error: {exc}", show_alert=True)
        return

    per_page = 8
    total_pages = max(1, (len(services) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    slice_items = services[(page - 1) * per_page : page * per_page]

    await callback.message.edit_text(
        f"📲 <b>GETSMSWEB SERVICES ON/OFF (Page {page}/{total_pages})</b>\n"
        f"Tap a service to enable/disable it:",
        reply_markup=kb.admin_otp_toggle_kb(slice_items, _disabled_otp, page, total_pages),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm_tog_otp:"))
async def cb_adm_tog_otp(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    _, sid, raw_page = callback.data.split(":", 2)
    page = int(raw_page)
    if sid in _disabled_otp:
        _disabled_otp.remove(sid)
        status = "ON ✅"
    else:
        _disabled_otp.add(sid)
        status = "OFF ⛔"
    await db.set_setting("disabled_otp", json.dumps(sorted(_disabled_otp)))
    try:
        services = await getsmsweb.get_services()
        per_page = 8
        total_pages = max(1, (len(services) + per_page - 1) // per_page)
        page = max(1, min(page, total_pages))
        slice_items = services[(page - 1) * per_page : page * per_page]
        await callback.message.edit_reply_markup(
            reply_markup=kb.admin_otp_toggle_kb(slice_items, _disabled_otp, page, total_pages)
        )
    except Exception:
        pass
    await callback.answer(f"Service #{sid} is now {status}")


@router.callback_query(F.data == "adm_refresh")
async def cb_adm_refresh(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    await callback.message.edit_text(
        await _admin_stats_text(), reply_markup=kb.admin_panel_kb()
    )
    await callback.answer("Refreshed!")


@router.callback_query(F.data == "adm_addbal_help")
async def cb_adm_addbal_help(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return
    await callback.message.answer(
        "➕ To credit a user manually, send:\n"
        "<code>/addbalance &lt;telegram_id&gt; &lt;amount&gt;</code>"
    )
    await callback.answer()


@router.callback_query(F.data == "adm_pending")
async def cb_adm_pending(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return

    pending = await db.get_pending_deposits(limit=10)
    if not pending:
        await callback.answer("No pending deposits!", show_alert=True)
        return

    sym = settings.currency_symbol
    for dep in pending:
        username = f"@{dep['username']}" if dep.get("username") else "No username"
        await callback.message.answer(
            f"⏳ <b>Pending Deposit #{dep['id']}</b>\n"
            f"👤 {html.escape(dep.get('full_name') or 'User')} ({username}) [<code>{dep['user_id']}</code>]\n"
            f"🏦 {dep['method'].upper()} | 💵 {sym}{dep['amount']:.2f}\n"
            f"📱 <code>{html.escape(dep['sender_number'])}</code> | 🧾 <code>{html.escape(dep['trx_id'])}</code>",
            reply_markup=kb.deposit_admin_kb(dep["id"]),
        )
    await callback.answer()


@router.message(Command("addbalance"))
async def cmd_addbalance(message: Message, bot: Bot) -> None:
    if not _is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer(
            "Usage: <code>/addbalance &lt;telegram_id&gt; &lt;amount&gt;</code>"
        )
        return

    try:
        target_id = int(parts[1])
        amount = float(parts[2])
    except ValueError:
        await message.answer("Invalid user ID or amount.")
        return

    user = await db.get_user(target_id)
    if not user:
        await message.answer("User not found (user must /start the bot first).")
        return

    new_bal = await db.add_balance(target_id, amount)
    sym = settings.currency_symbol
    await message.answer(
        f"✅ Updated balance for <code>{target_id}</code>: <b>{sym}{new_bal:.2f}</b>"
    )
    try:
        await bot.send_message(
            target_id,
            f"💰 Admin credited <b>{sym}{amount:.2f}</b> to your wallet.\n"
            f"New balance: <b>{sym}{new_bal:.2f}</b>",
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("dep_approve:") | F.data.startswith("dep_reject:"))
async def cb_deposit_decision(callback: CallbackQuery, bot: Bot) -> None:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only.", show_alert=True)
        return

    action, raw_id = callback.data.split(":", 1)
    deposit_id = int(raw_id)
    new_status = "approved" if action == "dep_approve" else "rejected"

    updated = await db.update_deposit_status(
        deposit_id=deposit_id,
        new_status=new_status,
        admin_note=f"Handled by {callback.from_user.id}",
    )
    if not updated:
        await callback.answer("Already processed.", show_alert=True)
        return

    sym = settings.currency_symbol
    badge = "✅ APPROVED" if new_status == "approved" else "❌ REJECTED"
    old_text = callback.message.html_text if callback.message else f"Deposit #{deposit_id}"
    await callback.message.edit_text(f"{old_text}\n\n<b>Status:</b> {badge}")
    await callback.answer(f"Deposit #{deposit_id} {new_status}!")

    try:
        if new_status == "approved":
            user = await db.get_user(updated["user_id"])
            bal = user["balance"] if user else updated["amount"]
            await bot.send_message(
                updated["user_id"],
                f"✅ <b>Deposit Approved!</b>\n\n"
                f"💵 <b>Amount:</b> {sym}{updated['amount']:.2f} ({updated['method'].upper()})\n"
                f"🧾 <b>TrxID:</b> <code>{html.escape(updated['trx_id'])}</code>\n"
                f"💰 <b>New Balance:</b> <b>{sym}{bal:.2f}</b>",
            )
        else:
            await bot.send_message(
                updated["user_id"],
                f"❌ <b>Deposit Rejected</b>\n\n"
                f"💵 <b>Amount:</b> {sym}{updated['amount']:.2f} ({updated['method'].upper()})\n"
                f"🧾 <b>TrxID:</b> <code>{html.escape(updated['trx_id'])}</code>\n"
                f"Please contact @{settings.support_username} if this is a mistake.",
            )
    except Exception:
        pass


async def _handle_piprapay_webhook(request: web.Request) -> web.Response:
    received_key = (
        request.headers.get("mh-piprapay-api-key")
        or request.headers.get("Mh-Piprapay-Api-Key")
        or ""
    )
    if settings.piprapay_api_key and received_key != settings.piprapay_api_key:
        return web.json_response({"status": False, "message": "Unauthorized"}, status=401)

    try:
        payload = await request.json()
    except Exception:
        post_data = await request.post()
        payload = dict(post_data)

    pp_id = str(payload.get("pp_id") or "").strip()
    if not pp_id:
        return web.json_response({"status": False, "message": "pp_id required"}, status=400)

    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    dep_id = meta.get("deposit_id")

    try:
        _, newly_approved, status_str = await _finalize_piprapay_payment(
            pp_id, deposit_id=int(dep_id) if dep_id else None
        )
        return web.json_response(
            {"status": True, "pp_id": pp_id, "payment_status": status_str, "credited": newly_approved}
        )
    except Exception as exc:
        logger.error("PipraPay webhook error for %s: %s", pp_id, exc)
        return web.json_response({"status": False, "message": str(exc)}, status=500)


def _html_redirect_page(title: str, subtitle: str, ok: bool) -> web.Response:
    bot_link = f"https://t.me/{_bot_username}" if _bot_username else "https://t.me"
    color = "#16a34a" if ok else "#dc2626"
    body = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #f8fafc; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 16px; }}
    .card {{ background: #1e293b; border-radius: 16px; padding: 28px; max-width: 400px; width: 100%; text-align: center; box-shadow: 0 10px 30px rgba(0,0,0,.35); }}
    h1 {{ color: {color}; font-size: 22px; margin-bottom: 10px; }}
    p {{ color: #cbd5e1; font-size: 15px; line-height: 1.5; margin-bottom: 22px; }}
    a.btn {{ display: inline-block; background: #2563eb; color: #fff; text-decoration: none; padding: 12px 22px; border-radius: 10px; font-weight: 600; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{html.escape(title)}</h1>
    <p>{html.escape(subtitle)}</p>
    <a class="btn" href="{html.escape(bot_link)}">Return to Telegram Bot</a>
  </div>
</body>
</html>"""
    return web.Response(text=body, content_type="text/html")


async def _handle_pay_success(request: web.Request) -> web.Response:
    pp_id = request.query.get("pp_id") or request.query.get("invoice_id") or ""
    if not pp_id and request.method == "POST":
        try:
            post_data = await request.post()
            pp_id = str(post_data.get("pp_id") or post_data.get("invoice_id") or "")
        except Exception:
            pass
    if pp_id:
        try:
            await _finalize_piprapay_payment(pp_id)
        except Exception as exc:
            logger.warning("Redirect fallback verify failed for %s: %s", pp_id, exc)
    return _html_redirect_page(
        "Payment Received",
        "Your payment has been submitted. You can return to the Telegram bot now.",
        ok=True,
    )


async def _handle_pay_cancel(request: web.Request) -> web.Response:
    return _html_redirect_page(
        "Payment Cancelled",
        "Your payment was cancelled. No funds were deducted.",
        ok=False,
    )


async def _start_web_server() -> None:
    app = web.Application()
    app.router.add_get(
        "/", lambda _: web.json_response({"status": "ok", "bot": "Pro PROXYA Seller", "gateway": "PipraPay"})
    )
    app.router.add_post("/api/piprapay-webhook", _handle_piprapay_webhook)
    app.router.add_get("/pay/success", _handle_pay_success)
    app.router.add_post("/pay/success", _handle_pay_success)
    app.router.add_get("/pay/cancel", _handle_pay_cancel)
    app.router.add_get("/health", lambda _: web.json_response({"status": "ok"}))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", settings.web_port)
    await site.start()
    logger.info("PipraPay Web Server listening on port %s", settings.web_port)


async def main() -> None:
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is missing in .env")

    global _maintenance_mode
    await db.init_db()
    saved_markup = await db.get_setting(
        "mail_markup_percent", str(settings.mail_markup_percent)
    )
    hotmail143.set_runtime_markup(float(saved_markup))
    _maintenance_mode = (await db.get_setting("maintenance_mode", "0")) == "1"
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)
    global _bot_instance, _bot_username
    _bot_instance = bot
    try:
        me = await bot.get_me()
        _bot_username = me.username or ""
    except Exception:
        pass

    await _start_web_server()
    asyncio.create_task(_daily_24h_report_loop(bot))
    logger.info("Starting Pro PROXYA Seller Bot...")
    await bot.delete_webhook(drop_pending_updates=True)
    await bot.set_my_commands(
        [BotCommand(command="start", description="Start / Main Menu")]
    )
    await _alert_admins(
        bot,
        "⚡ <b>BOT STARTED ONLINE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Pro PROXYA Seller is now running smoothly.",
    )
    try:
        await dp.start_polling(bot)
    except Exception as exc:
        await _alert_admins(
            bot,
            f"⚠️ <b>BOT CRASHED!</b>\n<code>{html.escape(str(exc))}</code>",
        )
        raise
    finally:
        await _send_accounting_backup(bot, reason="Bot Stopped / Shutdown")
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
