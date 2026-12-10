from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, enforce_sqlite_foreign_keys
from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
)


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    enforce_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def ledger(session_factory):
    with session_factory.begin() as db:
        bank = Account(
            name="Test Bank",
            kind=AccountKind.ASSET,
            subtype="BANK",
            opening_balance=10_000,
            opening_date=date(2026, 11, 1),
        )
        cash = Account(
            name="Test Cash",
            kind=AccountKind.ASSET,
            subtype="CASH",
            opening_balance=2_000,
            opening_date=date(2026, 11, 1),
        )
        reserved = Account(
            name="Test Reserve",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=500,
            opening_date=date(2026, 11, 1),
        )
        card = Account(
            name="Test Card",
            kind=AccountKind.LIABILITY,
            subtype="CREDIT_CARD",
            opening_balance=1_000,
            opening_date=date(2026, 11, 1),
        )
        debt = Account(
            name="Test Debt",
            kind=AccountKind.LIABILITY,
            subtype="PERSONAL_DEBT",
            opening_balance=5_000,
            opening_date=date(2026, 11, 1),
        )
        inactive_account = Account(
            name="Inactive Account",
            kind=AccountKind.ASSET,
            subtype="BANK",
            active=False,
            opening_date=date(2026, 11, 1),
        )
        food = Category(name="Food", tx_type=CategoryType.EXPENSE)
        household = Category(name="Household", tx_type=CategoryType.EXPENSE)
        salary = Category(name="Salary", tx_type=CategoryType.INCOME)
        inactive_category = Category(
            name="Inactive Expense",
            tx_type=CategoryType.EXPENSE,
            active=False,
        )
        config = BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25)
        db.add_all(
            [
                bank,
                cash,
                reserved,
                card,
                debt,
                inactive_account,
                food,
                household,
                salary,
                inactive_category,
                config,
            ]
        )
        db.flush()
        period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=date(2026, 11, 25),
            end_date=date(2026, 12, 24),
            overall_limit=100_000,
        )
        db.add(period)
        db.flush()
        ids = {
            "bank": bank.id,
            "cash": cash.id,
            "reserved": reserved.id,
            "card": card.id,
            "debt": debt.id,
            "inactive_account": inactive_account.id,
            "food": food.id,
            "household": household.id,
            "salary": salary.id,
            "inactive_category": inactive_category.id,
            "period": period.id,
        }
    return ids