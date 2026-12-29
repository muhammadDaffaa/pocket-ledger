from datetime import date
import hashlib
import json

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.category_defaults import CATEGORY_GUIDANCE
from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetPeriod,
    Category,
    CategoryType,
    AccountMovement,
    Transaction,
    TransactionItem,
    TransactionType,
)


def list_accounts(
    *,
    include_inactive: bool = False,
    include_balance: bool = False,
    kind: AccountKind | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(Account).order_by(Account.name)
        if not include_inactive:
            statement = statement.where(Account.active.is_(True))
        if kind is not None:
            statement = statement.where(Account.kind == kind)
        accounts = db.scalars(statement).all()
        from app.services.allocation import (
            suggested_category_ids_by_account,
        )

        suggestions = suggested_category_ids_by_account(db)
        movement_totals = {}
        movement_counts = {}
        if include_balance and accounts:
            movement_totals = dict(
                db.execute(
                    select(
                        AccountMovement.account_id,
                        func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                    ).group_by(AccountMovement.account_id)
                ).all()
            )
            movement_counts = dict(
                db.execute(
                    select(AccountMovement.account_id, func.count())
                    .group_by(AccountMovement.account_id)
                ).all()
            )
        return [
            {
                "id": account.id,
                "name": account.name,
                "kind": account.kind.value,
                "subtype": account.subtype,
                "is_reserved": account.is_reserved,
                "is_emergency_eligible": account.is_emergency_eligible,
                "currency": account.currency or "IDR",
                "description": account.description,
                "credit_limit": account.credit_limit,
                "opening_balance": account.opening_balance,
                "opening_date": account.opening_date,
                "active": account.active,
                # Default allocation suggestion for movements whose
                # destination is this account (pre-select only,
                # never binding). First id is the form default.
                "suggested_allocation_category_ids": suggestions.get(
                    account.id, []
                ),
                "suggested_allocation_category_id": (
                    suggestions.get(account.id, [None])[0]
                ),
                **(
                    {
                        "current_balance": account.opening_balance
                        + movement_totals.get(account.id, 0),
                        "has_movements": movement_counts.get(account.id, 0) > 0,
                    }
                    if include_balance
                    else {}
                ),
            }
            for account in accounts
        ]


def list_categories(
    *,
    tx_type: CategoryType | None = None,
    include_inactive: bool = False,
    parent_category_id: int | None = None,
    roots_only: bool = False,
    children_only: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(Category).order_by(Category.name)
        if tx_type is not None:
            statement = statement.where(Category.tx_type == tx_type)
        if roots_only:
            statement = statement.where(Category.parent_category_id.is_(None))
        if children_only:
            statement = statement.where(Category.parent_category_id.is_not(None))
        if parent_category_id is not None:
            statement = statement.where(
                Category.parent_category_id == parent_category_id
            )
        if not include_inactive:
            statement = statement.where(Category.active.is_(True))
        categories = db.scalars(statement).all()
        from app.services.allocation import suggested_accounts_by_category

        links = suggested_accounts_by_category(db)
        return [
            {
                "id": category.id,
                "name": category.name,
                "tx_type": category.tx_type.value,
                "active": category.active,
                "parent_category_id": category.parent_category_id,
                "expense_classification": category.expense_classification.value,
                "guidance": CATEGORY_GUIDANCE.get(
                    (category.name, category.tx_type.value), ""
                ),
                "suggested_accounts": links.get(category.id, []),
                # Compatibility alias (pre-redesign field name).
                "linked_accounts": links.get(category.id, []),
            }
            for category in categories
        ]


def get_budget_config(
    *, session_factory: sessionmaker[Session] = SessionLocal
) -> dict | None:
    with session_factory() as db:
        config = db.get(BudgetConfig, 1)
        if config is None:
            return None
        return {
            "id": config.id,
            "cycle_type": config.cycle_type.value,
            "payday_anchor": config.payday_anchor,
            "active": config.active,
        }


def list_budget_periods(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 100,
    offset: int = 0,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(BudgetPeriod).options(selectinload(BudgetPeriod.category_limits)).order_by(
            BudgetPeriod.start_date.desc()
        )
        if start_date is not None:
            statement = statement.where(BudgetPeriod.end_date >= start_date)
        if end_date is not None:
            statement = statement.where(BudgetPeriod.start_date <= end_date)
        statement = statement.limit(limit).offset(offset)
        periods = db.scalars(statement).all()
        return [
            {
                "id": period.id,
                "start_date": period.start_date,
                "end_date": period.end_date,
                "overall_limit": period.overall_limit,
                "category_limits": [
                    {
                        "category_id": limit.category_id,
                        "amount_limit": limit.amount_limit,
                    }
                    for limit in period.category_limits
                ],
            }
            for period in periods
        ]


def count_budget_periods(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory() as db:
        statement = select(func.count()).select_from(BudgetPeriod)
        if start_date is not None:
            statement = statement.where(BudgetPeriod.end_date >= start_date)
        if end_date is not None:
            statement = statement.where(BudgetPeriod.start_date <= end_date)
        return db.scalar(statement)


def count_transactions(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    tx_type: TransactionType | None = None,
    search: str | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    classification: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory() as db:
        statement = select(func.count(func.distinct(Transaction.id))).select_from(Transaction)
        needs_item_join = search is not None or category_id is not None or classification is not None
        if needs_item_join:
            statement = statement.outerjoin(
                TransactionItem,
                TransactionItem.transaction_id == Transaction.id,
            ).outerjoin(Category, Category.id == TransactionItem.category_id)
        if start_date is not None:
            statement = statement.where(Transaction.tx_date >= start_date)
        if end_date is not None:
            statement = statement.where(Transaction.tx_date <= end_date)
        if tx_type is not None:
            statement = statement.where(Transaction.tx_type == tx_type)
        if search:
            pattern = f"%{search.strip()}%"
            statement = statement.where(
                or_(
                    Transaction.counterparty.ilike(pattern),
                    Transaction.description.ilike(pattern),
                    TransactionItem.description.ilike(pattern),
                    Category.name.ilike(pattern),
                )
            )
        if account_id is not None:
            statement = statement.outerjoin(
                AccountMovement,
                AccountMovement.transaction_id == Transaction.id,
            ).where(
                AccountMovement.account_id == account_id,
            )
        if category_id is not None:
            statement = statement.where(
                or_(
                    TransactionItem.category_id == category_id,
                    Category.parent_category_id == category_id,
                    Transaction.allocation_category_id == category_id,
                )
            )
        if classification is not None:
            statement = statement.where(
                Category.expense_classification == classification,
            )
        return db.scalar(statement) or 0


def transaction_edit_token(transaction: Transaction) -> str:
    state = {
        "id": transaction.id,
        "tx_type": transaction.tx_type.value,
        "tx_date": transaction.tx_date.isoformat(),
        "counterparty": transaction.counterparty,
        "description": transaction.description,
        "budget_period_id": transaction.budget_period_id,
        "allocation_category_id": transaction.allocation_category_id,
        "allocation_amount": transaction.allocation_amount,
        "items": sorted(
            [
                {
                    "id": item.id,
                    "category_id": item.category_id,
                    "description": item.description,
                    "amount": item.amount,
                }
                for item in transaction.items
            ],
            key=lambda item: item["id"],
        ),
        "movements": sorted(
            [
                {
                    "id": movement.id,
                    "account_id": movement.account_id,
                    "role": movement.role.value,
                    "balance_delta": movement.balance_delta,
                }
                for movement in transaction.movements
            ],
            key=lambda movement: movement["id"],
        ),
    }
    encoded = json.dumps(state, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def list_transactions(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    tx_type: TransactionType | None = None,
    limit: int = 100,
    offset: int = 0,
    date_sort: str = "desc",
    search: str | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    classification: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(Transaction).options(
                selectinload(Transaction.items)
                .selectinload(TransactionItem.category)
                .selectinload(Category.parent),
                selectinload(Transaction.movements).selectinload(AccountMovement.account),
                selectinload(Transaction.budget_period),
                selectinload(Transaction.allocation_category)
                .selectinload(Category.parent),
            )
        needs_item_join = search is not None or category_id is not None or classification is not None
        if needs_item_join:
            statement = statement.outerjoin(
                TransactionItem,
                TransactionItem.transaction_id == Transaction.id,
            ).outerjoin(Category, Category.id == TransactionItem.category_id)
        if start_date is not None:
            statement = statement.where(Transaction.tx_date >= start_date)
        if end_date is not None:
            statement = statement.where(Transaction.tx_date <= end_date)
        if tx_type is not None:
            statement = statement.where(Transaction.tx_type == tx_type)
        if search:
            pattern = f"%{search.strip()}%"
            statement = statement.where(
                or_(
                    Transaction.counterparty.ilike(pattern),
                    Transaction.description.ilike(pattern),
                    TransactionItem.description.ilike(pattern),
                    Category.name.ilike(pattern),
                )
            )
        if account_id is not None:
            statement = statement.outerjoin(
                AccountMovement,
                AccountMovement.transaction_id == Transaction.id,
            ).where(AccountMovement.account_id == account_id)
        if category_id is not None:
            statement = statement.where(
                or_(
                    TransactionItem.category_id == category_id,
                    Category.parent_category_id == category_id,
                    Transaction.allocation_category_id == category_id,
                )
            )
        if classification is not None:
            statement = statement.where(
                Category.expense_classification == classification,
            )
        if date_sort == "asc":
            statement = statement.order_by(Transaction.tx_date.asc(), Transaction.id.asc())
        else:
            statement = statement.order_by(Transaction.tx_date.desc(), Transaction.id.desc())
        statement = statement.distinct().limit(limit).offset(offset)

        transactions = db.scalars(statement).all()
        return [
            {
                "id": transaction.id,
                "edit_token": transaction_edit_token(transaction),
                "tx_type": transaction.tx_type.value,
                "tx_date": transaction.tx_date,
                "counterparty": transaction.counterparty,
                "description": transaction.description,
                "budget_period_id": transaction.budget_period_id,
                "budget_period": (
                    {
                        "start_date": transaction.budget_period.start_date,
                        "end_date": transaction.budget_period.end_date,
                    }
                    if transaction.budget_period is not None
                    else None
                ),
                "allocation_category_id": (
                    transaction.allocation_category_id
                ),
                "allocation_amount": transaction.allocation_amount,
                "funding": getattr(transaction, "funding", None),
                "reimbursement_claim_id": getattr(
                    transaction, "reimbursement_claim_id", None),
                "allocation_category": (
                    f"{transaction.allocation_category.parent.name} / "
                    f"{transaction.allocation_category.name}"
                    if transaction.allocation_category is not None
                    and transaction.allocation_category.parent is not None
                    else transaction.allocation_category.name
                    if transaction.allocation_category is not None
                    else None
                ),
                "items": [
                    {
                        "category_id": item.category_id,
                        "category": (
                            f"{item.category.parent.name} / {item.category.name}"
                            if item.category.parent is not None
                            else item.category.name
                        ),
                        "parent_category": (
                            item.category.parent.name
                            if item.category.parent is not None
                            else item.category.name
                        ),
                        "subcategory": (
                            item.category.name
                            if item.category.parent is not None
                            else None
                        ),
                        "classification": item.category.expense_classification.value,
                        "description": item.description,
                        "amount": item.amount,
                    }
                    for item in transaction.items
                ],
                "movements": [
                    {
                        "account_id": movement.account_id,
                        "account": movement.account.name,
                        "role": movement.role.value,
                        "balance_delta": movement.balance_delta,
                    }
                    for movement in transaction.movements
                ],
            }
            for transaction in transactions
        ]