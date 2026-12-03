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
                KeyboardButton(text="💲 Set Markup %", style="primary"),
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


def shop_home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔍 Search Any Product (Live)",
                    switch_inline_query_current_chat="",
                    style="primary",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🌐 Proxy", callback_data="shop_grp:proxy", style="primary"
                ),
                InlineKeyboardButton(
                    text="🛡️ VPN", callback_data="shop_grp:vpn", style="primary"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📧 Gmail", callback_data="shop_grp:gmail", style="primary"
                ),
                InlineKeyboardButton(
                    text="🎓 Edu Mail", callback_data="shop_grp:edu", style="primary"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📨 Hotmail & Outlook",
                    callback_data="shop_grp:outlook",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="📱 Social & Others",
                    callback_data="shop_grp:other",
                    style="primary",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Close", callback_data="buy_close", style="danger"
                )
            ],
        ]
    )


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
                    text="📱 bKash", callback_data="dep_method:bkash", style="primary"
                ),
                InlineKeyboardButton(
                    text="📱 Nagad", callback_data="dep_method:nagad", style="primary"
                ),
                InlineKeyboardButton(
                    text="🚀 Rocket",
                    callback_data="dep_method:rocket",
                    style="primary",
                ),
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


def deposit_methods_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📱 bKash", callback_data="dep_method:bkash", style="primary"
                ),
                InlineKeyboardButton(
                    text="📱 Nagad", callback_data="dep_method:nagad", style="primary"
                ),
                InlineKeyboardButton(
                    text="🚀 Rocket",
                    callback_data="dep_method:rocket",
                    style="primary",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                )
            ],
        ]
    )


def deposit_submit_kb(method: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📝 I Sent Money (Submit TrxID)",
                    callback_data=f"dep_start:{method}",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Back", callback_data="open_deposit", style="primary"
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
                ),
            ],
        ]
    )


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


def deposit_mismatch_kb(method: str, support_username: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Try Again (আবার চেষ্টা করুন)",
                    callback_data=f"dep_start:{method}",
                    style="primary",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📸 Send Screenshot to Admin",
                    callback_data=f"dep_screenshot:{method}",
                    style="success",
                )
            ],
            [
                InlineKeyboardButton(
                    text="💬 Contact Admin",
                    url=f"https://t.me/{support_username}",
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel", callback_data="buy_close", style="danger"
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
