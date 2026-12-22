from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from telegram import KeyboardButton, ReplyKeyboardMarkup


SESSION_TTL_SECONDS = 15 * 60

CANCEL_LABEL = "❌ Cancel"
BACK_LABEL = "⬅️ Back"
SKIP_LABEL = "⏭️ Skip"
NONE_LABEL = "— none —"

# Labels that must never be shadowed by an account/category name.
_RESERVED_LABELS = {
    CANCEL_LABEL, BACK_LABEL, SKIP_LABEL,
    "Cancel", "Back", "Skip",
    "💸 Expense", "💵 Income", "🔁 Transfer",
    "✏️ Edit", "✅ Confirm", "🔒 Confirm (disabled)",
}


@dataclass
class WizardItem:
    category_id: int
    amount: int
    description: str | None = None
    # Wife claim transaction (purchase) date, ISO yyyy-mm-dd.
    # Separate from when the claim is recorded (created_at).
    purchase_date: str | None = None


@dataclass
class WizardPayment:
    account_id: int
    amount: int


@dataclass
class TransactionWizard:
    # type is None while the user is still on the type-picker step.
    type: Literal["expense", "income", "transfer", "reimbursement_claim"] | None = None
    state: str = "type"
    amount: int | None = None
    account_id: int | None = None
    account_name: str | None = None
    destination_account_id: int | None = None
    destination_name: str | None = None
    category_id: int | None = None
    category_name: str | None = None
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
    # Reply-keyboard choice mapping for the current picker step:
    # exact button label -> source row (or None for "— none —").
    # Labels are disambiguated with #id only when names collide.
    duplicate_warning: str | None = None
    choices: dict[str, dict | None] = field(default_factory=dict)
    choice_rows: list[list[str]] = field(default_factory=list)

    def expired(self) -> bool:
        return time.monotonic() - self.created_at > SESSION_TTL_SECONDS


def parse_positive_amount(value: str) -> int:
    """Parse a typed IDR amount.

    Sen decimals are dropped, never concatenated: "30.000,00" and
    "30,000.00" are both 30000, not 3000000 (Alex UAT 22 Dec 2026).
    Suffix rb/ribu/k multiplies, decimal comma allowed: "1,5rb"=1500.
    """
    normalized = value.strip().lower().replace(" ", "")
    if normalized.startswith("rp"):
        normalized = normalized[2:].lstrip(".")
    multiplier = 1
    for suffix in ("ribu", "rb", "k"):
        if normalized.endswith(suffix):
            multiplier = 1_000
            normalized = normalized[:-len(suffix)]
            break
    amount = None
    if multiplier > 1 and re.fullmatch(r"[0-9]+(?:[.,][0-9]{1,3})?", normalized):
        amount = round(float(normalized.replace(",", ".")) * multiplier)
    elif re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{2})?", normalized):
        amount = int(normalized.replace(",", "").split(".")[0])
    elif re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?", normalized):
        amount = int(normalized.replace(".", "").split(",")[0])
    elif re.fullmatch(r"[0-9]+(?:[.,][0-9]{2})?", normalized):
        amount = int(re.split(r"[.,]", normalized)[0])
    if not amount or amount <= 0:
        raise ValueError(
            "Masukkan nominal positif, contoh 300000, 300.000, atau 300rb.")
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


def _reply_keyboard(rows: list[list[str]]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[KeyboardButton(label) for label in row] for row in rows],
        resize_keyboard=True,
        one_time_keyboard=False,
        is_persistent=True,
    )


def wizard_cancel_keyboard() -> ReplyKeyboardMarkup:
    return _reply_keyboard([[CANCEL_LABEL]])


def wizard_type_keyboard() -> ReplyKeyboardMarkup:
    return _reply_keyboard([
        ["💸 Expense", "💵 Income"],
        ["🔁 Transfer"],
        [CANCEL_LABEL],
    ])


def wizard_description_keyboard() -> ReplyKeyboardMarkup:
    return _reply_keyboard([[SKIP_LABEL], [CANCEL_LABEL]])


def wizard_purpose_keyboard() -> ReplyKeyboardMarkup:
    return _reply_keyboard([[BACK_LABEL], [CANCEL_LABEL]])


def wizard_review_keyboard(
    confirm_enabled: bool = False, *, include_back: bool = False,
) -> ReplyKeyboardMarkup:
    confirm_label = "✅ Confirm" if confirm_enabled else "🔒 Confirm (disabled)"
    rows = [["✏️ Edit"]]
    if include_back:
        rows.append([BACK_LABEL])
    rows.extend([[confirm_label], [CANCEL_LABEL]])
    return _reply_keyboard(rows)


def _choice_keyboard(
    labelled_rows: list[tuple[str, dict | None]],
    *,
    extra_rows: list[list[str]] | None = None,
) -> tuple[ReplyKeyboardMarkup, dict[str, dict | None], list[list[str]]]:
    """Build a one-button-per-row reply keyboard plus its label map.

    Duplicate display labels (same account/category name, or a name
    colliding with a reserved control label) are disambiguated with
    the row id, so every button maps to exactly one row.
    """
    counts: dict[str, int] = {}
    for label, _row in labelled_rows:
        counts[label] = counts.get(label, 0) + 1

    choices: dict[str, dict | None] = {}
    rows: list[list[str]] = []
    for label, row in labelled_rows:
        unique = label
        if counts[label] > 1 or label in _RESERVED_LABELS:
            suffix = row.get("id") if isinstance(row, dict) else None
            unique = f"{label} #{suffix}" if suffix is not None else f"{label} (2)"
            while unique in choices:
                unique = f"{unique} (2)"
        choices[unique] = row
        rows.append([unique])
    if extra_rows:
        rows.extend(extra_rows)
    rows.append([CANCEL_LABEL])
    return _reply_keyboard(rows), choices, rows


def wizard_account_keyboard(
    accounts: list[dict],
) -> tuple[ReplyKeyboardMarkup, dict[str, dict | None], list[list[str]]]:
    return _choice_keyboard([
        (str(row["name"]), row) for row in accounts
    ])


def wizard_destination_account_keyboard(
    accounts: list[dict], source_account_id: int,
) -> tuple[ReplyKeyboardMarkup, dict[str, dict | None], list[list[str]]]:
    return _choice_keyboard([
        (str(row["name"]), row)
        for row in accounts
        if row["id"] != source_account_id
    ])


def wizard_category_keyboard(
    categories: list[dict],
) -> tuple[ReplyKeyboardMarkup, dict[str, dict | None], list[list[str]]]:
    return _choice_keyboard(
        [(str(row["name"]), row) for row in categories],
        extra_rows=[[BACK_LABEL]],
    )


def wizard_allocation_keyboard(
    categories: list[dict], destination_account_id: int | None,
) -> tuple[ReplyKeyboardMarkup, dict[str, dict | None], list[list[str]]]:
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
    labelled: list[tuple[str, dict | None]] = [(NONE_LABEL, None)]
    for row in ordered:
        mark = "⭐ " if suggested(row) else "🟣 "
        labelled.append((f"{mark}{row['name']}", row))
    return _choice_keyboard(labelled)
