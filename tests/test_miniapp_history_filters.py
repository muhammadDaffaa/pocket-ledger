"""History filters + daily subtotals (UI v2 Fase 4): read-only
q / tx_type / account_id / category_id params on the existing
paged history endpoint. Daily subtotals are backend-computed
income/expense item totals per date; transfers excluded.
"""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import (
    Account, AccountKind, AccountMovement, BudgetConfig,
    BudgetCycleType, BudgetPeriod, Category, CategoryType,
    MovementRole, Transaction, TransactionItem, TransactionType,
)


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _seed(session_factory):
    with session_factory.begin() as db:
        db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY,
                            payday_anchor=25))
        db.flush()
        period = BudgetPeriod(budget_config_id=1,
                              start_date=date(2026, 12, 25),
                              end_date=date(2027, 1, 24), overall_limit=0)
        bank = Account(name="Bank TEST", kind=AccountKind.ASSET,
                       subtype="BANK", opening_balance=0,
                       opening_date=date(2026, 12, 1))
        cash = Account(name="Cash TEST", kind=AccountKind.ASSET,
                       subtype="CASH", opening_balance=0,
                       opening_date=date(2026, 12, 1))
        living = Category(name="Living", tx_type=CategoryType.EXPENSE)
        salary = Category(name="Salary", tx_type=CategoryType.INCOME)
        db.add_all([period, bank, cash, living, salary])
        db.flush()
        groceries = Category(name="Groceries",
                             tx_type=CategoryType.EXPENSE,
                             parent_category_id=living.id)
        db.add(groceries)
        db.flush()

        def tx(tx_type, tx_date, desc, category_id, amount, account,
               delta):
            row = Transaction(
                tx_type=tx_type, tx_date=tx_date, description=desc,
                budget_period_id=period.id
                if tx_type is TransactionType.EXPENSE else None)
            db.add(row)
            db.flush()
            if category_id is not None:
                db.add(TransactionItem(transaction_id=row.id,
                                       category_id=category_id,
                                       amount=amount))
            db.add(AccountMovement(
                transaction_id=row.id, account_id=account.id,
                role=MovementRole.SOURCE, balance_delta=delta))
            return row

        tx(TransactionType.EXPENSE, date(2026, 12, 29), "Groceries run",
           groceries.id, 100_000, bank, -100_000)
        tx(TransactionType.INCOME, date(2026, 12, 29), "Salary Dec",
           salary.id, 1_000_000, bank, 1_000_000)
        tx(TransactionType.EXPENSE, date(2026, 12, 28), "Coffee",
           groceries.id, 30_000, cash, -30_000)
        tx(TransactionType.TRANSFER, date(2026, 12, 28), "Move cash",
           None, 500_000, bank, -500_000)
        return bank.id, cash.id, living.id, groceries.id


def _history(session_factory, **kw):
    return miniapp.miniapp_transaction_history(
        page=1, page_size=20, x_telegram_init_data="x",
        session_factory=session_factory, **kw)


def test_filters_and_daily_subtotals(session_factory):
    bank_id, cash_id, living_id, _groc = _seed(session_factory)

    all_rows = _history(session_factory)
    assert all_rows["total"] == 4
    assert all_rows["daily_subtotals"] == [
        {"tx_date": "2026-12-29", "income": 1_000_000,
         "expense": 100_000, "net": 900_000},
        {"tx_date": "2026-12-28", "income": 0,
         "expense": 30_000, "net": -30_000},
    ]

    assert _history(session_factory, q="coffee")["total"] == 1
    assert _history(session_factory, q="Groceries")["total"] == 2  # description + category name
    assert _history(session_factory, tx_type="EXPENSE")["total"] == 2
    assert _history(session_factory, tx_type="TRANSFER")["total"] == 1
    assert _history(session_factory, account_id=cash_id)["total"] == 1
    assert _history(session_factory, account_id=bank_id)["total"] == 3
    # Parent category matches subcategory items.
    assert _history(session_factory, category_id=living_id)["total"] == 2
    combo = _history(session_factory, tx_type="EXPENSE",
                     account_id=bank_id)
    assert combo["total"] == 1
    assert combo["items"][0]["description"] == "Groceries run"


def test_filter_validation(session_factory):
    _seed(session_factory)
    with pytest.raises(HTTPException):
        _history(session_factory, tx_type="NOPE")
    with pytest.raises(HTTPException):
        _history(session_factory, account_id=0)
    with pytest.raises(HTTPException):
        _history(session_factory, q="x" * 101)
