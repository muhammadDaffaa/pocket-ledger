from datetime import date
import os
import json
from calendar import monthrange
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from dotenv import dotenv_values
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.models.domain import (
    Account,
    AccountKind,
    Category,
    CategoryType,
    ExpenseClassification,
    Transaction,
)
from app.services.catalog import (
    count_transactions,
    list_accounts,
    list_categories,
    list_transactions,
)
from app.services.settings import (
    create_account,
    create_category,
    delete_account,
    delete_category,
    update_account_settings,
    update_category_active,
)
from app.api.schemas import (
    BalanceCorrectionPayload,
    ItemPayload,
    PaymentPayload,
    TransactionDeletePayload,
    ExpensePayload,
    IncomePayload,
    TransferPayload,
    LiabilityDisbursementPayload,
    LiabilityRepaymentPayload,
)
from app.models.domain import TransactionType
from app.services.transactions import (
    BatchOperation,
    ItemInput,
    PaymentInput,
    IdempotencyConflictError,
    TransactionValidationError,
    create_expense,
    create_income,
    create_transfer,
    create_balance_correction,
    create_liability_disbursement,
    create_liability_repayment,
    delete_transaction,
    get_transaction_delete_preview,
    TransactionDeleteMode,
    TransactionDeleteConflictError,
    update_expense_transaction,
    update_income_transaction,
    update_transfer_transaction,
    update_liability_repayment_transaction,
    update_liability_disbursement_transaction,
    create_transaction_batch,
    TransactionEditConflictError,
)
from app.services.catalog import list_budget_periods
from app.services.planning import get_budget_health, list_savings_goals
from app.services.kpis import (
    get_financial_position,
    get_pay_cycle_trend,
    get_expense_funding_analytics,
)
from app.services.functional import (
    FunctionalValidationError,
    create_asset_valuation,
    get_emergency_fund_coverage,
    get_expense_classification_summary,
    list_asset_valuations,
    list_audit_events,
    record_audit_event,
    set_category_expense_classification,
)

router = APIRouter(prefix="/api/v1", tags=["Health"])


@router.get("/health")
def api_v1_health() -> dict[str, str]:
    return {"status": "ok"}


class AccountCreateRequest(BaseModel):
    name: str
    kind: AccountKind
    subtype: str
    opening_balance: int
    opening_date: date
    is_reserved: bool = False
    is_emergency_eligible: bool = False
    description: str | None = None
    credit_limit: int | None = None


class AccountResponse(BaseModel):
    id: int
    name: str
    kind: str
    subtype: str
    is_reserved: bool
    opening_balance: int
    opening_date: date
    active: bool
    is_emergency_eligible: bool
    currency: str = "IDR"
    description: str | None = None
    credit_limit: int | None = None
    suggested_allocation_category_id: int | None = None
    suggested_allocation_category_ids: list[int] = []


class ActiveStateRequest(BaseModel):
    active: bool


class EmergencyEligibilityRequest(BaseModel):
    is_emergency_eligible: bool


class ExpenseClassificationRequest(BaseModel):
    classification: ExpenseClassification


class AssetValuationRequest(BaseModel):
    account_id: int
    value: int
    valuation_date: date
    source_type: str
    note: str | None = None


def _with_expense_parent_ids(
    items: list[ItemPayload],
    session_factory: sessionmaker[Session],
) -> list[ItemInput]:
    with session_factory() as db:
        resolved = []
        for item in items:
            category = db.get(Category, item.category_id)
            parent_id = category.parent_category_id if category is not None else None
            resolved.append(
                ItemInput(
                    category_id=item.category_id,
                    amount=item.amount,
                    description=item.description,
                    parent_category_id=parent_id,
                )
            )
        return resolved


def _edit_response(
    transaction_id: int,
    session_factory: sessionmaker[Session],
) -> dict:
    rows = list_transactions(limit=500, session_factory=session_factory)
    row = next((item for item in rows if item["id"] == transaction_id), None)
    return {
        "id": transaction_id,
        "edit_token": row["edit_token"] if row is not None else None,
    }


class CategoryCreateRequest(BaseModel):
    name: str
    tx_type: CategoryType
    parent_category_id: int | None = None


