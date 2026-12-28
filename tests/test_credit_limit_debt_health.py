"""CC credit limit + debt-vs-income (Alex, 28 Dec 2026)."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import (
    Account, AccountKind, BudgetConfig, BudgetCycleType, BudgetPeriod,
    Category, CategoryType,
    RecurringObligation, Transaction, TransactionItem, TransactionType,
)
from app.services.debt_health import get_debt_health
from app.services.kpis import get_financial_position
from app.services.settings import (
    SettingsValidationError, create_account, update_account_details,
)


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)


def _cc(session_factory, owed=2_748_354, limit=None):
    return create_account(
        name="CC BCA", kind=AccountKind.LIABILITY, subtype="CREDIT_CARD",
        opening_balance=owed, opening_date=date(2026, 12, 1),
        credit_limit=limit, session_factory=session_factory)


def test_limit_set_clear_and_utilization(session_factory):
    cc = _cc(session_factory)
    pos = get_financial_position(as_of=date(2026, 12, 28),
                                 session_factory=session_factory)
    row = pos["liability_accounts"][0]
    assert row["credit_limit"] is None
    assert row["utilization_pct"] is None  # empty = no display

    result = miniapp.miniapp_edit_account(
        cc, miniapp.MiniAppAccountEdit(credit_limit=7_000_000),
        x_telegram_init_data="x", session_factory=session_factory)
    assert result["credit_limit"] == 7_000_000
    pos = get_financial_position(as_of=date(2026, 12, 28),
                                 session_factory=session_factory)
    row = pos["liability_accounts"][0]
    assert row["utilization_pct"] == 39.3
    assert row["available_limit"] == 4_251_646

    miniapp.miniapp_edit_account(
        cc, miniapp.MiniAppAccountEdit(credit_limit=None),
        x_telegram_init_data="x", session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, cc).credit_limit is None


def test_limit_validation(session_factory):
    with pytest.raises(SettingsValidationError):
        create_account(name="Bank", kind=AccountKind.ASSET, subtype="BANK",
                       opening_balance=0, opening_date=date(2026, 12, 1),
                       credit_limit=1_000_000,
                       session_factory=session_factory)
    cc = _cc(session_factory, limit=5_000_000)
    with pytest.raises(SettingsValidationError):
        update_account_details(cc, credit_limit=0, update_credit_limit=True,
                               session_factory=session_factory)
    # Subtype away from CREDIT_CARD clears the limit.
    update_account_details(cc, subtype="LOAN",
                           session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, cc).credit_limit is None


def _seed_debt(session_factory, cc_recurring=False):
    cc = _cc(session_factory, limit=7_000_000)
    with session_factory.begin() as db:
        car = Account(name="Car Debt", kind=AccountKind.LIABILITY,
                      subtype="LOAN", opening_balance=115_560_000,
                      opening_date=date(2026, 12, 1))
        bank = Account(name="BCA", kind=AccountKind.ASSET, subtype="BANK",
                       opening_balance=0, opening_date=date(2026, 12, 1))
        salary = Category(name="Salary", tx_type=CategoryType.INCOME)
        db.add_all([car, bank, salary])
        db.flush()
        config = BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY,
                              payday_anchor=25)
        db.add(config)
        db.flush()
        db.add(BudgetPeriod(budget_config_id=config.id,
                            start_date=date(2026, 12, 25),
                            end_date=date(2027, 1, 24), overall_limit=0))
        tx = Transaction(tx_type=TransactionType.INCOME,
                         tx_date=date(2026, 12, 25))
        tx.items.append(TransactionItem(category_id=salary.id,
                                        amount=13_726_774))
        db.add(tx)
        db.add(RecurringObligation(name="Cicilan mobil TAF",
                                   amount=3_210_000, due_day=5,
                                   account_id=car.id))
        if cc_recurring:
            db.add(RecurringObligation(name="CC BCA tagihan",
                                       amount=4_185_669, due_day=3,
                                       account_id=cc))


def test_debt_health_estimate_basis(session_factory):
    _seed_debt(session_factory)
    h = get_debt_health(today=date(2026, 12, 28),
                        session_factory=session_factory)
    assert h["cc_owed"] == 2_748_354
    assert h["total_debt"] == 118_308_354
    assert h["monthly_income"] == 13_726_774
    assert h["income_is_current_cycle"] is True
    assert h["fixed_debt_service"] == 3_210_000
    assert h["cc_debt_service"] == 274_835  # 10% estimate, labelled
    assert h["cc_service_basis"] == "estimate_10pct"
    assert h["monthly_debt_service"] == 3_484_835
    assert h["debt_service_ratio_pct"] == 25.4
    assert h["dsr_status"] == "healthy"
    assert h["total_debt_income_multiple"] == 8.6
    assert h["multiple_status"] == "moderate"


def test_debt_health_recurring_cc_no_double_count(session_factory):
    _seed_debt(session_factory, cc_recurring=True)
    h = get_debt_health(today=date(2026, 12, 28),
                        session_factory=session_factory)
    assert h["cc_service_basis"] == "recurring"
    assert h["cc_debt_service"] == 4_185_669
    # Owed stock is not added on top of the recurring bill.
    assert h["monthly_debt_service"] == 3_210_000 + 4_185_669


def test_debt_health_no_income_ratios_none(session_factory):
    _cc(session_factory)
    h = get_debt_health(today=date(2026, 12, 28),
                        session_factory=session_factory)
    assert h["monthly_income"] is None
    assert h["debt_service_ratio_pct"] is None
    assert h["total_debt_income_multiple"] is None
