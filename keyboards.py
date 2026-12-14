from typing import Any
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


def main_menu_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [
            KeyboardButton(text="🛍️ Shop", style="primary"),
            KeyboardButton(text="📦 Orders", style="primary"),
            KeyboardButton(text="💳 Wallet", style="success"),
        ],
        [
            KeyboardButton(text="📊 MB Check", style="primary"),
            KeyboardButton(text="🔐 OTP", style="primary"),
            KeyboardButton(text="💬 Support", style="primary"),
        ],
        [KeyboardButton(text="📖 How to Use", style="primary")],
    ]
    if is_admin:
        rows[-1].append(KeyboardButton(text="🛠️ Admin Panel", style="danger"))
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Cancel", style="danger")]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def admin_menu_kb(maintenance: bool = False) -> ReplyKeyboardMarkup:
    maint_lbl = "Maintenance: ON" if maintenance else "🔧 Maintenance: OFF"
    maint_style = "success" if maintenance else "danger"
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="📊 Admin Stats", style="primary"),
                KeyboardButton(text="⏳ Pending Deposits", style="primary"),
            ],
            [
                KeyboardButton(text="➕ Add Balance", style="success"),
                KeyboardButton(text="➖ Cut Balance", style="danger"),
            ],
            [
                KeyboardButton(text="🔍 Find User", style="primary"),
                KeyboardButton(text="📢 Broadcast", style="primary"),
            ],
            [
                KeyboardButton(text="💲 Profit & Markup", style="primary"),
                KeyboardButton(text="🔀 Product ON/OFF", style="primary"),
            ],
            [
                KeyboardButton(text="🏦 Reseller Balance", style="primary"),
            ],
            [
                KeyboardButton(text=maint_lbl, style=maint_style),
                KeyboardButton(text="🔄 Reload Bot", style="primary"),
            ],
            [
                KeyboardButton(text="📤 Backup & Report", style="success"),
                KeyboardButton(text="⬅️ Back to User Menu", style="danger"),
            ],
        ],
        resize_keyboard=True,
    )


def user_ban_kb(target_id: int, is_banned: bool) -> InlineKeyboardMarkup:
    if is_banned:
        btn = InlineKeyboardButton(
            text="✅ Unban User",
            callback_data=f"adm_ban:{target_id}:0",
            style="success",
        )
    else:
        btn = InlineKeyboardButton(
            text="🚫 Ban User",
            callback_data=f"adm_ban:{target_id}:1",
            style="danger",
        )
    return InlineKeyboardMarkup(inline_keyboard=[[btn]])


