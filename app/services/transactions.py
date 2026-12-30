from app.security.context import audit_actor, audit_correlation_id
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
import hashlib
import json

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    AuditEvent,
    BalanceCorrection,
    BudgetPeriod,
    Category,
    CategoryType,
    IdempotencyRecord,
    MovementRole,
    RecurringObligation,
    Transaction,
    TransactionItem,
    TransactionType,
)


class TransactionValidationError(ValueError):
    pass


def _validate_budget_period(db, budget_period_id, *, required=False):
    """Explicit cycle assignment is allowed for every tx type and
    may point at a future payday cycle (early salary)."""
    if budget_period_id is None:
        if required:
            raise TransactionValidationError("Budget period is required")
        return None
    if db.get(BudgetPeriod, budget_period_id) is None:
        raise TransactionValidationError("Budget period does not exist")
    return budget_period_id


def _resolve_allocation_tag(db, *, allocation_category_id,
                            source_account_id, destination_account_id,
                            amount):
    """Validate an allocation intent tag (see
    app.services.allocation for the sign rule) and return
    (category_id, signed_amount); (None, None) when untagged."""
    from app.services.allocation import (
        AllocationTagError,
        resolve_allocation_tag,
    )

    try:
        return resolve_allocation_tag(
            db,
            allocation_category_id=allocation_category_id,
            source_account_id=source_account_id,
            destination_account_id=destination_account_id,
            amount=amount,
        )
    except AllocationTagError as exc:
        raise TransactionValidationError(str(exc)) from exc


def _validate_recurring_link(db, *, recurring_obligation_id,
                             recurring_due_date, liability_account_id=None,
                             expense_category_ids=None):
    """Due-safety explicit link: occurrence must exist and the
    payment destination/category must match the obligation."""
    if recurring_obligation_id is None and recurring_due_date is None:
        return None, None
    if recurring_obligation_id is None or recurring_due_date is None:
        raise TransactionValidationError(
            "Recurring link needs obligation and due date")
    from app.services.recurring import occurrence_dates, resolve_pay_account
    row = db.get(RecurringObligation, recurring_obligation_id)
    if row is None or not row.active:
        raise TransactionValidationError("Recurring obligation not found")
    if recurring_due_date not in occurrence_dates(
            row.due_day, recurring_due_date, recurring_due_date,
            start_date=row.start_date, end_date=row.end_date):
        raise TransactionValidationError(
            "Due date is not an occurrence of that obligation")
    accounts = db.scalars(select(Account)).all()
    pay_account = resolve_pay_account(row, accounts)
    if liability_account_id is not None:
        if pay_account is None or pay_account.id != liability_account_id:
            raise TransactionValidationError(
                "Payment does not match the obligation liability")
    elif expense_category_ids is not None:
        if pay_account is not None:
            raise TransactionValidationError(
                "That obligation is paid by Repay, not Expense")
        if row.category_id is not None \
                and row.category_id not in expense_category_ids:
            raise TransactionValidationError(
                "Expense category does not match the obligation")
    return recurring_obligation_id, recurring_due_date


class TransactionEditConflictError(TransactionValidationError):
    pass


class TransactionDeleteConflictError(TransactionValidationError):
    pass


class IdempotencyConflictError(TransactionValidationError):
    """Same idempotency key reused with a different payload."""


def _payload_fingerprint(operation: str, payload: dict) -> str:
    canonical = json.dumps(
        {"operation": operation, "payload": payload},
        sort_keys=True, separators=(",", ":"), default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _idem_begin(db: Session, key: str | None, operation: str, payload_hash: str | None):
    """Insert the idempotency record first, inside the financial
    transaction, so record + transaction commit or roll back together."""
    if not key:
        return None
    record = IdempotencyRecord(
        key=key, operation=operation,
        payload_hash=payload_hash or "", actor=audit_actor(),
    )
    db.add(record)
    db.flush()
    return record


def _idem_replay(session_factory, key: str, payload_hash: str) -> int | None:
    with session_factory() as db:
        record = db.scalars(
            select(IdempotencyRecord).where(IdempotencyRecord.key == key)
        ).first()
        if record is None:
            return None
        if record.payload_hash != payload_hash:
            raise IdempotencyConflictError(
                "Idempotency key already used with a different payload"
            )
        return record.transaction_id


def _with_idempotency(session_factory, key, payload_hash, impl, **kwargs) -> int:
    if not key:
        return impl(session_factory=session_factory, **kwargs)
    existing = _idem_replay(session_factory, key, payload_hash)
    if existing is not None:
        return existing
    try:
        return impl(
            session_factory=session_factory,
            idempotency_key=key, payload_hash=payload_hash, **kwargs,
        )
    except (IntegrityError, OperationalError):
        # Concurrent duplicate won the unique-key race; replay its result.
        for _ in range(5):
            existing = _idem_replay(session_factory, key, payload_hash)
            if existing is not None:
                return existing
        raise


class TransactionDeleteMode(str, Enum):
    NORMAL = "NORMAL"
    CORRECTION_ONLY = "CORRECTION_ONLY"
    REFERENCED_ONLY = "REFERENCED_ONLY"
    BOTH = "BOTH"


@dataclass(frozen=True)
class TransactionDeletePreview:
    transaction_id: int
    mode: str
    has_balance_correction: bool
    correction_id: int | None = None
    correction_transaction_id: int | None = None
    referenced_transaction_id: int | None = None
    related_movement_id: int | None = None
    affected_account_id: int | None = None
    affected_account_name: str | None = None
    correction_amount: int | None = None
    allowed_modes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "transaction_id": self.transaction_id,
            "mode": self.mode,
            "has_balance_correction": self.has_balance_correction,
            "correction_id": self.correction_id,
            "correction_transaction_id": self.correction_transaction_id,
            "referenced_transaction_id": self.referenced_transaction_id,
            "related_movement_id": self.related_movement_id,
            "affected_account_id": self.affected_account_id,
            "affected_account_name": self.affected_account_name,
            "correction_amount": self.correction_amount,
            "allowed_modes": list(self.allowed_modes),
        }


@dataclass(frozen=True)
class ItemInput:
    category_id: int
    amount: int
    description: str | None = None
    parent_category_id: int | None = None


@dataclass(frozen=True)
class PaymentInput:
    account_id: int
    amount: int


@dataclass(frozen=True)
class IncomeEntryInput:
    destination_account_id: int
    category_id: int
    amount: int
    counterparty: str | None = None
    budget_period_id: int | None = None


@dataclass(frozen=True)
class TransferEntryInput:
    source_account_id: int
    destination_account_id: int
    amount: int
    description: str | None = None
    allocation_category_id: int | None = None
    budget_period_id: int | None = None


@dataclass(frozen=True)
class BatchOperation:
    operation_type: str
    tx_date: date
    budget_period_id: int | None = None
    items: Sequence[ItemInput] = ()
    payments: Sequence[PaymentInput] = ()
    destination_account_id: int | None = None
    received_amount: int | None = None
    source_account_id: int | None = None
    destination_transfer_account_id: int | None = None
    amount: int | None = None
    counterparty: str | None = None
    description: str | None = None
    asset_account_id: int | None = None
    liability_account_id: int | None = None
    allocation_category_id: int | None = None


def _record_audit_event(
    db: Session,
    *,
    operation: str,
    transaction_id: int,
    source: str = "SYSTEM",
    payload: dict | None = None,
) -> None:
    db.add(
        AuditEvent(
            operation=operation,
            source=source,
            actor=audit_actor(),
            correlation_id=audit_correlation_id(),
            entity_type="Transaction",
            entity_id=transaction_id,
            related_transaction_id=transaction_id,
            payload=json.dumps(payload, sort_keys=True) if payload is not None else None,
        )
    )


