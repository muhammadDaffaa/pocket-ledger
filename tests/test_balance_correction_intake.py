"""Balance-correction Confirm path: currency match, USD cents,
idempotent replay (Confirm writes once)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.dependencies import get_session_factory
from app.main import app
from app.models.domain import (
    Account, AccountKind, AccountMovement, BalanceCorrection,
    Transaction,
)
from app.services.transactions import (
    IdempotencyConflictError, TransactionValidationError,
    create_balance_correction,
)


@pytest.fixture
def client(session_factory):
    app.dependency_overrides[get_session_factory] = (
        lambda: session_factory)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session_factory, None)


@pytest.fixture
def usd_account(session_factory, ledger):
    with session_factory.begin() as db:
        us = Account(name="Saving US", kind=AccountKind.ASSET,
                     subtype="INVESTMENT", currency="USD",
                     opening_balance=1250,
                     opening_date=date(2026, 12, 1))
        db.add(us)
        db.flush()
        return us.id


def _balance(session_factory, account_id):
    with session_factory() as db:
        account = db.get(Account, account_id)
        moved = db.scalar(
            select(func.coalesce(
                func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == account_id))
        return account.opening_balance + moved


def test_correction_currency_mismatch_never_writes(
        session_factory, ledger, usd_account):
    # USD cents declared against an IDR account, and rupiah
    # declared against a USD account: both rejected, no rows.
    with pytest.raises(TransactionValidationError,
                       match="does not match"):
        create_balance_correction(
            tx_date=date(2026, 12, 29), account_id=ledger["bank"],
            amount=-1250, reason="r", classification="OPENING",
            evidence="e", currency="USD",
            session_factory=session_factory)
    with pytest.raises(TransactionValidationError,
                       match="does not match"):
        create_balance_correction(
            tx_date=date(2026, 12, 29), account_id=usd_account,
            amount=123456, reason="r",
            classification="INVESTMENT_SALE_SETTLEMENT",
            evidence="e", currency="IDR",
            session_factory=session_factory)
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(
            select(func.count()).select_from(BalanceCorrection)) == 0


def test_usd_correction_cents_separate_from_idr(
        session_factory, ledger, usd_account):
    tx_id = create_balance_correction(
        tx_date=date(2026, 12, 29), account_id=usd_account,
        amount=-1250, reason="US saving emptied",
        classification="INVESTMENT_SALE_SETTLEMENT",
        evidence="broker history", currency="USD",
        session_factory=session_factory)
    assert tx_id
    assert _balance(session_factory, usd_account) == 0
    assert _balance(session_factory, ledger["bank"]) == 10_000


def test_correction_idempotent_confirm_writes_once(
        session_factory, ledger):
    kwargs = dict(
        tx_date=date(2026, 12, 29), account_id=ledger["bank"],
        amount=123456, reason="settlement",
        classification="INVESTMENT_SALE_SETTLEMENT",
        evidence="broker history", currency="IDR",
        idempotency_key="confirm-key-1",
        session_factory=session_factory)
    first = create_balance_correction(**kwargs)
    second = create_balance_correction(**kwargs)
    assert first == second
    assert _balance(session_factory, ledger["bank"]) == 133_456
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(BalanceCorrection)) == 1
    with pytest.raises(IdempotencyConflictError):
        create_balance_correction(**{**kwargs, "amount": 1})


def test_v1_balance_correction_endpoint_idempotent(
        client, ledger, session_factory):
    payload = {
        "tx_date": "2026-12-29",
        "budget_period_id": ledger["period"],
        "account_id": ledger["bank"],
        "amount": 123456,
        "reason": "settlement",
        "classification": "INVESTMENT_SALE_SETTLEMENT",
        "evidence": "broker history",
        "currency": "IDR",
    }
    headers = {"Idempotency-Key": "confirm-key-2"}
    first = client.post(
        "/api/v1/transactions/balance-corrections",
        json=payload, headers=headers)
    assert first.status_code == 201, first.text
    second = client.post(
        "/api/v1/transactions/balance-corrections",
        json=payload, headers=headers)
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    mismatch = client.post(
        "/api/v1/transactions/balance-corrections",
        json={**payload, "currency": "USD"},
        headers={"Idempotency-Key": "confirm-key-3"})
    assert mismatch.status_code == 422
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(BalanceCorrection)) == 1
