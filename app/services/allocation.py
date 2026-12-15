"""ALLOCATION categories: account links + budget actuals.

An allocation category budgets a money movement that is not
spending (Alex, 15 Dec 2026):

- Saving: a monthly budget; transferring into a linked saving
  account fills the actual. Net worth is unchanged by the transfer
  and the amount never appears in expense reports/totals.
- Car installment: principal repayment of the linked liability
  fills the actual. No interest split is invented; the whole
  repayment counts as allocation / liability reduction.

Actual for a period (by transaction date, transfers carry no
budget_period_id):

- Linked ASSET account: net TRANSFER movement into it
  (destination +, source -), so transferring back out un-fills the
  allocation and moving between two accounts linked to the same
  category nets to zero.
- Linked LIABILITY account: repayments only, i.e. negative
  TRANSFER deltas counted positive. A disbursement (positive
  liability delta, new debt) never counts.

Income received straight into a saving account and expenses paid
from it are not transfers, so they do not fill/un-fill allocation.
"""
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    Category,
    CategoryAccountLink,
    CategoryType,
    Transaction,
    TransactionType,
)
from app.services.settings import SettingsValidationError


def link_category_account(
    category_id: int,
    account_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise SettingsValidationError("Category does not exist")
        if category.tx_type is not CategoryType.ALLOCATION:
            raise SettingsValidationError(
                "Only Allocation categories can link accounts"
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


def linked_accounts_by_category(db: Session) -> dict[int, list[dict]]:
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


def allocation_actuals(
    db: Session, *, start_date: date, end_date: date
) -> dict[int, int]:
    """category_id -> allocation actual inside [start_date, end_date]."""
    rows = db.execute(
        select(
            CategoryAccountLink.category_id,
            Account.kind,
            AccountMovement.balance_delta,
        )
        .join(
            AccountMovement,
            AccountMovement.account_id == CategoryAccountLink.account_id,
        )
        .join(Account, Account.id == CategoryAccountLink.account_id)
        .join(
            Transaction,
            Transaction.id == AccountMovement.transaction_id,
        )
        .where(
            Transaction.tx_type == TransactionType.TRANSFER,
            Transaction.tx_date >= start_date,
            Transaction.tx_date <= end_date,
        )
    ).all()
    actuals: dict[int, int] = {}
    for category_id, kind, delta in rows:
        if kind is AccountKind.ASSET:
            amount = delta
        else:
            # Liability: repayment reduces the balance (delta < 0);
            # disbursement (delta > 0) is new debt, never allocation.
            amount = -delta if delta < 0 else 0
        if amount:
            actuals[category_id] = actuals.get(category_id, 0) + amount
    return actuals
