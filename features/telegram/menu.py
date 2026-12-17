from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from features.telegram.authorization import reject_if_unauthorized
from features.telegram.formatting import format_idr
from features.telegram.read_api import (
    get_accounts,
    get_categories,
    get_current_budget,
    get_current_budget_period_id,
    get_financial_position,
    get_history,
    get_monthly_summary,
    get_transaction,
)
from features.telegram.wizard import (
    TransactionWizard,
    WizardItem,
    WizardPayment,
    parse_positive_amount,
    validate_split,
    wizard_account_keyboard,
    wizard_allocation_keyboard,
    wizard_destination_account_keyboard,
    wizard_category_keyboard,
    wizard_review_keyboard,
    wizard_review_keyboard,
    wizard_type_keyboard,
)
from features.telegram.write_api import TestWriteIdempotency, mode_label, writes_enabled


CALLBACK_TTL_SECONDS = 10 * 60

LOG = logging.getLogger("pocket-ledger.telegram")


def _transaction_amount_suffix(row: dict) -> str:
    items = row.get("items") if isinstance(row, dict) else None
    if not isinstance(items, list) or not items:
        return ""
    amounts = [item.get("amount") for item in items if isinstance(item, dict)]
    if not amounts or any(not isinstance(a, int) for a in amounts):
        return ""
    return f" - {format_idr(sum(amounts))}"


DIVIDER = "━━━━━━━━━━━━━━━"


# Mirror the backend Available definition in app/services/kpis.py:
# active, non-reserved, liquid subtype. Display grouping only; the
# authoritative totals still come from the financial-position payload.
_LIQUID_SUBTYPES = {"CASH", "CHECKING", "E_WALLET", "BANK"}
_INVESTMENT_SUBTYPES = {
    "SAVINGS_FUND",
    "INVESTMENT",
    "BROKERAGE",
    "STOCK",
    "STOCKS",
    "MUTUAL_FUND",
    "RDPU",
}