def _validate_items(
    db: Session,
    items: Sequence[ItemInput],
    category_type: CategoryType,
) -> None:
    if not items:
        raise TransactionValidationError("At least one transaction item is required")
    if any(item.amount <= 0 for item in items):
        raise TransactionValidationError("Item amounts must be positive")

    category_ids = {item.category_id for item in items} | {
        item.parent_category_id
        for item in items
        if item.parent_category_id is not None
    }
    categories = db.scalars(
        select(Category).where(Category.id.in_(category_ids))
    ).all()
    categories_by_id = {category.id: category for category in categories}
    for item in items:
        category = categories_by_id.get(item.category_id)
        if category is None:
            raise TransactionValidationError("Category does not exist")
        if not category.active:
            raise TransactionValidationError("Category is inactive")
        if category.tx_type is not category_type:
            raise TransactionValidationError("Category type does not match transaction type")
        if category_type is CategoryType.EXPENSE:
            parent_id = item.parent_category_id
            if parent_id is None:
                if category.parent_category_id is not None:
                    raise TransactionValidationError(
                        "Expense Subcategory requires a parent Category"
                    )
                continue
            parent = categories_by_id.get(parent_id)
            if (
                parent is None
                or parent.tx_type is not CategoryType.EXPENSE
                or not parent.active
                or parent.parent_category_id is not None
            ):
                raise TransactionValidationError(
                    "Expense parent Category is invalid or inactive"
                )
            if category.id != parent.id and category.parent_category_id != parent.id:
                raise TransactionValidationError(
                    "Expense Subcategory does not belong to the selected Category"
                )


def _get_active_accounts(db: Session, account_ids: set[int]) -> dict[int, Account]:
    accounts = db.scalars(select(Account).where(Account.id.in_(account_ids))).all()
    accounts_by_id = {account.id: account for account in accounts}
    for account_id in account_ids:
        account = accounts_by_id.get(account_id)
        if account is None:
            raise TransactionValidationError("Account does not exist")
        if not account.active:
            raise TransactionValidationError("Account is inactive")
        if (account.currency or "IDR") != "IDR":
            # Foreign-currency accounts (e.g. USD investment) only take
            # balance corrections, so cents can never leak into IDR
            # budgets/cashflow as rupiah.
            raise TransactionValidationError(
                f"{account.name} is a {account.currency} account; "
                "only balance corrections can record it (no FX conversion)"
            )
    return accounts_by_id


def _add_items(db: Session, transaction: Transaction, items: Sequence[ItemInput]) -> None:
    db.add_all(
        [
            TransactionItem(
                transaction=transaction,
                category_id=item.category_id,
                amount=item.amount,
                description=item.description,
            )
            for item in items
        ]
    )


def _impact_result(db: Session, tx_type: TransactionType, deltas: dict[int, int], spending: int) -> dict:
    account_impacts = []
    cashflow = 0
    net_worth = 0
    for account_id, delta in deltas.items():
        account = db.get(Account, account_id)
        movement_total = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == account_id
            )
        )
        balance = account.opening_balance + movement_total
        if account.kind is AccountKind.ASSET:
            cashflow += delta
            net_worth += delta
        else:
            net_worth -= delta
        account_impacts.append(
            {
                "account_id": account.id,
                "account": account.name,
                "before": balance,
                "delta": delta,
                "after": balance + delta,
            }
        )
    if tx_type is TransactionType.TRANSFER:
        impacted_accounts = [db.get(Account, account_id) for account_id in deltas]
        if all(account.kind is AccountKind.ASSET for account in impacted_accounts):
            cashflow = 0
    return {
        "tx_type": tx_type.value,
        "amount": sum(abs(delta) for delta in deltas.values()) // 2 if tx_type is TransactionType.TRANSFER else sum(deltas.values()) if tx_type is TransactionType.INCOME else spending,
        "spending_delta": spending,
        "cashflow_delta": cashflow,
        "net_worth_delta": net_worth,
        "accounts": account_impacts,
    }


