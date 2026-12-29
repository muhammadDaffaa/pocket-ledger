from datetime import date

from pydantic import BaseModel


class ItemPayload(BaseModel):
    category_id: int
    amount: int
    description: str | None = None


class PaymentPayload(BaseModel):
    account_id: int
    amount: int


class ExpensePayload(BaseModel):
    tx_date: date
    budget_period_id: int
    items: list[ItemPayload]
    payments: list[PaymentPayload]
    counterparty: str | None = None
    description: str | None = None


class IncomePayload(BaseModel):
    tx_date: date
    budget_period_id: int | None = None
    destination_account_id: int
    received_amount: int
    items: list[ItemPayload]
    counterparty: str | None = None
    description: str | None = None


class TransferPayload(BaseModel):
    tx_date: date
    budget_period_id: int | None = None
    source_account_id: int
    destination_account_id: int
    amount: int
    description: str | None = None
    # Optional ALLOCATION intent tag; destination account does
    # not decide the budget actual.
    allocation_category_id: int | None = None


class LiabilityDisbursementPayload(BaseModel):
    tx_date: date
    budget_period_id: int | None = None
    liability_account_id: int
    destination_asset_account_id: int
    amount: int
    description: str | None = None
    # Accepted only so it can be rejected explicitly: new debt
    # never carries allocation intent.
    allocation_category_id: int | None = None


class LiabilityRepaymentPayload(BaseModel):
    tx_date: date
    budget_period_id: int | None = None
    asset_account_id: int
    liability_account_id: int
    amount: int
    description: str | None = None
    allocation_category_id: int | None = None


class BalanceCorrectionPayload(BaseModel):
    tx_date: date
    budget_period_id: int | None = None
    account_id: int
    # Signed minor units: whole rupiah for IDR, cents for USD.
    amount: int
    reason: str
    classification: str
    evidence: str | None = None
    # Declared currency; must match the account currency.
    currency: str | None = None
    related_transaction_id: int | None = None
    related_movement_id: int | None = None


class TransactionDeletePayload(BaseModel):
    mode: str = "NORMAL"
    expected_correction_id: int | None = None
    expected_referenced_transaction_id: int | None = None
    expected_related_movement_id: int | None = None