def shop_home_kb(disabled_groups: set[str] | None = None) -> InlineKeyboardMarkup:
    dis = disabled_groups or set()
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🔍 Search Any Product (Live)",
                switch_inline_query_current_chat="",
                style="primary",
            )
        ]
    ]
    pairs = [
        ("proxy", "🌐 Proxy"),
        ("vpn", "🛡️ VPN"),
        ("gmail", "📧 Gmail"),
        ("edu", "🎓 Edu Mail"),
        ("outlook", "📨 Hotmail & Outlook"),
        ("other", "📱 Social & Others"),
    ]
    buf: list[InlineKeyboardButton] = []
    for key, label in pairs:
        if key not in dis:
            buf.append(
                InlineKeyboardButton(
                    text=label, callback_data=f"shop_grp:{key}", style="primary"
                )
            )
            if len(buf) == 2:
                rows.append(buf)
                buf = []
    if buf:
        rows.append(buf)

    if "otp" not in dis:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📲 Virtual OTP Numbers (GetSmsWeb)",
                    callback_data="shop_grp:otp",
                    style="success",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="❌ Close", callback_data="buy_close", style="danger"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_product_toggle_kb(disabled_groups: set[str]) -> InlineKeyboardMarkup:
    items = [
        ("proxy", "🌐 Proxy (H143)"),
        ("vpn", "🛡️ VPN Accounts"),
        ("gmail", "📧 Gmail & OTP"),
        ("edu", "🎓 Edu Mail"),
        ("outlook", "📨 Hotmail & Outlook"),
        ("other", "📱 Social & Others"),
        ("otp", "📲 Virtual OTP (GetSmsWeb)"),
    ]
    rows: list[list[InlineKeyboardButton]] = []
    for key, label in items:
        is_on = key not in disabled_groups
        badge = "✅ ON" if is_on else "⛔ OFF"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{label}: {badge}",
                    callback_data=f"adm_tog_grp:{key}",
                    style="success" if is_on else "danger",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="📲 Toggle Individual GetSmsWeb Services",
                callback_data="adm_tog_otp_list:1",
                style="primary",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_otp_toggle_kb(
    services: list[dict[str, Any]],
    disabled_otp: set[str],
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for s in services:
        sid = str(s.get("id") or s.get("service_id") or "")
        name = str(s.get("name") or s.get("service_name") or "Service")[:20]
        country = str(s.get("country") or s.get("country_name") or "")[:10]
        is_on = sid not in disabled_otp
        badge = "✅" if is_on else "⛔"
        lbl = f"{badge} {name} ({country})" if country else f"{badge} {name}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=lbl[:58],
                    callback_data=f"adm_tog_otp:{sid}:{page}",
                    style="success" if is_on else "danger",
                )
            ]
        )
    nav: list[InlineKeyboardButton] = []
    if page > 1:
        nav.append(
            InlineKeyboardButton(
                text="⬅️ Prev",
                callback_data=f"adm_tog_otp_list:{page - 1}",
                style="primary",
            )
        )
    if page < total_pages:
        nav.append(
            InlineKeyboardButton(
                text="Next ➡️",
                callback_data=f"adm_tog_otp_list:{page + 1}",
                style="primary",
            )
        )
    if nav:
        rows.append(nav)
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Product ON/OFF",
                callback_data="adm_tog_back",
                style="primary",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def shop_group_kb(
    matched_categories: list[dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🔍 Search Any Product (Live)",
                switch_inline_query_current_chat="",
                style="primary",
            )
        ]
    ]

    for cat in matched_categories:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📁 {cat['name']} ({cat['products']})",
                    callback_data=f"mail_cat:{cat['slug']}:1",
                    style="primary",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Shop", callback_data="shop_home", style="primary"
            ),
            InlineKeyboardButton(
                text="❌ Close", callback_data="buy_close", style="danger"
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def proxy_packages_kb(
    packages: list[dict[str, Any]], currency_symbol: str = "৳"
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🔍 Search Any Product (Live)",
                switch_inline_query_current_chat="",
                style="primary",
            )
        ]
    ]
    for pkg in packages:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{pkg['label']}  •  {currency_symbol}{pkg['price']:.0f}",
                    callback_data=f"buy_pkg:{pkg['id']}",
                    style="primary",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Shop", callback_data="shop_home", style="primary"
            ),
            InlineKeyboardButton(
                text="❌ Close", callback_data="buy_close", style="danger"
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_package_kb(
    package_id: str, quantity: int, has_balance: bool
) -> InlineKeyboardMarkup:
    dec_qty = max(1, quantity - 1)
    inc_qty = min(50, quantity + 1)

    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="➖",
                callback_data=f"qty_step:{package_id}:{dec_qty}",
                style="danger",
            ),
            InlineKeyboardButton(
                text=f"📦 Qty: {quantity}",
                callback_data=f"qty_info:{quantity}",
                style="primary",
            ),
            InlineKeyboardButton(
                text="➕",
                callback_data=f"qty_step:{package_id}:{inc_qty}",
                style="success",
            ),
        ]
    ]
    if has_balance:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"✅ Confirm & Buy ({quantity}x)",
                    callback_data=f"buy_confirm:{package_id}:{quantity}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="💳 Add Money Now",
                    callback_data="open_deposit",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Packages",
                callback_data="buy_back_pkgs",
                style="primary",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mail_products_kb(
    items: list[dict[str, Any]],
    category_slug: str,
    meta: dict[str, Any],
    price_fn: Any,
    currency_symbol: str = "৳",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🔍 Search Any Product (Live)",
                switch_inline_query_current_chat="",
                style="primary",
            )
        ]
    ]
    for p in items:
        cost = float(p.get("your_price", p.get("price", 0)))
        sell = price_fn(cost)
        stock = p.get("stock", 0)
        title = str(p.get("title", "Product"))[:28]
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{title} • {currency_symbol}{sell:.2f} ({stock})",
                    callback_data=f"mail_prod:{p['id']}",
                    style="primary",
                )
            ]
        )

    nav: list[InlineKeyboardButton] = []
    page = int(meta.get("page", 1))
    if page > 1:
        nav.append(
            InlineKeyboardButton(
                text="⬅️ Prev",
                callback_data=f"mail_cat:{category_slug}:{page - 1}",
                style="primary",
            )
        )
    if meta.get("has_more"):
        nav.append(
            InlineKeyboardButton(
                text="Next ➡️",
                callback_data=f"mail_cat:{category_slug}:{page + 1}",
                style="primary",
            )
        )
    if nav:
        rows.append(nav)

    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Shop", callback_data="shop_home", style="primary"
            ),
            InlineKeyboardButton(
                text="❌ Close", callback_data="buy_close", style="danger"
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mail_confirm_kb(
    product_id: int,
    quantity: int,
    max_qty: int,
    packs: list[dict[str, Any]] | None,
    has_balance: bool,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if packs:
        pack_row: list[InlineKeyboardButton] = []
        for pk in packs:
            if pk.get("available"):
                q = int(pk["quantity"])
                mark = "✓ " if q == quantity else ""
                pack_row.append(
                    InlineKeyboardButton(
                        text=f"{mark}{q}x",
                        callback_data=f"mail_qty:{product_id}:{q}",
                        style="success" if q == quantity else "primary",
                    )
                )
        if pack_row:
            rows.append(pack_row)
    else:
        dec_q = max(1, quantity - 1)
        inc_q = min(max(1, max_qty), quantity + 1)
        rows.append(
            [
                InlineKeyboardButton(
                    text="➖",
                    callback_data=f"mail_qty:{product_id}:{dec_q}",
                    style="danger",
                ),
                InlineKeyboardButton(
                    text=f"📦 Qty: {quantity}",
                    callback_data=f"qty_info:{quantity}",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="➕",
                    callback_data=f"mail_qty:{product_id}:{inc_q}",
                    style="success",
                ),
            ]
        )

    if has_balance:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"✅ Confirm & Buy ({quantity}x)",
                    callback_data=f"mail_buy:{product_id}:{quantity}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="💳 Add Money Now",
                    callback_data="open_deposit",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Shop", callback_data="shop_home", style="primary"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def orders_tabs_kb(active: str = "proxies") -> InlineKeyboardMarkup:
    def _lbl(key: str, text: str) -> str:
        return f"• {text} •" if active == key else text

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=_lbl("proxies", "🌐 Proxies"),
                    callback_data="ord_tab:proxies",
                    style="success" if active == "proxies" else "primary",
                ),
                InlineKeyboardButton(
                    text=_lbl("accounts", "📧 Accounts"),
                    callback_data="ord_tab:accounts",
                    style="success" if active == "accounts" else "primary",
                ),
                InlineKeyboardButton(
                    text=_lbl("deposits", "📜 Deposits"),
                    callback_data="ord_tab:deposits",
                    style="success" if active == "deposits" else "primary",
                ),
            ]
        ]
    )


