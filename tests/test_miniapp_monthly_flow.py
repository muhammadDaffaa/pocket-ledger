"""Monthly flow diagram endpoint (V2.2 Phase E): additive
read-only. Transfers separate, never income/expense, and the
opening->closing equation reconciles exactly via the residual."""
from datetime import date

import pytest

import app.api.miniapp as miniapp
from app.models.domain import (
    Account, AccountKind, AccountMovement, BudgetConfig,
    BudgetCycleType, BudgetPeriod, Category, CategoryType,
    MovementRole,
    Transaction, TransactionItem, TransactionType,
)
from app.services.kpis import get_monthly_flow_diagram


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _seed(session_factory):
    """Dec 2026: opening available 12,000 (bank 10,000 + cash 2,000;
    reserved 500 excluded). Income 5,000 to bank, expense 2,000
    from bank, transfer 1,000 bank->cash (nets zero on available),
    transfer 700 bank->reserved (leaves available), CC expense
    item 300 with no available movement (lands in other)."""
    with session_factory.begin() as db:
        bank = Account(name="Bank", kind=AccountKind.ASSET,
                       subtype="BANK", opening_balance=10_000,
                       opening_date=date(2026, 11, 1))
        cash = Account(name="Cash", kind=AccountKind.ASSET,
                       subtype="CASH", opening_balance=2_000,
                       opening_date=date(2026, 11, 1))
        reserve = Account(name="Reserve", kind=AccountKind.ASSET,
                          subtype="SAVINGS", is_reserved=True,
                          opening_balance=500,
                          opening_date=date(2026, 11, 1))
        cat = Category(name="Living", tx_type=CategoryType.EXPENSE)
        config = BudgetConfig(id=1,
                              cycle_type=BudgetCycleType.CALENDAR_MONTH)
        db.add_all([bank, cash, reserve, cat, config])
        db.flush()
        period = BudgetPeriod(budget_config_id=1,
                              start_date=date(2026, 1, 1),
                              end_date=date(2027, 12, 31), overall_limit=0)
        db.add(period)
        db.flush()

        def tx(tx_type, day, amount=None, movements=()):
            row = Transaction(tx_type=tx_type, tx_date=day,
                              description=tx_type.value,
                              budget_period_id=period.id)
            db.add(row)
            db.flush()
            if amount is not None:
                db.add(TransactionItem(transaction_id=row.id,
                                       category_id=cat.id,
                                       amount=amount))
            for account, delta in movements:
                db.add(AccountMovement(
                    transaction_id=row.id, account_id=account.id,
                    role=(MovementRole.SOURCE if delta < 0
                          else MovementRole.DESTINATION),
                    balance_delta=delta))
            return row

        tx(TransactionType.INCOME, date(2026, 12, 5), 5_000,
           [(bank, 5_000)])
        tx(TransactionType.EXPENSE, date(2026, 12, 6), 2_000,
           [(bank, -2_000)])
        tx(TransactionType.TRANSFER, date(2026, 12, 7), None,
           [(bank, -1_000), (cash, 1_000)])
        tx(TransactionType.TRANSFER, date(2026, 12, 8), None,
           [(bank, -700), (reserve, 700)])
        tx(TransactionType.EXPENSE, date(2026, 12, 9), 300, [])
        # Previous month must not leak into December figures.
        tx(TransactionType.INCOME, date(2026, 11, 20), 9_999,
           [(bank, 9_999)])


def test_monthly_flow_reconciles_and_separates_transfers(session_factory):
    _seed(session_factory)
    result = get_monthly_flow_diagram(
        as_of=date(2026, 12, 28), session_factory=session_factory)
    # Opening includes the November income movement: 12,000+9,999.
    assert result["opening_available"] == 21_999
    assert result["income"] == 5_000
    assert result["expense"] == 2_300
    assert result["surplus"] == 2_700
    # Internal transfer nets zero; reserved transfer leaves available.
    assert result["transfers_net"] == -700
    assert result["transfers_in"] == 1_000
    assert result["transfers_out"] == 1_700
    # CC expense (300, no available movement) is the residual.
    assert result["other_movements"] == 300
    assert result["closing_available"] == (
        result["opening_available"] + result["income"]
        - result["expense"] + result["transfers_net"]
        + result["other_movements"])
    assert result["closing_available"] == 24_299
    assert result["label"] == "Dec 2026"
    assert result["is_partial"] is True


def test_monthly_flow_empty_and_endpoint_shape(session_factory):
    result = miniapp.miniapp_insights_monthly_flow(
        x_telegram_init_data="x", session_factory=session_factory)
    assert result["opening_available"] == 0
    assert result["closing_available"] == 0
    assert result["income"] == result["expense"] == 0
    assert result["transfers_net"] == result["other_movements"] == 0
    assert isinstance(result["period_start"], str)
    assert isinstance(result["as_of"], str)