def _decimal_amount(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() else None


def _active_account_rows(rows) -> list[dict]:
    if not isinstance(rows, list):
        return []
    return [
        row for row in rows
        if isinstance(row, dict) and row.get("active", True)
    ]


def _account_subtype(row: dict) -> str:
    return str(row.get("subtype") or "").upper()


def _account_icon(row: dict, group: str) -> str:
    subtype = _account_subtype(row)
    name = str(row.get("name") or "").lower()
    if group == "investment":
        return "📈"
    if group == "liabilities":
        if subtype == "CREDIT_CARD":
            return "💳"
        if subtype == "PAYLATER":
            return "🧾"
        if "car" in name:
            return "🚗"
        return "🔴"
    if row.get("reserved"):
        return "🔒"
    if subtype == "CASH":
        return "💵"
    if subtype in {"E_WALLET", "EWALLET"}:
        return "📱"
    return "🏦"


def _account_balance_line(row: dict, group: str) -> str:
    name = str(row.get("name") or "Unnamed account")
    return (
        f"{_account_icon(row, group)} {name} — "
        f"{format_idr(row.get('balance_as_of'))}"
    )


def _rows_subtotal(rows: list[dict]) -> Decimal:
    return sum(
        (
            amount
            for row in rows
            if (amount := _decimal_amount(row.get("balance_as_of"))) is not None
        ),
        Decimal(0),
    )


def _balance_section(title: str, rows: list[dict], group: str, subtotal) -> list[str]:
    lines = [f"{title} · {format_idr(subtotal)}"]
    if rows:
        ordered = sorted(
            rows,
            key=lambda row: (
                -(_decimal_amount(row.get("balance_as_of")) or Decimal(0)),
                str(row.get("name") or "").lower(),
            ),
        )
        lines.extend(_account_balance_line(row, group) for row in ordered)
    else:
        lines.append("— none —")
    return lines


def _balance_body(position) -> str:
    if not position or not isinstance(position, dict):
        return "💰 Your Balance\n" + DIVIDER + "\nNo financial position returned."

    # Older payloads without account detail keep the summary-only body.
    if "asset_accounts" not in position and "liability_accounts" not in position:
        return (
            "💰 Your Balance\n" + DIVIDER + "\n"
            f"🟢 Available\n   {format_idr(position.get('available_balance'))}\n\n"
            f"🏦 Tracked net worth\n   {format_idr(position.get('tracked_net_worth'))}\n"
            + DIVIDER + f"\n{mode_label()}"
        )

    assets = _active_account_rows(position.get("asset_accounts"))
    liabilities = _active_account_rows(position.get("liability_accounts"))

    available_rows = [
        row for row in assets
        if not row.get("reserved")
        and _account_subtype(row) in _LIQUID_SUBTYPES
    ]
    available_ids = {id(row) for row in available_rows}
    investment_rows = [
        row for row in assets
        if id(row) not in available_ids
        and _account_subtype(row) in _INVESTMENT_SUBTYPES
    ]
    grouped_ids = available_ids | {id(row) for row in investment_rows}
    saving_rows = [row for row in assets if id(row) not in grouped_ids]

    tracked_assets = _decimal_amount(position.get("tracked_assets"))
    if tracked_assets is None:
        tracked_assets = _rows_subtotal(assets)
    tracked_liabilities = _decimal_amount(position.get("tracked_liabilities"))
    if tracked_liabilities is None:
        tracked_liabilities = _rows_subtotal(liabilities)
    available_balance = _decimal_amount(position.get("available_balance"))
    if available_balance is None:
        available_balance = _rows_subtotal(available_rows)
    tracked_net_worth = _decimal_amount(position.get("tracked_net_worth"))
    if tracked_net_worth is None:
        tracked_net_worth = tracked_assets - tracked_liabilities

    lines = ["💰 Your Balance", DIVIDER]
    lines.extend(_balance_section(
        "🟢 Available", available_rows, "available", available_balance
    ))
    if saving_rows:
        lines.append("")
        lines.extend(_balance_section(
            "🏦 Saving", saving_rows, "saving", _rows_subtotal(saving_rows)
        ))
    if investment_rows:
        lines.append("")
        lines.extend(_balance_section(
            "📈 Investment",
            investment_rows,
            "investment",
            _rows_subtotal(investment_rows),
        ))
    if liabilities:
        lines.append("")
        lines.extend(_balance_section(
            "🔴 Liabilities",
            liabilities,
            "liabilities",
            _rows_subtotal(liabilities),
        ))
    lines.extend([
        DIVIDER,
        f"Total assets — {format_idr(tracked_assets)}",
        f"Net worth — {format_idr(tracked_net_worth)}",
        DIVIDER,
        mode_label(),
    ])
    return "\n".join(lines)


def _monthly_body(bucket) -> str:
    surplus = bucket.get("surplus") or 0
    icon = "📈" if surplus >= 0 else "📉"
    return (
        "📊 Monthly Summary\n" + DIVIDER + "\n"
        f"🟢 Income    {format_idr(bucket.get('income'))}\n"
        f"🔴 Expense   {format_idr(bucket.get('expense'))}\n"
        + DIVIDER + f"\n{icon} Surplus   {format_idr(bucket.get('surplus'))}"
    )


def _recent_body(items) -> str:
    if not items:
        return "🧾 Recent Activity\n" + DIVIDER + "\nNo recent transactions."
    icons = {"INCOME": "🟢", "EXPENSE": "🔴", "TRANSFER": "🔁"}
    lines = [
        f"{icons.get(row.get('tx_type'), '•')} #{row['id']} "
        f"{row.get('description') or row.get('counterparty') or row['tx_type']}"
        f"{_transaction_amount_suffix(row)}"
        for row in items[:10]
    ]
    return "🧾 Recent Activity\n" + DIVIDER + "\n" + "\n".join(lines)


def _accounts_body(accounts) -> str:
    if not accounts:
        return "🏦 Accounts\n" + DIVIDER + "\nNo accounts found."
    lines = [
        f"▸ {row['name']}\n   {format_idr(row.get('current_balance', row.get('opening_balance')))}"
        for row in accounts
    ]
    return "🏦 Accounts\n" + DIVIDER + "\n" + "\n".join(lines)


def settings_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏷️ Categories", callback_data="settings:categories"),
         InlineKeyboardButton("📊 Budget", callback_data="settings:budget")],
        [InlineKeyboardButton("➕ Expense Category", callback_data="settings:addcat:EXPENSE"),
         InlineKeyboardButton("➕ Income Category", callback_data="settings:addcat:INCOME")],
        [InlineKeyboardButton("➕ Allocation Category", callback_data="settings:addcat:ALLOCATION")],
        [InlineKeyboardButton("⬅️ Back", callback_data="action:back"),
         InlineKeyboardButton("🏠 Main Menu", callback_data="action:main")],
    ])