def wallet_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💳 Add Money (PipraPay)",
                    callback_data="open_deposit",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📜 Deposit History",
                    callback_data="ord_tab:deposits",
                    style="primary",
                )
            ],
        ]
    )


def piprapay_checkout_kb(
    pay_url: str, pp_id: str = "", deposit_id: int = 0
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="💳 Pay Now (bKash / Nagad / Rocket)",
                url=pay_url,
                style="success",
            )
        ]
    ]
    if pp_id:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🔄 Check Payment Status",
                    callback_data=f"pp_check:{pp_id}",
                    style="primary",
                )
            ]
        )
    elif deposit_id:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🔄 Check Payment Status",
                    callback_data=f"pp_check_dep:{deposit_id}",
                    style="primary",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="❌ Cancel", callback_data="buy_close", style="danger"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def deposit_success_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🛍️ Shop Now", callback_data="shop_home", style="primary"
                ),
                InlineKeyboardButton(
                    text="❌ Close", callback_data="buy_close", style="danger"
                ),
            ]
        ]
    )


def order_success_kb(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🛒 আবার কিনুন (Buy Again)",
                    callback_data=f"mail_prod:{product_id}",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🛍️ Shop", callback_data="shop_home", style="primary"
                ),
                InlineKeyboardButton(
                    text="📊 MB Check", callback_data="usage_manual", style="primary"
                ),
            ],
        ]
    )





