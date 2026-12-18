"""USD account: cents stored, excluded from IDR totals, no FX (19 Dec 2026)."""
from datetime import date

import pytest

from app.models.domain import Account, AccountKind, BudgetConfig, BudgetCycleType, BudgetPeriod, Category, CategoryType
from app.services.kpis import get_financial_position, get_kpis
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_balance_correction,
    create_expense,
    create_transfer,
)
from features.telegram.formatting import format_money, format_usd_cents
from features.telegram.menu import _balance_body


@pytest.fixture
def usd_ledger(session_factory):
    with session_factory.begin() as db:
        bank = Account(name="BCA", kind=AccountKind.ASSET, subtype="BANK",
                       opening_balance=1_000_000, opening_date=date(2026, 11, 1))
        us = Account(name="Investment US Stock", kind=AccountKind.ASSET,
                     subtype="INVESTMENT", currency="USD", opening_balance=0,
                     opening_date=date(2026, 12, 4))
        cat = Category(name="Food", tx_type=CategoryType.EXPENSE)
        db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.CALENDAR_MONTH))
        db.flush()
        period = BudgetPeriod(budget_config_id=1, start_date=date(2026, 12, 1),
                              end_date=date(2026, 12, 31), overall_limit=0)
        db.add_all([bank, us, cat, period])
        db.flush()
        ids = (bank.id, us.id, cat.id, period.id)
    create_balance_correction(
        tx_date=date(2026, 12, 4), account_id=ids[1], amount=4999,
        reason="AMDY 1.414987226 sh @ $35.22", classification="OPENING",
        session_factory=session_factory)
    return ids


def test_usd_excluded_from_idr_totals(session_factory, usd_ledger):
    pos = get_financial_position(as_of=date(2026, 12, 19),
                                 session_factory=session_factory)
    assert pos["tracked_assets"] == 1_000_000
    assert pos["available_balance"] == 1_000_000
    assert pos["tracked_net_worth"] == 1_000_000
    assert pos["foreign_assets"] == {"USD": 4999}
    us = [a for a in pos["asset_accounts"] if a["currency"] == "USD"][0]
    assert us["balance_as_of"] == 4999
    kpis = get_kpis(start_date=date(2026, 12, 1), end_date=date(2026, 12, 19),
                    session_factory=session_factory)
    assert kpis.net_worth == 1_000_000
    assert kpis.cashflow == 0


def test_usd_rejects_expense_and_transfer(session_factory, usd_ledger):
    bank_id, us_id, cat_id, period_id = usd_ledger
    with pytest.raises(TransactionValidationError, match="USD account"):
        create_expense(tx_date=date(2026, 12, 19), budget_period_id=period_id,
                       items=[ItemInput(category_id=cat_id, amount=100)],
                       payments=[PaymentInput(account_id=us_id, amount=100)],
                       session_factory=session_factory)
    with pytest.raises(TransactionValidationError, match="USD account"):
        create_transfer(tx_date=date(2026, 12, 19), amount=100,
                        source_account_id=bank_id,
                        destination_account_id=us_id,
                        session_factory=session_factory)


def test_format_and_telegram_body(session_factory, usd_ledger):
    assert format_usd_cents(4999) == "$49.99"
    assert format_usd_cents(-123456) == "-$1,234.56"
    assert format_money(4999, "USD") == "$49.99"
    assert format_money(4999, "IDR") == "Rp4.999"
    pos = get_financial_position(as_of=date(2026, 12, 19),
                                 session_factory=session_factory)
    body = _balance_body(pos)
    assert "Investment US Stock — $49.99" in body
    assert "US assets — $49.99 (separate, not converted)" in body
    assert "Total assets — Rp1.000.000" in body
