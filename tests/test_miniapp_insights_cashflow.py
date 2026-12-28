"""Insights cash-flow endpoint (V2.2 Phase D): additive read-only
buckets. Transfers/balance corrections are never income/expense."""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import (
    BudgetConfig, BudgetCycleType, BudgetPeriod,
    Category, CategoryType, Transaction, TransactionItem, TransactionType,
)
from app.services.kpis import KPIQueryError, get_cashflow_series


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _seed(session_factory, today):
    with session_factory.begin() as db:
        cat = Category(name="Living", tx_type=CategoryType.EXPENSE)
        config = BudgetConfig(id=1, cycle_type=BudgetCycleType.CALENDAR_MONTH)
        db.add_all([cat, config])
        db.flush()
        period = BudgetPeriod(budget_config_id=1,
                              start_date=date(2026, 1, 1),
                              end_date=date(2027, 12, 31), overall_limit=0)
        db.add(period)
        db.flush()
        rows = [
            (TransactionType.INCOME, today, 5_000),
            (TransactionType.EXPENSE, today, 2_000),
            (TransactionType.EXPENSE, today - timedelta(days=3), 1_000),
            (TransactionType.TRANSFER, today, 9_999),
            (TransactionType.BALANCE_CORRECTION, today, 8_888),
            (TransactionType.INCOME, today - timedelta(days=40), 7_000),
        ]
        for tx_type, tx_date, amount in rows:
            tx = Transaction(tx_type=tx_type, tx_date=tx_date,
                             description=tx_type.value,
                             budget_period_id=period.id)
            db.add(tx)
            db.flush()
            db.add(TransactionItem(transaction_id=tx.id,
                                   category_id=cat.id, amount=amount))


def test_daily_7d_buckets_exclude_transfers(session_factory):
    today = date(2026, 12, 28)
    _seed(session_factory, today)
    result = get_cashflow_series(as_of=today, period="7d",
                                 session_factory=session_factory)
    assert len(result["buckets"]) == 7
    last = result["buckets"][-1]
    assert (last["income"], last["expense"], last["net"]) == (5_000, 2_000, 3_000)
    assert last["is_partial"] is True
    assert result["buckets"][-4]["expense"] == 1_000
    assert sum(b["income"] for b in result["buckets"]) == 5_000


def test_daily_30d_and_monthly_counts(session_factory):
    today = date(2026, 12, 28)
    _seed(session_factory, today)
    assert len(get_cashflow_series(
        as_of=today, period="30d",
        session_factory=session_factory)["buckets"]) == 30
    for period, count in (("3m", 3), ("6m", 6), ("12m", 12)):
        result = get_cashflow_series(as_of=today, period=period,
                                     session_factory=session_factory)
        assert len(result["buckets"]) == count
        dec = result["buckets"][-1]
        assert (dec["income"], dec["expense"], dec["net"]) == (5_000, 3_000, 2_000)
        assert dec["is_partial"] is True


def test_invalid_period_rejected(session_factory):
    with pytest.raises(KPIQueryError):
        get_cashflow_series(as_of=date(2026, 12, 28), period="90d",
                            session_factory=session_factory)
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_insights_cashflow(
            period="1y", x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422


def test_endpoint_shape(session_factory):
    result = miniapp.miniapp_insights_cashflow(
        period="7d", x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["period"] == "7d"
    assert len(result["buckets"]) == 7
    assert all(isinstance(b["period_start"], str)
               for b in result["buckets"])
    assert all(b["income"] == b["expense"] == b["net"] == 0
               for b in result["buckets"])
