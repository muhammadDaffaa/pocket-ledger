from __future__ import annotations

import time
from typing import Iterable

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from features.telegram.authorization import reject_if_unauthorized
from features.telegram.read_api import (
    get_accounts,
    get_financial_position,
    get_history,
    get_monthly_summary,
    get_transaction,
)


CALLBACK_TTL_SECONDS = 10 * 60

MAIN_LABELS = (
    "Add Transaction",
    "Check Balance",
    "Monthly Summary",
    "Recent Activity",
    "Accounts",
    "Settings",
)


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            ["Add Transaction", "Check Balance"],
            ["Monthly Summary", "Recent Activity"],
            ["Accounts", "Settings"],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )


def main_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Add Transaction", callback_data="menu:add"),
            InlineKeyboardButton("Check Balance", callback_data="menu:balance"),
        ],
        [
            InlineKeyboardButton("Monthly Summary", callback_data="menu:monthly"),
            InlineKeyboardButton("Recent Activity", callback_data="menu:recent"),
        ],
        [
            InlineKeyboardButton("Accounts", callback_data="menu:accounts"),
            InlineKeyboardButton("Settings", callback_data="menu:settings"),
        ],
        [
            InlineKeyboardButton("Main Menu", callback_data="action:main"),
        ],
    ])


def context_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Back", callback_data="action:back"),
            InlineKeyboardButton("Cancel", callback_data="action:cancel"),
        ],
        [InlineKeyboardButton("Main Menu", callback_data="action:main")],
    ])


def recent_inline_keyboard(items: Iterable[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            f"#{row['id']} {row.get('description') or row.get('counterparty') or row['tx_type']}",
            callback_data=f"tx:{row['id']}",
        )]
        for row in items[:8]
    ]
    rows.append([InlineKeyboardButton("Main Menu", callback_data="action:main")])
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


async def menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return
    text = (update.message.text or "").strip()
    if text not in MAIN_LABELS:
        await update.message.reply_text(
            "Unknown menu action. Use the main menu.",
            reply_markup=main_reply_keyboard(),
        )
        return
    try:
        if text == "Accounts":
            accounts = await get_accounts()
            body = "No accounts found." if not accounts else "\n".join(
                f"{row['name']}: {row.get('current_balance', row.get('opening_balance', 0))}"
                for row in accounts
            )
        elif text == "Check Balance":
            position = await get_financial_position()
            body = (
                "No financial position returned."
                if not position
                else f"Available: {position.get('available_balance', 0)}\n"
                f"Tracked net worth: {position.get('tracked_net_worth', 0)}"
            )
        elif text == "Recent Activity":
            history = await get_history()
            items = history.get("items", [])
            body = "No recent transactions." if not items else "\n".join(
                f"#{row['id']} {row.get('description') or row.get('counterparty') or row['tx_type']}"
                for row in items[:10]
            )
        elif text == "Monthly Summary":
            summary = await get_monthly_summary()
            body = (
                f"Income: {summary['cash_flow'].get('buckets', [{}])[-1].get('income', 0)}\n"
                f"Expense: {summary['cash_flow'].get('buckets', [{}])[-1].get('expense', 0)}\n"
                f"Surplus: {summary['cash_flow'].get('buckets', [{}])[-1].get('surplus', 0)}"
            )
        else:
            body = f"{text}: preview mode. Financial writes are disabled."
    except Exception:
        body = "Pocket Ledger API is unavailable. Please try again."

    await update.message.reply_text(body, reply_markup=context_inline_keyboard())


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        if update.callback_query is not None:
            await update.callback_query.answer("Access denied.")
        return

    query = update.callback_query
    if query is None:
        return

    data = query.data or ""
    if not data.startswith(("menu:", "action:", "tx:")):
        await query.answer("Invalid action.")
        await query.edit_message_text("Invalid callback. Return to the main menu.")
        return

    callback_id = f"{query.id}:{data}"
    if callback_is_expired(context, callback_id):
        register_callback(context, callback_id)

    if data == "action:cancel":
        await query.answer("Cancelled.")
        await query.edit_message_text(
            "Cancelled. No data was changed.",
            reply_markup=context_inline_keyboard(),
        )
        return
    if data == "action:main":
        await query.answer("Main menu.")
        await query.edit_message_text("Main Menu", reply_markup=main_inline_keyboard())
        return
    if data == "action:back":
        await query.answer("Back.")
        await query.edit_message_text("Main Menu", reply_markup=main_inline_keyboard())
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
                    f"Description: {transaction.get('description') or '-'}"
                )
        except Exception:
            body = "Transaction could not be loaded."
        await query.answer()
        await query.edit_message_text(body, reply_markup=context_inline_keyboard())
        return

    label = data.split(":", 1)[1].replace("-", " ").title()
    if data == "menu:add":
        label = "Add Transaction"
    keyboard = context_inline_keyboard()
    try:
        if data == "menu:accounts":
            accounts = await get_accounts()
            body = "No accounts found." if not accounts else "\n".join(
                f"{row['name']}: {row.get('current_balance', row.get('opening_balance', 0))}"
                for row in accounts
            )
        elif data == "menu:balance":
            position = await get_financial_position()
            body = (
                "No financial position returned."
                if not position
                else f"Available: {position.get('available_balance', 0)}\n"
                f"Tracked net worth: {position.get('tracked_net_worth', 0)}"
            )
        elif data == "menu:recent":
            history = await get_history()
            items = history.get("items", [])
            body = "No recent transactions." if not items else "\n".join(
                f"#{row['id']} {row.get('description') or row.get('counterparty') or row['tx_type']}"
                for row in items[:10]
            )
            keyboard = recent_inline_keyboard(items) if items else context_inline_keyboard()
        elif data == "menu:monthly":
            summary = await get_monthly_summary()
            bucket = summary["cash_flow"].get("buckets", [{}])[-1]
            body = (
                f"Income: {bucket.get('income', 0)}\n"
                f"Expense: {bucket.get('expense', 0)}\n"
                f"Surplus: {bucket.get('surplus', 0)}"
            )
        else:
            body = f"{label}: preview mode. Financial writes are disabled."
    except Exception:
        body = "Pocket Ledger API is unavailable. Please try again."
    await query.answer()
    await query.edit_message_text(
        body,
        reply_markup=keyboard,
    )
