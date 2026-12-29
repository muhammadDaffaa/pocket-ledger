"""Non-token iOS Shortcut intake via Telegram chat.

Shortcut OCRs a screenshot on-device and shares the text to this bot.
The bot only builds an editable draft; a transaction is written solely
after the allowlisted user taps Confirm. No device token is involved:
Telegram's own authenticated chat + the bot allowlist are the auth.
"""
from __future__ import annotations

import hashlib
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from features.telegram.formatting import format_money

JAKARTA = ZoneInfo("Asia/Jakarta")
PREFIX = "PLINTAKE:"
SESSION_TTL_SECONDS = 30 * 60

_SENSITIVE = re.compile(
    r"\b(?:\d[ -]?){12,19}\b"
    r"|\b(?:otp|kode verifikasi|verification code)\D*\d{4,8}\b"
    r"|\b(?:no\.?\s*(?:rek|rekening|kartu)|account)\D*\d{6,}\b",
    re.I,
)
_AMOUNT = re.compile(
    r"(?:IDR|Rp\.?)\s*([0-9]{1,3}(?:[.,][0-9]{3})+(?:[.,][0-9]{2})?|[0-9]+(?:[.,][0-9]{2})?)",
    re.I,
)
_AMOUNT_BARE = re.compile(r"\b([0-9]{1,3}(?:\.[0-9]{3})+)\b")
_BCA_SPENT = re.compile(
    r"you spent\s+(?:IDR|Rp\.?)\s*([0-9][0-9.,]*)\s+at\s+(.+)",
    re.I,
)
_DATE_TIME = re.compile(
    r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})"
    r"(?:[ ,]+(?:pukul\s*)?(\d{1,2})[:.](\d{2}))?\b"
)
_DATE_ISO = re.compile(
    r"\b(\d{4})-(\d{1,2})-(\d{1,2})"
    r"(?:[ T]+(\d{1,2})[:.](\d{2}))?\b"
)
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTHS.update({m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "mei", "jun",
     "jul", "agu", "sep", "okt", "nov", "des"])})
_DATE_NAMED = re.compile(
    r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+(\d{4})"
    r"(?:[ ,]+(\d{1,2})[:.](\d{2}))?\b"
)

_EXPENSE_WORDS = (
    "you spent", "spent", "pembayaran", "debit", "terpotong",
    "bayar", "pembelian", "transfer ke", "keluar", "qris",
    # Jago push notification paste (Alex, 24 Dec 2026):
    # "... melakukan transaksi sebesar Rp32.000 di Kantong ..."
    # carried no classic expense word, so it fell through to
    # "Unknown menu action" instead of becoming a draft.
    "melakukan transaksi", "transaksi sebesar", "transaksi senilai",
    "kantong",
)
_INCOME_WORDS = (
    "you received", "received", "masuk", "kredit", "diterima",
    "menerima", "refund", "top up berhasil", "transfer dari",
)
_ACCOUNT_HINTS = (
    ("bca", "BCA"), ("financial diary", "BCA"),
    # Specific Jago pockets before generic "jago": the generic hint
    # ties Monthly Tracker vs Rent House and resolution would keep
    # whichever account the API lists first.
    ("monthly tracker", "Jago - Monthly Tracker"),
    ("rent house", "Jago - Rent House"),
    ("jago", "Jago"), ("ovo", "OVO"), ("gopay", "GoPay"),
    ("dana", "DANA"), ("shopeepay", "ShopeePay"),
    ("tunai", "KAS FISIK"), ("cash", "KAS FISIK"),
)
_CATEGORY_HINTS = (
    (("food & beverage", "food and beverage", "restaurant",
      "makan", "warteg", "cafe", "coffee", "kopi"), "Food"),
    (("grocer", "supermarket", "indomaret", "alfamart"), "Groceries"),
    (("grab", "gojek", "bensin", "gasoline", "parkir", "tol ",
      "transport"), "Transport"),
    (("apotek", "pharmacy", "dokter", "doctor", "hospital",
      "rumah sakit"), "Health"),
    (("diaper", "popok", "susu", "milk", "baby"), "Baby Needs"),
    (("donasi", "donation", "infaq", "sedekah", "sodaqoh"), "Charity"),
    (("gaji", "salary", "payroll"), "Salary"),
    (("listrik", "electric", "wifi", "internet", "pulsa"), "Core Living"),
)


