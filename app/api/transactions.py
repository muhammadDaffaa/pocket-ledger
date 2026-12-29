from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.api.schemas import (
    BalanceCorrectionPayload,
    ExpensePayload,
    IncomePayload,
    LiabilityDisbursementPayload,
    LiabilityRepaymentPayload,
    TransferPayload,
)
from app.models.domain import Category, TransactionType
from app.services.catalog import list_transactions
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_expense,
    create_income,
    create_transfer,
    create_liability_disbursement,
    create_liability_repayment,
    create_balance_correction,
)

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("")
def get_transactions(
    start_date: date | None = None,
    end_date: date | None = None,
    tx_type: TransactionType | None = None,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> list[dict]:
    return list_transactions(
        start_date=start_date,
        end_date=end_date,
        tx_type=tx_type,
        session_factory=session_factory,
    )


@router.post("/expense", status_code=201)
def post_expense(
    payload: ExpensePayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    with session_factory() as db:
        item_inputs = []
        for item in payload.items:
            category = db.get(Category, item.category_id)
            item_inputs.append(
                ItemInput(
                    category_id=item.category_id,
                    amount=item.amount,
                    description=item.description,
                    parent_category_id=(
                        category.parent_category_id if category is not None else None
                    ),
                )
            )
    transaction_id = create_expense(
        tx_date=payload.tx_date,
        budget_period_id=payload.budget_period_id,
        items=item_inputs,
        payments=[PaymentInput(**payment.model_dump()) for payment in payload.payments],
        counterparty=payload.counterparty,
        description=payload.description,
        session_factory=session_factory,
    )
    return {"transaction_id": transaction_id}


@router.post("/income", status_code=201)
def post_income(
    payload: IncomePayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    transaction_id = create_income(
        tx_date=payload.tx_date,
        destination_account_id=payload.destination_account_id,
        received_amount=payload.received_amount,
        items=[ItemInput(**item.model_dump()) for item in payload.items],
        counterparty=payload.counterparty,
        description=payload.description,
        session_factory=session_factory,
    )
    return {"transaction_id": transaction_id}


@router.post("/transfer", status_code=201)
def post_transfer(
    payload: TransferPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    transaction_id = create_transfer(
        tx_date=payload.tx_date,
        source_account_id=payload.source_account_id,
        destination_account_id=payload.destination_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
    )
    return {"transaction_id": transaction_id}


@router.post("/liability-disbursement", status_code=201)
def post_liability_disbursement(
    payload: LiabilityDisbursementPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    transaction_id = create_liability_disbursement(
        tx_date=payload.tx_date,
        liability_account_id=payload.liability_account_id,
        destination_asset_account_id=payload.destination_asset_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
    )
    return {"transaction_id": transaction_id}


@router.post("/liability-repayment", status_code=201)
def post_liability_repayment(
    payload: LiabilityRepaymentPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    transaction_id = create_liability_repayment(
        tx_date=payload.tx_date,
        asset_account_id=payload.asset_account_id,
        liability_account_id=payload.liability_account_id,
        amount=payload.amount,
        description=payload.description,
        allocation_category_id=payload.allocation_category_id,
        session_factory=session_factory,
    )
    return {"transaction_id": transaction_id}


@router.post("/balance-correction", status_code=201)
def post_balance_correction(
    payload: BalanceCorrectionPayload,
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, int]:
    transaction_id = create_balance_correction(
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
    return {"transaction_id": transaction_id}