class CategoryResponse(BaseModel):
    id: int
    name: str
    tx_type: str
    active: bool
    parent_category_id: int | None
    expense_classification: str
    suggested_accounts: list[dict] = []
    linked_accounts: list[dict] = []


class CategoryLinkRequest(BaseModel):
    account_id: int


class TransactionEditPayload(BaseModel):
    expected_edit_token: str | None = None
    mode: Literal[
        "EXPENSE",
        "INCOME",
        "TRANSFER",
        "LIABILITY_REPAYMENT",
        "LIABILITY_DISBURSEMENT",
    ] | None = None
    tx_date: date
    budget_period_id: int | None = None
    items: list[ItemPayload] | None = None
    payments: list[PaymentPayload] | None = None
    counterparty: str | None = None
    description: str | None = None
    received_amount: int | None = None
    destination_account_id: int | None = None
    source_account_id: int | None = None
    destination_transfer_account_id: int | None = None
    amount: int | None = None
    asset_account_id: int | None = None
    liability_account_id: int | None = None
    allocation_category_id: int | None = None
    destination_asset_account_id: int | None = None


class TransactionActivityEvent(BaseModel):
    id: int
    event_type: str
    occurred_at: str
    title: str
    summary: str
    reason: str | None = None
    changed_fields: list[dict]
    before: dict | None = None
    after: dict | None = None
    related_transaction_id: int | None = None
    related_movement_id: int | None = None
    affected_account_id: int | None = None
    affected_account_name: str | None = None
    amount: int | None = None


class BatchOperationPayload(BaseModel):
    operation_type: Literal[
        "EXPENSE",
        "INCOME",
        "TRANSFER",
        "LIABILITY_REPAYMENT",
        "LIABILITY_DISBURSEMENT",
    ]
    tx_date: date
    budget_period_id: int | None = None
    items: list[ItemPayload] | None = None
    payments: list[PaymentPayload] | None = None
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


class TransactionBatchPayload(BaseModel):
    operations: list[BatchOperationPayload]