def redact(text: str) -> str:
    return _SENSITIVE.sub("[REDACTED]", text or "")


def _parse_amount(raw: str) -> int | None:
    raw = raw.strip().rstrip(".,")
    # 67,000.00 / 67.000,00 / 67.000 / 67000
    if re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{2})?", raw):
        value = raw.replace(",", "").split(".")[0]
    elif re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?", raw):
        value = raw.replace(".", "").split(",")[0]
    elif re.fullmatch(r"[0-9]+(?:[.,][0-9]{2})?", raw):
        value = re.split(r"[.,]", raw)[0]
    else:
        return None
    amount = int(value)
    return amount if amount > 0 else None


def jakarta_now() -> datetime:
    return datetime.now(JAKARTA).replace(second=0, microsecond=0)


def parse_datetime_text(text: str) -> datetime | None:
    """Parse an editable datetime typed by the user (Asia/Jakarta)."""
    raw = (text or "").strip()
    for fmt in ("%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M",
                "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d",
                "%d %b %Y %H:%M", "%d %b %Y"):
        try:
            parsed = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        if "%H" not in fmt:
            now = jakarta_now()
            parsed = parsed.replace(hour=now.hour, minute=now.minute)
        return parsed.replace(tzinfo=JAKARTA)
    return None


def _extract_datetime(clean: str) -> datetime | None:
    m = _DATE_ISO.search(clean)
    if m:
        y, mo, d, hh, mm = m.groups()
        try:
            return datetime(int(y), int(mo), int(d),
                            int(hh or 0), int(mm or 0), tzinfo=JAKARTA)
        except ValueError:
            return None
    m = _DATE_TIME.search(clean)
    if m:
        d, mo, y, hh, mm = m.groups()
        y = int(y) + (2000 if int(y) < 100 else 0)
        try:
            return datetime(y, int(mo), int(d),
                            int(hh or 0), int(mm or 0), tzinfo=JAKARTA)
        except ValueError:
            return None
    m = _DATE_NAMED.search(clean)
    if m:
        d, mon, y, hh, mm = m.groups()
        month = _MONTHS.get(mon[:3].lower())
        if month:
            try:
                return datetime(int(y), month, int(d),
                                int(hh or 0), int(mm or 0), tzinfo=JAKARTA)
            except ValueError:
                return None
    return None


TX_TYPES = {
    "expense": "🔴 Expense",
    "income": "🟢 Income",
    "transfer": "🔁 Transfer",
    "repay": "💳 Repay",
}
# Balance correction is deliberately NOT in TX_TYPES: it is not a
# type a Shortcut/Gmail draft can switch into, and a correction
# draft cannot switch out (its signed amount, classification and
# evidence have no meaning as expense/income/transfer/repay).
BALANCE_CORRECTION = "balance_correction"
CORRECTION_CLASSIFICATIONS = {
    "OPENING_POSITION", "OPENING", "INFLOW",
    "INVESTMENT_SALE_SETTLEMENT",
}
CORRECTION_CURRENCIES = {"IDR", "USD"}