def preview_expense(
    *,
    budget_period_id: int,
    items: Sequence[ItemInput],
    payments: Sequence[PaymentInput],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    with session_factory() as db:
        _validate_items(db, items, CategoryType.EXPENSE)
        if db.get(BudgetPeriod, budget_period_id) is None:
            raise TransactionValidationError("Budget period does not exist")
        if not payments:
            raise TransactionValidationError("At least one source payment is required")
        if any(payment.amount <= 0 for payment in payments):
            raise TransactionValidationError("Payment amounts must be positive")
        accounts = _get_active_accounts(db, {payment.account_id for payment in payments})
        item_total = sum(item.amount for item in items)
        if item_total != sum(payment.amount for payment in payments):
            raise TransactionValidationError("Expense items and payments must balance")
        deltas: dict[int, int] = {}
        for payment in payments:
            sign = -1 if accounts[payment.account_id].kind is AccountKind.ASSET else 1
            deltas[payment.account_id] = deltas.get(payment.account_id, 0) + sign * payment.amount
        return _impact_result(db, TransactionType.EXPENSE, deltas, item_total)


def preview_income(
    *,
    destination_account_id: int,
    received_amount: int,
    items: Sequence[ItemInput],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    with session_factory() as db:
        _validate_items(db, items, CategoryType.INCOME)
        if received_amount <= 0:
            raise TransactionValidationError("Received amount must be positive")
        if sum(item.amount for item in items) != received_amount:
            raise TransactionValidationError("Income items and received amount must balance")
        destination = _get_active_accounts(db, {destination_account_id})[destination_account_id]
        if destination.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Income must be received into an asset account")
        return _impact_result(
            db,
            TransactionType.INCOME,
            {destination_account_id: received_amount},
            0,
        )


def preview_transfer(
    *,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    with session_factory() as db:
        if amount <= 0:
            raise TransactionValidationError("Transfer amount must be positive")
        if source_account_id == destination_account_id:
            raise TransactionValidationError("Transfer accounts must be different")
        accounts = _get_active_accounts(db, {source_account_id, destination_account_id})
        source = accounts[source_account_id]
        destination = accounts[destination_account_id]
        if source.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Transfer source must be an asset account")
        deltas = {
            source_account_id: -amount,
            destination_account_id: amount if destination.kind is AccountKind.ASSET else -amount,
        }
        return _impact_result(db, TransactionType.TRANSFER, deltas, 0)


def preview_income_batch(
    entries: Sequence[IncomeEntryInput],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not entries:
        raise TransactionValidationError("Add at least one Income row")
    with session_factory() as db:
        _validate_items(
            db,
            [ItemInput(entry.category_id, entry.amount) for entry in entries],
            CategoryType.INCOME,
        )
        if any(entry.amount <= 0 for entry in entries):
            raise TransactionValidationError("Income amounts must be positive")
        accounts = _get_active_accounts(
            db, {entry.destination_account_id for entry in entries}
        )
        if any(accounts[entry.destination_account_id].kind is not AccountKind.ASSET for entry in entries):
            raise TransactionValidationError("Income must be received into an asset account")
        deltas: dict[int, int] = {}
        for entry in entries:
            deltas[entry.destination_account_id] = (
                deltas.get(entry.destination_account_id, 0) + entry.amount
            )
        return _impact_result(
            db,
            TransactionType.INCOME,
            deltas,
            0,
        )


def preview_transfer_batch(
    entries: Sequence[TransferEntryInput],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not entries:
        raise TransactionValidationError("Add at least one Transfer row")
    with session_factory() as db:
        if any(entry.amount <= 0 for entry in entries):
            raise TransactionValidationError("Transfer amounts must be positive")
        if any(entry.source_account_id == entry.destination_account_id for entry in entries):
            raise TransactionValidationError("Transfer accounts must be different")
        accounts = _get_active_accounts(
            db,
            {
                account_id
                for entry in entries
                for account_id in (entry.source_account_id, entry.destination_account_id)
            },
        )
        deltas: dict[int, int] = {}
        for entry in entries:
            source = accounts[entry.source_account_id]
            destination = accounts[entry.destination_account_id]
            if source.kind is not AccountKind.ASSET:
                raise TransactionValidationError("Transfer source must be an asset account")
            deltas[entry.source_account_id] = deltas.get(entry.source_account_id, 0) - entry.amount
            deltas[entry.destination_account_id] = deltas.get(entry.destination_account_id, 0) + (
                entry.amount if destination.kind is AccountKind.ASSET else -entry.amount
            )
        result = _impact_result(db, TransactionType.TRANSFER, deltas, 0)
        result["amount"] = sum(entry.amount for entry in entries)
        return result


def _create_expense_impl(
    *,
    tx_date: date,
    budget_period_id: int,
    items: Sequence[ItemInput],
    payments: Sequence[PaymentInput],
    counterparty: str | None = None,
    description: str | None = None,
    recurring_obligation_id: int | None = None,
    recurring_due_date: date | None = None,
    recurring_settles: bool = False,
    idempotency_key: str | None = None,
    payload_hash: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        _idem_record = _idem_begin(db, idempotency_key, "EXPENSE", payload_hash)
        _validate_recurring_link(
            db, recurring_obligation_id=recurring_obligation_id,
            recurring_due_date=recurring_due_date,
            expense_category_ids={item.category_id for item in items})
        _validate_items(db, items, CategoryType.EXPENSE)
        if db.get(BudgetPeriod, budget_period_id) is None:
            raise TransactionValidationError("Budget period does not exist")
        if not payments:
            raise TransactionValidationError("At least one source payment is required")
        if any(payment.amount <= 0 for payment in payments):
            raise TransactionValidationError("Payment amounts must be positive")

        accounts = _get_active_accounts(db, {payment.account_id for payment in payments})
        item_total = sum(item.amount for item in items)
        payment_total = sum(payment.amount for payment in payments)
        if item_total != payment_total:
            raise TransactionValidationError("Expense items and payments must balance")

        transaction = Transaction(
            tx_type=TransactionType.EXPENSE,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            counterparty=counterparty,
            description=description,
            recurring_obligation_id=recurring_obligation_id,
            recurring_due_date=recurring_due_date,
            recurring_settles=bool(recurring_settles)
            and recurring_obligation_id is not None,
        )
        db.add(transaction)
        db.flush()
        _add_items(db, transaction, items)
        db.add_all(
            [
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=payment.account_id,
                    role=MovementRole.SOURCE,
                    balance_delta=(
                        -payment.amount
                        if accounts[payment.account_id].kind is AccountKind.ASSET
                        else payment.amount
                    ),
                )
                for payment in payments
            ]
        )
        transaction_id = transaction.id
        db.refresh(transaction, attribute_names=["items", "movements"])
        _record_audit_event(
            db,
            operation="TRANSACTION_CREATED_EXPENSE",
            transaction_id=transaction_id,
            payload={"transaction": _transaction_edit_state(transaction)},
        )
        if _idem_record is not None:
            _idem_record.transaction_id = transaction_id
    return transaction_id


def _create_income_impl(
    *,
    tx_date: date,
    budget_period_id: int | None = None,
    destination_account_id: int,
    received_amount: int,
    items: Sequence[ItemInput],
    counterparty: str | None = None,
    description: str | None = None,
    idempotency_key: str | None = None,
    payload_hash: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        _idem_record = _idem_begin(db, idempotency_key, "INCOME", payload_hash)
        _validate_items(db, items, CategoryType.INCOME)
        if received_amount <= 0:
            raise TransactionValidationError("Received amount must be positive")
        if sum(item.amount for item in items) != received_amount:
            raise TransactionValidationError("Income items and received amount must balance")

        destination = _get_active_accounts(db, {destination_account_id})[destination_account_id]
        if destination.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Income must be received into an asset account")
        _validate_budget_period(db, budget_period_id)

        transaction = Transaction(
            tx_type=TransactionType.INCOME,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            counterparty=counterparty,
            description=description,
        )
        db.add(transaction)
        db.flush()
        _add_items(db, transaction, items)
        db.add(
            AccountMovement(
                transaction_id=transaction.id,
                account_id=destination_account_id,
                role=MovementRole.DESTINATION,
                balance_delta=received_amount,
            )
        )
        transaction_id = transaction.id
        db.refresh(transaction, attribute_names=["items", "movements"])
        _record_audit_event(
            db,
            operation="TRANSACTION_CREATED_INCOME",
            transaction_id=transaction_id,
            payload={"transaction": _transaction_edit_state(transaction)},
        )
        if _idem_record is not None:
            _idem_record.transaction_id = transaction_id
    return transaction_id


def _create_transfer_impl(
    *,
    tx_date: date,
    budget_period_id: int | None = None,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    idempotency_key: str | None = None,
    payload_hash: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        _idem_record = _idem_begin(db, idempotency_key, "TRANSFER", payload_hash)
        if amount <= 0:
            raise TransactionValidationError("Transfer amount must be positive")
        if source_account_id == destination_account_id:
            raise TransactionValidationError("Transfer accounts must be different")

        accounts = _get_active_accounts(db, {source_account_id, destination_account_id})
        source = accounts[source_account_id]
        destination = accounts[destination_account_id]
        if source.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Transfer source must be an asset account")
        tag_category_id, tag_amount = _resolve_allocation_tag(
            db,
            allocation_category_id=allocation_category_id,
            source_account_id=source_account_id,
            destination_account_id=destination_account_id,
            amount=amount,
        )
        _validate_budget_period(db, budget_period_id)

        transaction = Transaction(
            tx_type=TransactionType.TRANSFER,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            description=description,
            allocation_category_id=tag_category_id,
            allocation_amount=tag_amount,
        )
        db.add(transaction)
        db.flush()
        db.add_all(
            [
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=source_account_id,
                    role=MovementRole.SOURCE,
                    balance_delta=-amount,
                ),
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=destination_account_id,
                    role=MovementRole.DESTINATION,
                    balance_delta=(
                        amount if destination.kind is AccountKind.ASSET else -amount
                    ),
                ),
            ]
        )
        transaction_id = transaction.id
        db.refresh(transaction, attribute_names=["items", "movements"])
        _record_audit_event(
            db,
            operation="TRANSACTION_CREATED_TRANSFER",
            transaction_id=transaction_id,
            payload={"transaction": _transaction_edit_state(transaction)},
        )
        if _idem_record is not None:
            _idem_record.transaction_id = transaction_id
    return transaction_id



def create_expense(*, idempotency_key: str | None = None,
                   session_factory: sessionmaker[Session] = SessionLocal,
                   **kwargs) -> int:
    payload_hash = _payload_fingerprint("EXPENSE", {
        k: ([vars(i) for i in v] if k in ("items", "payments") else v)
        for k, v in kwargs.items()
    }) if idempotency_key else None
    return _with_idempotency(session_factory, idempotency_key, payload_hash,
                             _create_expense_impl, **kwargs)


def create_income(*, idempotency_key: str | None = None,
                  session_factory: sessionmaker[Session] = SessionLocal,
                  **kwargs) -> int:
    payload_hash = _payload_fingerprint("INCOME", {
        k: ([vars(i) for i in v] if k == "items" else v)
        for k, v in kwargs.items()
    }) if idempotency_key else None
    return _with_idempotency(session_factory, idempotency_key, payload_hash,
                             _create_income_impl, **kwargs)


def create_transfer(*, idempotency_key: str | None = None,
                    session_factory: sessionmaker[Session] = SessionLocal,
                    **kwargs) -> int:
    payload_hash = _payload_fingerprint("TRANSFER", kwargs) if idempotency_key else None
    return _with_idempotency(session_factory, idempotency_key, payload_hash,
                             _create_transfer_impl, **kwargs)


def create_liability_disbursement(
    *,
    tx_date: date,
    budget_period_id: int | None = None,
    liability_account_id: int,
    destination_asset_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    if allocation_category_id is not None:
        raise TransactionValidationError(
            "Liability disbursement cannot carry an allocation tag"
        )
    if amount <= 0:
        raise TransactionValidationError("Disbursement amount must be positive")
    if liability_account_id == destination_asset_account_id:
        raise TransactionValidationError("Liability and destination Asset must be different")

    with session_factory.begin() as db:
        liability = db.get(Account, liability_account_id)
        destination = db.get(Account, destination_asset_account_id)
        if (
            liability is None
            or liability.kind is not AccountKind.LIABILITY
            or not liability.active
        ):
            raise TransactionValidationError("Liability account does not exist or is inactive")
        if (
            destination is None
            or destination.kind is not AccountKind.ASSET
            or not destination.active
        ):
            raise TransactionValidationError("Destination Asset does not exist or is inactive")

        _validate_budget_period(db, budget_period_id)
        transaction = Transaction(
            tx_type=TransactionType.TRANSFER,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            description=description,
        )
        db.add(transaction)
        db.flush()
        db.add_all(
            [
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=liability_account_id,
                    role=MovementRole.DESTINATION,
                    balance_delta=amount,
                ),
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=destination_asset_account_id,
                    role=MovementRole.DESTINATION,
                    balance_delta=amount,
                ),
            ]
        )
        transaction_id = transaction.id
        _record_audit_event(db, operation="LIABILITY_DISBURSEMENT_CREATED", transaction_id=transaction_id)
    return transaction_id


def _create_liability_repayment_impl(
    *,
    tx_date: date,
    budget_period_id: int | None = None,
    asset_account_id: int,
    liability_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    recurring_obligation_id: int | None = None,
    recurring_due_date: date | None = None,
    recurring_settles: bool = False,
    idempotency_key: str | None = None,
    payload_hash: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    if amount <= 0:
        raise TransactionValidationError("Repayment amount must be positive")
    if asset_account_id == liability_account_id:
        raise TransactionValidationError("Asset and Liability accounts must be different")

    with session_factory.begin() as db:
        _idem_record = _idem_begin(
            db, idempotency_key, "LIABILITY_REPAYMENT", payload_hash)
        asset = db.get(Account, asset_account_id)
        liability = db.get(Account, liability_account_id)
        if (
            asset is None
            or asset.kind is not AccountKind.ASSET
            or not asset.active
        ):
            raise TransactionValidationError("Source Asset does not exist or is inactive")
        if (
            liability is None
            or liability.kind is not AccountKind.LIABILITY
            or not liability.active
        ):
            raise TransactionValidationError("Liability account does not exist or is inactive")

        liability_delta = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == liability_account_id
            )
        )
        outstanding = liability.opening_balance + liability_delta
        if amount > outstanding:
            raise TransactionValidationError(
                "Repayment amount cannot exceed current liability outstanding"
            )
        _validate_recurring_link(
            db, recurring_obligation_id=recurring_obligation_id,
            recurring_due_date=recurring_due_date,
            liability_account_id=liability_account_id)
        tag_category_id, tag_amount = _resolve_allocation_tag(
            db,
            allocation_category_id=allocation_category_id,
            source_account_id=asset_account_id,
            destination_account_id=liability_account_id,
            amount=amount,
        )

        _validate_budget_period(db, budget_period_id)
        transaction = Transaction(
            tx_type=TransactionType.TRANSFER,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            description=description,
            allocation_category_id=tag_category_id,
            allocation_amount=tag_amount,
            recurring_obligation_id=recurring_obligation_id,
            recurring_due_date=recurring_due_date,
            recurring_settles=bool(recurring_settles)
            and recurring_obligation_id is not None,
        )
        db.add(transaction)
        db.flush()
        db.add_all(
            [
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=asset_account_id,
                    role=MovementRole.SOURCE,
                    balance_delta=-amount,
                ),
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=liability_account_id,
                    role=MovementRole.SOURCE,
                    balance_delta=-amount,
                ),
            ]
        )
        transaction_id = transaction.id
        _record_audit_event(
            db, operation="LIABILITY_REPAYMENT_CREATED",
            transaction_id=transaction_id,
            payload={"allocation_category_id": tag_category_id,
                     "allocation_amount": tag_amount},
        )
        if _idem_record is not None:
            _idem_record.transaction_id = transaction_id
    return transaction_id


def create_liability_repayment(*, idempotency_key: str | None = None,
                               session_factory: sessionmaker[Session] = SessionLocal,
                               **kwargs) -> int:
    payload_hash = _payload_fingerprint(
        "LIABILITY_REPAYMENT", kwargs) if idempotency_key else None
    return _with_idempotency(session_factory, idempotency_key, payload_hash,
                             _create_liability_repayment_impl, **kwargs)


def create_income_batch(
    *,
    tx_date: date,
    entries: Sequence[IncomeEntryInput],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[int]:
    if not entries:
        raise TransactionValidationError("Add at least one Income row")
    with session_factory.begin() as db:
        _validate_items(
            db,
            [ItemInput(entry.category_id, entry.amount) for entry in entries],
            CategoryType.INCOME,
        )
        if any(entry.amount <= 0 for entry in entries):
            raise TransactionValidationError("Income amounts must be positive")
        accounts = _get_active_accounts(
            db, {entry.destination_account_id for entry in entries}
        )
        if any(accounts[entry.destination_account_id].kind is not AccountKind.ASSET for entry in entries):
            raise TransactionValidationError("Income must be received into an asset account")
        for entry in entries:
            _validate_budget_period(db, entry.budget_period_id)

        transaction_ids = []
        for entry in entries:
            transaction = Transaction(
                tx_type=TransactionType.INCOME,
                tx_date=tx_date,
                budget_period_id=entry.budget_period_id,
                counterparty=entry.counterparty,
            )
            db.add(transaction)
            db.flush()
            _add_items(
                db,
                transaction,
                [ItemInput(entry.category_id, entry.amount)],
            )
            db.add(
                AccountMovement(
                    transaction_id=transaction.id,
                    account_id=entry.destination_account_id,
                    role=MovementRole.DESTINATION,
                    balance_delta=entry.amount,
                )
            )
            transaction_ids.append(transaction.id)
    return transaction_ids


def create_transfer_batch(
    *,
    tx_date: date,
    entries: Sequence[TransferEntryInput],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[int]:
    if not entries:
        raise TransactionValidationError("Add at least one Transfer row")
    with session_factory.begin() as db:
        if any(entry.amount <= 0 for entry in entries):
            raise TransactionValidationError("Transfer amounts must be positive")
        if any(entry.source_account_id == entry.destination_account_id for entry in entries):
            raise TransactionValidationError("Transfer accounts must be different")
        accounts = _get_active_accounts(
            db,
            {
                account_id
                for entry in entries
                for account_id in (entry.source_account_id, entry.destination_account_id)
            },
        )
        if any(accounts[entry.source_account_id].kind is not AccountKind.ASSET for entry in entries):
            raise TransactionValidationError("Transfer source must be an asset account")
        for entry in entries:
            _validate_budget_period(db, entry.budget_period_id)
        tags = [
            _resolve_allocation_tag(
                db,
                allocation_category_id=entry.allocation_category_id,
                source_account_id=entry.source_account_id,
                destination_account_id=entry.destination_account_id,
                amount=entry.amount,
            )
            for entry in entries
        ]

        transaction_ids = []
        for entry, (tag_category_id, tag_amount) in zip(entries, tags):
            transaction = Transaction(
                tx_type=TransactionType.TRANSFER,
                tx_date=tx_date,
                budget_period_id=entry.budget_period_id,
                description=entry.description,
                allocation_category_id=tag_category_id,
                allocation_amount=tag_amount,
            )
            db.add(transaction)
            db.flush()
            destination_delta = (
                entry.amount
                if accounts[entry.destination_account_id].kind is AccountKind.ASSET
                else -entry.amount
            )
            db.add_all(
                [
                    AccountMovement(
                        transaction_id=transaction.id,
                        account_id=entry.source_account_id,
                        role=MovementRole.SOURCE,
                        balance_delta=-entry.amount,
                    ),
                    AccountMovement(
                        transaction_id=transaction.id,
                        account_id=entry.destination_account_id,
                        role=MovementRole.DESTINATION,
                        balance_delta=destination_delta,
                    ),
                ]
            )
            transaction_ids.append(transaction.id)
    return transaction_ids


def _create_balance_correction_impl(
    *,
    tx_date: date,
    budget_period_id: int | None = None,
    account_id: int,
    amount: int,
    reason: str,
    classification: str,
    evidence: str | None = None,
    currency: str | None = None,
    related_transaction_id: int | None = None,
    related_movement_id: int | None = None,
    idempotency_key: str | None = None,
    payload_hash: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    if amount == 0:
        raise TransactionValidationError("Balance correction amount cannot be zero")
    if not reason.strip():
        raise TransactionValidationError("Balance correction reason is required")
    if not classification.strip():
        raise TransactionValidationError("Balance correction classification is required")

    with session_factory.begin() as db:
        _idem_record = _idem_begin(
            db, idempotency_key, "BALANCE_CORRECTION", payload_hash)
        account = db.get(Account, account_id)
        if account is None or not account.active:
            raise TransactionValidationError(
                "Correction target account does not exist or is inactive"
            )
        if currency is not None and (
                str(account.currency or "IDR").upper()
                != currency.upper()):
            # Minor units are currency-specific (USD cents vs
            # whole rupiah): a declared-currency mismatch must
            # never write, or cents would land as rupiah.
            raise TransactionValidationError(
                f"Balance correction currency {currency.upper()} "
                f"does not match account currency "
                f"{str(account.currency or 'IDR').upper()}"
            )

        if related_transaction_id is not None:
            if db.get(Transaction, related_transaction_id) is None:
                raise TransactionValidationError("Related transaction does not exist")
        if related_movement_id is not None:
            movement = db.get(AccountMovement, related_movement_id)
            if movement is None:
                raise TransactionValidationError("Related movement does not exist")
            if (
                related_transaction_id is not None
                and movement.transaction_id != related_transaction_id
            ):
                raise TransactionValidationError(
                    "Related movement does not belong to related transaction"
                )

        movement_total = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == account_id
            )
        )
        before = account.opening_balance + movement_total
        after = before + amount
        if account.kind is AccountKind.LIABILITY and after < 0:
            raise TransactionValidationError(
                "Balance correction cannot create a negative liability"
            )

        _validate_budget_period(db, budget_period_id)
        transaction = Transaction(
            tx_type=TransactionType.BALANCE_CORRECTION,
            tx_date=tx_date,
            budget_period_id=budget_period_id,
            description=reason,
        )
        db.add(transaction)
        db.flush()
        db.add(
            AccountMovement(
                transaction_id=transaction.id,
                account_id=account_id,
                role=MovementRole.CORRECTION,
                balance_delta=amount,
            )
        )
        db.add(
            BalanceCorrection(
                transaction_id=transaction.id,
                account_id=account_id,
                amount=amount,
                reason=reason,
                effective_date=tx_date,
                related_transaction_id=related_transaction_id,
                related_movement_id=related_movement_id,
                classification=classification,
                evidence=evidence,
            )
        )
        transaction_id = transaction.id
        _record_audit_event(
            db,
            operation="BALANCE_CORRECTION_CREATED",
            transaction_id=transaction_id,
            payload={
                "account_id": account_id,
                "amount": amount,
                "effective_date": tx_date.isoformat(),
                "reason": reason,
                "classification": classification,
                "evidence": evidence,
                "related_transaction_id": related_transaction_id,
                "related_movement_id": related_movement_id,
            },
        )
        if _idem_record is not None:
            _idem_record.transaction_id = transaction_id
    return transaction_id


def create_balance_correction(
    *,
    idempotency_key: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
    **kwargs,
) -> int:
    """Balance correction; idempotent when a key is supplied.

    Confirm-only intake drafts pass their confirmation key, so a
    double Confirm (or a retry after a lost response) replays the
    same transaction instead of writing the correction twice.
    """
    payload_hash = _payload_fingerprint(
        "BALANCE_CORRECTION", kwargs) if idempotency_key else None
    return _with_idempotency(
        session_factory, idempotency_key, payload_hash,
        _create_balance_correction_impl, **kwargs)


def create_transaction_batch(
    *,
    operations: Sequence[BatchOperation],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[int]:
    if not operations:
        raise TransactionValidationError("Batch must contain at least one operation")

    with session_factory.begin() as db:
        prepared = []
        for operation in operations:
            _validate_budget_period(
                db, operation.budget_period_id,
                required=operation.operation_type.upper() == "EXPENSE")
            kind = operation.operation_type.upper()
            if (
                operation.allocation_category_id is not None
                and kind not in ("TRANSFER", "LIABILITY_REPAYMENT")
            ):
                raise TransactionValidationError(
                    "Only transfers and liability repayments can "
                    "carry an allocation tag"
                )
            if kind == "EXPENSE":
                if operation.budget_period_id is None:
                    raise TransactionValidationError("Expense batch operation requires a budget period")
                _validate_items(db, operation.items, CategoryType.EXPENSE)
                if db.get(BudgetPeriod, operation.budget_period_id) is None:
                    raise TransactionValidationError("Budget period does not exist")
                if not operation.payments:
                    raise TransactionValidationError("At least one source payment is required")
                if any(payment.amount <= 0 for payment in operation.payments):
                    raise TransactionValidationError("Payment amounts must be positive")
                accounts = _get_active_accounts(db, {payment.account_id for payment in operation.payments})
                item_total = sum(item.amount for item in operation.items)
                payment_total = sum(payment.amount for payment in operation.payments)
                if item_total != payment_total:
                    raise TransactionValidationError("Expense items and payments must balance")
                prepared.append((kind, operation, accounts))
            elif kind == "INCOME":
                if operation.destination_account_id is None or operation.received_amount is None:
                    raise TransactionValidationError("Income batch operation requires destination and amount")
                _validate_items(db, operation.items, CategoryType.INCOME)
                if sum(item.amount for item in operation.items) != operation.received_amount:
                    raise TransactionValidationError("Income items and received amount must balance")
                accounts = _get_active_accounts(db, {operation.destination_account_id})
                if accounts[operation.destination_account_id].kind is not AccountKind.ASSET:
                    raise TransactionValidationError("Income must be received into an asset account")
                prepared.append((kind, operation, accounts))
            elif kind == "TRANSFER":
                if (
                    operation.source_account_id is None
                    or operation.destination_transfer_account_id is None
                    or operation.amount is None
                ):
                    raise TransactionValidationError("Transfer batch operation requires source, destination, and amount")
                if operation.amount <= 0:
                    raise TransactionValidationError("Transfer amount must be positive")
                if operation.source_account_id == operation.destination_transfer_account_id:
                    raise TransactionValidationError("Transfer accounts must be different")
                accounts = _get_active_accounts(
                    db,
                    {operation.source_account_id, operation.destination_transfer_account_id},
                )
                if accounts[operation.source_account_id].kind is not AccountKind.ASSET:
                    raise TransactionValidationError("Transfer source must be an asset account")
                prepared.append((kind, operation, accounts))
            elif kind in ("LIABILITY_REPAYMENT", "LIABILITY_DISBURSEMENT"):
                if operation.amount is None or operation.amount <= 0:
                    raise TransactionValidationError("Liability batch operation amount must be positive")
                if kind == "LIABILITY_REPAYMENT":
                    if operation.asset_account_id is None or operation.liability_account_id is None:
                        raise TransactionValidationError("Liability repayment requires asset and liability")
                    asset = db.get(Account, operation.asset_account_id)
                    liability = db.get(Account, operation.liability_account_id)
                    if asset is None or asset.kind is not AccountKind.ASSET or not asset.active:
                        raise TransactionValidationError("Source Asset does not exist or is inactive")
                    if liability is None or liability.kind is not AccountKind.LIABILITY or not liability.active:
                        raise TransactionValidationError("Liability account does not exist or is inactive")
                    liability_delta = db.scalar(
                        select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                            AccountMovement.account_id == operation.liability_account_id
                        )
                    )
                    outstanding = liability.opening_balance + (liability_delta or 0)
                    if operation.amount > outstanding:
                        raise TransactionValidationError("Repayment amount cannot exceed current liability outstanding")
                elif operation.liability_account_id is None or operation.destination_account_id is None:
                    raise TransactionValidationError("Liability disbursement requires liability and destination asset")
                else:
                    liability = db.get(Account, operation.liability_account_id)
                    destination = db.get(Account, operation.destination_account_id)
                    if liability is None or liability.kind is not AccountKind.LIABILITY or not liability.active:
                        raise TransactionValidationError("Liability account does not exist or is inactive")
                    if destination is None or destination.kind is not AccountKind.ASSET or not destination.active:
                        raise TransactionValidationError("Destination Asset does not exist or is inactive")
                prepared.append((kind, operation, None))
            else:
                raise TransactionValidationError("Unsupported batch operation")

        transaction_ids = []
        for kind, operation, accounts in prepared:
            if kind == "EXPENSE":
                transaction = Transaction(
                    tx_type=TransactionType.EXPENSE,
                    tx_date=operation.tx_date,
                    budget_period_id=operation.budget_period_id,
                    counterparty=operation.counterparty,
                    description=operation.description,
                )
                db.add(transaction)
                db.flush()
                _add_items(db, transaction, operation.items)
                db.add_all([
                    AccountMovement(
                        transaction_id=transaction.id,
                        account_id=payment.account_id,
                        role=MovementRole.SOURCE,
                        balance_delta=-payment.amount
                        if accounts[payment.account_id].kind is AccountKind.ASSET
                        else payment.amount,
                    )
                    for payment in operation.payments
                ])
            elif kind == "INCOME":
                transaction = Transaction(
                    tx_type=TransactionType.INCOME,
                    tx_date=operation.tx_date,
                    budget_period_id=operation.budget_period_id,
                    counterparty=operation.counterparty,
                    description=operation.description,
                )
                db.add(transaction)
                db.flush()
                _add_items(db, transaction, operation.items)
                db.add(AccountMovement(
                    transaction_id=transaction.id,
                    account_id=operation.destination_account_id,
                    role=MovementRole.DESTINATION,
                    balance_delta=operation.received_amount,
                ))
            elif kind == "TRANSFER":
                tag_category_id, tag_amount = _resolve_allocation_tag(
                    db,
                    allocation_category_id=operation.allocation_category_id,
                    source_account_id=operation.source_account_id,
                    destination_account_id=(
                        operation.destination_transfer_account_id
                    ),
                    amount=operation.amount,
                )
                transaction = Transaction(
                    tx_type=TransactionType.TRANSFER,
                    tx_date=operation.tx_date,
                    budget_period_id=operation.budget_period_id,
                    description=operation.description,
                    allocation_category_id=tag_category_id,
                    allocation_amount=tag_amount,
                )
                db.add(transaction)
                db.flush()
                destination = accounts[operation.destination_transfer_account_id]
                db.add_all([
                    AccountMovement(
                        transaction_id=transaction.id,
                        account_id=operation.source_account_id,
                        role=MovementRole.SOURCE,
                        balance_delta=-operation.amount,
                    ),
                    AccountMovement(
                        transaction_id=transaction.id,
                        account_id=operation.destination_transfer_account_id,
                        role=MovementRole.DESTINATION,
                        balance_delta=operation.amount
                        if destination.kind is AccountKind.ASSET
                        else -operation.amount,
                    ),
                ])
            elif kind == "LIABILITY_REPAYMENT":
                tag_category_id, tag_amount = _resolve_allocation_tag(
                    db,
                    allocation_category_id=operation.allocation_category_id,
                    source_account_id=operation.asset_account_id,
                    destination_account_id=operation.liability_account_id,
                    amount=operation.amount,
                )
                transaction = Transaction(
                    tx_type=TransactionType.TRANSFER,
                    tx_date=operation.tx_date,
                    budget_period_id=operation.budget_period_id,
                    description=operation.description,
                    allocation_category_id=tag_category_id,
                    allocation_amount=tag_amount,
                )
                db.add(transaction)
                db.flush()
                db.add_all([
                    AccountMovement(transaction_id=transaction.id, account_id=operation.asset_account_id, role=MovementRole.SOURCE, balance_delta=-operation.amount),
                    AccountMovement(transaction_id=transaction.id, account_id=operation.liability_account_id, role=MovementRole.SOURCE, balance_delta=-operation.amount),
                ])
            else:
                transaction = Transaction(
                    tx_type=TransactionType.TRANSFER,
                    tx_date=operation.tx_date,
                    budget_period_id=operation.budget_period_id,
                    description=operation.description,
                )
                db.add(transaction)
                db.flush()
                db.add_all([
                    AccountMovement(transaction_id=transaction.id, account_id=operation.liability_account_id, role=MovementRole.DESTINATION, balance_delta=operation.amount),
                    AccountMovement(transaction_id=transaction.id, account_id=operation.destination_account_id, role=MovementRole.DESTINATION, balance_delta=operation.amount),
                ])
            _record_audit_event(
                db,
                operation="H03_BATCH_TRANSACTION",
                transaction_id=transaction.id,
            )
            transaction_ids.append(transaction.id)
    return transaction_ids


def _transaction_edit_state(transaction: Transaction) -> dict:
    return {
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


def _transaction_edit_token(transaction: Transaction) -> str:
    encoded = json.dumps(
        _transaction_edit_state(transaction),
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _guard_editable_transaction(
    db: Session,
    transaction_id: int,
    expected_edit_token: str | None = None,
) -> Transaction:
    transaction = db.get(Transaction, transaction_id)
    if transaction is None:
        raise TransactionValidationError("Transaction does not exist")
    if expected_edit_token is None:
        raise TransactionEditConflictError("Expected edit token is required")
    if _transaction_edit_token(transaction) != expected_edit_token:
        raise TransactionEditConflictError(
            "Transaction changed since it was loaded"
        )
    correction = db.scalar(
        select(BalanceCorrection).where(
            BalanceCorrection.transaction_id == transaction_id
        )
    )
    if (
        transaction.tx_type is TransactionType.BALANCE_CORRECTION
        or correction is not None
    ):
        raise TransactionValidationError(
            "Balance corrections and transactions referenced by corrections cannot be edited"
        )
    if getattr(transaction, "reimbursement_claim_id", None) is not None:
        raise TransactionValidationError(
            "Reimbursement transactions are edited via the "
            "reimbursement claim/settlement endpoints")
    referenced_corrections = db.scalar(
        select(func.count())
        .select_from(BalanceCorrection)
        .where(BalanceCorrection.related_transaction_id == transaction_id)
    )
    if referenced_corrections:
        raise TransactionValidationError(
            "This transaction is referenced by a balance correction"
        )
    return transaction


def update_expense_transaction(
    *,
    transaction_id: int,
    tx_date: date,
    budget_period_id: int,
    items: Sequence[ItemInput],
    payments: Sequence[PaymentInput],
    counterparty: str | None = None,
    description: str | None = None,
    expected_edit_token: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        transaction = _guard_editable_transaction(db, transaction_id, expected_edit_token)
        before = _transaction_edit_state(transaction)
        if transaction.tx_type is not TransactionType.EXPENSE:
            raise TransactionValidationError("Transaction is not an Expense")
        _validate_items(db, items, CategoryType.EXPENSE)
        if db.get(BudgetPeriod, budget_period_id) is None:
            raise TransactionValidationError("Budget period does not exist")
        if not payments:
            raise TransactionValidationError("At least one source payment is required")
        if any(payment.amount <= 0 for payment in payments):
            raise TransactionValidationError("Payment amounts must be positive")
        accounts = _get_active_accounts(db, {payment.account_id for payment in payments})
        item_total = sum(item.amount for item in items)
        payment_total = sum(payment.amount for payment in payments)
        if item_total != payment_total:
            raise TransactionValidationError("Expense items and payments must balance")

        transaction.tx_date = tx_date
        transaction.budget_period_id = budget_period_id
        transaction.counterparty = counterparty
        transaction.description = description
        db.execute(delete(TransactionItem).where(TransactionItem.transaction_id == transaction_id))
        db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
        db.flush()
        _add_items(db, transaction, items)
        db.add_all([
            AccountMovement(
                transaction_id=transaction.id,
                account_id=payment.account_id,
                role=MovementRole.SOURCE,
                balance_delta=-payment.amount
                if accounts[payment.account_id].kind is AccountKind.ASSET
                else payment.amount,
            )
            for payment in payments
        ])
        db.flush()
        db.refresh(transaction, attribute_names=["items", "movements"])
        after = _transaction_edit_state(transaction)
        _record_audit_event(
            db,
            operation="TRANSACTION_EDIT",
            transaction_id=transaction_id,
            payload={
                "transaction_type": "EXPENSE",
                "before": before,
                "after": after,
            },
        )
    return transaction_id


def update_income_transaction(
    *,
    transaction_id: int,
    tx_date: date,
    budget_period_id: int | None = None,
    destination_account_id: int,
    received_amount: int,
    items: Sequence[ItemInput],
    counterparty: str | None = None,
    description: str | None = None,
    expected_edit_token: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        transaction = _guard_editable_transaction(db, transaction_id, expected_edit_token)
        before = _transaction_edit_state(transaction)
        if transaction.tx_type is not TransactionType.INCOME:
            raise TransactionValidationError("Transaction is not Income")
        _validate_items(db, items, CategoryType.INCOME)
        if received_amount <= 0:
            raise TransactionValidationError("Received amount must be positive")
        if sum(item.amount for item in items) != received_amount:
            raise TransactionValidationError("Income items and received amount must balance")
        destination = _get_active_accounts(db, {destination_account_id})[destination_account_id]
        if destination.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Income must be received into an asset account")

        _validate_budget_period(db, budget_period_id)
        transaction.tx_date = tx_date
        transaction.budget_period_id = budget_period_id
        transaction.counterparty = counterparty
        transaction.description = description
        db.execute(delete(TransactionItem).where(TransactionItem.transaction_id == transaction_id))
        db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
        db.flush()
        _add_items(db, transaction, items)
        db.add(AccountMovement(
            transaction_id=transaction.id,
            account_id=destination_account_id,
            role=MovementRole.DESTINATION,
            balance_delta=received_amount,
        ))
        db.flush()
        db.refresh(transaction, attribute_names=["items", "movements"])
        after = _transaction_edit_state(transaction)
        _record_audit_event(
            db,
            operation="TRANSACTION_EDIT",
            transaction_id=transaction_id,
            payload={
                "transaction_type": "INCOME",
                "before": before,
                "after": after,
            },
        )
    return transaction_id


def update_transfer_transaction(
    *,
    transaction_id: int,
    tx_date: date,
    budget_period_id: int | None = None,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    expected_edit_token: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        transaction = _guard_editable_transaction(db, transaction_id, expected_edit_token)
        before = _transaction_edit_state(transaction)
        if transaction.tx_type is not TransactionType.TRANSFER:
            raise TransactionValidationError("Transaction is not a Transfer")
        if amount <= 0:
            raise TransactionValidationError("Transfer amount must be positive")
        if source_account_id == destination_account_id:
            raise TransactionValidationError("Transfer accounts must be different")
        accounts = _get_active_accounts(db, {source_account_id, destination_account_id})
        source = accounts[source_account_id]
        destination = accounts[destination_account_id]
        if source.kind is not AccountKind.ASSET:
            raise TransactionValidationError("Transfer source must be an asset account")
        tag_category_id, tag_amount = _resolve_allocation_tag(
            db,
            allocation_category_id=allocation_category_id,
            source_account_id=source_account_id,
            destination_account_id=destination_account_id,
            amount=amount,
        )

        _validate_budget_period(db, budget_period_id)
        transaction.tx_date = tx_date
        transaction.budget_period_id = budget_period_id
        transaction.description = description
        transaction.allocation_category_id = tag_category_id
        transaction.allocation_amount = tag_amount
        db.execute(delete(TransactionItem).where(TransactionItem.transaction_id == transaction_id))
        db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
        db.flush()
        db.add_all([
            AccountMovement(
                transaction_id=transaction.id,
                account_id=source_account_id,
                role=MovementRole.SOURCE,
                balance_delta=-amount,
            ),
            AccountMovement(
                transaction_id=transaction.id,
                account_id=destination_account_id,
                role=MovementRole.DESTINATION,
                balance_delta=amount
                if destination.kind is AccountKind.ASSET
                else -amount,
            ),
        ])
        db.flush()
        db.refresh(transaction, attribute_names=["movements"])
        after = _transaction_edit_state(transaction)
        _record_audit_event(
            db,
            operation="TRANSACTION_EDIT",
            transaction_id=transaction_id,
            payload={
                "transaction_type": "TRANSFER",
                "before": before,
                "after": after,
            },
        )
    return transaction_id


def update_liability_repayment_transaction(
    *,
    transaction_id: int,
    tx_date: date,
    budget_period_id: int | None = None,
    asset_account_id: int,
    liability_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    expected_edit_token: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        transaction = _guard_editable_transaction(db, transaction_id, expected_edit_token)
        if transaction.tx_type is not TransactionType.TRANSFER:
            raise TransactionValidationError("Transaction is not a liability operation")
        if amount <= 0:
            raise TransactionValidationError("Repayment amount must be positive")
        if asset_account_id == liability_account_id:
            raise TransactionValidationError("Asset and Liability accounts must be different")
        asset = db.get(Account, asset_account_id)
        liability = db.get(Account, liability_account_id)
        if asset is None or asset.kind is not AccountKind.ASSET or not asset.active:
            raise TransactionValidationError("Source Asset does not exist or is inactive")
        if liability is None or liability.kind is not AccountKind.LIABILITY or not liability.active:
            raise TransactionValidationError("Liability account does not exist or is inactive")

        liability_delta = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == liability_account_id,
                AccountMovement.transaction_id != transaction_id,
            )
        )
        outstanding = liability.opening_balance + (liability_delta or 0)
        if amount > outstanding:
            raise TransactionValidationError(
                "Repayment amount cannot exceed current liability outstanding"
            )
        tag_category_id, tag_amount = _resolve_allocation_tag(
            db,
            allocation_category_id=allocation_category_id,
            source_account_id=asset_account_id,
            destination_account_id=liability_account_id,
            amount=amount,
        )

        _validate_budget_period(db, budget_period_id)
        transaction.tx_date = tx_date
        transaction.budget_period_id = budget_period_id
        transaction.description = description
        transaction.allocation_category_id = tag_category_id
        transaction.allocation_amount = tag_amount
        db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
        db.flush()
        db.add_all([
            AccountMovement(
                transaction_id=transaction.id,
                account_id=asset_account_id,
                role=MovementRole.SOURCE,
                balance_delta=-amount,
            ),
            AccountMovement(
                transaction_id=transaction.id,
                account_id=liability_account_id,
                role=MovementRole.SOURCE,
                balance_delta=-amount,
            ),
        ])
        _record_audit_event(db, operation="TRANSACTION_EDIT", transaction_id=transaction_id)
    return transaction_id


def update_liability_disbursement_transaction(
    *,
    transaction_id: int,
    tx_date: date,
    budget_period_id: int | None = None,
    liability_account_id: int,
    destination_asset_account_id: int,
    amount: int,
    description: str | None = None,
    allocation_category_id: int | None = None,
    expected_edit_token: str | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        transaction = _guard_editable_transaction(db, transaction_id, expected_edit_token)
        if transaction.tx_type is not TransactionType.TRANSFER:
            raise TransactionValidationError("Transaction is not a liability operation")
        if amount <= 0:
            raise TransactionValidationError("Disbursement amount must be positive")
        if liability_account_id == destination_asset_account_id:
            raise TransactionValidationError("Liability and destination Asset must be different")
        liability = db.get(Account, liability_account_id)
        destination = db.get(Account, destination_asset_account_id)
        if liability is None or liability.kind is not AccountKind.LIABILITY or not liability.active:
            raise TransactionValidationError("Liability account does not exist or is inactive")
        if destination is None or destination.kind is not AccountKind.ASSET or not destination.active:
            raise TransactionValidationError("Destination Asset does not exist or is inactive")
        if allocation_category_id is not None:
            raise TransactionValidationError(
                "Liability disbursement cannot carry an allocation tag"
            )

        _validate_budget_period(db, budget_period_id)
        transaction.tx_date = tx_date
        transaction.budget_period_id = budget_period_id
        transaction.description = description
        transaction.allocation_category_id = None
        transaction.allocation_amount = None
        db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
        db.flush()
        db.add_all([
            AccountMovement(
                transaction_id=transaction.id,
                account_id=liability_account_id,
                role=MovementRole.DESTINATION,
                balance_delta=amount,
            ),
            AccountMovement(
                transaction_id=transaction.id,
                account_id=destination_asset_account_id,
                role=MovementRole.DESTINATION,
                balance_delta=amount,
            ),
        ])
        _record_audit_event(db, operation="TRANSACTION_EDIT", transaction_id=transaction_id)
    return transaction_id


def _linked_corrections(
    db: Session,
    transaction_id: int,
) -> list[BalanceCorrection]:
    own = db.scalars(
        select(BalanceCorrection).where(
            BalanceCorrection.transaction_id == transaction_id
        )
    ).all()
    referenced = db.scalars(
        select(BalanceCorrection).where(
            BalanceCorrection.related_transaction_id == transaction_id
        )
    ).all()
    by_id = {correction.id: correction for correction in [*own, *referenced]}
    return list(by_id.values())


def get_transaction_delete_preview(
    transaction_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> TransactionDeletePreview:
    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        if transaction is None:
            raise TransactionValidationError("Transaction does not exist")
        corrections = _linked_corrections(db, transaction_id)
        if len(corrections) > 1:
            raise TransactionDeleteConflictError(
                "Multiple balance corrections are linked to this transaction"
            )
        if not corrections:
            return TransactionDeletePreview(
                transaction_id=transaction_id,
                mode=TransactionDeleteMode.NORMAL.value,
                has_balance_correction=False,
                allowed_modes=(TransactionDeleteMode.NORMAL.value,),
            )

        correction = corrections[0]
        account = db.get(Account, correction.account_id)
        return TransactionDeletePreview(
            transaction_id=transaction_id,
            mode="LINKED",
            has_balance_correction=True,
            correction_id=correction.id,
            correction_transaction_id=correction.transaction_id,
            referenced_transaction_id=correction.related_transaction_id,
            related_movement_id=correction.related_movement_id,
            affected_account_id=correction.account_id,
            affected_account_name=account.name if account else None,
            correction_amount=correction.amount,
            allowed_modes=(
                TransactionDeleteMode.CORRECTION_ONLY.value,
                TransactionDeleteMode.BOTH.value,
            ),
        )


def _account_balance(db: Session, account_id: int) -> int:
    account = db.get(Account, account_id)
    if account is None:
        raise TransactionValidationError("Affected account does not exist")
    movement_total = db.scalar(
        select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
            AccountMovement.account_id == account_id
        )
    ) or 0
    return account.opening_balance + movement_total


def _reconcile_affected_accounts(
    db: Session,
    account_ids: set[int],
) -> dict[int, int]:
    balances = {}
    for account_id in account_ids:
        account = db.get(Account, account_id)
        if account is None:
            raise TransactionValidationError("Affected account does not exist")
        balance = _account_balance(db, account_id)
        if account.kind is AccountKind.LIABILITY and balance < 0:
            raise TransactionValidationError(
                "Deletion would create a negative liability balance"
            )
        balances[account_id] = balance
    return balances


def _detach_and_audit_delete(
    db: Session,
    *,
    mode: TransactionDeleteMode,
    payload: dict,
) -> None:
    transaction_ids = {
        value
        for value in (
            payload.get("transaction_id"),
            payload.get("correction_transaction_id"),
            payload.get("referenced_transaction_id"),
        )
        if isinstance(value, int)
    }
    if transaction_ids:
        db.execute(
            update(AuditEvent)
            .where(AuditEvent.related_transaction_id.in_(transaction_ids))
            .values(related_transaction_id=None)
        )
    db.add(
        AuditEvent(
            operation="TRANSACTION_DELETE",
            source="WEB",
            actor=audit_actor(),
            correlation_id=audit_correlation_id(),
            entity_type="Transaction",
            entity_id=payload.get("transaction_id"),
            reason=f"deletion_mode={mode.value}",
            payload=json.dumps(payload, sort_keys=True),
        )
    )


def delete_transaction(
    transaction_id: int,
    *,
    mode: TransactionDeleteMode = TransactionDeleteMode.NORMAL,
    expected_correction_id: int | None = None,
    expected_referenced_transaction_id: int | None = None,
    expected_related_movement_id: int | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> bool:
    if not isinstance(mode, TransactionDeleteMode):
        try:
            mode = TransactionDeleteMode(mode)
        except ValueError as exc:
            raise TransactionValidationError("Invalid transaction deletion mode") from exc

    with session_factory.begin() as db:
        transaction = db.get(Transaction, transaction_id)
        if transaction is None:
            return False

        own_corrections = db.scalars(
            select(BalanceCorrection).where(
                BalanceCorrection.transaction_id == transaction_id
            )
        ).all()
        referenced_corrections = db.scalars(
            select(BalanceCorrection).where(
                BalanceCorrection.related_transaction_id == transaction_id
            )
        ).all()
        linked = list({item.id: item for item in [*own_corrections, *referenced_corrections]}.values())
        if len(linked) > 1:
            raise TransactionDeleteConflictError(
                "Multiple balance corrections are linked to this transaction"
            )
        correction = linked[0] if linked else None

        if mode is TransactionDeleteMode.NORMAL:
            if getattr(transaction, "reimbursement_claim_id", None) \
                    is not None:
                raise TransactionDeleteConflictError(
                    "Reimbursement transactions are deleted via the "
                    "reimbursement settlement endpoint (both legs "
                    "reverse atomically)")
            if correction is not None:
                raise TransactionDeleteConflictError(
                    "Transaction is linked to a balance correction"
                )
            affected_account_ids = {
                movement.account_id
                for movement in db.scalars(
                    select(AccountMovement).where(
                        AccountMovement.transaction_id == transaction_id
                    )
                )
            }
            db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.transaction_id == transaction_id))
            db.execute(delete(TransactionItem).where(TransactionItem.transaction_id == transaction_id))
            db.execute(delete(AccountMovement).where(AccountMovement.transaction_id == transaction_id))
            db.execute(
                update(AuditEvent)
                .where(AuditEvent.related_transaction_id == transaction_id)
                .values(related_transaction_id=None)
            )
            db.delete(transaction)
            db.flush()
            _reconcile_affected_accounts(db, affected_account_ids)
            _detach_and_audit_delete(
                db,
                mode=mode,
                payload={"transaction_id": transaction_id},
            )
            return True

        if mode is TransactionDeleteMode.REFERENCED_ONLY:
            raise TransactionValidationError(
                "Deleting a referenced transaction only is not supported"
            )

        if correction is None:
            raise TransactionDeleteConflictError(
                "No balance correction is linked to this transaction"
            )

        if (
            expected_correction_id is not None
            and expected_correction_id != correction.id
        ):
            raise TransactionDeleteConflictError(
                "Balance correction dependency changed"
            )
        if (
            expected_referenced_transaction_id is not None
            and expected_referenced_transaction_id != correction.related_transaction_id
        ):
            raise TransactionDeleteConflictError(
                "Referenced transaction changed"
            )
        if (
            expected_related_movement_id is not None
            and expected_related_movement_id != correction.related_movement_id
        ):
            raise TransactionDeleteConflictError(
                "Referenced movement changed"
            )

        correction_transaction = db.get(Transaction, correction.transaction_id)
        if correction_transaction is None:
            raise TransactionDeleteConflictError(
                "Correction transaction is missing"
            )

        if mode is TransactionDeleteMode.CORRECTION_ONLY:
            affected_account_ids = {correction.account_id}
            db.execute(delete(BalanceCorrection).where(BalanceCorrection.id == correction.id))
            db.execute(
                delete(AccountMovement).where(
                    AccountMovement.transaction_id == correction.transaction_id
                )
            )
            db.execute(
                delete(TransactionItem).where(
                    TransactionItem.transaction_id == correction.transaction_id
                )
            )
            db.execute(
                update(AuditEvent)
                .where(
                    AuditEvent.related_transaction_id.in_(
                        [correction.transaction_id, correction.related_transaction_id]
                    )
                )
                .values(related_transaction_id=None)
            )
            db.delete(correction_transaction)
            db.flush()
            _reconcile_affected_accounts(db, affected_account_ids)
            _detach_and_audit_delete(
                db,
                mode=mode,
                payload={
                    "transaction_id": transaction_id,
                    "correction_id": correction.id,
                    "correction_transaction_id": correction.transaction_id,
                    "referenced_transaction_id": correction.related_transaction_id,
                    "related_movement_id": correction.related_movement_id,
                    "affected_account_id": correction.account_id,
                    "correction_amount": correction.amount,
                },
            )
            return True

        if mode is TransactionDeleteMode.BOTH:
            referenced_transaction_id = correction.related_transaction_id
            referenced_movement_id = correction.related_movement_id
            if referenced_transaction_id is None:
                raise TransactionDeleteConflictError(
                    "Correction has no referenced transaction"
                )
            referenced_transaction = db.get(Transaction, referenced_transaction_id)
            if referenced_transaction is None:
                raise TransactionDeleteConflictError(
                    "Referenced transaction is missing"
                )
            referenced_movement = (
                db.get(AccountMovement, referenced_movement_id)
                if referenced_movement_id is not None
                else None
            )
            if referenced_movement is None:
                raise TransactionDeleteConflictError(
                    "Referenced movement is missing"
                )
            if referenced_movement.transaction_id != referenced_transaction_id:
                raise TransactionDeleteConflictError(
                    "Referenced movement does not belong to referenced transaction"
                )

            affected_account_ids = {correction.account_id}
            affected_account_ids.update(
                movement.account_id
                for movement in db.scalars(
                    select(AccountMovement).where(
                        AccountMovement.transaction_id.in_(
                            [correction.transaction_id,
                             referenced_transaction_id]
                        )
                    )
                )
            )

            db.execute(delete(BalanceCorrection).where(BalanceCorrection.id == correction.id))
            db.execute(
                delete(AccountMovement).where(
                    AccountMovement.transaction_id == correction.transaction_id
                )
            )
            db.execute(
                delete(TransactionItem).where(
                    TransactionItem.transaction_id == correction.transaction_id
                )
            )
            db.execute(
                delete(AccountMovement).where(
                    AccountMovement.transaction_id == referenced_transaction_id
                )
            )
            db.execute(
                delete(TransactionItem).where(
                    TransactionItem.transaction_id == referenced_transaction_id
                )
            )
            db.execute(
                update(AuditEvent)
                .where(
                    AuditEvent.related_transaction_id.in_(
                        [correction.transaction_id, referenced_transaction_id]
                    )
                )
                .values(related_transaction_id=None)
            )
            db.delete(correction_transaction)
            db.delete(referenced_transaction)
            db.flush()
            _reconcile_affected_accounts(db, affected_account_ids)
            _detach_and_audit_delete(
                db,
                mode=mode,
                payload={
                    "transaction_id": transaction_id,
                    "correction_id": correction.id,
                    "correction_transaction_id": correction.transaction_id,
                    "referenced_transaction_id": referenced_transaction_id,
                    "related_movement_id": referenced_movement_id,
                    "affected_account_id": correction.account_id,
                    "correction_amount": correction.amount,
                },
            )
            return True

        raise TransactionValidationError("Invalid transaction deletion mode")