@router.get("/accounts", tags=["Accounts"], response_model=list[AccountResponse])
def api_v1_accounts(
    kind: AccountKind | None = None,
    active: bool | None = Query(default=None),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    include_inactive = active is None or active is False
    rows = list_accounts(
        include_inactive=include_inactive,
        kind=kind,
        include_balance=True,
        session_factory=session_factory,
    )
    if active is True:
        rows = [row for row in rows if row["active"]]
    return rows


@router.get("/accounts/{account_id}", tags=["Accounts"], response_model=AccountResponse)
def api_v1_account(
    account_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    rows = list_accounts(
        include_inactive=True,
        include_balance=True,
        session_factory=session_factory,
    )
    row = next((item for item in rows if item["id"] == account_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Account does not exist")
    return row


@router.post("/accounts", tags=["Accounts"], status_code=201)
def api_v1_create_account(
    payload: AccountCreateRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    account_id = create_account(
        name=payload.name,
        kind=payload.kind,
        subtype=payload.subtype,
        opening_balance=payload.opening_balance,
        opening_date=payload.opening_date,
        is_reserved=payload.is_reserved,
        is_emergency_eligible=payload.is_emergency_eligible,
        description=payload.description,
        credit_limit=payload.credit_limit,
        session_factory=session_factory,
    )
    return {"id": account_id}


@router.patch("/accounts/{account_id}/active", tags=["Accounts"], status_code=200)
def api_v1_account_active(
    account_id: int,
    payload: ActiveStateRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    update_account_settings(
        account_id,
        active=payload.active,
        session_factory=session_factory,
    )
    return {"id": account_id, "active": payload.active}


@router.patch("/accounts/{account_id}/emergency-eligible", tags=["Accounts"], status_code=200)
def api_v1_account_emergency_eligible(
    account_id: int,
    payload: EmergencyEligibilityRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    update_account_settings(
        account_id,
        is_emergency_eligible=payload.is_emergency_eligible,
        session_factory=session_factory,
    )
    return {
        "id": account_id,
        "is_emergency_eligible": payload.is_emergency_eligible,
    }


@router.delete("/accounts/{account_id}", tags=["Accounts"], status_code=204)
def api_v1_delete_account(
    account_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> None:
    delete_account(account_id, session_factory=session_factory)


@router.get("/categories", tags=["Categories"], response_model=list[CategoryResponse])
def api_v1_categories(
    tx_type: CategoryType | None = None,
    active: bool | None = Query(default=None),
    parent_category_id: int | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    include_inactive = active is None or active is False
    rows = list_categories(
        tx_type=tx_type,
        include_inactive=include_inactive,
        parent_category_id=parent_category_id,
        session_factory=session_factory,
    )
    if active is True:
        rows = [row for row in rows if row["active"]]
    return rows


@router.get("/categories/{category_id}", tags=["Categories"], response_model=CategoryResponse)
def api_v1_category(
    category_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    rows = list_categories(
        include_inactive=True,
        session_factory=session_factory,
    )
    row = next((item for item in rows if item["id"] == category_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Category does not exist")
    return row


@router.post("/categories", tags=["Categories"], status_code=201)
def api_v1_create_category(
    payload: CategoryCreateRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    category_id = create_category(
        name=payload.name,
        tx_type=payload.tx_type,
        parent_category_id=payload.parent_category_id,
        session_factory=session_factory,
    )
    return {"id": category_id}


@router.post(
    "/categories/{category_id}/account-links",
    tags=["Categories"],
    status_code=201,
)
def api_v1_link_category_account(
    category_id: int,
    payload: CategoryLinkRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    from app.services.allocation import link_category_account

    link_id = link_category_account(
        category_id, payload.account_id, session_factory=session_factory
    )
    return {"id": link_id, "category_id": category_id,
            "account_id": payload.account_id}


@router.delete(
    "/categories/{category_id}/account-links/{account_id}",
    tags=["Categories"],
    status_code=200,
)
def api_v1_unlink_category_account(
    category_id: int,
    account_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    from app.services.allocation import unlink_category_account

    if not unlink_category_account(
        category_id, account_id, session_factory=session_factory
    ):
        raise HTTPException(
            status_code=404,
            detail="That account has no default suggestion for this category",
        )
    return {"unlinked": True, "category_id": category_id,
            "account_id": account_id}


@router.patch("/categories/{category_id}/active", tags=["Categories"], status_code=200)
def api_v1_category_active(
    category_id: int,
    payload: ActiveStateRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    update_category_active(
        category_id,
        active=payload.active,
        session_factory=session_factory,
    )
    return {"id": category_id, "active": payload.active}


@router.patch("/categories/{category_id}/expense-classification", tags=["Categories"], status_code=200)
def api_v1_category_expense_classification(
    category_id: int,
    payload: ExpenseClassificationRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    set_category_expense_classification(
        category_id,
        payload.classification,
        session_factory=session_factory,
    )
    return {
        "id": category_id,
        "expense_classification": payload.classification.value,
    }


@router.delete("/categories/{category_id}", tags=["Categories"], status_code=204)
def api_v1_delete_category(
    category_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> None:
    delete_category(category_id, session_factory=session_factory)


@router.get("/transactions", tags=["Transactions"])
def api_v1_transactions(
    start_date: date | None = None,
    end_date: date | None = None,
    tx_type: TransactionType | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_transactions(
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        limit=limit,
        offset=offset,
        session_factory=session_factory,
    )


@router.get("/transactions/history", tags=["Transactions"])
def api_v1_transaction_history(
    start_date: date | None = None,
    end_date: date | None = None,
    tx_type: TransactionType | None = None,
    search: str | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    classification: ExpenseClassification | None = None,
    date_sort: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=5, le=50),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    total = count_transactions(
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        search=search,
        account_id=account_id,
        category_id=category_id,
        classification=classification.value if classification is not None else None,
        session_factory=session_factory,
    )
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(page, pages)
    items = list_transactions(
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        search=search,
        account_id=account_id,
        category_id=category_id,
        classification=classification.value if classification is not None else None,
        date_sort=date_sort,
        limit=page_size,
        offset=(page - 1) * page_size,
        session_factory=session_factory,
    )
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


@router.get("/transactions/{transaction_id}", tags=["Transactions"])
def api_v1_transaction(
    transaction_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    rows = list_transactions(
        limit=500,
        session_factory=session_factory,
    )
    row = next((item for item in rows if item["id"] == transaction_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Transaction does not exist")
    return row


@router.get("/transactions/{transaction_id}/activity", tags=["Audit"])
def api_v1_transaction_activity(
    transaction_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[TransactionActivityEvent]:
    rows = list_audit_events(
        related_transaction_id=transaction_id,
        limit=limit,
        session_factory=session_factory,
    )
    if not rows:
        with session_factory() as db:
            transaction_exists = db.get(Transaction, transaction_id)
            if transaction_exists is None:
                raise HTTPException(status_code=404, detail="Transaction does not exist")

    activities: list[TransactionActivityEvent] = []
    for row in rows:
        payload = json.loads(row["payload"]) if row["payload"] else {}
        operation = row["operation"]
        changed_fields: list[dict] = []
        before = payload.get("before")
        after = payload.get("after")
        if isinstance(before, dict) and isinstance(after, dict):
            for key in ("tx_date", "counterparty", "description", "budget_period_id"):
                if before.get(key) != after.get(key):
                    changed_fields.append({"field": key, "before": before.get(key), "after": after.get(key)})
            if before.get("movements") != after.get("movements"):
                changed_fields.append({
                    "field": "account_movements",
                    "before": before.get("movements"),
                    "after": after.get("movements"),
                })
            if before.get("items") != after.get("items"):
                changed_fields.append({
                    "field": "items",
                    "before": before.get("items"),
                    "after": after.get("items"),
                })

        if operation.startswith("TRANSACTION_CREATED"):
            event_type = "TRANSACTION_CREATED"
            title = "Transaction created"
            summary = "Transaction was recorded."
        elif operation == "TRANSACTION_EDIT":
            event_type = "TRANSACTION_EDITED"
            title = "Transaction edited"
            summary = "Transaction details or movements were updated."
        elif operation == "TRANSACTION_DELETE":
            mode = str(row["reason"] or "").replace("deletion_mode=", "")
            event_type = "TRANSACTION_AND_CORRECTION_DELETED" if mode == "BOTH" else (
                "CORRECTION_REMOVED" if mode == "CORRECTION_ONLY" else "TRANSACTION_DELETED"
            )
            title = "Transaction deleted" if mode == "NORMAL" else "Balance activity removed"
            summary = "Correction-only deletion preserved the original transaction." if mode == "CORRECTION_ONLY" else (
                "The transaction and linked correction were deleted." if mode == "BOTH" else "Transaction was deleted."
            )
        elif operation == "BALANCE_CORRECTION_CREATED":
            event_type = "BALANCE_ADJUSTMENT_RECORDED"
            title = "Balance adjustment recorded"
            summary = "A balance adjustment was recorded."
        else:
            event_type = operation
            title = operation.replace("_", " ").title()
            summary = "Activity recorded."

        affected_account_id = payload.get("affected_account_id") or payload.get("account_id")
        affected_account_name = None
        if affected_account_id is not None:
            with session_factory() as db:
                account = db.get(Account, affected_account_id)
                affected_account_name = account.name if account is not None else None

        activities.append(TransactionActivityEvent(
            id=row["id"],
            event_type=event_type,
            occurred_at=row["created_at"].isoformat(),
            title=title,
            summary=summary,
            reason=payload.get("reason") or row["reason"],
            changed_fields=changed_fields,
            before=before,
            after=after,
            related_transaction_id=payload.get("referenced_transaction_id") or row["related_transaction_id"],
            related_movement_id=payload.get("related_movement_id"),
            affected_account_id=affected_account_id,
            affected_account_name=affected_account_name,
            amount=payload.get("correction_amount") if "correction_amount" in payload else payload.get("amount"),
        ))
    return activities


@router.get("/transactions/{transaction_id}/delete-preview", tags=["Transactions"])
def api_v1_transaction_delete_preview(
    transaction_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    try:
        preview = get_transaction_delete_preview(
            transaction_id,
            session_factory=session_factory,
        )
    except TransactionValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return preview.to_dict()


@router.delete("/transactions/{transaction_id}", tags=["Transactions"])
def api_v1_delete_transaction(
    transaction_id: int,
    payload: TransactionDeletePayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    try:
        mode = TransactionDeleteMode(payload.mode)
        deleted = delete_transaction(
            transaction_id,
            mode=mode,
            expected_correction_id=payload.expected_correction_id,
            expected_referenced_transaction_id=payload.expected_referenced_transaction_id,
            expected_related_movement_id=payload.expected_related_movement_id,
            session_factory=session_factory,
        )
    except TransactionDeleteConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "DELETE_CONFLICT", "message": str(exc)},
        ) from exc
    except TransactionValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "DELETE_VALIDATION_ERROR", "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_DELETE_MODE", "message": str(exc)},
        ) from exc
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "TRANSACTION_NOT_FOUND",
                "message": "Transaction not found",
            },
        )
    return {"deleted": True, "mode": payload.mode}


@router.put("/transactions/{transaction_id}", tags=["Transactions"])
@router.patch("/transactions/{transaction_id}", tags=["Transactions"])
def api_v1_edit_transaction(
    transaction_id: int,
    payload: TransactionEditPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    rows = list_transactions(limit=500, session_factory=session_factory)
    existing = next((item for item in rows if item["id"] == transaction_id), None)
    if existing is None:
        raise HTTPException(status_code=404, detail="Transaction does not exist")

    mode = payload.mode or existing["tx_type"]
    if payload.allocation_category_id is not None and mode not in (
        "TRANSFER", "LIABILITY_REPAYMENT"
    ):
        raise HTTPException(
            status_code=422,
            detail="Only transfers and liability repayments can "
                   "carry an allocation tag",
        )
    if mode == "EXPENSE":
        if payload.budget_period_id is None or payload.items is None or payload.payments is None:
            raise HTTPException(status_code=422, detail="Expense edit requires budget_period_id, items, and payments")
        result = update_expense_transaction(
            transaction_id=transaction_id,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            items=_with_expense_parent_ids(payload.items, session_factory),
            payments=[PaymentInput(**payment.model_dump()) for payment in payload.payments],
            counterparty=payload.counterparty,
            description=payload.description,
            expected_edit_token=payload.expected_edit_token,
            session_factory=session_factory,
        )
        return _edit_response(result, session_factory)
    if mode == "INCOME":
        if payload.destination_account_id is None or payload.received_amount is None or payload.items is None:
            raise HTTPException(status_code=422, detail="Income edit requires destination, received_amount, and items")
        result = update_income_transaction(
            transaction_id=transaction_id,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            destination_account_id=payload.destination_account_id,
            received_amount=payload.received_amount,
            items=[ItemInput(**item.model_dump()) for item in payload.items],
            counterparty=payload.counterparty,
            description=payload.description,
            expected_edit_token=payload.expected_edit_token,
            session_factory=session_factory,
        )
        return _edit_response(result, session_factory)
    if mode == "LIABILITY_REPAYMENT":
        if payload.asset_account_id is None or payload.liability_account_id is None or payload.amount is None:
            raise HTTPException(status_code=422, detail="Liability repayment edit requires asset, liability, and amount")
        result = update_liability_repayment_transaction(
            transaction_id=transaction_id,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            asset_account_id=payload.asset_account_id,
            liability_account_id=payload.liability_account_id,
            amount=payload.amount,
            description=payload.description,
            allocation_category_id=payload.allocation_category_id,
            expected_edit_token=payload.expected_edit_token,
            session_factory=session_factory,
        )
        return _edit_response(result, session_factory)
    if mode == "LIABILITY_DISBURSEMENT":
        if payload.liability_account_id is None or payload.destination_asset_account_id is None or payload.amount is None:
            raise HTTPException(status_code=422, detail="Liability disbursement edit requires liability, asset, and amount")
        result = update_liability_disbursement_transaction(
            transaction_id=transaction_id,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            liability_account_id=payload.liability_account_id,
            destination_asset_account_id=payload.destination_asset_account_id,
            amount=payload.amount,
            description=payload.description,
            expected_edit_token=payload.expected_edit_token,
            session_factory=session_factory,
        )
        return _edit_response(result, session_factory)
    if mode == "TRANSFER":
        source = payload.source_account_id
        destination = payload.destination_account_id or payload.destination_transfer_account_id
        if source is None or destination is None or payload.amount is None:
            raise HTTPException(status_code=422, detail="Transfer edit requires source, destination, and amount")
        result = update_transfer_transaction(
            transaction_id=transaction_id,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            source_account_id=source,
            destination_account_id=destination,
            amount=payload.amount,
            description=payload.description,
            allocation_category_id=payload.allocation_category_id,
            expected_edit_token=payload.expected_edit_token,
            session_factory=session_factory,
        )
        return _edit_response(result, session_factory)
    raise HTTPException(status_code=422, detail="Unsupported transaction edit mode")


@router.post("/transactions/expenses", tags=["Transactions"], status_code=201)
def api_v1_create_expense(
    payload: ExpensePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    try:
        transaction_id = create_expense(
        idempotency_key=idempotency_key,
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        items=_with_expense_parent_ids(payload.items, session_factory),
        payments=[PaymentInput(**payment.model_dump()) for payment in payload.payments],
        counterparty=payload.counterparty,
        description=payload.description,
        session_factory=session_factory,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": transaction_id}


@router.post("/transactions/income", tags=["Transactions"], status_code=201)
def api_v1_create_income(
    payload: IncomePayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    try:
        transaction_id = create_income(
        idempotency_key=idempotency_key,
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        destination_account_id=payload.destination_account_id,
        received_amount=payload.received_amount,
        items=[ItemInput(**item.model_dump()) for item in payload.items],
        counterparty=payload.counterparty,
        description=payload.description,
        session_factory=session_factory,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": transaction_id}


@router.post("/transactions/transfers", tags=["Transactions"], status_code=201)
def api_v1_create_transfer(
    payload: TransferPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    try:
        transaction_id = create_transfer(
        idempotency_key=idempotency_key,
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        source_account_id=payload.source_account_id,
        destination_account_id=payload.destination_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": transaction_id}


@router.post("/transactions/balance-corrections", tags=["Transactions"], status_code=201)
def api_v1_create_balance_correction(
    payload: BalanceCorrectionPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Confirm-only intake write path for balance corrections.

    Amount is signed minor units (whole rupiah for IDR, cents
    for USD) and the declared currency must match the account,
    enforced in the service layer. Idempotency-Key makes a
    repeated Confirm replay instead of double-writing.
    """
    try:
        transaction_id = create_balance_correction(
            idempotency_key=idempotency_key,
            tx_date=payload.tx_date,
            budget_period_id=payload.budget_period_id,
            account_id=payload.account_id,
            amount=payload.amount,
            reason=payload.reason,
            classification=payload.classification,
            evidence=payload.evidence,
            currency=payload.currency,
            related_transaction_id=payload.related_transaction_id,
            related_movement_id=payload.related_movement_id,
            session_factory=session_factory,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": transaction_id}


@router.post("/liabilities/repayments", tags=["Liabilities"], status_code=201)
def api_v1_create_liability_repayment(
    payload: LiabilityRepaymentPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    transaction_id = create_liability_repayment(
        idempotency_key=idempotency_key,
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        asset_account_id=payload.asset_account_id,
        liability_account_id=payload.liability_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
    )
    return {"id": transaction_id}


@router.post("/liabilities/disbursements", tags=["Liabilities"], status_code=201)
def api_v1_create_liability_disbursement(
    payload: LiabilityDisbursementPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    transaction_id = create_liability_disbursement(
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        liability_account_id=payload.liability_account_id,
        destination_asset_account_id=payload.destination_asset_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
    )
    return {"id": transaction_id}


@router.post("/transactions/batch", tags=["Transactions"], status_code=201)
def api_v1_create_transaction_batch(
    payload: TransactionBatchPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    operations = [
        BatchOperation(
            operation_type=operation.operation_type,
            tx_date=operation.tx_date,
            budget_period_id=operation.budget_period_id,
            items=tuple(_with_expense_parent_ids(operation.items or [], session_factory)),
            payments=tuple(PaymentInput(**payment.model_dump()) for payment in operation.payments or []),
            destination_account_id=operation.destination_account_id,
            received_amount=operation.received_amount,
            source_account_id=operation.source_account_id,
            destination_transfer_account_id=operation.destination_transfer_account_id,
            amount=operation.amount,
            counterparty=operation.counterparty,
            description=operation.description,
            asset_account_id=operation.asset_account_id,
            liability_account_id=operation.liability_account_id,
            allocation_category_id=operation.allocation_category_id,
        )
        for operation in payload.operations
    ]
    transaction_ids = create_transaction_batch(
        operations=operations,
        session_factory=session_factory,
    )
    return {"transaction_ids": transaction_ids}


@router.get("/budgets", tags=["Budgets"])
def api_v1_budgets(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Payday cycles for pickers (Telegram inline cycle button)."""
    periods = list_budget_periods(limit=24, session_factory=session_factory)
    today = date.today()
    rows = [{
        "id": p["id"],
        "start_date": p["start_date"].isoformat(),
        "end_date": p["end_date"].isoformat(),
        "overall_limit": p["overall_limit"],
        "is_current": p["start_date"] <= today <= p["end_date"],
        "label": (
            f"{p['start_date'].strftime('%d %b %Y')}–"
            f"{p['end_date'].strftime('%d %b %Y')}"),
    } for p in sorted(periods, key=lambda row: row["start_date"])]
    return {"periods": rows}


@router.get("/budgets/current", tags=["Budgets"])
def api_v1_current_budget(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    today = date.today()
    periods = list_budget_periods(
        start_date=today,
        end_date=today,
        limit=1,
        offset=0,
        session_factory=session_factory,
    )
    if not periods:
        raise HTTPException(status_code=404, detail="No current budget period")
    period = periods[0]
    health = get_budget_health(
        period["id"],
        session_factory=session_factory,
    )
    return {"period": period, "parents": health["parents"]}


@router.get("/budgets/{period_id}", tags=["Budgets"])
def api_v1_budget(
    period_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    periods = list_budget_periods(
        limit=500,
        session_factory=session_factory,
    )
    period = next((item for item in periods if item["id"] == period_id), None)
    if period is None:
        raise HTTPException(status_code=404, detail="Budget period does not exist")
    health = get_budget_health(
        period_id,
        session_factory=session_factory,
    )
    return {"period": period, "parents": health["parents"]}


@router.get("/savings-goals", tags=["Goals"])
def api_v1_savings_goals(
    include_inactive: bool = False,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_savings_goals(
        None,
        include_inactive=include_inactive,
        session_factory=session_factory,
    )


@router.get("/savings-goals/{goal_id}", tags=["Goals"])
def api_v1_savings_goal(
    goal_id: int,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    goals = list_savings_goals(
        None,
        include_inactive=True,
        session_factory=session_factory,
    )
    goal = next((item for item in goals if item["id"] == goal_id), None)
    if goal is None:
        raise HTTPException(status_code=404, detail="Savings goal does not exist")
    return goal


@router.get("/analytics/financial-position", tags=["Analytics"])
def api_v1_financial_position(
    as_of: date,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    position = get_financial_position(
        as_of=as_of,
        session_factory=session_factory,
    )
    # Whole-debt detail for Telegram Check Balance (Alex, 30 Dec
    # 2026): share/remaining/installment per liability, read-only.
    try:
        from app.services.debt_health import get_debt_health
        position["debt_health"] = get_debt_health(
            today=as_of, session_factory=session_factory)
    except Exception:
        position["debt_health"] = None
    return position


@router.get("/analytics/investment", tags=["Analytics"])
def api_v1_investment(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Investment/Journey summary for the Telegram Investment button.

    Read-only and deterministic (0-token): holdings snapshot,
    received vs expected dividends kept separate, IDR/USD never
    converted. Same enable gate as the Mini App dividend card:
    Production stays dark unless POCKET_LEDGER_DIVIDEND_ENABLED=1.
    """
    production = (
        os.getenv("POCKET_LEDGER_ENV", "").strip().lower()
        == "production")
    if production and os.getenv(
            "POCKET_LEDGER_DIVIDEND_ENABLED", "0") != "1":
        return {"enabled": False, "summary": None}
    try:
        from app.services.dividends import get_dividend_summary
        summary = get_dividend_summary(
            today=date.today(), session_factory=session_factory)
    except Exception:
        # Pre-migration DB: report MISSING, never break the button.
        return {"enabled": True, "summary": None}
    return {"enabled": True, "summary": summary}


@router.get("/analytics/cash-flow", tags=["Analytics"])
def api_v1_cash_flow(
    as_of: date,
    mode: Literal["PAY_CYCLE", "CALENDAR_MONTH"] = "CALENDAR_MONTH",
    cycles: int = Query(default=6),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    if cycles not in (3, 6, 12):
        raise HTTPException(
            status_code=422,
            detail="cycles must be 3, 6, or 12",
        )
    return get_pay_cycle_trend(
        as_of=as_of,
        mode=mode,
        cycle_count=cycles,
        session_factory=session_factory,
    )


@router.get("/analytics/funding", tags=["Analytics"])
def api_v1_funding(
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    return get_expense_funding_analytics(
        start_date=start_date,
        end_date=end_date,
        session_factory=session_factory,
    )


@router.get("/analytics/expense-classification", tags=["Analytics"])
def api_v1_expense_classification(
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    return get_expense_classification_summary(
        start_date=start_date,
        end_date=end_date,
        session_factory=session_factory,
    )


@router.get("/analytics/emergency-fund", tags=["Analytics"])
def api_v1_emergency_fund(
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    return get_emergency_fund_coverage(
        start_date=start_date,
        end_date=end_date,
        session_factory=session_factory,
    )


@router.post("/valuations", tags=["Analytics"], status_code=201)
def api_v1_create_asset_valuation(
    payload: AssetValuationRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    valuation_id = create_asset_valuation(
        account_id=payload.account_id,
        value=payload.value,
        valuation_date=payload.valuation_date,
        source_type=payload.source_type,
        note=payload.note,
        session_factory=session_factory,
    )
    return {"id": valuation_id}


@router.get("/valuations", tags=["Analytics"])
def api_v1_asset_valuations(
    account_id: int | None = None,
    as_of: date | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_asset_valuations(
        account_id=account_id,
        as_of=as_of,
        session_factory=session_factory,
    )


@router.get("/audit-events", tags=["Audit"])
def api_v1_audit_events(
    related_transaction_id: int | None = None,
    operation: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_audit_events(
        related_transaction_id=related_transaction_id,
        operation=operation,
        limit=limit,
        offset=offset,
        session_factory=session_factory,
    )


# --- Wife reimbursement via Telegram reply keyboard -----------------
# The bot has already authenticated the private-chat user against its
# allowlist; this endpoint re-checks the actor against the same server
# allowlist files before recording. Wife is never an account and no
# wife balance/source is accepted or returned.

class ReimbursementClaimRequest(BaseModel):
    amount: int = Field(gt=0)
    purchase_date: date
    category_id: int
    description: str = Field(min_length=1, max_length=200)
    actor_telegram_id: int
    idempotency_key: str | None = Field(
        default=None, min_length=16, max_length=128)


def _telegram_allowed_user_ids() -> set[int]:
    allowed: set[int] = set()
    env = os.getenv("POCKET_LEDGER_ENV", "").strip().lower()
    name = (".env.telegram.prod.local" if env in {"prod", "production"}
            else ".env.telegram.local")
    for name in (name,):
        values = dotenv_values(Path(name))
        raw_ids = values.get("TELEGRAM_ALLOWED_USER_IDS") or ""
        allowed |= {
            int(x) for x in raw_ids.replace(";", ",").split(",")
            if x.strip().isdigit()
        }
    return allowed


def _check_reimbursement_date(value: date) -> None:
    today = date.today()
    if value > today:
        raise HTTPException(422, "Date cannot be in the future")
    month_index = today.year * 12 + today.month - 1 - 2
    year, month = month_index // 12, month_index % 12 + 1
    min_date = date(year, month, min(today.day, monthrange(year, month)[1]))
    if value < min_date:
        raise HTTPException(
            422,
            f"Backdating is limited to 2 months — earliest {min_date.isoformat()}")


@router.get("/reimbursement/claims", tags=["Reimbursement"])
def api_v1_reimbursement_claims(
    outstanding_only: bool = False,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    from app.services import reimbursement as reimb
    return reimb.list_claims(
        outstanding_only=outstanding_only,
        session_factory=session_factory)


@router.post("/reimbursement/claims", tags=["Reimbursement"],
             status_code=201)
def api_v1_create_reimbursement_claim(
    payload: ReimbursementClaimRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    if payload.actor_telegram_id not in _telegram_allowed_user_ids():
        raise HTTPException(403, "Access denied")
    _check_reimbursement_date(payload.purchase_date)
    from app.services import reimbursement as reimb
    try:
        return reimb.create_claim(
            amount=payload.amount,
            purchase_date=payload.purchase_date,
            category_id=payload.category_id,
            description=payload.description.strip(),
            actor=payload.actor_telegram_id,
            idempotency_key=payload.idempotency_key,
            source="TELEGRAM_BOT",
            session_factory=session_factory)
    except reimb.ReimbursementConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except reimb.ReimbursementValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