def parse_signed_amount(value: str) -> int:
    """Parse a typed signed correction amount in minor units.

    IDR amounts are whole rupiah; USD amounts are cents (the draft
    body and edit prompt say so explicitly, so cents can never be
    typed or read as rupiah). Thousands separators only -- a
    decimal fraction is rejected instead of being silently
    dropped or concatenated.
    """
    raw = (value or "").strip().replace(" ", "")
    sign = 1
    if raw[:1] in ("+", "-"):
        sign = -1 if raw[0] == "-" else 1
        raw = raw[1:]
    low = raw.lower()
    for prefix in ("rp.", "rp", "idr", "usd", "$"):
        if low.startswith(prefix):
            raw = raw[len(prefix):]
            break
    if re.fullmatch(r"[0-9]+", raw):
        amount = int(raw)
    elif re.fullmatch(r"[0-9]{1,3}(?:[.,][0-9]{3})+", raw):
        amount = int(re.sub(r"[.,]", "", raw))
    else:
        raise ValueError(
            "Enter a signed whole amount, e.g. +123456 or -50000 "
            "(USD: cents, e.g. -1250 = -$12.50).")
    amount *= sign
    if amount == 0:
        raise ValueError("Balance correction amount cannot be zero.")
    return amount


def format_signed_money(amount, currency) -> str:
    if amount is None:
        return "— not read yet —"
    text = format_money(amount, currency)
    return f"+{text}" if isinstance(amount, int) and amount > 0 else text

PICKER_PAGE_SIZE = 8