def _categories_body(categories) -> str:
    lines = ["⚙️ Categories", DIVIDER]
    for tx_type, icon in (("EXPENSE", "🔴"), ("INCOME", "🟢"), ("ALLOCATION", "🟣")):
        rows = [c for c in categories if c.get("tx_type") == tx_type]
        lines.append(f"{icon} {tx_type.title()}")
        lines += [f"   ▸ {c['name']}" for c in rows] or ["   (none)"]
    return "\n".join(lines)


def _budget_body(payload) -> str:
    if not payload:
        return "📊 Budget\n" + DIVIDER + "\nNo current budget period."
    period = payload.get("period", {})
    lines = ["📊 Budget", DIVIDER,
             f"🗓️ {period.get('start_date')} → {period.get('end_date')}"]
    overall = period.get("overall_limit")
    if overall:
        lines.append(f"🎯 Overall limit: {format_idr(overall)}")
    for parent in payload.get("parents", []):
        ceiling = parent.get("ceiling") or 0
        actual = parent.get("actual") or 0
        if ceiling:
            badge = " 🟣" if parent.get("tx_type") == "ALLOCATION" else ""
            lines.append(
                f"▸ {parent.get('name')}{badge}: {format_idr(actual)} / "
                f"{format_idr(ceiling)}"
            )
        else:
            lines.append(f"▸ {parent.get('name')}: {format_idr(actual)} spent · no ceiling set")
    return "\n".join(lines)

# Centralized menu labels: (plain label, icon, inline callback_data).
# Reply and inline keyboards render the same icon label; text routing
# accepts both the icon label and the legacy plain label.
MENU_ITEMS = (
    ("Add Transaction", "➕", "menu:add"),
    ("Check Balance", "💰", "menu:balance"),
    ("Monthly Summary", "📊", "menu:monthly"),
    ("Recent Activity", "🧾", "menu:recent"),
    ("Accounts", "🏦", "menu:accounts"),
    ("Settings", "⚙️", "menu:settings"),
)
MAIN_LABELS = tuple(label for label, _icon, _cb in MENU_ITEMS)


def menu_label(plain_label: str) -> str:
    for label, icon, _cb in MENU_ITEMS:
        if label == plain_label:
            return f"{icon} {label}"
    return plain_label


def normalize_menu_text(text: str) -> str | None:
    """Map icon or legacy plain menu text to the plain label, else None."""
    cleaned = (text or "").strip()
    if cleaned in MAIN_LABELS:
        return cleaned
    for label, icon, _cb in MENU_ITEMS:
        if cleaned == f"{icon} {label}":
            return label
    # Tolerate icon variants: strip leading non-alphanumeric symbols.
    stripped = cleaned.lstrip()
    while stripped and not stripped[0].isalnum():
        stripped = stripped[1:].lstrip()
    return stripped if stripped in MAIN_LABELS else None


def _menu_rows(items):
    return [items[i:i + 2] for i in range(0, len(items), 2)]


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        _menu_rows([menu_label(label) for label in MAIN_LABELS]),
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def main_inline_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(menu_label(label), callback_data=cb)
            for label, _icon, cb in row
        ]
        for row in _menu_rows(list(MENU_ITEMS))
    ]
    rows.append([
        InlineKeyboardButton("🏠 Main Menu", callback_data="action:main"),
        InlineKeyboardButton("🔄 Refresh Menu", callback_data="action:refresh"),
    ])
    return InlineKeyboardMarkup(rows)


def context_inline_keyboard() -> InlineKeyboardMarkup:
    # Read-only screens: Back/Main Menu only. Cancel is reserved for
    # active transaction wizards (wizard keyboards keep wizard:cancel).
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⬅️ Back", callback_data="action:back"),
            InlineKeyboardButton("🏠 Main Menu", callback_data="action:main"),
        ],
    ])


