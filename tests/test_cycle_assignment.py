"""Cycle assignment for every tx type (Alex, 23 Dec 2026).

Salary landing before payday must be assignable to the next
payday cycle; same for transfer/repay/correction. Expense still
requires a cycle.
"""
from datetime import date

import pytest
from sqlalchemy import select

from app.models.domain import BudgetPeriod, Transaction
from app.services.allocation import allocation_actuals
from app.services.planning import get_budget_health
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_balance_correction,
    create_expense,
    create_income,
    create_liability_repayment,
    create_transfer,
)

EARLY = date(2026, 12, 23)  # before 25 Dec payday


def _next_period(session_factory, ledger):
    with session_factory.begin() as db:
        period = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=0,
        )
        db.add(period)
        db.flush()
        return period.id


def test_income_assigned_to_next_cycle_before_payday(session_factory, ledger):
    next_id = _next_period(session_factory, ledger)
    tx_id = create_income(
        tx_date=EARLY, budget_period_id=next_id,
        destination_account_id=ledger["bank"], received_amount=13_726_774,
        items=[ItemInput(ledger["salary"], 13_726_774)],
        description="Salary", session_factory=session_factory)
    with session_factory() as db:
        tx = db.get(Transaction, tx_id)
        assert tx.budget_period_id == next_id
    health = get_budget_health(next_id, session_factory=session_factory)
    assert health["income_actual"] == 13_726_774
    assert health["transaction_count"] == 1


def test_transfer_repay_correction_carry_cycle(session_factory, ledger):
    next_id = _next_period(session_factory, ledger)
    t = create_transfer(
        tx_date=EARLY, budget_period_id=next_id,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"], amount=100,
        session_factory=session_factory)
    r = create_liability_repayment(
        tx_date=EARLY, budget_period_id=next_id,
        asset_account_id=ledger["bank"],
        liability_account_id=ledger["card"], amount=100,
        session_factory=session_factory)
    c = create_balance_correction(
        tx_date=EARLY, budget_period_id=next_id,
        account_id=ledger["cash"], amount=50,
        reason="opening", classification="OPENING",
        session_factory=session_factory)
    with session_factory() as db:
        for tx_id in (t, r, c):
            assert db.get(Transaction, tx_id).budget_period_id == next_id


def test_unknown_cycle_rejected(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_income(
            tx_date=EARLY, budget_period_id=999_999,
            destination_account_id=ledger["bank"], received_amount=100,
            items=[ItemInput(ledger["salary"], 100)],
            session_factory=session_factory)


def test_expense_still_requires_cycle(session_factory, ledger):
    with pytest.raises(Exception):
        create_expense(
            tx_date=EARLY, budget_period_id=None,
            items=[ItemInput(ledger["food"], 100)],
            payments=[PaymentInput(ledger["bank"], 100)],
            session_factory=session_factory)


def test_allocation_actual_follows_explicit_cycle(session_factory, ledger):
    from app.models.domain import Category, CategoryType
    next_id = _next_period(session_factory, ledger)
    with session_factory.begin() as db:
        alloc = Category(name="Saving", tx_type=CategoryType.ALLOCATION)
        db.add(alloc)
        db.flush()
        alloc_id = alloc.id
    create_transfer(
        tx_date=EARLY, budget_period_id=next_id,
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=500,
        allocation_category_id=alloc_id,
        session_factory=session_factory)
    with session_factory() as db:
        actuals = allocation_actuals(
            db, start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24), budget_period_id=next_id)
        assert actuals.get(alloc_id) == 500
        old = allocation_actuals(
            db, start_date=date(2026, 11, 25),
            end_date=date(2026, 12, 24),
            budget_period_id=ledger["period"])
        assert alloc_id not in old