@dataclass
class IntakeDraft:
    direction: str = "expense"  # expense|income|transfer|repay|balance_correction
    amount: int | None = None  # signed for balance_correction
    # Balance-correction fields. currency is the draft's declared
    # currency; account_currency is copied from the resolved
    # account and must match it before Confirm unlocks. USD
    # amounts are cents, IDR amounts whole rupiah -- never mixed.
    currency: str = "IDR"
    account_currency: str | None = None
    correction_classification: str | None = None
    correction_reason: str | None = None
    correction_evidence: str | None = None
    account_id: int | None = None
    account_name: str | None = None
    account_hint: str | None = None
    account_kind: str | None = None
    destination_account_id: int | None = None
    destination_account_name: str | None = None
    destination_hint: str | None = None
    destination_kind: str | None = None
    allocation_category_id: int | None = None
    allocation_category_name: str | None = None
    type_note: str | None = None
    category_id: int | None = None     # parent category
    category_name: str | None = None
    category_hint: str | None = None
    subcategory_id: int | None = None
    subcategory_name: str | None = None
    has_subcategories: bool = False
    budget_period_id: int | None = None
    budget_period_label: str | None = None
    tx_datetime: datetime = field(default_factory=jakarta_now)
    datetime_defaulted: bool = True
    description: str | None = None
    merchant: str | None = None
    duplicate_warning: str | None = None
    source_label: str | None = None
    hold_reason: str | None = None
    duplicate_override: bool = False
    raw_text_redacted: str = ""
    state: str = "review"               # review | edit_amount | edit_datetime
    # Gmail drafts persist across expiry/restart until Confirm or
    # Cancel (Alex, 23 Dec 2026: resend button). gmail_draft_id is
    # the dedupe message hash; draft_received_at is the wall-clock
    # timestamp shown on the draft + resend list.
    gmail_draft_id: str | None = None
    draft_received_at: datetime | None = None
    created_at: float = field(default_factory=time.monotonic)
    confirmed: bool = False
    confirmation_key: str = field(default_factory=lambda: uuid.uuid4().hex)

    def expired(self) -> bool:
        return time.monotonic() - self.created_at > SESSION_TTL_SECONDS

    def touch(self) -> None:
        """Any interaction extends the TTL (Alex, 23 Dec 2026)."""
        self.created_at = time.monotonic()

    @property
    def fingerprint(self) -> str:
        basis = "|".join([
            self.direction, str(self.amount),
            self.tx_datetime.date().isoformat(),
            (self.merchant or self.description or "").lower(),
            (self.account_name or self.account_hint or "").lower(),
            self.currency, self.correction_classification or "",
        ])
        return hashlib.sha256(basis.encode()).hexdigest()[:16]

    def missing(self) -> list[str]:
        gaps = []
        if self.hold_reason:
            gaps.append("hold")
        if not self.amount:
            gaps.append("amount")
        if self.account_id is None:
            gaps.append("account")
        if self.direction == BALANCE_CORRECTION:
            if self.currency not in CORRECTION_CURRENCIES:
                gaps.append("currency")
            elif (self.account_id is not None
                    and (self.account_currency or "").upper()
                    != self.currency):
                gaps.append("currency match")
            if self.correction_classification not in (
                    CORRECTION_CLASSIFICATIONS):
                gaps.append("classification")
            if not (self.correction_reason or "").strip():
                gaps.append("reason")
            if not (self.correction_evidence or "").strip():
                gaps.append("evidence")
            return gaps
        if self.direction in ("transfer", "repay"):
            if self.destination_account_id is None:
                gaps.append("destination")
            elif self.destination_account_id == self.account_id:
                gaps.append("destination must differ")
        elif self.category_id is None:
            gaps.append("category")
        # Subcategory is optional (Alex, 23 Dec 2026): it may stay
        # empty and the detail is clarified in Description instead,
        # so an unpicked subcategory never blocks Confirm.
        return gaps

    def set_type(self, direction: str) -> None:
        """Switch type dynamically, clearing incompatible picks.

        Allocation is an optional intent tag on Transfer/Repay,
        never a standalone transaction (backend model). Category
        picks belong to Expense/Income only and never carry across
        types, so a stale category cannot write the wrong type.
        """
        if self.direction == BALANCE_CORRECTION:
            return
        if direction not in TX_TYPES or direction == self.direction:
            self.direction = direction if direction in TX_TYPES else self.direction
            return
        self.direction = direction
        self.category_id = self.category_name = None
        self.subcategory_id = self.subcategory_name = None
        self.has_subcategories = False
        if direction in ("expense", "income"):
            self.destination_account_id = None
            self.destination_account_name = None
            self.destination_kind = None
            self.allocation_category_id = None
            self.allocation_category_name = None
        # Source must be an asset except Expense (CC-funded spend).
        if direction != "expense" and self.account_kind == "LIABILITY":
            self.account_id = self.account_name = self.account_kind = None
        if direction == "transfer" and self.destination_kind == "LIABILITY":
            self.destination_account_id = None
            self.destination_account_name = self.destination_kind = None
        if direction == "repay" and self.destination_kind == "ASSET":
            self.destination_account_id = None
            self.destination_account_name = self.destination_kind = None
        if self.destination_account_id == self.account_id:
            self.destination_account_id = None
            self.destination_account_name = self.destination_kind = None
        self.duplicate_override = False


def looks_like_intake(text: str) -> bool:
    raw = (text or "").strip()
    if raw.upper().startswith(PREFIX):
        return True
    low = raw.lower()
    has_amount = bool(_AMOUNT.search(raw))
    has_signal = any(w in low for w in _EXPENSE_WORDS + _INCOME_WORDS)
    return has_amount and has_signal