def recent_inline_keyboard(items: Iterable[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            f"#{row['id']} {row.get('description') or row.get('counterparty') or row['tx_type']}{_transaction_amount_suffix(row)}",
            callback_data=f"tx:{row['id']}",
        )]
        for row in items[:8]
    ]
    rows.append([
        InlineKeyboardButton("⬅️ Back", callback_data="action:back"),
        InlineKeyboardButton("🏠 Main Menu", callback_data="action:main"),
    ])
    return InlineKeyboardMarkup(rows)


def register_callback(context: ContextTypes.DEFAULT_TYPE, callback_id: str) -> None:
    callbacks = context.bot_data.setdefault("callbacks", {})
    callbacks[callback_id] = time.monotonic()


def callback_is_expired(context: ContextTypes.DEFAULT_TYPE, callback_id: str) -> bool:
    callbacks = context.bot_data.setdefault("callbacks", {})
    created = callbacks.get(callback_id)
    if created is None:
        return True
    return time.monotonic() - created > CALLBACK_TTL_SECONDS


def _is_duplicate_callback(context: ContextTypes.DEFAULT_TYPE, query_id: str) -> bool:
    """True if this exact callback query was already processed."""
    processed = context.bot_data.setdefault("processed_callbacks", {})
    now = time.monotonic()
    for key in [k for k, ts in processed.items() if now - ts > CALLBACK_TTL_SECONDS]:
        processed.pop(key, None)
    if query_id in processed:
        return True
    processed[query_id] = now
    return False


def _is_stale_callback(query) -> bool:
    """True if the button message is older than the callback TTL."""
    message = getattr(query, "message", None)
    candidates = [
        value
        for value in (getattr(message, "date", None), getattr(message, "edit_date", None))
        if isinstance(value, datetime)
    ]
    if not candidates:
        return False
    sent_at = max(
        value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        for value in candidates
    )
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - sent_at).total_seconds() > CALLBACK_TTL_SECONDS


async def _safe_edit(query, text: str, reply_markup=None) -> bool:
    """Edit in place; on failure send nothing (no duplicate menus)."""
    try:
        await query.edit_message_text(text, reply_markup=reply_markup)
        return True
    except Exception:
        return False


# Read-only navigation that must keep working on an expired message,
# otherwise every button on that message is dead and the only way out
# is typing /start. These actions never write financial data.
_RECOVERY_ACTIONS = {"action:main", "action:back", "action:refresh"}


async def _send_fresh_main_menu(query) -> bool:
    """Send a brand-new Main Menu message and retire the expired one.

    Editing the expired message in place is not enough: when it already
    shows "Main Menu" with the same keyboard, Telegram rejects the edit
    as not modified, edit_date never moves, and every button stays
    expired. A new message starts a fresh callback TTL.
    """
    message = getattr(query, "message", None)
    reply_text = getattr(message, "reply_text", None)
    if reply_text is None:
        return await _safe_edit(query, "Main Menu", reply_markup=main_inline_keyboard())
    try:
        await reply_text("🏠 Main Menu", reply_markup=main_inline_keyboard())
    except Exception:
        return await _safe_edit(query, "Main Menu", reply_markup=main_inline_keyboard())
    # Fresh menu is out; clear the dead buttons so they cannot be tapped
    # again by mistake. Failure here is harmless.
    try:
        await query.edit_message_text(
            "⏰ Menu expired — use the fresh menu below.",
            reply_markup=None,
        )
    except Exception:
        pass
    return True


