from datetime import date

import pytest
from sqlalchemy import func, select

from app.models.domain import Account, AccountKind, AccountMovement, Category, CategoryType, TransactionItem
from app.services.settings import (
    SettingsValidationError,
    create_account,
    create_category,
    delete_account,
    delete_category,
    update_account_settings,
)
from app.services.transactions import ItemInput, PaymentInput, TransactionValidationError, create_expense, create_transfer


def test_category_delete_only_when_unreferenced(session_factory, ledger):
    unused_id = create_category(
        name="Unused",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    delete_category(unused_id, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Category, unused_id) is None

    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="deactivate it instead"):
        delete_category(ledger["food"], session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Category, ledger["food"]).active is True
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1

    with pytest.raises(SettingsValidationError, match="does not exist"):
        delete_category(999999, session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="does not exist"):
        delete_category(999999, session_factory=session_factory)


def test_account_create_delete_and_delete_guards(session_factory, ledger):
    new_id = create_account(
        name="Temporary",
        kind=AccountKind.ASSET,
        subtype="CASH",
        opening_balance=250,
        opening_date=date(2026, 11, 1),
        session_factory=session_factory,
    )
    with session_factory() as db:
        new_account = db.get(Account, new_id)
        assert new_account.opening_balance == 250
        assert new_account.active is True
    delete_account(new_id, session_factory=session_factory)

    create_transfer(
        tx_date=date(2026, 11, 26),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=100,
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="ledger history"):
        delete_account(ledger["bank"], session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]) is not None
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 2


def test_account_active_state_controls_new_transactions(session_factory, ledger):
    update_account_settings(
        ledger["bank"], active=False, session_factory=session_factory
    )
    with pytest.raises(TransactionValidationError, match="inactive"):
        create_transfer(
            tx_date=date(2026, 11, 26),
            source_account_id=ledger["bank"],
            destination_account_id=ledger["cash"],
            amount=100,
            session_factory=session_factory,
        )
    update_account_settings(
        ledger["bank"], active=True, session_factory=session_factory
    )
    create_transfer(
        tx_date=date(2026, 11, 26),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=100,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).active is True