def deposit_admin_kb(deposit_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Approve",
                    callback_data=f"dep_approve:{deposit_id}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Reject",
                    callback_data=f"dep_reject:{deposit_id}",
                    style="danger",
                ),
            ]
        ]
    )


def admin_panel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⏳ Pending Deposits",
                    callback_data="adm_pending",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="➕ Add Balance",
                    callback_data="adm_addbal_help",
                    style="success",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🔄 Refresh Stats",
                    callback_data="adm_refresh",
                    style="primary",
                )
            ],
        ]
    )


def my_proxies_kb(orders: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="🌐 Proxies", callback_data="ord_tab:proxies", style="success"
            ),
            InlineKeyboardButton(
                text="📧 Accounts", callback_data="ord_tab:accounts", style="primary"
            ),
            InlineKeyboardButton(
                text="📜 Deposits", callback_data="ord_tab:deposits", style="primary"
            ),
        ]
    ]
    for o in orders[:3]:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📊 Check Usage (Order #{o['id']})",
                    callback_data=f"usage_order:{o['id']}",
                    style="primary",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="🔍 Check by Username (MB/GB)",
                callback_data="usage_manual",
                style="primary",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def usage_result_kb(username: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Refresh Usage",
                    callback_data=f"usage_recheck:{username}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="🔍 Check Another",
                    callback_data="usage_manual",
                    style="primary",
                ),
            ]
        ]
    )


def otp_refresh_kb(target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Refresh Code",
                    callback_data=f"otp_refresh:{target[:50]}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="🔍 Check Another",
                    callback_data="otp_another",
                    style="primary",
                ),
            ]
        ]
    )


def admin_markup_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📧 Mail & Accounts %",
                    callback_data="adm_mk:mail",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="🌐 Proxy %",
                    callback_data="adm_mk:proxy",
                    style="primary",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📲 Virtual OTP %",
                    callback_data="adm_mk:otp",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="💵 OTP Min Profit (৳)",
                    callback_data="adm_mk:otp_min",
                    style="primary",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🔄 Reset All to Default",
                    callback_data="adm_mk:reset",
                    style="danger",
                )
            ],
        ]
    )


def otp_services_kb(
    services: list[dict[str, Any]],
    page: int,
    total_pages: int,
    price_fn: Any,
    currency_symbol: str = "৳",
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for s in services:
        sid = str(s.get("id") or s.get("service_id") or "")
        name = str(s.get("name") or s.get("service_name") or "Service")[:20]
        country = str(s.get("country") or s.get("country_name") or "")[:12]
        cost = float(s.get("price") or s.get("cost") or 0)
        sell = price_fn(cost)
        lbl = f"{name} ({country}) • {currency_symbol}{sell:.2f}" if country else f"{name} • {currency_symbol}{sell:.2f}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=lbl[:60],
                    callback_data=f"gs_prod:{sid}",
                    style="primary",
                )
            ]
        )
    nav: list[InlineKeyboardButton] = []
    if page > 1:
        nav.append(
            InlineKeyboardButton(
                text="⬅️ Prev", callback_data=f"gs_page:{page - 1}", style="primary"
            )
        )
    if page < total_pages:
        nav.append(
            InlineKeyboardButton(
                text="Next ➡️", callback_data=f"gs_page:{page + 1}", style="primary"
            )
        )
    if nav:
        rows.append(nav)
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to Shop", callback_data="shop_home", style="primary"
            ),
            InlineKeyboardButton(
                text="❌ Close", callback_data="buy_close", style="danger"
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def otp_confirm_kb(service_id: str, has_balance: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if has_balance:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Buy Number Now",
                    callback_data=f"gs_buy:{service_id}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="💳 Add Money Now",
                    callback_data="open_deposit",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="⬅️ Back to OTP List", callback_data="gs_page:1", style="primary"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def otp_order_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Check OTP Code",
                    callback_data=f"gs_check:{order_id}",
                    style="success",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel & Refund",
                    callback_data=f"gs_cancel:{order_id}",
                    style="danger",
                ),
            ]
        ]
    )