async def menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return

    user_id = getattr(getattr(update, "effective_user", None), "id", 0)
    sessions = context.bot_data.setdefault("wizard_sessions", {})
    pending = context.bot_data.setdefault("settings_pending", {})
    if user_id in pending and writes_enabled():
        tx_type = pending.pop(user_id)
        name = (update.message.text or "").strip()
        try:
            from features.telegram.write_api import create_category
            await create_category(name=name, tx_type=tx_type)
            body = f"✅ {tx_type.title()} category added: {name}"
        except Exception:
            body = "⚠️ Could not add category. Please try again."
        await update.message.reply_text(body, reply_markup=settings_inline_keyboard())
        return
    wizard = sessions.get(user_id)
    if wizard is not None:
        if wizard.expired():
            sessions.pop(user_id, None)
            await update.message.reply_text(
                "Wizard session expired. No transaction was changed.",
                reply_markup=main_reply_keyboard(),
            )
            return
        text = (update.message.text or "").strip()
        if wizard.state == "amount":
            try:
                wizard.amount = parse_positive_amount(text)
                wizard.state = "account"
                accounts = await get_accounts()
                if not accounts:
                    await update.message.reply_text(
                        "No TEST accounts are available.",
                        reply_markup=context_inline_keyboard(),
                    )
                    return
                await update.message.reply_text(
                    "Choose an account.",
                    reply_markup=wizard_account_keyboard(accounts),
                )
            except Exception as cause:
                await update.message.reply_text(
                    str(cause),
                    reply_markup=context_inline_keyboard(),
                )
            return
        if wizard.state == "description":
            wizard.description = None if text.lower() in ("-", "none") else text
            wizard.state = "review"
            review = (
                f"🧾 Review Transaction\n{DIVIDER}\n"
                f"Type: {wizard.type.title()}\n"
                f"Amount: {format_idr(wizard.amount)}\n"
                f"Account ID: {wizard.account_id}\n"
                f"Destination ID: {wizard.destination_account_id or '-'}\n"
                f"Category ID: {wizard.category_id}\n"
                f"Allocation: {wizard.allocation_name or '— none —'}\n"
                f"Description: {wizard.description or '-'}"
            )
            await update.message.reply_text(
                review,
                reply_markup=wizard_review_keyboard(
                    confirm_enabled=writes_enabled()
                ),
            )
            return

    # Authorization already checked above; normalize icon/legacy text.
    text = normalize_menu_text(update.message.text or "")
    if text is None:
        await update.message.reply_text(
            "Unknown menu action. Use the main menu.",
            reply_markup=main_reply_keyboard(),
        )
        return
    try:
        if text == "Accounts":
            accounts = await get_accounts()
            body = _accounts_body(accounts)
        elif text == "Check Balance":
            position = await get_financial_position()
            body = _balance_body(position)
        elif text == "Recent Activity":
            history = await get_history()
            items = history.get("items", [])
            body = _recent_body(items)
        elif text == "Monthly Summary":
            summary = await get_monthly_summary()
            body = _monthly_body(summary["cash_flow"].get("buckets", [{}])[-1])
        elif text == "Settings":
            await update.message.reply_text(
                "⚙️ Settings\n" + DIVIDER
                + "\nView categories & budget, or add a category.",
                reply_markup=settings_inline_keyboard(),
            )
            return
        elif text == "Add Transaction":
            await update.message.reply_text(
                "Choose transaction type.",
                reply_markup=wizard_type_keyboard(),
            )
            return
        else:
            body = "⚙️ Settings\n" + DIVIDER + "\nTap ⚙️ Settings in the inline menu."
    except Exception:
        body = "Pocket Ledger API is unavailable. Please try again."

    await update.message.reply_text(body, reply_markup=context_inline_keyboard())


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        if update.callback_query is not None:
            LOG.info("callback outcome=unauthorized")
            await update.callback_query.answer("🚫 Access denied.", show_alert=True)
        return

    query = update.callback_query
    if query is None:
        return

    data = query.data or ""
    if not data.startswith(("menu:", "action:", "tx:", "wizard:", "settings:")):
        LOG.info("callback outcome=invalid")
        await query.answer("⚠️ Invalid action.", show_alert=True)
        await query.edit_message_text("Invalid callback. Return to the main menu.")
        return

    if _is_duplicate_callback(context, str(query.id)):
        LOG.info("callback outcome=duplicate data_prefix=%s", data.split(":", 1)[0])
        await query.answer("ℹ️ Already processed.", show_alert=True)
        return
    is_stale = _is_stale_callback(query)
    if is_stale and data not in _RECOVERY_ACTIONS:
        LOG.info("callback outcome=stale data_prefix=%s", data.split(":", 1)[0])
        # show_alert: a plain toast is transient and easily missed.
        # The requested action is not executed, but the same tap still
        # delivers a fresh menu so the user is never stuck.
        await query.answer(
            "⏰ This button has expired. Fresh menu sent below.",
            show_alert=True,
        )
        await _send_fresh_main_menu(query)
        return
    register_callback(context, f"{query.id}:{data}")
    LOG.info("callback outcome=ok action=%s",
             ":".join(data.split(":")[:2]))

    if data == "action:cancel":
        # Legacy read-only Cancel buttons on old messages still work.
        await query.answer("Cancelled.")
        await _safe_edit(
            query,
            "Cancelled. No data was changed.",
            reply_markup=context_inline_keyboard(),
        )
        return
    if data in _RECOVERY_ACTIONS:
        if is_stale:
            LOG.info("callback outcome=stale-recovery action=%s", data)
            await query.answer("🔄 Fresh menu sent below.")
            await _send_fresh_main_menu(query)
            return
        answers = {
            "action:main": "Main menu.",
            "action:back": "Back.",
            "action:refresh": "🔄 Menu refreshed.",
        }
        await query.answer(answers[data])
        await _safe_edit(query, "Main Menu", reply_markup=main_inline_keyboard())
        return

    if data.startswith("tx:"):
        try:
            transaction_id = int(data.split(":", 1)[1])
            transaction = await get_transaction(transaction_id)
            if not transaction:
                body = "Transaction not found."
            else:
                body = (
                    f"#{transaction['id']} {transaction['tx_type']}\n"
                    f"Date: {transaction['tx_date']}\n"
                    f"Description: {transaction.get('description') or '-'}\n"
                    f"Amount:{_transaction_amount_suffix(transaction) or ' Rp-'}"
                )
        except Exception:
            body = "Transaction could not be loaded."
        await query.answer()
        await query.edit_message_text(body, reply_markup=context_inline_keyboard())
        return

    if data.startswith("wizard:"):
        action = data.split(":", 2)[1:]
        if action[0] == "cancel":
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            context.bot_data.setdefault("wizard_sessions", {}).pop(user_id, None)
            await query.answer("Cancelled.")
            await query.edit_message_text(
                "Wizard cancelled. No transaction was changed.",
                reply_markup=main_inline_keyboard(),
            )
            return
        if action[0] == "confirm":
            if not writes_enabled():
                await query.answer("⚠️ Writes are disabled.", show_alert=True)
                await query.edit_message_text(
                    "Confirmation is preview-only. No transaction was submitted.",
                    reply_markup=context_inline_keyboard(),
                )
                return
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is None or wizard.expired():
                await query.answer("⚠️ Wizard expired.", show_alert=True)
                await query.edit_message_text("Wizard session expired. No transaction was submitted.")
                return
            if wizard.confirmed:
                await query.answer("⚠️ Already confirmed.", show_alert=True)
                await query.edit_message_text("This confirmation was already processed.")
                return
            if wizard.amount is None or wizard.account_id is None:
                await query.answer("⚠️ Wizard incomplete.", show_alert=True)
                await query.edit_message_text("Wizard review is incomplete.")
                return
            if wizard.type != "transfer" and wizard.category_id is None:
                await query.answer("⚠️ Wizard incomplete.", show_alert=True)
                await query.edit_message_text("Wizard review is incomplete.")
                return
            if wizard.type == "transfer" and wizard.destination_account_id is None:
                await query.answer("⚠️ Wizard incomplete.", show_alert=True)
                await query.edit_message_text("Wizard review is incomplete.")
                return
            gate = context.bot_data.setdefault("write_idempotency", TestWriteIdempotency())
            wizard.confirmed = True
            confirmation_key = wizard.confirmation_key
            try:
                if wizard.type == "expense":
                    validate_split(
                        [WizardItem(category_id=wizard.category_id, amount=wizard.amount)],
                        [WizardPayment(account_id=wizard.account_id, amount=wizard.amount)],
                    )
                    result = await gate.submit_expense(
                        confirmation_key,
                        tx_date=date.today().isoformat(),
                        budget_period_id=wizard.budget_period_id
                        or await get_current_budget_period_id(),
                        item_category_id=wizard.category_id,
                        item_amount=wizard.amount,
                        payment_account_id=wizard.account_id,
                        description=wizard.description or "TGB-06 synthetic expense",
                    )
                elif wizard.type == "income":
                    result = await gate.submit_income(
                        confirmation_key,
                        tx_date=date.today().isoformat(),
                        destination_account_id=wizard.account_id,
                        received_amount=wizard.amount,
                        item_category_id=wizard.category_id,
                        description=wizard.description or "TGB-06 synthetic income",
                    )
                else:
                    result = await gate.submit_transfer(
                        confirmation_key,
                        tx_date=date.today().isoformat(),
                        source_account_id=wizard.account_id,
                        destination_account_id=wizard.destination_account_id,
                        amount=wizard.amount,
                        description=wizard.description or "TGB-07 synthetic transfer",
                        allocation_category_id=wizard.allocation_category_id,
                    )
                await query.answer("Transaction submitted.")
                await query.edit_message_text(
                    f"✅ Transaction submitted!\n{DIVIDER}\nAmount: {format_idr(wizard.amount)}\n"
                    f"{'ID' if 'id' in result else 'IDs'}: "
                    f"{result.get('id') or result.get('transaction_ids')}",
                )
            except Exception:
                wizard.confirmed = False
                await query.answer("⚠️ Submission failed.", show_alert=True)
                await query.edit_message_text(
                    "TEST transaction failed safely. No success was assumed.",
                    reply_markup=context_inline_keyboard(),
                )
            return
        if action[0] == "edit":
            await query.answer("Edit mode.")
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is not None:
                wizard.state = "amount"
            await query.edit_message_text(
                "Enter the amount again.",
                reply_markup=wizard_type_keyboard(),
            )
            return
        if action[0] == "type" and len(action) > 1:
            transaction_type = action[1]
            if transaction_type not in ("expense", "income", "transfer"):
                await query.answer("Invalid transaction type.")
                await query.edit_message_text("Invalid transaction type.")
                return
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            sessions[user_id] = TransactionWizard(type=transaction_type)
            await query.answer("Type selected.")
            await query.edit_message_text(
                f"{transaction_type.title()} selected. Enter a positive whole-Rupiah amount.",
                reply_markup=context_inline_keyboard(),
            )
            return
        if action[0] == "account" and len(action) > 1:
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is None or wizard.expired():
                await query.answer("⚠️ Wizard expired.", show_alert=True)
                await query.edit_message_text("Wizard session expired.")
                return
            try:
                wizard.account_id = int(action[1])
                if wizard.type == "transfer":
                    wizard.state = "destination"
                    accounts = await get_accounts()
                    await query.answer("Source selected.")
                    await query.edit_message_text(
                        "Choose a destination account.",
                        reply_markup=wizard_destination_account_keyboard(accounts, wizard.account_id),
                    )
                    return
                wizard.state = "category"
                categories = await get_categories(
                    "EXPENSE" if wizard.type == "expense" else "INCOME"
                )
                if not categories:
                    await query.answer("No categories.")
                    await query.edit_message_text("No TEST categories are available.")
                    return
                await query.answer("Account selected.")
                await query.edit_message_text(
                    "Choose a category.",
                    reply_markup=wizard_category_keyboard(categories),
                )
            except Exception:
                await query.answer("Invalid account.")
            return
        if action[0] == "destination" and len(action) > 1:
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is None or wizard.expired():
                await query.answer("⚠️ Wizard expired.", show_alert=True)
                await query.edit_message_text("Wizard session expired.")
                return
            try:
                destination_id = int(action[1])
                if wizard.account_id == destination_id:
                    await query.answer("Same account is invalid.")
                    await query.edit_message_text("Source and destination must be different.")
                    return
                wizard.destination_account_id = destination_id
                wizard.state = "allocation"
                categories = await get_categories("ALLOCATION")
                await query.answer("Destination selected.")
                if not categories:
                    wizard.state = "description"
                    await query.edit_message_text(
                        "Enter a description, or send '-' for none.",
                        reply_markup=context_inline_keyboard(),
                    )
                    return
                await query.edit_message_text(
                    "🟣 Allocation (optional intent — fills that "
                    "allocation budget, not spending). "
                    "⭐ = default suggestion for this destination.",
                    reply_markup=wizard_allocation_keyboard(
                        categories, destination_id),
                )
            except Exception:
                await query.answer("Invalid destination.")
            return
        if action[0] == "allocation" and len(action) > 1:
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is None or wizard.expired():
                await query.answer("⚠️ Wizard expired.", show_alert=True)
                await query.edit_message_text("Wizard session expired.")
                return
            try:
                allocation_id = int(action[1])
                if allocation_id:
                    categories = await get_categories("ALLOCATION")
                    chosen = next(
                        (c for c in categories
                         if c.get("id") == allocation_id), None)
                    if chosen is None:
                        await query.answer("Invalid allocation.")
                        return
                    wizard.allocation_category_id = allocation_id
                    wizard.allocation_name = str(chosen["name"])
                else:
                    wizard.allocation_category_id = None
                    wizard.allocation_name = None
                wizard.state = "description"
                await query.answer("Allocation selected.")
                await query.edit_message_text(
                    "Enter a description, or send '-' for none.",
                    reply_markup=context_inline_keyboard(),
                )
            except Exception:
                await query.answer("Invalid allocation.")
            return
        if action[0] == "category" and len(action) > 1:
            user_id = getattr(getattr(update, "effective_user", None), "id", 0)
            sessions = context.bot_data.setdefault("wizard_sessions", {})
            wizard = sessions.get(user_id)
            if wizard is None or wizard.expired():
                await query.answer("⚠️ Wizard expired.", show_alert=True)
                await query.edit_message_text("Wizard session expired.")
                return
            try:
                wizard.category_id = int(action[1])
                wizard.state = "description"
                await query.answer("Category selected.")
                await query.edit_message_text(
                    "Enter a description, or send '-' for none.",
                    reply_markup=context_inline_keyboard(),
                )
            except Exception:
                await query.answer("Invalid category.")
            return

    if data.startswith("settings:"):
        parts = data.split(":")
        try:
            if parts[1] == "categories":
                cats = (await get_categories("EXPENSE")
                        + await get_categories("INCOME")
                        + await get_categories("ALLOCATION"))
                body = _categories_body(cats)
            elif parts[1] == "budget":
                body = _budget_body(await get_current_budget())
            elif parts[1] == "addcat" and len(parts) > 2:
                if not writes_enabled():
                    body = ("⚙️ Settings\n" + DIVIDER + "\n"
                            f"{mode_label()} · writes disabled.\n"
                            "Category creation opens with Production writes.")
                else:
                    user_id = getattr(getattr(update, "effective_user", None), "id", 0)
                    context.bot_data.setdefault("settings_pending", {})[user_id] = parts[2]
                    body = f"Send the new {parts[2].title()} category name."
            else:
                body = "⚙️ Settings"
        except Exception:
            body = "Pocket Ledger API is unavailable. Please try again."
        await query.answer()
        await query.edit_message_text(body, reply_markup=settings_inline_keyboard())
        return

    label = data.split(":", 1)[1].replace("-", " ").title()
    if data == "menu:add":
        label = "Add Transaction"
    keyboard = context_inline_keyboard()
    if data == "menu:add":
        await query.answer("Transaction wizard preview.")
        await query.edit_message_text(
            "Choose transaction type.",
            reply_markup=wizard_type_keyboard(),
        )
        return

    try:
        if data == "menu:accounts":
            accounts = await get_accounts()
            body = _accounts_body(accounts)
        elif data == "menu:balance":
            position = await get_financial_position()
            body = _balance_body(position)
        elif data == "menu:recent":
            history = await get_history()
            items = history.get("items", [])
            body = _recent_body(items)
            keyboard = recent_inline_keyboard(items) if items else context_inline_keyboard()
        elif data == "menu:monthly":
            summary = await get_monthly_summary()
            bucket = summary["cash_flow"].get("buckets", [{}])[-1]
            body = _monthly_body(bucket)
        else:
            body = "⚙️ Settings\n" + DIVIDER + "\nView categories & budget, or add a category."
            keyboard = settings_inline_keyboard()
    except Exception:
        body = "Pocket Ledger API is unavailable. Please try again."
    await query.answer()
    await query.edit_message_text(
        body,
        reply_markup=keyboard,
    )
