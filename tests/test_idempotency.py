"""S2-D durable idempotency tests (isolated DBs only)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.db import Base, enforce_sqlite_foreign_keys
from app.models.domain import IdempotencyRecord, Transaction
from app.services.transactions import (
    IdempotencyConflictError,
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
    create_transfer,
)

TX_DATE = date(2026, 12, 11)


def _expense(factory, ledger, key, amount=250):
    return create_expense(
        tx_date=TX_DATE,
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], amount)],
        payments=[PaymentInput(ledger["bank"], amount)],
        idempotency_key=key,
        session_factory=factory,
    )


def _counts(factory):
    with factory() as db:
        return (
            db.scalar(select(func.count()).select_from(Transaction)),
            db.scalar(select(func.count()).select_from(IdempotencyRecord)),
        )


def test_replay_same_key_same_payload_no_duplicate(session_factory, ledger):
    first = _expense(session_factory, ledger, "key-1")
    second = _expense(session_factory, ledger, "key-1")
    assert first == second
    assert _counts(session_factory) == (1, 1)


def test_same_key_different_payload_rejected(session_factory, ledger):
    _expense(session_factory, ledger, "key-2", amount=250)
    with pytest.raises(IdempotencyConflictError):
        _expense(session_factory, ledger, "key-2", amount=300)
    assert _counts(session_factory) == (1, 1)


def test_failed_validation_rolls_back_record(session_factory, ledger):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE,
            budget_period_id=ledger["period"],
            items=[ItemInput(ledger["food"], 250)],
            payments=[PaymentInput(ledger["bank"], 999)],
            idempotency_key="key-rollback",
            session_factory=session_factory,
        )
    assert _counts(session_factory) == (0, 0)
    # Key remains usable after rollback.
    assert _expense(session_factory, ledger, "key-rollback") is not None
    assert _counts(session_factory) == (1, 1)


def _file_factory(tmp_path, session_factory, name="idem.db"):
    from sqlalchemy import event

    db_file = tmp_path / name
    engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"timeout": 30}
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    enforce_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with session_factory() as src, factory.begin() as dst:
        for table in Base.metadata.sorted_tables:
            rows = [dict(r._mapping) for r in src.execute(select(table))]
            if rows:
                dst.execute(table.insert(), rows)
    return engine, factory


def test_concurrent_duplicate_transfer_single_transaction(
    tmp_path, session_factory, ledger
):
    engine, factory = _file_factory(tmp_path, session_factory, "concurrent.db")

    def submit(_):
        return create_transfer(
            tx_date=TX_DATE,
            source_account_id=ledger["bank"],
            destination_account_id=ledger["cash"],
            amount=500,
            idempotency_key="key-concurrent",
            session_factory=factory,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    assert len(set(results)) == 1
    assert _counts(factory) == (1, 1)
    engine.dispose()


def test_replay_survives_restart_file_db(tmp_path, session_factory, ledger):
    engine, factory = _file_factory(tmp_path, session_factory)
    first = _expense(factory, ledger, "key-restart")
    engine.dispose()
    # Simulated restart: brand-new engine/factory over the same file.
    engine2 = create_engine(f"sqlite:///{tmp_path / 'idem.db'}")
    enforce_sqlite_foreign_keys(engine2)
    factory2 = sessionmaker(bind=engine2, autoflush=False, expire_on_commit=False)
    second = _expense(factory2, ledger, "key-restart")
    assert first == second
    assert _counts(factory2) == (1, 1)
    engine2.dispose()
