from datetime import date

import pytest
from sqlalchemy import func, select

from app.models.domain import Account, BudgetConfig, Category
from app.services.settings import (
    AccountInput,
    CategoryInput,
    SettingsValidationError,
    create_accounts,
    create_categories,
    update_account_opening,
    update_account_settings,
    update_budget_config,
    update_category_active,
    update_category,
)
from app.services.transactions import create_transfer
from app.models.domain import (
    AccountKind,
    AccountMovement,
    BudgetCycleType,
    CategoryType,
    Transaction,
)


def test_settings_services_update_budget_and_catalog(session_factory, ledger):
    update_account_settings(
        ledger["bank"], is_reserved=True, session_factory=session_factory
    )
    update_category_active(
        ledger["food"], active=False, session_factory=session_factory
    )
    update_budget_config(
        cycle_type=BudgetCycleType.CALENDAR_MONTH,
        payday_anchor=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).is_reserved is True
        assert db.get(Category, ledger["food"]).active is False
        config = db.get(BudgetConfig, 1)
        assert (config.cycle_type, config.payday_anchor) == (
            BudgetCycleType.CALENDAR_MONTH,
            None,
        )


def test_account_batch_is_atomic_and_has_no_ledger_side_effects(session_factory):
    account_rows = [
        AccountInput("Bank", AccountKind.ASSET, "BANK", 10_000_000, date(2026, 11, 17)),
        AccountInput("Cash", AccountKind.ASSET, "CASH", 500_000, date(2026, 11, 17)),
        AccountInput("Credit Card", AccountKind.LIABILITY, "CREDIT_CARD", 0, date(2026, 11, 17)),
        AccountInput("Personal Debt", AccountKind.LIABILITY, "PERSONAL_DEBT", 500_000, date(2026, 11, 17)),
        AccountInput("Tabungan Anak", AccountKind.ASSET, "SAVINGS_FUND", 0, date(2026, 11, 17)),
        AccountInput("Dana Darurat", AccountKind.ASSET, "SAVINGS_FUND", 0, date(2026, 11, 17)),
    ]
    created_ids = create_accounts(account_rows, session_factory=session_factory)
    with session_factory() as db:
        assert len(created_ids) == 6
        assert db.scalar(select(func.count()).select_from(Account)) == 6
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_account_batch_invalid_or_duplicate_row_creates_none(session_factory):
    valid_row = AccountInput("Valid Account", AccountKind.ASSET, "BANK", 0, date(2026, 11, 17))
    with pytest.raises(SettingsValidationError, match="negative"):
        create_accounts(
            [
                valid_row,
                AccountInput("Invalid Account", AccountKind.ASSET, "CASH", -1, date(2026, 11, 17)),
            ],
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 0

    create_accounts([valid_row], session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="already exists"):
        create_accounts(
            [
                AccountInput("Another Account", AccountKind.ASSET, "CASH", 0, date(2026, 11, 17)),
                valid_row,
            ],
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert [account.name for account in db.scalars(select(Account).order_by(Account.id))] == [
            "Valid Account"
        ]


def test_category_batch_is_atomic_for_valid_blank_and_duplicate_rows(session_factory):
    created_ids = create_categories(
        [
            CategoryInput("Salary", CategoryType.INCOME),
            CategoryInput("Food", CategoryType.EXPENSE),
            CategoryInput("Baby Needs", CategoryType.EXPENSE),
        ],
        session_factory=session_factory,
    )
    assert len(created_ids) == 3

    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Category)) == 3

    with pytest.raises(SettingsValidationError, match="required"):
        create_categories(
            [CategoryInput("Would Be Added", CategoryType.EXPENSE), CategoryInput(" ", CategoryType.INCOME)],
            session_factory=session_factory,
        )
    with pytest.raises(SettingsValidationError, match="already exists"):
        create_categories(
            [
                CategoryInput("Would Also Be Added", CategoryType.EXPENSE),
                CategoryInput("Food", CategoryType.EXPENSE),
            ],
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Category)) == 3


def test_category_hierarchy_edit_validation_preserves_roots(
    session_factory, ledger
):
    second_parent = create_categories(
        [CategoryInput("Other Parent", CategoryType.EXPENSE)],
        session_factory=session_factory,
    )[0]
    child = create_categories(
        [
            CategoryInput(
                "Child",
                CategoryType.EXPENSE,
                parent_category_id=ledger["food"],
            )
        ],
        session_factory=session_factory,
    )[0]

    update_category(
        child,
        name="Renamed Child",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=second_parent,
        session_factory=session_factory,
    )
    with session_factory() as db:
        updated = db.get(Category, child)
        assert updated.name == "Renamed Child"
        assert updated.parent_category_id == second_parent
        assert db.get(Category, ledger["food"]).parent_category_id is None

    with pytest.raises(SettingsValidationError, match="own parent"):
        update_category(
            child,
            name="Self",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=child,
            session_factory=session_factory,
        )
    with pytest.raises(SettingsValidationError, match="must remain a root"):
        update_category(
            second_parent,
            name="Other Parent",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=ledger["food"],
            session_factory=session_factory,
        )

def test_account_opening_values_lock_after_movements(session_factory, ledger):
    update_account_opening(
        ledger["bank"],
        opening_balance=11_000,
        opening_date=date(2026, 11, 2),
        session_factory=session_factory,
    )
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert (bank.opening_balance, bank.opening_date) == (11_000, date(2026, 11, 2))

    create_transfer(
        tx_date=date(2026, 11, 17),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=100,
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="movements exist"):
        update_account_opening(
            ledger["bank"],
            opening_balance=12_000,
            opening_date=date(2026, 11, 3),
            session_factory=session_factory,
        )
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert (bank.opening_balance, bank.opening_date) == (11_000, date(2026, 11, 2))