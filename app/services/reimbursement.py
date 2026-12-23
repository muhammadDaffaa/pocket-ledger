"""Wife reimbursement backend (Model A accrual payable, 20 Dec 2026).

Privacy: wife is never an account; no balance/source is tracked.
Claim expense hits its category ceiling at purchase date with no
account movement. Settlement moves money out of Alex's chosen source
account (asset -, liability/CC +): repay leg is a non-expense
TRANSFER, overpay excess is a gift EXPENSE in subcategory
"Hadiah / uang saku istri" under the configured parent category
(default Charity) at payment date.
Backend derives the repay/gift split; client split is never trusted.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path
from datetime import date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account, AccountKind, AccountMovement, AuditEvent, BudgetCategoryLimit,
    BudgetChildAllocation, BudgetConfig, BudgetPeriod, Category,
    CategoryType, ExpenseClassification, IdempotencyRecord, MovementRole,
    ReimbursementClaim, ReimbursementNotification,
    ReimbursementSettlement, Transaction, TransactionItem, TransactionType,
)

GIFT_CATEGORY_NAME = "Hadiah / uang saku istri"
GIFT_PARENT_NAME = "Charity"
LIQUID_SUBTYPES = {"CASH", "CHECKING", "EWALLET", "E_WALLET", "BANK", "SAVINGS"}


class ReimbursementValidationError(ValueError):
    pass


class ReimbursementNotFoundError(ReimbursementValidationError):
    pass


class ReimbursementConflictError(ReimbursementValidationError):
    pass


# --- helpers ---------------------------------------------------------

def _actor(actor) -> str:
    return str(actor) if actor not in (None, "") else "UNKNOWN"


def _audit(db, *, operation, actor, claim_id, transaction_id=None,
           reason=None, payload=None, source="MINIAPP"):
    db.add(AuditEvent(
        operation=operation, source=source, actor=_actor(actor),
        entity_type="ReimbursementClaim", entity_id=claim_id,
        related_transaction_id=transaction_id, reason=reason,
        payload=json.dumps(payload, sort_keys=True, default=str)
        if payload is not None else None))


def _period_for_date(db: Session, on: date) -> BudgetPeriod:
    period = db.scalar(select(BudgetPeriod).where(
        BudgetPeriod.start_date <= on, BudgetPeriod.end_date >= on)
        .order_by(BudgetPeriod.start_date.desc(), BudgetPeriod.id.desc()))
    if period is not None:
        return period
    config = db.get(BudgetConfig, 1)
    if config is None or not config.active:
        raise ReimbursementValidationError(
            "No budget period for that date and no active budget config")
    from app.services.budgets import budget_period_dates
    start, end = budget_period_dates(
        cycle_type=config.cycle_type, payday_anchor=config.payday_anchor,
        reference_date=on)
    period = db.scalar(select(BudgetPeriod).where(
        BudgetPeriod.budget_config_id == config.id,
        BudgetPeriod.start_date == start))
    if period is None:
        period = BudgetPeriod(budget_config_id=config.id, start_date=start,
                              end_date=end, overall_limit=0)
        db.add(period)
        db.flush()
    return period


def _settled_repay(db, claim_id: int, exclude_settlement_id=None) -> int:
    q = select(func.coalesce(func.sum(
        ReimbursementSettlement.repay_amount), 0)).where(
        ReimbursementSettlement.claim_id == claim_id)
    if exclude_settlement_id is not None:
        q = q.where(ReimbursementSettlement.id != exclude_settlement_id)
    return int(db.scalar(q) or 0)


def claim_outstanding(db, claim: ReimbursementClaim,
                      exclude_settlement_id=None) -> int:
    return (claim.amount - claim.waived_amount - claim.cancelled_amount
            - _settled_repay(db, claim.id, exclude_settlement_id))


def claim_status(db, claim: ReimbursementClaim) -> tuple[str, str]:
    settled = _settled_repay(db, claim.id)
    outstanding = claim.amount - claim.waived_amount \
        - claim.cancelled_amount - settled
    if outstanding > 0:
        return ("PARTIAL", "Dibayar sebagian") if settled > 0 \
            else ("UNPAID", "Belum dibayar")
    if claim.cancelled_amount > 0 and settled == 0:
        return ("CANCELLED", "Dibatalkan")
    if claim.waived_amount > 0 and settled == 0:
        return ("WAIVED", "Diikhlaskan")
    if claim.waived_amount > 0:
        return ("WAIVED", "Diikhlaskan")
    if claim.cancelled_amount > 0:
        return ("CANCELLED", "Dibatalkan")
    return ("PAID", "Lunas")


def _account_balance(db, account_id: int) -> int:
    account = db.get(Account, account_id)
    total = db.scalar(select(func.coalesce(
        func.sum(AccountMovement.balance_delta), 0)).where(
        AccountMovement.account_id == account_id)) or 0
    return account.opening_balance + int(total)


def _liquid_total(db) -> int:
    total = 0
    for account in db.scalars(select(Account).where(
            Account.active.is_(True),
            Account.kind == AccountKind.ASSET)).all():
        if (account.currency or "IDR") != "IDR" or account.is_reserved:
            continue
        if account.subtype.upper() in LIQUID_SUBTYPES:
            total += _account_balance(db, account.id)
    return total


def _validate_source_account(db, account_id: int) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise ReimbursementValidationError("Source account does not exist")
    if not account.active:
        raise ReimbursementValidationError("Source account is inactive")
    if (account.currency or "IDR") != "IDR":
        raise ReimbursementValidationError(
            "Source account must be an IDR account")
    return account


def _movement_delta(account: Account, amount: int) -> int:
    # Asset pays out (-); liability/CC balance grows (+).
    return -amount if account.kind is AccountKind.ASSET else amount


def _idem_check(db, key, operation, payload):
    """Return existing IdempotencyRecord on exact replay, raise on
    conflict, insert+return new record otherwise. None if no key."""
    if not key:
        return None
    digest = hashlib.sha256(json.dumps(
        {"operation": operation, "payload": payload}, sort_keys=True,
        default=str).encode()).hexdigest()
    existing = db.scalar(select(IdempotencyRecord).where(
        IdempotencyRecord.key == key))
    if existing is not None:
        if existing.operation != operation or existing.payload_hash != digest:
            raise ReimbursementConflictError(
                "Idempotency key reused with a different payload")
        return existing
    record = IdempotencyRecord(key=key, operation=operation,
                               payload_hash=digest)
    db.add(record)
    db.flush()
    return record


def _is_replay(record) -> bool:
    return record is not None and record.transaction_id is not None


# --- serialization ---------------------------------------------------

def serialize_settlement(db, s: ReimbursementSettlement) -> dict:
    account = db.get(Account, s.source_account_id)
    return {
        "id": s.id, "claim_id": s.claim_id,
        "amount_paid": s.amount_paid, "repay_amount": s.repay_amount,
        "gift_amount": s.gift_amount, "excess_as": s.excess_as,
        "paid_date": s.paid_date.isoformat(),
        "source_account_id": s.source_account_id,
        "source_account_name": account.name if account else None,
        "method": s.method, "note": s.note,
        "repay_transaction_id": s.repay_transaction_id,
        "gift_transaction_id": s.gift_transaction_id,
        "gift_category_id": s.gift_category_id,
        "gift_category_created": bool(s.gift_category_created),
        "created_by_actor": s.created_by_actor,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "updated_by_actor": s.updated_by_actor,
    }


def serialize_claim(db, claim: ReimbursementClaim,
                    include_settlements=False) -> dict:
    settled = _settled_repay(db, claim.id)
    outstanding = claim.amount - claim.waived_amount \
        - claim.cancelled_amount - settled
    code, label = claim_status(db, claim)
    category = db.get(Category, claim.category_id)
    data = {
        "id": claim.id, "claimant": claim.claimant,
        "amount": claim.amount,
        "purchase_date": claim.purchase_date.isoformat(),
        "category_id": claim.category_id,
        "category_name": category.name if category else None,
        "description": claim.description,
        "status": code, "status_label": label,
        "settled_amount": settled, "outstanding_amount": outstanding,
        "waived_amount": claim.waived_amount,
        "cancelled_amount": claim.cancelled_amount,
        "cancel_reason": claim.cancel_reason,
        "waive_reason": claim.waive_reason,
        "expense_transaction_id": claim.expense_transaction_id,
        "created_by_actor": claim.created_by_actor,
        "created_at": claim.created_at.isoformat()
        if claim.created_at else None,
    }
    if include_settlements:
        rows = db.scalars(select(ReimbursementSettlement).where(
            ReimbursementSettlement.claim_id == claim.id)
            .order_by(ReimbursementSettlement.paid_date,
                      ReimbursementSettlement.id)).all()
        data["settlements"] = [serialize_settlement(db, r) for r in rows]
        notes = db.scalars(select(ReimbursementNotification).where(
            ReimbursementNotification.claim_id == claim.id)
            .order_by(ReimbursementNotification.id)).all()
        data["notifications"] = [{
            "id": n.id, "event": n.event,
            "recipient_role": n.recipient_role, "status": n.status,
            "message_id": n.message_id, "error": n.error,
            "settlement_id": n.settlement_id,
            "created_at": n.created_at.isoformat()
            if n.created_at else None,
        } for n in notes]
    return data


# --- notifications ---------------------------------------------------
# Environment-locked routing (20 Dec 2026 leak fix): TEST/dev claims
# notify only via the TEST bot env file, Production only via the prod
# bot env file. Unknown environment or a mismatched env-file name
# fails closed (intent recorded, nothing sent) so a TEST claim can
# never surface in the Production bot or vice versa. Bot-created
# claims are notified by that bot itself, so
# create_claim(source="TELEGRAM_BOT") skips API dispatch.

_BOT_ENV_FILES = {
    "test": ".env.telegram.local",
    "production": ".env.telegram.prod.local",
}


def _notification_environment():
    raw = os.getenv("POCKET_LEDGER_ENV", "").strip().lower()
    if raw in {"dev", "development", "test", "testing"}:
        return "test"
    if raw in {"prod", "production"}:
        return "production"
    return None


def _bot_env_path(environment):
    expected = _BOT_ENV_FILES.get(environment)
    if expected is None:
        return None
    configured = os.getenv("POCKET_LEDGER_BOT_ENV_FILE", "").strip()
    if configured:
        path = Path(configured)
        # Fail closed on cross-environment env files.
        return path if path.name == expected else None
    return Path(expected)


def _bot_env_values(environment=None) -> dict:
    path = _bot_env_path(environment or _notification_environment())
    if path is None:
        return {}
    values = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        raw = raw.strip().strip("\"'")
        values[key.strip()] = raw
    return values


def _allowed_ids(environment=None) -> list:
    raw = _bot_env_values(environment).get(
        "TELEGRAM_ALLOWED_USER_IDS", "")
    return [x for x in re.split(r"[,\s;]+", raw.strip()) if x.isdigit()]


def _recipient_id(role: str):
    environment = _notification_environment()
    if environment is None:
        return None
    raw = os.getenv(f"POCKET_LEDGER_{role.upper()}_TELEGRAM_ID", "").strip()
    if raw:
        return raw
    ids = _allowed_ids(environment)
    # Ordered allowlist: Alex first, wife second (household convention).
    idx = 0 if role == "alex" else 1
    return ids[idx] if len(ids) > idx else None


def _environment_sender(environment):
    token = _bot_env_values(environment).get(
        "TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return None
    prefix = "[TEST] " if environment == "test" else "[PRODUCTION] "
    def send(recipient_id, text):
        if not text.startswith(prefix):
            text = prefix + text
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps({"chat_id": int(recipient_id),
                             "text": text}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode())
        return body["result"]["message_id"]
    return send


def _record_notifications(db, *, claim, settlement_id, event, text,
                          actor, roles=("wife", "alex")):
    rows = []
    for role in roles:
        rid = _recipient_id(role)
        if rid is not None and str(actor) == rid:
            continue  # creator already sees the confirmation
        row = ReimbursementNotification(
            claim_id=claim.id, settlement_id=settlement_id, event=event,
            recipient_role=role, recipient_telegram_id=rid,
            status="intent_recorded", text=text)
        db.add(row)
        rows.append(row)
    db.flush()
    return [r.id for r in rows]


def dispatch_notifications(notification_ids, *, sender=None,
                           session_factory=SessionLocal) -> list[dict]:
    """Send recorded intents only through the current environment's
    own bot. Unknown environment fails closed (intent recorded).
    Failure is recorded, never raised into the financial write."""
    results = []
    environment = _notification_environment()
    if sender is None and environment is not None:
        sender = _environment_sender(environment)
    for nid in notification_ids or []:
        with session_factory.begin() as db:
            row = db.get(ReimbursementNotification, nid)
            if row is None:
                continue
            if environment is None or not sender:
                row.status = "intent_recorded"
                if environment is not None and not sender:
                    row.error = (
                        f"{environment} bot env file missing or "
                        "mismatched; notification not sent")
                results.append({"id": nid, "status": row.status,
                                "message_id": None})
                continue
            if not row.recipient_telegram_id:
                row.status = "failed"
                row.error = "recipient telegram id not configured"
                results.append({"id": nid, "status": "failed",
                                "message_id": None})
                continue
            try:
                message_id = sender(row.recipient_telegram_id, row.text)
                row.status = "sent"
                row.message_id = int(message_id)
                row.error = None
            except Exception as exc:  # never roll back the write
                row.status = "failed"
                row.error = str(exc)[:500]
            results.append({"id": nid, "status": row.status,
                            "message_id": row.message_id})
    return results


def _finish(result: dict, notification_ids, sender, session_factory):
    result["notifications"] = dispatch_notifications(
        notification_ids, sender=sender, session_factory=session_factory)
    return result


# --- claim create/list/detail ---------------------------------------

def create_claim(*, amount, purchase_date, category_id, description=None,
                 actor=None, idempotency_key=None, sender=None,
                 source="MINIAPP", session_factory=SessionLocal) -> dict:
    if not isinstance(amount, int) or amount <= 0:
        raise ReimbursementValidationError("Claim amount must be positive")
    description = (description or "").strip() or None
    payload = {"amount": amount, "purchase_date": str(purchase_date),
               "category_id": category_id, "description": description}
    with session_factory.begin() as db:
        record = _idem_check(db, idempotency_key, "REIMB_CLAIM", payload)
        if _is_replay(record):
            claim = db.scalar(select(ReimbursementClaim).where(
                ReimbursementClaim.expense_transaction_id
                == record.transaction_id))
            result = serialize_claim(db, claim, include_settlements=True)
            result["duplicate_warning"] = None
            result["idempotent_replay"] = True
            return _finish(result, [], sender, session_factory)
        category = db.get(Category, category_id)
        if category is None or not category.active:
            raise ReimbursementValidationError("Category does not exist")
        if category.tx_type is not CategoryType.EXPENSE:
            raise ReimbursementValidationError(
                "Claim category must be an expense category")
        # Duplicate guard: warn (never block) same amount+date+similar
        # description on a still-open claim.
        dup_ids = []
        for other in db.scalars(select(ReimbursementClaim).where(
                ReimbursementClaim.amount == amount,
                ReimbursementClaim.purchase_date == purchase_date)).all():
            if claim_outstanding(db, other) <= 0:
                continue
            a = (description or "").casefold()
            b = (other.description or "").casefold()
            if not a or not b or a in b or b in a:
                dup_ids.append(other.id)
        period = _period_for_date(db, purchase_date)
        claim = ReimbursementClaim(
            amount=amount, purchase_date=purchase_date,
            category_id=category_id, description=description,
            created_by_actor=_actor(actor))
        db.add(claim)
        db.flush()
        tx = Transaction(
            tx_type=TransactionType.EXPENSE, tx_date=purchase_date,
            budget_period_id=period.id, description=description,
            counterparty="Reimburse istri",
            reimbursement_claim_id=claim.id, funding="wife_reimburse")
        db.add(tx)
        db.flush()
        db.add(TransactionItem(transaction_id=tx.id,
                               category_id=category_id, amount=amount,
                               description=description))
        claim.expense_transaction_id = tx.id
        if record is not None:
            record.transaction_id = tx.id
            record.actor = _actor(actor)
        _audit(db, operation="REIMBURSEMENT_CLAIM_CREATED", actor=actor,
               claim_id=claim.id, transaction_id=tx.id, source=source,
               payload={"amount": amount, "category_id": category_id,
                        "purchase_date": str(purchase_date)})
        text = (f"Reimburse istri baru Rp{amount:,} · {category.name} · "
                f"{purchase_date.isoformat()}")
        nids = _record_notifications(
            db, claim=claim, settlement_id=None, event="claim_created",
            text=text, actor=actor)
        result = serialize_claim(db, claim, include_settlements=True)
        result["duplicate_warning"] = (
            {"claim_ids": dup_ids,
             "message": "Klaim mirip sudah ada (nominal+tanggal sama)"}
            if dup_ids else None)
        result["budget_period_id"] = period.id
        open_claims = [
            c for c in db.scalars(select(ReimbursementClaim)).all()
            if claim_outstanding(db, c) > 0
        ]
        result["outstanding_total"] = sum(
            claim_outstanding(db, c) for c in open_claims)
        result["outstanding_count"] = len(open_claims)
    if source == "TELEGRAM_BOT" and sender is None:
        sender = False
    return _finish(result, nids, sender, session_factory)


def list_claims(*, status=None, outstanding_only=False,
                session_factory=SessionLocal) -> dict:
    with session_factory() as db:
        claims = db.scalars(select(ReimbursementClaim).order_by(
            ReimbursementClaim.purchase_date, ReimbursementClaim.id)).all()
        items = [serialize_claim(db, c) for c in claims]
    if outstanding_only:
        items = [i for i in items if i["outstanding_amount"] > 0]
    if status:
        items = [i for i in items if i["status"] == status.upper()]
    return {"claims": items,
            "outstanding_total": sum(i["outstanding_amount"] for i in items
                                     if i["outstanding_amount"] > 0),
            "outstanding_count": sum(1 for i in items
                                     if i["outstanding_amount"] > 0)}


def get_claim(claim_id, *, session_factory=SessionLocal) -> dict:
    with session_factory() as db:
        claim = db.get(ReimbursementClaim, claim_id)
        if claim is None:
            raise ReimbursementNotFoundError("Claim does not exist")
        return serialize_claim(db, claim, include_settlements=True)


# --- settlement legs --------------------------------------------------

def _gift_classification(parent: Category) -> ExpenseClassification:
    if parent.expense_classification is not ExpenseClassification.UNCLASSIFIED:
        return parent.expense_classification
    return ExpenseClassification.OTHER


def _valid_gift_parent(db, category_id) -> Category | None:
    if not category_id:
        return None
    parent = db.get(Category, category_id)
    if (parent is None or not parent.active
            or parent.tx_type is not CategoryType.EXPENSE
            or parent.parent_category_id is not None):
        return None
    return parent


def _configured_gift_parent(db) -> Category:
    config = db.get(BudgetConfig, 1)
    parent = _valid_gift_parent(
        db, config.wife_gift_parent_category_id if config else None)
    if parent is not None:
        return parent
    parent = db.scalar(select(Category).where(
        Category.name == GIFT_PARENT_NAME,
        Category.tx_type == CategoryType.EXPENSE,
        Category.parent_category_id.is_(None)))
    if parent is None:
        parent = Category(
            name=GIFT_PARENT_NAME, tx_type=CategoryType.EXPENSE,
            expense_classification=ExpenseClassification.UNCLASSIFIED)
        db.add(parent)
        db.flush()
    elif not parent.active:
        parent.active = True
    if config is not None:
        config.wife_gift_parent_category_id = parent.id
    return parent


def _find_gift_category(db, parent: Category) -> Category | None:
    gift = db.scalar(select(Category).where(
        Category.name == GIFT_CATEGORY_NAME,
        Category.parent_category_id == parent.id))
    if gift is not None:
        return gift
    return db.scalar(select(Category).where(
        Category.name == GIFT_CATEGORY_NAME,
        Category.tx_type == CategoryType.EXPENSE)
        .order_by(Category.id))


def wife_gift_setting(db) -> dict:
    config = db.get(BudgetConfig, 1)
    parent = _valid_gift_parent(
        db, config.wife_gift_parent_category_id if config else None)
    if parent is None:
        parent = db.scalar(select(Category).where(
            Category.name == GIFT_PARENT_NAME,
            Category.tx_type == CategoryType.EXPENSE,
            Category.parent_category_id.is_(None)))
    gift = _find_gift_category(db, parent) if parent else db.scalar(
        select(Category).where(
            Category.name == GIFT_CATEGORY_NAME,
            Category.tx_type == CategoryType.EXPENSE).order_by(Category.id))
    return {
        "parent_category_id": parent.id if parent else None,
        "parent_category_name": parent.name if parent else GIFT_PARENT_NAME,
        "gift_category_id": gift.id if gift else None,
        "gift_category_name": GIFT_CATEGORY_NAME,
    }


def get_wife_gift_setting(*, session_factory=SessionLocal) -> dict:
    with session_factory() as db:
        return wife_gift_setting(db)


def set_wife_gift_parent(parent_category_id=None, *, new_parent_name=None,
                         actor=None,
                         session_factory=SessionLocal) -> dict:
    """Move the existing gift subcategory (same category id, so
    transactions, child ceilings and audit history are preserved)
    under a configurable active Expense root category.

    Either an existing parent_category_id, or new_parent_name to
    create the parent inline in the same transaction. A new name
    matching an existing Expense root (case-insensitive) reuses it,
    so retries/double-taps never create duplicate parents."""
    with session_factory.begin() as db:
        created_parent = False
        if new_parent_name is not None and str(new_parent_name).strip():
            name = str(new_parent_name).strip()
            if len(name) > 80:
                raise ReimbursementValidationError(
                    "New parent category name is too long (max 80)")
            if name.casefold() == GIFT_CATEGORY_NAME.casefold():
                raise ReimbursementValidationError(
                    "New parent cannot use the gift subcategory name")
            parent = db.scalar(select(Category).where(
                func.lower(Category.name) == name.casefold(),
                Category.tx_type == CategoryType.EXPENSE,
                Category.parent_category_id.is_(None)))
            if parent is None:
                parent = Category(
                    name=name, tx_type=CategoryType.EXPENSE,
                    expense_classification=(
                        ExpenseClassification.UNCLASSIFIED))
                db.add(parent)
                db.flush()
                created_parent = True
            elif not parent.active:
                parent.active = True
        else:
            parent = _valid_gift_parent(db, parent_category_id)
            if parent is None:
                raise ReimbursementValidationError(
                    "Gift parent must be an active main Expense category")
        config = db.get(BudgetConfig, 1)
        if config is None:
            raise ReimbursementValidationError(
                "Budget config is not set up yet")
        old_parent = _valid_gift_parent(
            db, config.wife_gift_parent_category_id)
        gift = _find_gift_category(db, parent)
        if gift is not None and old_parent is None:
            old_parent = db.get(Category, gift.parent_category_id) \
                if gift.parent_category_id else None
        config.wife_gift_parent_category_id = parent.id
        moved = False
        if gift is not None:
            moved = gift.parent_category_id != parent.id
            gift.parent_category_id = parent.id
            gift.active = True
            gift.expense_classification = _gift_classification(parent)
        db.add(AuditEvent(
            operation="WIFE_GIFT_CATEGORY_PARENT_CHANGED",
            source="MINIAPP", actor=_actor(actor),
            entity_type="Category",
            entity_id=gift.id if gift else parent.id,
            reason="Wife gift subcategory parent configured",
            payload=json.dumps({
                "gift_category_id": gift.id if gift else None,
                "gift_category_name": GIFT_CATEGORY_NAME,
                "old_parent_category_id": old_parent.id if old_parent else None,
                "old_parent_category_name": old_parent.name if old_parent else None,
                "new_parent_category_id": parent.id,
                "new_parent_category_name": parent.name,
                "moved_existing_category": moved,
                "created_parent_category": created_parent,
            }, sort_keys=True)))
        db.flush()
        return {**wife_gift_setting(db),
                "moved_existing_category": moved,
                "created_parent_category": created_parent}


def _ensure_gift_category(db) -> tuple[Category, bool]:
    parent = _configured_gift_parent(db)
    gift = _find_gift_category(db, parent)
    if gift is not None:
        # Preserve the category id/history; align it with the
        # configured parent (default Charity).
        gift.parent_category_id = parent.id
        gift.active = True
        gift.expense_classification = _gift_classification(parent)
        return gift, False
    gift = Category(
        name=GIFT_CATEGORY_NAME, tx_type=CategoryType.EXPENSE,
        parent_category_id=parent.id,
        expense_classification=_gift_classification(parent))
    db.add(gift)
    db.flush()
    return gift, True


def _gift_ceiling(db, gift: Category, period: BudgetPeriod) -> dict:
    actual = int(db.scalar(select(func.coalesce(
        func.sum(TransactionItem.amount), 0)).join(
        Transaction, Transaction.id == TransactionItem.transaction_id)
        .where(Transaction.tx_type == TransactionType.EXPENSE,
               Transaction.budget_period_id == period.id,
               TransactionItem.category_id == gift.id)) or 0)
    alloc = db.scalar(select(BudgetChildAllocation.planned_amount).where(
        BudgetChildAllocation.budget_period_id == period.id,
        BudgetChildAllocation.child_category_id == gift.id))
    ceiling = int(alloc) if alloc else None
    if ceiling is None and gift.parent_category_id is not None:
        limit = db.scalar(select(BudgetCategoryLimit.amount_limit).where(
            BudgetCategoryLimit.budget_period_id == period.id,
            BudgetCategoryLimit.category_id == gift.parent_category_id))
        ceiling = int(limit) if limit else None
    return {"category_id": gift.id, "category_name": gift.name,
            "ceiling_set": ceiling is not None,
            "ceiling_amount": ceiling, "actual_after": actual,
            "remaining": (ceiling - actual) if ceiling is not None else None,
            "budget_period_id": period.id}


def _create_legs(db, *, claim, settlement, account):
    """Create repay (+gift) transactions for a flushed settlement."""
    if settlement.repay_amount > 0:
        tx = Transaction(
            tx_type=TransactionType.TRANSFER, tx_date=settlement.paid_date,
            budget_period_id=_period_for_date(db, settlement.paid_date).id,
            description="Repay reimburse istri",
            counterparty="Reimburse istri",
            reimbursement_claim_id=claim.id,
            reimbursement_settlement_id=settlement.id,
            funding="wife_reimburse_repay")
        db.add(tx)
        db.flush()
        db.add(AccountMovement(
            transaction_id=tx.id, account_id=account.id,
            role=MovementRole.SOURCE,
            balance_delta=_movement_delta(account, settlement.repay_amount)))
        settlement.repay_transaction_id = tx.id
    gift_ceiling = None
    if settlement.gift_amount > 0:
        gift, created = _ensure_gift_category(db)
        settlement.gift_category_id = gift.id
        settlement.gift_category_created = created
        period = _period_for_date(db, settlement.paid_date)
        tx = Transaction(
            tx_type=TransactionType.EXPENSE, tx_date=settlement.paid_date,
            budget_period_id=period.id,
            description=GIFT_CATEGORY_NAME, counterparty="Reimburse istri",
            reimbursement_claim_id=claim.id,
            reimbursement_settlement_id=settlement.id,
            funding="wife_reimburse_gift")
        db.add(tx)
        db.flush()
        db.add(TransactionItem(transaction_id=tx.id, category_id=gift.id,
                               amount=settlement.gift_amount,
                               description=GIFT_CATEGORY_NAME))
        db.add(AccountMovement(
            transaction_id=tx.id, account_id=account.id,
            role=MovementRole.SOURCE,
            balance_delta=_movement_delta(account, settlement.gift_amount)))
        settlement.gift_transaction_id = tx.id
        db.flush()
        gift_ceiling = _gift_ceiling(db, gift, period)
    else:
        settlement.gift_category_id = None
        settlement.gift_category_created = False
    db.flush()
    return gift_ceiling


def _delete_legs(db, settlement):
    """Delete repay/gift leg transactions. FK-safe order (TEST/prod
    enforce FKs): detach settlement + audit + idempotency pointers and
    flush BEFORE deleting the transactions. Returns idempotency
    record ids that pointed at the old repay leg so an edit can
    repoint them at the recreated leg (replay stays a replay)."""
    tx_ids = [t for t in (settlement.repay_transaction_id,
                          settlement.gift_transaction_id)
              if t is not None]
    idem_ids = []
    if settlement.repay_transaction_id is not None:
        idem_ids = list(db.scalars(select(IdempotencyRecord.id).where(
            IdempotencyRecord.transaction_id
            == settlement.repay_transaction_id)).all())
    settlement.repay_transaction_id = None
    settlement.gift_transaction_id = None
    db.flush()
    for tx_id in tx_ids:
        db.execute(update(AuditEvent).where(
            AuditEvent.related_transaction_id == tx_id)
            .values(related_transaction_id=None))
        db.execute(update(IdempotencyRecord).where(
            IdempotencyRecord.transaction_id == tx_id)
            .values(transaction_id=None))
    db.flush()
    for tx_id in tx_ids:
        tx = db.get(Transaction, tx_id)
        if tx is not None:
            db.delete(tx)  # items/movements cascade
    db.flush()
    return idem_ids


def _settlement_result(db, claim, settlement, account, gift_ceiling):
    return {
        "settlement": serialize_settlement(db, settlement),
        "claim": serialize_claim(db, claim, include_settlements=True),
        "repay_amount": settlement.repay_amount,
        "gift_amount": settlement.gift_amount,
        "gift_category_created": bool(settlement.gift_category_created),
        "gift_ceiling": gift_ceiling,
        "source_account_id": account.id,
        "source_balance_after": _account_balance(db, account.id),
        "liquid_total_after": _liquid_total(db),
        "outstanding_after": claim_outstanding(db, claim),
    }


def settle_claim(claim_id, *, amount_paid, source_account_id, paid_date,
                 method="transfer", note=None, excess_as="gift",
                 actor=None, idempotency_key=None, sender=None,
                 session_factory=SessionLocal) -> dict:
    if not isinstance(amount_paid, int) or amount_paid <= 0:
        raise ReimbursementValidationError("Amount paid must be positive")
    if excess_as != "gift":
        raise ReimbursementValidationError(
            "Only excess_as='gift' is supported in v1 "
            "(titipan is a later phase)")
    if method not in ("transfer", "cash"):
        raise ReimbursementValidationError("Method must be transfer or cash")
    payload = {"claim_id": claim_id, "amount_paid": amount_paid,
               "source_account_id": source_account_id,
               "paid_date": str(paid_date), "method": method}
    with session_factory.begin() as db:
        record = _idem_check(db, idempotency_key, "REIMB_SETTLE", payload)
        if _is_replay(record):
            settlement = db.scalar(select(ReimbursementSettlement).where(
                ReimbursementSettlement.repay_transaction_id
                == record.transaction_id))
            claim = db.get(ReimbursementClaim, settlement.claim_id)
            account = db.get(Account, settlement.source_account_id)
            result = _settlement_result(db, claim, settlement, account, None)
            result["idempotent_replay"] = True
            return _finish(result, [], sender, session_factory)
        claim = db.get(ReimbursementClaim, claim_id)
        if claim is None:
            raise ReimbursementNotFoundError("Claim does not exist")
        outstanding = claim_outstanding(db, claim)
        if outstanding <= 0:
            raise ReimbursementValidationError(
                "Claim has no outstanding amount to settle")
        account = _validate_source_account(db, source_account_id)
        repay = min(amount_paid, outstanding)
        gift = amount_paid - repay
        settlement = ReimbursementSettlement(
            claim_id=claim.id, amount_paid=amount_paid, repay_amount=repay,
            gift_amount=gift, excess_as="gift", paid_date=paid_date,
            source_account_id=source_account_id, method=method,
            note=(note or "").strip() or None,
            created_by_actor=_actor(actor))
        db.add(settlement)
        db.flush()
        gift_ceiling = _create_legs(db, claim=claim, settlement=settlement,
                                    account=account)
        if record is not None:
            record.transaction_id = settlement.repay_transaction_id
            record.actor = _actor(actor)
        _audit(db, operation="REIMBURSEMENT_SETTLED", actor=actor,
               claim_id=claim.id,
               transaction_id=settlement.repay_transaction_id,
               payload={"settlement_id": settlement.id,
                        "amount_paid": amount_paid, "repay_amount": repay,
                        "gift_amount": gift,
                        "source_account_id": source_account_id})
        remaining = outstanding - repay
        if gift > 0:
            text = (f"Reimburse lunas Rp{repay:,} + hadiah Rp{gift:,}")
        elif remaining > 0:
            text = (f"Reimburse dibayar Rp{repay:,}, "
                    f"sisa Rp{remaining:,}")
        else:
            text = f"Reimburse lunas Rp{repay:,}"
        nids = _record_notifications(
            db, claim=claim, settlement_id=settlement.id,
            event="settlement_created", text=text, actor=actor,
            roles=("wife",))
        result = _settlement_result(db, claim, settlement, account,
                                    gift_ceiling)
    return _finish(result, nids, sender, session_factory)


def _guard_settlement_mutable(claim):
    if claim.waived_amount > 0 or claim.cancelled_amount > 0:
        raise ReimbursementValidationError(
            "Settlement cannot be edited/deleted after the remainder "
            "was waived/cancelled")


def update_settlement(settlement_id, *, amount_paid=None,
                      source_account_id=None, paid_date=None, method=None,
                      note=None, actor=None, sender=None,
                      session_factory=SessionLocal) -> dict:
    """Edit reverses both old legs and recreates them atomically."""
    with session_factory.begin() as db:
        settlement = db.get(ReimbursementSettlement, settlement_id)
        if settlement is None:
            raise ReimbursementNotFoundError("Settlement does not exist")
        claim = db.get(ReimbursementClaim, settlement.claim_id)
        _guard_settlement_mutable(claim)
        new_paid = settlement.amount_paid if amount_paid is None \
            else amount_paid
        if not isinstance(new_paid, int) or new_paid <= 0:
            raise ReimbursementValidationError(
                "Amount paid must be positive")
        new_source = settlement.source_account_id \
            if source_account_id is None else source_account_id
        account = _validate_source_account(db, new_source)
        if method is not None and method not in ("transfer", "cash"):
            raise ReimbursementValidationError(
                "Method must be transfer or cash")
        outstanding_before = claim_outstanding(
            db, claim, exclude_settlement_id=settlement.id)
        repay = min(new_paid, outstanding_before)
        gift = new_paid - repay
        idem_ids = _delete_legs(db, settlement)
        settlement.amount_paid = new_paid
        settlement.repay_amount = repay
        settlement.gift_amount = gift
        settlement.source_account_id = new_source
        if paid_date is not None:
            settlement.paid_date = paid_date
        if method is not None:
            settlement.method = method
        if note is not None:
            settlement.note = note.strip() or None
        settlement.updated_at = datetime.now()
        settlement.updated_by_actor = _actor(actor)
        db.flush()
        gift_ceiling = _create_legs(db, claim=claim, settlement=settlement,
                                    account=account)
        if idem_ids and settlement.repay_transaction_id is not None:
            db.execute(update(IdempotencyRecord).where(
                IdempotencyRecord.id.in_(idem_ids)).values(
                transaction_id=settlement.repay_transaction_id))
            db.flush()
        _audit(db, operation="REIMBURSEMENT_SETTLEMENT_UPDATED",
               actor=actor, claim_id=claim.id,
               transaction_id=settlement.repay_transaction_id,
               payload={"settlement_id": settlement.id,
                        "amount_paid": new_paid, "repay_amount": repay,
                        "gift_amount": gift})
        nids = _record_notifications(
            db, claim=claim, settlement_id=settlement.id,
            event="settlement_updated",
            text=(f"Reimburse diperbarui: dibayar Rp{new_paid:,} "
                  f"(repay Rp{repay:,}"
                  + (f" + hadiah Rp{gift:,}" if gift else "") + ")"),
            actor=actor, roles=("wife",))
        result = _settlement_result(db, claim, settlement, account,
                                    gift_ceiling)
    return _finish(result, nids, sender, session_factory)


def delete_settlement(settlement_id, *, actor=None, sender=None,
                      session_factory=SessionLocal) -> dict:
    """Delete reverses both legs atomically; claim reopens."""
    with session_factory.begin() as db:
        settlement = db.get(ReimbursementSettlement, settlement_id)
        if settlement is None:
            raise ReimbursementNotFoundError("Settlement does not exist")
        claim = db.get(ReimbursementClaim, settlement.claim_id)
        _guard_settlement_mutable(claim)
        account = db.get(Account, settlement.source_account_id)
        snapshot = serialize_settlement(db, settlement)
        _delete_legs(db, settlement)
        db.execute(update(ReimbursementNotification).where(
            ReimbursementNotification.settlement_id == settlement.id)
            .values(settlement_id=None))
        db.delete(settlement)
        db.flush()
        _audit(db, operation="REIMBURSEMENT_SETTLEMENT_DELETED",
               actor=actor, claim_id=claim.id, payload=snapshot)
        nids = _record_notifications(
            db, claim=claim, settlement_id=None,
            event="settlement_deleted",
            text="Pembayaran reimburse dibatalkan/dihapus",
            actor=actor, roles=("wife",))
        result = {"deleted_settlement_id": settlement_id,
                  "claim": serialize_claim(db, claim,
                                           include_settlements=True),
                  "source_account_id": account.id if account else None,
                  "source_balance_after": _account_balance(db, account.id)
                  if account else None,
                  "liquid_total_after": _liquid_total(db),
                  "outstanding_after": claim_outstanding(db, claim)}
    return _finish(result, nids, sender, session_factory)


# --- cancel / waive ---------------------------------------------------

def _close_remainder(claim_id, *, kind, reason, actor, sender,
                     session_factory):
    reason = (reason or "").strip()
    if not reason:
        raise ReimbursementValidationError(
            f"A reason is required to {kind} the remainder")
    with session_factory.begin() as db:
        claim = db.get(ReimbursementClaim, claim_id)
        if claim is None:
            raise ReimbursementNotFoundError("Claim does not exist")
        outstanding = claim_outstanding(db, claim)
        if outstanding <= 0:
            raise ReimbursementValidationError(
                "Claim has no unsettled remainder")
        # Reverse the remainder's expense (ceiling actual drops).
        if claim.expense_transaction_id is not None:
            item = db.scalar(select(TransactionItem).where(
                TransactionItem.transaction_id
                == claim.expense_transaction_id))
            if item is not None:
                item.amount -= outstanding
                if item.amount <= 0:
                    db.delete(item)
        now = datetime.now()
        if kind == "cancel":
            claim.cancelled_amount += outstanding
            claim.cancelled_at = now
            claim.cancel_reason = reason
            claim.cancelled_by_actor = _actor(actor)
            operation, event = "REIMBURSEMENT_CLAIM_CANCELLED", \
                "claim_cancelled"
            text = f"Klaim reimburse dibatalkan Rp{outstanding:,}: {reason}"
        else:
            claim.waived_amount += outstanding
            claim.waived_at = now
            claim.waive_reason = reason
            claim.waived_by_actor = _actor(actor)
            operation, event = "REIMBURSEMENT_CLAIM_WAIVED", "claim_waived"
            text = f"Sisa reimburse diikhlaskan Rp{outstanding:,}: {reason}"
        db.flush()
        _audit(db, operation=operation, actor=actor, claim_id=claim.id,
               transaction_id=claim.expense_transaction_id, reason=reason,
               payload={"remainder_amount": outstanding})
        nids = _record_notifications(
            db, claim=claim, settlement_id=None, event=event, text=text,
            actor=actor)
        result = serialize_claim(db, claim, include_settlements=True)
        result["closed_remainder_amount"] = outstanding
    return _finish(result, nids, sender, session_factory)


def cancel_claim(claim_id, *, reason, actor=None, sender=None,
                 session_factory=SessionLocal) -> dict:
    return _close_remainder(claim_id, kind="cancel", reason=reason,
                            actor=actor, sender=sender,
                            session_factory=session_factory)


def waive_claim(claim_id, *, reason, actor=None, sender=None,
                session_factory=SessionLocal) -> dict:
    return _close_remainder(claim_id, kind="waive", reason=reason,
                            actor=actor, sender=sender,
                            session_factory=session_factory)


# --- summary payable --------------------------------------------------

def reimbursement_payable_as_of(db, as_of: date) -> dict:
    """Outstanding payable at a date: claims purchased on/before it,
    minus repayments paid on/before it and remainders closed
    on/before it. Separate liability line; liquid unchanged."""
    total = 0
    count = 0
    claims = db.scalars(select(ReimbursementClaim).where(
        ReimbursementClaim.purchase_date <= as_of)).all()
    for claim in claims:
        repaid = int(db.scalar(select(func.coalesce(func.sum(
            ReimbursementSettlement.repay_amount), 0)).where(
            ReimbursementSettlement.claim_id == claim.id,
            ReimbursementSettlement.paid_date <= as_of)) or 0)
        waived = claim.waived_amount if claim.waived_at \
            and claim.waived_at.date() <= as_of else 0
        cancelled = claim.cancelled_amount if claim.cancelled_at \
            and claim.cancelled_at.date() <= as_of else 0
        outstanding = claim.amount - repaid - waived - cancelled
        if outstanding > 0:
            total += outstanding
            count += 1
    return {"label": "Reimburse istri", "amount": total,
            "claim_count": count}
