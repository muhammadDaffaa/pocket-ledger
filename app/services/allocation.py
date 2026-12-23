"""ALLOCATION categories: intent tags + default suggestions.

Redesign (Alex, 15 Dec 2026): allocation intent is chosen at
transaction time, not bound to an account. A transfer or liability
payment may carry one optional ALLOCATION category tag
(``Transaction.allocation_category_id``) with a signed amount
snapshotted at save time (``Transaction.allocation_amount``):

- The tagged amount fills that category's budget actual for the
  period containing the transaction date, whatever the
  destination account is. A subcategory tag also rolls up to its
  parent in budget views (planning layer).
- Untagged movements fill nothing. Existing movements are never
  backfilled with invented tags.
- ``category_account_links`` rows are now only default
  suggestions: a destination account with a suggestion
  pre-selects that category in the form; the user can change or
  clear it before saving. Changing a suggestion later never
  rewrites already-tagged actuals.
- Sign / reverse handling, consistent with the previous net
  movement semantics: normally a tag counts ``+amount``. The one
  exception is a tagged movement OUT of an account whose
  suggestion is the chosen category (and whose destination does
  not suggest the same category): that is a withdrawal / reverse
  and counts ``-amount``, un-filling the allocation. Reshuffling
  between two accounts that suggest the same category should be
  left untagged (it nets to no new allocation).
- Liability disbursement (new debt) can never be tagged; only
  transfers and liability repayments carry allocation intent.
  Allocation is never an expense/income item, so it stays out of
  expense reports/totals and net worth is unchanged by the
  movement itself.
"""
from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    Category,
    CategoryAccountLink,
    CategoryType,
    Transaction,
    TransactionType,
)
from app.services.settings import SettingsValidationError


class AllocationTagError(ValueError):
    """Invalid allocation tag on a movement."""


def link_category_account(
    category_id: int,
    account_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    """Set a default suggestion: movements whose destination is
    ``account_id`` pre-select ``category_id`` in the form. This
    does not bind actuals to the account."""
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise SettingsValidationError("Category does not exist")
        if category.tx_type is not CategoryType.ALLOCATION:
            raise SettingsValidationError(
                "Only Allocation categories can have default suggestions"
            )
        account = db.get(Account, account_id)
        if account is None or not account.active:
            raise SettingsValidationError(
                "Account does not exist or is inactive"
            )
        existing = db.scalar(
            select(CategoryAccountLink.id).where(
                CategoryAccountLink.category_id == category_id,
                CategoryAccountLink.account_id == account_id,
            )
        )
        if existing is not None:
            return existing
        link = CategoryAccountLink(
            category_id=category_id, account_id=account_id
        )
        db.add(link)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return db.scalar(
                select(CategoryAccountLink.id).where(
                    CategoryAccountLink.category_id == category_id,
                    CategoryAccountLink.account_id == account_id,
                )
            )
        return link.id


def unlink_category_account(
    category_id: int,
    account_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> bool:
    """Remove a default suggestion. Already-tagged movements keep
    their tags and actuals."""
    with session_factory.begin() as db:
        link = db.scalar(
            select(CategoryAccountLink).where(
                CategoryAccountLink.category_id == category_id,
                CategoryAccountLink.account_id == account_id,
            )
        )
        if link is None:
            return False
        db.delete(link)
        return True


# Clearer names for the repurposed suggestion mapping; the old
# link/unlink names stay as the implementation for compatibility.
set_allocation_suggestion = link_category_account
remove_allocation_suggestion = unlink_category_account


def suggested_accounts_by_category(db: Session) -> dict[int, list[dict]]:
    """category_id -> accounts whose destination pre-selects it."""
    rows = db.execute(
        select(CategoryAccountLink.category_id, Account)
        .join(Account, Account.id == CategoryAccountLink.account_id)
        .order_by(Account.name, Account.id)
    ).all()
    result: dict[int, list[dict]] = {}
    for category_id, account in rows:
        result.setdefault(category_id, []).append(
            {
                "id": account.id,
                "name": account.name,
                "kind": account.kind.value,
                "active": account.active,
            }
        )
    return result


# Compatibility alias (pre-redesign name).
linked_accounts_by_category = suggested_accounts_by_category


def suggested_category_ids_by_account(db: Session) -> dict[int, list[int]]:
    """account_id -> suggested allocation category ids, in a
    deterministic order (category name, then id). Forms pre-select
    the first entry; the user can change or clear it."""
    rows = db.execute(
        select(CategoryAccountLink.account_id, CategoryAccountLink.category_id)
        .join(Category, Category.id == CategoryAccountLink.category_id)
        .where(Category.tx_type == CategoryType.ALLOCATION)
        .order_by(Category.name, Category.id)
    ).all()
    result: dict[int, list[int]] = {}
    for account_id, category_id in rows:
        result.setdefault(account_id, []).append(category_id)
    return result


def resolve_allocation_tag(
    db: Session,
    *,
    allocation_category_id: int | None,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
) -> tuple[int | None, int | None]:
    """Validate a tag and snapshot its signed amount.

    Returns ``(category_id, signed_amount)`` or ``(None, None)``
    when untagged. Destination is the receiving account (the
    liability account for a repayment). See module docstring for
    the sign rule.
    """
    if allocation_category_id is None:
        return None, None
    category = db.get(Category, allocation_category_id)
    if category is None:
        raise AllocationTagError("Allocation category does not exist")
    if not category.active:
        raise AllocationTagError("Allocation category is inactive")
    if category.tx_type is not CategoryType.ALLOCATION:
        raise AllocationTagError(
            "Allocation tag must be an Allocation category"
        )
    suggestions = suggested_category_ids_by_account(db)
    destination_suggests = (
        allocation_category_id in suggestions.get(destination_account_id, [])
    )
    source_suggests = (
        allocation_category_id in suggestions.get(source_account_id, [])
    )
    if source_suggests and not destination_suggests:
        # Tagged withdrawal / reverse out of the suggested
        # account un-fills the allocation.
        return allocation_category_id, -amount
    return allocation_category_id, amount


def allocation_actuals(
    db: Session, *, start_date: date, end_date: date,
    budget_period_id: int | None = None,
) -> dict[int, int]:
    """category_id -> tagged allocation actual for a cycle.

    Explicit cycle assignment wins (Alex, 23 Dec 2026): a tagged
    transfer assigned to the next payday cycle counts there even
    if paid before payday. Legacy unassigned transfers fall back
    to the transaction-date window. Destination account is
    irrelevant and untagged movements fill nothing."""
    rows = db.execute(
        select(
            Transaction.allocation_category_id,
            func.coalesce(func.sum(Transaction.allocation_amount), 0),
        )
        .where(
            Transaction.tx_type == TransactionType.TRANSFER,
            Transaction.allocation_category_id.is_not(None),
            or_(
                Transaction.budget_period_id == budget_period_id,
                and_(
                    Transaction.budget_period_id.is_(None),
                    Transaction.tx_date >= start_date,
                    Transaction.tx_date <= end_date,
                ),
            ) if budget_period_id is not None else and_(
                Transaction.tx_date >= start_date,
                Transaction.tx_date <= end_date,
            ),
        )
        .group_by(Transaction.allocation_category_id)
    ).all()
    return {
        category_id: int(total)
        for category_id, total in rows
        if category_id is not None and total
    }
