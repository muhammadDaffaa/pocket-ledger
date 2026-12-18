from app.security.context import audit_actor, audit_correlation_id
from datetime import date
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    AssetValuation,
    AuditEvent,
    Category,
    CategoryType,
    ExpenseClassification,
    Transaction,
    TransactionItem,
    TransactionType,
)


class FunctionalValidationError(ValueError):
    pass


def set_category_expense_classification(
    category_id: int,
    classification: ExpenseClassification,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if not isinstance(classification, ExpenseClassification):
        raise FunctionalValidationError("Expense classification is invalid")
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise FunctionalValidationError("Category does not exist")
        if category.tx_type is not CategoryType.EXPENSE:
            raise FunctionalValidationError("Only Expense categories can be classified")
        category.expense_classification = classification


def get_expense_classification_summary(
    *,
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if start_date > end_date:
        raise FunctionalValidationError("Reporting start date must not be after end date")
    totals = {item.value: 0 for item in ExpenseClassification}
    with session_factory() as db:
        rows = db.execute(
            select(TransactionItem.amount, Category.expense_classification, Category.parent_category_id)
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .join(Category, Category.id == TransactionItem.category_id)
            .where(
                Transaction.tx_type == TransactionType.EXPENSE,
                Transaction.tx_date >= start_date,
                Transaction.tx_date <= end_date,
            )
        ).all()
        for amount, classification, parent_id in rows:
            effective = classification
            if effective is ExpenseClassification.UNCLASSIFIED and parent_id is not None:
                parent = db.get(Category, parent_id)
                if parent is not None:
                    effective = parent.expense_classification
            totals[effective.value] += amount
    return {
        "start_date": start_date,
        "end_date": end_date,
        "essential_expense": totals[ExpenseClassification.ESSENTIAL.value],
        "lifestyle_expense": totals[ExpenseClassification.LIFESTYLE.value],
        "financial_expense": totals[ExpenseClassification.FINANCIAL.value],
        "other_expense": totals[ExpenseClassification.OTHER.value],
        "unclassified_expense": totals[ExpenseClassification.UNCLASSIFIED.value],
        "totals": totals,
    }


def get_emergency_fund_coverage(
    *,
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    summary = get_expense_classification_summary(
        start_date=start_date,
        end_date=end_date,
        session_factory=session_factory,
    )
    month_count = (end_date.year - start_date.year) * 12 + end_date.month - start_date.month + 1
    monthly_essential = (
        summary["essential_expense"] / month_count
        if month_count > 0
        else 0
    )
    with session_factory() as db:
        eligible = db.scalars(
            select(Account).where(
                Account.kind == AccountKind.ASSET,
                Account.active.is_(True),
                Account.is_emergency_eligible.is_(True),
                Account.currency == "IDR",
            )
        ).all()
        eligible_asset_total = 0
        eligible_assets = []
        for account in eligible:
            movements = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .where(
                    AccountMovement.account_id == account.id,
                    Transaction.tx_date <= end_date,
                )
            ) or 0
            balance = account.opening_balance + movements
            eligible_asset_total += balance
            eligible_assets.append({
                "account_id": account.id,
                "name": account.name,
                "balance": balance,
            })
    coverage = (
        eligible_asset_total / monthly_essential
        if monthly_essential > 0
        else None
    )
    return {
        "eligible_emergency_assets": eligible_asset_total,
        "eligible_assets": eligible_assets,
        "monthly_essential_expense": round(monthly_essential, 2),
        "coverage_months": round(coverage, 2) if coverage is not None else None,
        "essential_expense": summary["essential_expense"],
        "month_count": month_count,
    }


def create_asset_valuation(
    *,
    account_id: int,
    value: int,
    valuation_date: date,
    source_type: str,
    note: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    if value < 0:
        raise FunctionalValidationError("Valuation value cannot be negative")
    source_type = source_type.strip()
    if not source_type:
        raise FunctionalValidationError("Valuation source type is required")
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise FunctionalValidationError("Account does not exist")
        if account.kind is not AccountKind.ASSET:
            raise FunctionalValidationError("Valuation requires an Asset account")
        valuation = AssetValuation(
            account_id=account_id,
            value=value,
            valuation_date=valuation_date,
            source_type=source_type,
            note=note,
        )
        db.add(valuation)
        db.flush()
        db.add(AuditEvent(
            operation="ASSET_VALUATION_CREATED",
            source="API",
            actor=audit_actor(),
            correlation_id=audit_correlation_id(),
            entity_type="AssetValuation",
            entity_id=valuation.id,
            reason=None,
            payload=f"account_id={account_id};value={value}",
        ))
        return valuation.id


def list_asset_valuations(
    *,
    account_id: int | None = None,
    as_of: date | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(AssetValuation).order_by(
            AssetValuation.valuation_date.desc(),
            AssetValuation.id.desc(),
        )
        if account_id is not None:
            statement = statement.where(AssetValuation.account_id == account_id)
        if as_of is not None:
            statement = statement.where(AssetValuation.valuation_date <= as_of)
        rows = db.scalars(statement).all()
        return [
            {
                "id": row.id,
                "account_id": row.account_id,
                "value": row.value,
                "valuation_date": row.valuation_date,
                "source_type": row.source_type,
                "note": row.note,
            }
            for row in rows
        ]


def record_audit_event(
    *,
    operation: str,
    source: str,
    actor: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    related_transaction_id: int | None = None,
    correlation_id: str | None = None,
    reason: str | None = None,
    payload: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        event = AuditEvent(
            operation=operation,
            source=source,
            actor=actor if actor is not None else audit_actor(),
            entity_type=entity_type,
            entity_id=entity_id,
            related_transaction_id=related_transaction_id,
            correlation_id=correlation_id if correlation_id is not None else audit_correlation_id(),
            reason=reason,
            payload=payload,
        )
        db.add(event)
        db.flush()
        return event.id


def list_audit_events(
    *,
    related_transaction_id: int | None = None,
    operation: str | None = None,
    limit: int = 100,
    offset: int = 0,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        statement = select(AuditEvent).order_by(
            AuditEvent.created_at.desc(),
            AuditEvent.id.desc(),
        )
        if related_transaction_id is not None:
            statement = statement.where(
                AuditEvent.related_transaction_id == related_transaction_id
            )
        if operation is not None:
            statement = statement.where(AuditEvent.operation == operation)
        rows = db.scalars(statement.limit(limit).offset(offset)).all()
        return [
            {
                "id": row.id,
                "created_at": row.created_at,
                "operation": row.operation,
                "source": row.source,
                "actor": row.actor,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "related_transaction_id": row.related_transaction_id,
                "correlation_id": row.correlation_id,
                "reason": row.reason,
                "payload": row.payload,
            }
            for row in rows
        ]