def parse_intake(text: str) -> IntakeDraft:
    raw = (text or "").strip()
    if raw.upper().startswith(PREFIX):
        raw = raw[len(PREFIX):].strip()
    clean = redact(raw)
    low = clean.lower()
    draft = IntakeDraft(raw_text_redacted=clean[:2000])

    bca = _BCA_SPENT.search(clean)
    if bca:
        draft.direction = "expense"
        draft.amount = _parse_amount(bca.group(1))
        place = bca.group(2).strip(" .\n")
        draft.merchant = place or None
        draft.description = place or "Food & Beverage"
        draft.account_hint = "BCA"
    else:
        amounts = [a for a in (_parse_amount(m.group(1))
                               for m in _AMOUNT.finditer(clean)) if a]
        if not amounts:
            amounts = [a for a in (_parse_amount(m.group(1))
                                   for m in _AMOUNT_BARE.finditer(clean)) if a]
        draft.amount = amounts[0] if amounts else None
        if any(w in low for w in _INCOME_WORDS) and not any(
                w in low for w in ("you spent", "pembayaran", "debit")):
            draft.direction = "income"
        if ("kartu kredit" in low or "credit card" in low) and any(
                w in low for w in ("pembayaran", "bayar", "payment", "repay")):
            draft.direction = "repay"
            draft.destination_hint = "CC BCA"
            draft.type_note = "Credit card payment = Repay, not Expense."
        elif any(w in low for w in ("transfer antar", "pindah saldo",
                                     "top up flazz", "flazz top up")):
            draft.direction = "transfer"
            draft.type_note = "Transfer between your own accounts; check the destination."
        merchant = re.search(
            r"(?:ke|di|at|merchant|toko)\s+([A-Za-z][A-Za-z0-9 .&-]{2,40}?)"
            r"(?=\s+(?:Rp|IDR)\b|\s+\d|$)", clean)
        if merchant:
            draft.merchant = merchant.group(1).strip(" .")
            draft.description = draft.merchant

    # Jago Kantong name is the account discriminator (24 Dec 2026).
    kantong = re.search(
        r"kantong\s+([A-Za-z][A-Za-z0-9 ]{1,40}?)"
        r"(?=\s+(?:sebesar|senilai|butuh bantuan|Rp|IDR)|[.,\n]|$)",
        clean, re.I)
    if kantong and "jago" in low:
        pocket = " ".join(kantong.group(1).split()).strip(" -")
        if pocket:
            draft.account_hint = f"Jago - {pocket.title()}"
            if not draft.description:
                draft.description = f"Jago pocket: {pocket.title()}"
            draft.source_label = (
                "🧾 Draft from Jago paste — not recorded yet")

    for needle, hint in _ACCOUNT_HINTS:
        if needle in low:
            draft.account_hint = draft.account_hint or hint
            break
    for needles, category in _CATEGORY_HINTS:
        if any(n in low for n in needles):
            draft.category_hint = category
            break
    if draft.direction == "income" and not draft.category_hint:
        draft.category_hint = "Salary"
    if draft.direction in ("transfer", "repay"):
        draft.category_hint = None

    found = _extract_datetime(clean)
    if found is not None:
        draft.tx_datetime = found
        draft.datetime_defaulted = False
    return draft


def _account_rank(hint: str, row: dict) -> int | None:
    """Lower is better; None = no match. Exact name beats substring,
    name beats description, so hint "BCA" never resolves to the
    "CC BCA" liability when a plain "BCA" asset exists."""
    name = str(row.get("name") or "").lower()
    desc = str(row.get("description") or "").lower()
    if name == hint:
        return 0
    if name.startswith(hint):
        return 1
    if hint in name:
        return 2
    if hint in desc:
        return 3
    return None


def _best_account(hint: str, accounts: list[dict], *,
                  kind: str | None, exclude_id=None,
                  currency: str = "IDR") -> dict | None:
    best, best_key = None, None
    for row in accounts:
        if not row.get("active", True):
            continue
        if str(row.get("currency") or "IDR").upper() != currency:
            continue
        if kind and row.get("kind") not in (kind, None):
            continue
        if exclude_id is not None and row.get("id") == exclude_id:
            continue
        rank = _account_rank(hint, row)
        if rank is None:
            continue
        # Expense source prefers ASSET over LIABILITY on ties.
        liability = 1 if row.get("kind") == "LIABILITY" else 0
        key = (rank, liability)
        if best_key is None or key < best_key:
            best, best_key = row, key
    return best


