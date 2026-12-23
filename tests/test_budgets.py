from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.domain import (
    BudgetCategoryLimit,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Transaction,
    TransactionType,
)
from app.services.budgets import (
    budget_period_dates,
    ensure_budget_period,
    next_budget_period_dates,
)
from app.services.transactions import ItemInput, PaymentInput, create_expense, create_income


def configure_cycle(session_factory, cycle_type, payday_anchor):
    with session_factory.begin() as db:
        config = db.get(BudgetConfig, 1)
        config.cycle_type = cycle_type
        config.payday_anchor = payday_anchor


def test_calendar_month_period(session_factory, ledger):
    configure_cycle(session_factory, BudgetCycleType.CALENDAR_MONTH, None)
    assert budget_period_dates(
        cycle_type=BudgetCycleType.CALENDAR_MONTH,
        payday_anchor=None,
        reference_date=date(2026, 11, 17),
    ) == (date(2026, 11, 1), date(2026, 11, 30))
    period_id = ensure_budget_period(
        reference_date=date(2026, 11, 17), session_factory=session_factory
    )
    with session_factory() as db:
        period = db.get(BudgetPeriod, period_id)
        assert (period.start_date, period.end_date) == (
            date(2026, 11, 1),
            date(2026, 11, 30),
        )


def test_payday_anchor_25_and_period_is_stable(session_factory, ledger):
    previous_id = ensure_budget_period(
        reference_date=date(2026, 11, 23), session_factory=session_factory
    )
    current_id = ensure_budget_period(
        reference_date=date(2026, 11, 25), overall_limit=50_000, session_factory=session_factory
    )
    assert budget_period_dates(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=25,
        reference_date=date(2026, 11, 23),
    ) == (date(2026, 10, 25), date(2026, 11, 24))
    assert budget_period_dates(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=25,
        reference_date=date(2026, 11, 25),
    ) == (date(2026, 11, 25), date(2026, 12, 24))
    assert ensure_budget_period(
        reference_date=date(2026, 11, 25), overall_limit=90_000, session_factory=session_factory
    ) == current_id
    with session_factory() as db:
        previous = db.get(BudgetPeriod, previous_id)
        current = db.get(BudgetPeriod, current_id)
        assert (previous.start_date, previous.end_date) == (
            date(2026, 10, 25),
            date(2026, 11, 24),
        )
        assert (current.start_date, current.end_date, current.overall_limit) == (
            date(2026, 11, 25),
            date(2026, 12, 24),
            100_000,
        )


@pytest.mark.parametrize("anchor", [29, 30, 31])
def test_payday_anchor_short_month_fallback(anchor):
    assert budget_period_dates(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=anchor,
        reference_date=date(2027, 2, 28),
    )[0] == date(2027, 2, 28)


def test_payday_anchor_29_uses_leap_day_in_leap_year():
    assert budget_period_dates(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=29,
        reference_date=date(2028, 2, 29),
    ) == (date(2028, 2, 29), date(2028, 3, 28))


def test_payday_cycle_crosses_year_boundary():
    assert budget_period_dates(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=25,
        reference_date=date(2027, 1, 10),
    ) == (date(2026, 12, 25), date(2027, 1, 24))


def test_next_payday_cycle_starts_after_previous_end_and_uses_current_anchor():
    assert next_budget_period_dates(
        previous_end_date=date(2026, 11, 24),
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=25,
    ) == (date(2026, 11, 25), date(2026, 12, 24))
    assert next_budget_period_dates(
        previous_end_date=date(2026, 12, 24),
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=28,
    ) == (date(2026, 12, 28), date(2027, 1, 27))
    assert next_budget_period_dates(
        previous_end_date=date(2027, 1, 27),
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=31,
    ) == (date(2027, 1, 31), date(2027, 2, 27))


def test_next_calendar_month_cycle_starts_after_previous_end():
    assert next_budget_period_dates(
        previous_end_date=date(2026, 11, 30),
        cycle_type=BudgetCycleType.CALENDAR_MONTH,
        payday_anchor=None,
    ) == (date(2026, 12, 1), date(2026, 12, 31))


def test_early_salary_does_not_shift_configured_cycle(session_factory, ledger):
    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ledger["bank"],
        received_amount=1_000,
        items=[ItemInput(ledger["salary"], 1_000)],
        session_factory=session_factory,
    )
    period_id = ensure_budget_period(
        reference_date=date(2026, 11, 25), session_factory=session_factory
    )
    with session_factory() as db:
        period = db.get(BudgetPeriod, period_id)
        assert (period.start_date, period.end_date) == (
            date(2026, 11, 25),
            date(2026, 12, 24),
        )


def test_actual_date_can_be_assigned_to_explicit_future_cycle(session_factory, ledger):
    period_id = ensure_budget_period(
        reference_date=date(2026, 11, 25), session_factory=session_factory
    )
    transaction_id = create_expense(
        tx_date=date(2026, 11, 23),
        budget_period_id=period_id,
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        period = db.get(BudgetPeriod, transaction.budget_period_id)
        assert transaction.tx_date == date(2026, 11, 23)
        assert (period.start_date, period.end_date) == (
            date(2026, 11, 25),
            date(2026, 12, 24),
        )


@pytest.mark.parametrize("tx_type", [TransactionType.INCOME, TransactionType.TRANSFER])
def test_non_expense_transaction_can_have_budget_period(session_factory, ledger, tx_type):
    # Alex, 23 Dec 2026: explicit cycle assignment for every type,
    # including salary landing before payday.
    with session_factory.begin() as db:
        tx = Transaction(
            tx_type=tx_type,
            tx_date=date(2026, 11, 23),
            budget_period_id=ledger["period"],
        )
        db.add(tx)
        db.flush()
        assert tx.budget_period_id == ledger["period"]


def test_category_limit_cannot_be_negative(session_factory, ledger):
    with pytest.raises(IntegrityError):
        with session_factory.begin() as db:
            db.add(
                BudgetCategoryLimit(
                    budget_period_id=ledger["period"],
                    category_id=ledger["food"],
                    amount_limit=-1,
                )
            )


def test_overall_limit_cannot_be_negative(session_factory, ledger):
    with pytest.raises(IntegrityError):
        with session_factory.begin() as db:
            db.add(
                BudgetPeriod(
                    budget_config_id=1,
                    start_date=date(2027, 1, 1),
                    end_date=date(2027, 1, 31),
                    overall_limit=-1,
                )
            )


def test_budget_period_generation_does_not_duplicate(session_factory, ledger):
    before_count = None
    with session_factory() as db:
        before_count = db.scalar(select(func.count()).select_from(BudgetPeriod))
    first = ensure_budget_period(
        reference_date=date(2026, 11, 25), session_factory=session_factory
    )
    second = ensure_budget_period(
        reference_date=date(2026, 11, 25), session_factory=session_factory
    )
    with session_factory() as db:
        after_count = db.scalar(select(func.count()).select_from(BudgetPeriod))
    assert first == second
    assert after_count == before_count