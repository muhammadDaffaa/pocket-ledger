"""Period comparison (UI v2 Fase 3): read-only payday-period
income/expense (max 6), current vs previous at the same day N,
top-5 parent-category deltas. Transfers never count as expense.
"""
from datetime import date

import pytest

import app.api.miniapp as miniapp
from app.models.domain import (
    BudgetConfig, BudgetCycleType, BudgetPeriod, Category,
    CategoryType, Transaction, TransactionItem, TransactionType,
)
from app.services.kpis import KPIQueryError, get_period_comparison

AS_OF = date(2026, 12, 29)  # day 5 of the 25 Dec period


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _setup(db):
    db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY,
                        payday_anchor=25))
    db.flush()
    prev = BudgetPeriod(budget_config_id=1, start_date=date(2026, 11, 25),
                        end_date=date(2026, 12, 24), overall_limit=0)
    cur = BudgetPeriod(budget_config_id=1, start_date=date(2026, 12, 25),
                       end_date=date(2027, 1, 24), overall_limit=0)
    future = BudgetPeriod(budget_config_id=1,
                          start_date=date(2027, 1, 25),
                          end_date=date(2027, 2, 24), overall_limit=0)
    db.add_all([prev, cur, future])
    living = Category(name="Living", tx_type=CategoryType.EXPENSE)
    food = Category(name="Food", tx_type=CategoryType.EXPENSE)
    salary = Category(name="Salary", tx_type=CategoryType.INCOME)
    db.add_all([living, food, salary])
    db.flush()
    groceries = Category(name="Groceries", tx_type=CategoryType.EXPENSE,
                         parent_category_id=living.id)
    db.add(groceries)
    db.flush()
    return prev, cur, living, groceries, food, salary


def _tx(db, tx_type, tx_date, category_id, amount, period_id=None):
    tx = Transaction(tx_type=tx_type, tx_date=tx_date, description="t",
                     budget_period_id=period_id)
    db.add(tx)
    db.flush()
    db.add(TransactionItem(transaction_id=tx.id,
                           category_id=category_id, amount=amount))


def test_day_n_comparison_excludes_transfers_and_late_prev_days(
        session_factory):
    with session_factory.begin() as db:
        prev, cur, living, groceries, food, salary = _setup(db)
        # Previous period days 1-5 (25-29 Nov): 100k + 50k.
        _tx(db, TransactionType.EXPENSE, date(2026, 11, 25),
            groceries.id, 100_000, prev.id)
        _tx(db, TransactionType.EXPENSE, date(2026, 11, 29),
            food.id, 50_000, prev.id)
        # Previous day 6+ must NOT enter the day-5 window.
        _tx(db, TransactionType.EXPENSE, date(2026, 11, 30),
            groceries.id, 900_000, prev.id)
        # Current period days 1-5 (25-29 Dec).
        _tx(db, TransactionType.EXPENSE, date(2026, 12, 26),
            groceries.id, 160_000, cur.id)
        _tx(db, TransactionType.EXPENSE, date(2026, 12, 29),
            food.id, 20_000, cur.id)
        _tx(db, TransactionType.INCOME, date(2026, 12, 25),
            salary.id, 1_000_000)
        # Never expense: transfer + future-dated expense.
        _tx(db, TransactionType.TRANSFER, date(2026, 12, 27),
            living.id, 9_999_999)
        _tx(db, TransactionType.EXPENSE, date(2027, 1, 10),
            groceries.id, 8_888_888, cur.id)

    result = get_period_comparison(as_of=AS_OF,
                                   session_factory=session_factory)
    assert result["has_current"] and result["has_previous"]
    assert [p["short_label"] for p in result["periods"]] == [
        "25 Nov", "25 Dec"]
    cur_period = result["periods"][-1]
    assert cur_period["income"] == 1_000_000
    assert cur_period["expense"] == 180_000
    assert cur_period["net"] == 820_000
    comp = result["comparison"]
    assert comp["day_n"] == 5
    assert comp["current_expense"] == 180_000
    assert comp["previous_expense"] == 150_000
    assert comp["delta"] == 30_000
    assert comp["delta_pct"] == 20.0
    # Groceries rolls up to Living; ranked by absolute delta.
    assert [(c["name"], c["delta"], c["direction"])
            for c in comp["categories"]] == [
        ("Living", 60_000, "up"), ("Food", -30_000, "down")]


def test_no_previous_period_is_honest(session_factory):
    with session_factory.begin() as db:
        db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY,
                            payday_anchor=25))
        db.flush()
        db.add(BudgetPeriod(budget_config_id=1,
                            start_date=date(2026, 12, 25),
                            end_date=date(2027, 1, 24), overall_limit=0))
    result = get_period_comparison(as_of=AS_OF,
                                   session_factory=session_factory)
    assert result["has_current"] and not result["has_previous"]
    assert result["comparison"]["previous_expense"] is None
    assert result["comparison"]["delta"] is None
    assert result["comparison"]["categories"] == []


