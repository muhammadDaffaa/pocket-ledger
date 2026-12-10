from datetime import date

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal, engine
from app.models.domain import Transaction, TransactionItem
from app.services.transactions import ItemInput, PaymentInput, create_expense


def test_application_engine_enables_sqlite_foreign_keys():
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_session_local_enables_sqlite_foreign_keys():
    with SessionLocal() as session:
        assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_test_fixture_enables_sqlite_foreign_keys(session_factory):
    with session_factory() as session:
        assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_foreign_key_rejection_rolls_back_and_valid_flows_remain_compatible(
    session_factory, ledger
):
    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            transaction = Transaction(
                tx_type="EXPENSE",
                tx_date=date(2026, 11, 25),
                budget_period_id=ledger["period"],
            )
            session.add(transaction)
            session.flush()
            session.add(
                TransactionItem(
                    transaction_id=transaction.id,
                    category_id=999_999,
                    amount=100,
                )
            )

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Transaction)) == 0
        assert session.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert session.execute(text("PRAGMA foreign_key_check")).all() == []

    transaction_id = create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 250)],
        payments=[PaymentInput(ledger["bank"], 250)],
        session_factory=session_factory,
    )

    with session_factory() as session:
        transaction = session.get(Transaction, transaction_id)
        item = session.scalar(
            select(TransactionItem).where(
                TransactionItem.transaction_id == transaction_id
            )
        )
        assert transaction is not None
        assert item is not None and item.category_id == ledger["food"]
        assert session.execute(text("PRAGMA foreign_key_check")).all() == []
