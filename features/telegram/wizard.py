from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


SESSION_TTL_SECONDS = 15 * 60


@dataclass
class WizardItem:
    category_id: int
    amount: int
    description: str | None = None


@dataclass
class WizardPayment:
    account_id: int
    amount: int


@dataclass
class TransactionWizard:
    type: Literal["expense", "income", "transfer"]
    state: str = "amount"
    amount: int | None = None
    account_id: int | None = None
    destination_account_id: int | None = None
    category_id: int | None = None
    # Allocation intent tag for transfers (optional). The
    # destination's default suggestion is marked in the picker;
    # choosing "— none —" clears it.
    allocation_category_id: int | None = None
    allocation_name: str | None = None
    description: str | None = None
    created_at: float = field(default_factory=time.monotonic)
    items: list[WizardItem] = field(default_factory=list)
    payments: list[WizardPayment] = field(default_factory=list)
    confirmed: bool = False
    # Session-scoped idempotency key: stable across double-taps of
    # Confirm, contains no user or callback identifiers.
    confirmation_key: str = field(default_factory=lambda: uuid.uuid4().hex)
    budget_period_id: int | None = None

    def expired(self) -> bool:
        return time.monotonic() - self.created_at > SESSION_TTL_SECONDS


def parse_positive_amount(value: str) -> int:
    normalized = value.strip().replace(".", "").replace(",", "")
    if not normalized.isdigit():
        raise ValueError("Enter a positive whole-Rupiah amount.")
    amount = int(normalized)
    if amount <= 0:
        raise ValueError("Enter a positive whole-Rupiah amount.")
    return amount


def validate_split(items: list[WizardItem], payments: list[WizardPayment]) -> None:
    if not items:
        raise ValueError("At least one expense item is required.")
    if not payments:
        raise ValueError("At least one funding account is required.")
    if any(item.amount <= 0 for item in items):
        raise ValueError("Expense item amounts must be positive.")
    if any(payment.amount <= 0 for payment in payments):
        raise ValueError("Payment amounts must be positive.")
    if sum(item.amount for item in items) != sum(payment.amount for payment in payments):
        raise ValueError("Split payment total must equal the transaction total.")


def wizard_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💸 Expense", callback_data="wizard:type:expense"),
            InlineKeyboardButton("💵 Income", callback_data="wizard:type:income"),
        ],
        [InlineKeyboardButton("🔁 Transfer", callback_data="wizard:type:transfer")],
        [InlineKeyboardButton("❌ Cancel", callback_data="wizard:cancel")],
    ])


def wizard_review_keyboard(confirm_enabled: bool = False) -> InlineKeyboardMarkup:
    confirm_button = (
        InlineKeyboardButton("✅ Confirm", callback_data="wizard:confirm")
        if confirm_enabled
        else InlineKeyboardButton("🔒 Confirm (disabled)", callback_data="wizard:confirm")
    )
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ Edit", callback_data="wizard:edit")],
        [confirm_button],
        [InlineKeyboardButton("❌ Cancel", callback_data="wizard:cancel")],
    ])


def wizard_account_keyboard(accounts: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            str(row["name"]),
            callback_data=f"wizard:account:{row['id']}",
        )]
        for row in accounts
    ]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="wizard:cancel")])
    return InlineKeyboardMarkup(rows)


def wizard_destination_account_keyboard(accounts: list[dict], source_account_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            str(row["name"]),
            callback_data=f"wizard:destination:{row['id']}",
        )]
        for row in accounts
        if row["id"] != source_account_id
    ]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="wizard:cancel")])
    return InlineKeyboardMarkup(rows)


def wizard_category_keyboard(categories: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            str(row["name"]),
            callback_data=f"wizard:category:{row['id']}",
        )]
        for row in categories
    ]
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="wizard:edit")])
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="wizard:cancel")])
    return InlineKeyboardMarkup(rows)


def wizard_allocation_keyboard(
    categories: list[dict], destination_account_id: int | None,
) -> InlineKeyboardMarkup:
    """Optional allocation intent picker for transfers. The
    destination account's default suggestion is marked ⭐ and
    listed first; it is never forced."""
    def suggested(row: dict) -> bool:
        accounts = row.get("suggested_accounts") or row.get(
            "linked_accounts") or []
        return any(a.get("id") == destination_account_id
                   for a in accounts if isinstance(a, dict))

    ordered = sorted(categories, key=lambda r: (not suggested(r),
                                                str(r["name"])))
    rows = [[InlineKeyboardButton(
        "— none —", callback_data="wizard:allocation:0")]]
    for row in ordered:
        mark = "⭐ " if suggested(row) else "🟣 "
        rows.append([InlineKeyboardButton(
            f"{mark}{row['name']}",
            callback_data=f"wizard:allocation:{row['id']}",
        )])
    rows.append([InlineKeyboardButton("❌ Cancel",
                                      callback_data="wizard:cancel")])
    return InlineKeyboardMarkup(rows)