def resolve_account(draft: IntakeDraft, accounts: list[dict]) -> None:
    if draft.account_id is not None or not draft.account_hint:
        return
    if draft.direction == BALANCE_CORRECTION:
        # Any active account kind (asset or liability) in the
        # draft's declared currency only: a USD correction can
        # never resolve to an IDR account, or vice versa.
        row = _best_account(draft.account_hint.lower(), accounts,
                            kind=None, currency=draft.currency)
    else:
        kind = None if draft.direction == "expense" else "ASSET"
        row = _best_account(draft.account_hint.lower(), accounts,
                            kind=kind)
    if row is not None:
        draft.account_id = row.get("id")
        draft.account_name = row.get("name")
        draft.account_kind = row.get("kind")
        draft.account_currency = str(
            row.get("currency") or "IDR").upper()


def resolve_destination(draft: IntakeDraft, accounts: list[dict]) -> None:
    if draft.direction == BALANCE_CORRECTION:
        return
    if draft.destination_account_id is not None or not draft.destination_hint:
        return
    want_kind = "LIABILITY" if draft.direction == "repay" else "ASSET"
    row = _best_account(draft.destination_hint.lower(), accounts,
                        kind=want_kind, exclude_id=draft.account_id)
    if row is not None:
        draft.destination_account_id = row.get("id")
        draft.destination_account_name = row.get("name")
        draft.destination_kind = row.get("kind")


def resolve_category(draft: IntakeDraft, categories: list[dict]) -> None:
    """categories: active rows of the draft's tx_type."""
    parents = [c for c in categories if not c.get("parent_category_id")]
    if draft.category_id is None and draft.category_hint:
        for row in parents:
            if str(row.get("name") or "").lower() == draft.category_hint.lower():
                draft.category_id = row.get("id")
                draft.category_name = row.get("name")
                break
    if draft.category_id is not None:
        draft.has_subcategories = any(
            c.get("parent_category_id") == draft.category_id
            for c in categories)


def _hint_label(hint: str | None) -> str:
    """Unresolved hint must not look selected (Alex UAT 22 Dec 2026:
    "Account: GoPay" shown while account was still missing)."""
    return f"— choose — (hint: {hint}, no match yet)" if hint else "— choose —"