def test_no_periods_and_bad_input(session_factory):
    result = get_period_comparison(as_of=AS_OF,
                                   session_factory=session_factory)
    assert result["periods"] == []
    assert result["comparison"] is None
    with pytest.raises(KPIQueryError):
        get_period_comparison(as_of=AS_OF, periods=7,
                              session_factory=session_factory)


def test_endpoint_shape(session_factory, monkeypatch):
    with session_factory.begin() as db:
        _setup(db)
    monkeypatch.setattr(miniapp, "date", type(
        "D", (), {"today": staticmethod(lambda: AS_OF)}))
    body = miniapp.miniapp_insights_period_comparison(
        periods=6, x_telegram_init_data="x",
        session_factory=session_factory)
    assert body["as_of"] == "2026-12-29"
    assert body["periods"][-1]["period_start"] == "2026-12-25"
    assert body["comparison"]["day_n"] == 5
    with pytest.raises(Exception):
        miniapp.miniapp_insights_period_comparison(
            periods=9, x_telegram_init_data="x",
            session_factory=session_factory)


def test_cash_outflow_includes_repay_not_expense(session_factory):
    """Cash outflow (30 Dec 2026): expense paid from asset +
    debt repayment, separate from expense/budget. CC expense
    counts only at repay; asset->asset transfer never counts."""
    from app.models.domain import (
        Account, AccountKind, AccountMovement, MovementRole)
    from app.services.kpis import get_custom_range
    with session_factory.begin() as db:
        prev, cur, living, groceries, food, salary = _setup(db)
        bank = Account(name="Bank TEST", kind=AccountKind.ASSET, subtype="BANK", opening_date=date(2026,12,1))
        saving = Account(name="Saving TEST", kind=AccountKind.ASSET, subtype="SAVINGS", opening_date=date(2026,12,1))
        hutang = Account(name="Hutang TEST",
                         kind=AccountKind.LIABILITY, subtype="PERSONAL_DEBT", opening_date=date(2026,12,1))
        cc = Account(name="CC TEST", kind=AccountKind.LIABILITY, subtype="CREDIT_CARD", opening_date=date(2026,12,1))
        db.add_all([bank, saving, hutang, cc]); db.flush()

        def move(tx_type, tx_date, legs, category_id=None,
                 amount=None, funding=None):
            tx = Transaction(tx_type=tx_type, tx_date=tx_date,
                             description="t", funding=funding,
                             budget_period_id=cur.id)
            db.add(tx); db.flush()
            if category_id is not None:
                db.add(TransactionItem(transaction_id=tx.id,
                                       category_id=category_id,
                                       amount=amount))
            for acc, delta in legs:
                db.add(AccountMovement(
                    transaction_id=tx.id, account_id=acc.id,
                    role=MovementRole.SOURCE, balance_delta=delta))
            return tx

        d = date(2026, 12, 28)
        # Expense paid from bank: expense + outflow.
        move(TransactionType.EXPENSE, d, [(bank, -100_000)],
             groceries.id, 100_000)
        # Expense on CC: expense yes, outflow not yet.
        move(TransactionType.EXPENSE, d, [(cc, 50_000)],
             food.id, 50_000)
        # Repay Hutang from saving: outflow, never expense.
        move(TransactionType.TRANSFER, d,
             [(saving, -1_500_000), (hutang, -1_500_000)])
        # Asset -> asset saving transfer: neither.
        move(TransactionType.TRANSFER, d,
             [(bank, -200_000), (saving, 200_000)])
        # Wife reimburse repay leg: outflow as repayment.
        move(TransactionType.TRANSFER, d, [(bank, -75_000)],
             funding="wife_reimburse_repay")

    result = get_period_comparison(as_of=AS_OF,
                                   session_factory=session_factory)
    cur_period = result["periods"][-1]
    assert cur_period["expense"] == 150_000
    assert cur_period["expense_paid"] == 100_000
    assert cur_period["debt_repayment"] == 1_575_000
    assert cur_period["cash_outflow"] == 1_675_000
    assert [(r["name"], r["amount"], r["sources"])
            for r in cur_period["repayments"]] == [
        ("Hutang TEST", 1_500_000, ["Saving TEST"]),
        ("Reimburse istri", 75_000, ["Bank TEST"])]
    custom = get_custom_range(start=date(2026, 12, 25),
                              end=date(2026, 12, 29),
                              session_factory=session_factory)
    assert custom["expense"] == 150_000
    assert custom["cash_outflow"] == 1_675_000
    assert custom["debt_repayment"] == 1_575_000