def draft_body(draft: IntakeDraft, mode_label: str, format_idr) -> str:
    when = draft.tx_datetime.strftime("%d %b %Y %H:%M")
    defaulted = " (today — edit if different)" if draft.datetime_defaulted else ""
    if draft.direction == BALANCE_CORRECTION:
        unit = " (cents)" if draft.currency == "USD" else ""
        lines = [
            draft.source_label
            or "🧾 Balance correction draft — not recorded yet",
            "━━━━━━━━━━━━━━━",
            "Type: ⚖️ Balance correction",
            f"Amount: {format_signed_money(draft.amount, draft.currency)}"
            f"{unit}",
            f"Account: {draft.account_name or _hint_label(draft.account_hint)}",
            f"Currency: {draft.currency}",
            f"Classification: {draft.correction_classification or '—'}",
            f"Reason: {draft.correction_reason or '—'}",
            f"Evidence: {draft.correction_evidence or '—'}",
            f"Cycle: {draft.budget_period_label or 'Auto (by date)'}",
            f"Date & time: {when} WIB{defaulted}",
        ]
        if draft.draft_received_at is not None:
            lines.append(
                "Received: "
                + draft.draft_received_at.strftime("%d %b %Y %H:%M")
                + " WIB")
            lines.append("Tap Gmail Drafts to resend this draft.")
        if draft.type_note:
            lines.append(f"Note: {draft.type_note}")
        if draft.hold_reason:
            lines.append(f"⛔ HOLD: {draft.hold_reason}")
        if draft.duplicate_warning:
            lines.append(f"⚠️ {draft.duplicate_warning}")
            if not draft.duplicate_override:
                lines.append(
                    "Tap Confirm once to override the duplicate warning.")
                lines.append("Tap Confirm again to save.")
        gaps = [g for g in draft.missing() if g != "hold"]
        if gaps:
            lines.append(f"✏️ Still needed: {', '.join(gaps)}")
        lines.append("Status: not recorded yet")
        lines.append("Tap Confirm to save. Tap Cancel to discard.")
        lines.append(mode_label)
        return "\n".join(lines)
    lines = [
        draft.source_label or "🧾 Draft from Shortcut — not recorded yet",
        "━━━━━━━━━━━━━━━",
        f"Type: {draft.direction.title()}",
        f"Amount: {format_idr(draft.amount) if draft.amount else '— not read yet —'}",
        f"{'From' if draft.direction in ('transfer', 'repay') else 'Account'}: "
        f"{draft.account_name or _hint_label(draft.account_hint)}",
    ]
    if draft.direction in ("transfer", "repay"):
        label = "To liability" if draft.direction == "repay" else "To account"
        lines.append(
            f"{label}: {draft.destination_account_name or _hint_label(draft.destination_hint)}")
        lines.append(
            f"Allocation: {draft.allocation_category_name or '— optional —'}")
    else:
        lines.append(
            f"Category: {draft.category_name or _hint_label(draft.category_hint)}")
        lines.append(
            "Subcategory: " + (draft.subcategory_name or (
                "— none, detail goes in Description —"
                if draft.has_subcategories else "—")))
    lines += [
        f"Cycle: {draft.budget_period_label or 'Auto (by date)'}",
        f"Date & time: {when} WIB{defaulted}",
        f"Description: {draft.description or '—'}",
    ]
    if draft.draft_received_at is not None:
        lines.append(
            "Received: "
            + draft.draft_received_at.strftime("%d %b %Y %H:%M")
            + " WIB")
        lines.append("Tap Gmail Drafts to resend this draft.")
    if draft.type_note:
        lines.append(f"Note: {draft.type_note}")
    if draft.hold_reason:
        lines.append(f"⛔ HOLD: {draft.hold_reason}")
        lines.append("Change Type only if you are sure, or Cancel this draft.")
    if draft.duplicate_warning:
        lines.append(f"⚠️ {draft.duplicate_warning}")
        if not draft.duplicate_override:
            lines.append("Tap Confirm once to override the duplicate warning.")
            lines.append("Tap Confirm again to save.")
    gaps = [g for g in draft.missing() if g != "hold"]
    if gaps:
        lines.append(f"✏️ Still needed: {', '.join(gaps)}")
    lines.append("Status: not recorded yet")
    lines.append("Tap Confirm to save. Tap Cancel to discard.")
    lines.append(mode_label)
    return "\n".join(lines)

def draft_keyboard(draft: IntakeDraft) -> InlineKeyboardMarkup:
    """Compact 3-row draft keyboard (Alex, 22 Dec 2026).

    Field buttons share rows three-across instead of stacking
    down the screen; pickers page 8-at-a-time, two-across.
    """
    confirm = "✅ Confirm" if not draft.missing() else "🔒 Confirm"
    if draft.direction == BALANCE_CORRECTION:
        cycle_label = draft.budget_period_label or "Auto"
        return InlineKeyboardMarkup([
            [InlineKeyboardButton(
                f"🔄 Cycle: {cycle_label}"[:60],
                callback_data="intake:edit_cycle")],
            [InlineKeyboardButton(
                "💰 Amount", callback_data="intake:edit_amount"),
             InlineKeyboardButton(
                 "🏦 Account", callback_data="intake:edit_account"),
             InlineKeyboardButton(
                 "🗓️ Date", callback_data="intake:edit_datetime")],
            [InlineKeyboardButton(
                "📝 Reason", callback_data="intake:edit_description"),
             InlineKeyboardButton(confirm, callback_data="intake:confirm"),
             InlineKeyboardButton("❌ Cancel", callback_data="intake:cancel")],
        ])
    if draft.direction in ("transfer", "repay"):
        middle = [
            InlineKeyboardButton("🎯 Destination", callback_data="intake:edit_destination"),
            InlineKeyboardButton("🟣 Allocation", callback_data="intake:edit_allocation"),
            InlineKeyboardButton("🗓️ Date", callback_data="intake:edit_datetime"),
        ]
    else:
        middle = [
            InlineKeyboardButton("🏷️ Category", callback_data="intake:edit_category"),
            InlineKeyboardButton("↳ Subcat", callback_data="intake:edit_subcategory"),
            InlineKeyboardButton("🗓️ Date", callback_data="intake:edit_datetime"),
        ]
    cycle_label = draft.budget_period_label or "Auto"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"🔄 Cycle: {cycle_label}"[:60],
            callback_data="intake:edit_cycle")],
        [InlineKeyboardButton(TX_TYPES[draft.direction],
                              callback_data="intake:edit_type"),
         InlineKeyboardButton("💰 Amount", callback_data="intake:edit_amount"),
         InlineKeyboardButton("🏦 Account", callback_data="intake:edit_account")],
        middle,
        [InlineKeyboardButton("📝 Description", callback_data="intake:edit_description"),
         InlineKeyboardButton(confirm, callback_data="intake:confirm"),
         InlineKeyboardButton("❌ Cancel", callback_data="intake:cancel")],
    ])


def type_keyboard(current: str) -> InlineKeyboardMarkup:
    rows = []
    items = list(TX_TYPES.items())
    for i in range(0, len(items), 2):
        rows.append([
            InlineKeyboardButton(
                ("✓ " if key == current else "") + label,
                callback_data=f"intake:type:{key}")
            for key, label in items[i:i + 2]
        ])
    rows.append([
        InlineKeyboardButton("⬅️ Back", callback_data="intake:back"),
        InlineKeyboardButton("❌ Cancel draft", callback_data="intake:cancel"),
    ])
    return InlineKeyboardMarkup(rows)


def picker_keyboard(kind: str, rows: list[dict], page: int = 0) -> InlineKeyboardMarkup:
    """Two-across paged picker: max 8 choices + nav + Back/Cancel."""
    total_pages = max(1, (len(rows) + PICKER_PAGE_SIZE - 1) // PICKER_PAGE_SIZE)
    page = min(max(page, 0), total_pages - 1)
    chunk = rows[page * PICKER_PAGE_SIZE:(page + 1) * PICKER_PAGE_SIZE]
    buttons = []
    for i in range(0, len(chunk), 2):
        buttons.append([
            InlineKeyboardButton(
                str(r.get("name") or r.get("id"))[:40],
                callback_data=f"intake:{kind}:{r.get('id')}")
            for r in chunk[i:i + 2]
        ])
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(
                "⬅️ Prev", callback_data=f"intake:page:{kind}:{page - 1}"))
        nav.append(InlineKeyboardButton(
            f"{page + 1}/{total_pages}", callback_data="intake:noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(
                "Next ➡️", callback_data=f"intake:page:{kind}:{page + 1}"))
        buttons.append(nav)
    buttons.append([
        InlineKeyboardButton("⬅️ Back", callback_data="intake:back"),
        InlineKeyboardButton("❌ Cancel draft", callback_data="intake:cancel"),
    ])
    return InlineKeyboardMarkup(buttons)


def edit_prompt_keyboard() -> InlineKeyboardMarkup:
    """Inline Back/Cancel for typed edits.

    Never a ReplyKeyboardMarkup here: a reply keyboard pops the
    bottom keyboard up over the draft (Alex, 22 Dec 2026), and a
    lone Cancel made backing out of one field cancel the whole
    draft. Back returns to the draft untouched; Cancel draft is
    the explicit whole-draft cancel.
    """
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("⬅️ Back", callback_data="intake:back"),
        InlineKeyboardButton("❌ Cancel draft", callback_data="intake:cancel"),
    ]])
