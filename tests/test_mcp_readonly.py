"""MCP read-only prototype guards + tool behaviour on a dummy DB."""

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import mcp_readonly
from app.db import Base
from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
    Transaction,
    TransactionItem,
    TransactionType,
)


@pytest.fixture
def dummy_db(tmp_path, monkeypatch):
    path = tmp_path / mcp_readonly.TEST_DB_FILENAME
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    today = mcp_readonly._today()
    with factory.begin() as db:
        db.add(Account(
            name="Dummy Bank", kind=AccountKind.ASSET, subtype="BANK",
            opening_balance=100_000, opening_date=today - timedelta(days=30),
        ))
        config = BudgetConfig(
            id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25,
        )
        db.add(config)
        db.flush()
        period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=today - timedelta(days=5),
            end_date=today + timedelta(days=25),
            overall_limit=0,
        )
        db.add(period)
        category = Category(name="Food", tx_type=CategoryType.EXPENSE)
        db.add(category)
        db.flush()
        tx = Transaction(
            tx_type=TransactionType.EXPENSE, tx_date=today,
            description="Dummy kopi", budget_period_id=period.id,
        )
        db.add(tx)
        db.flush()
        db.add(TransactionItem(
            transaction_id=tx.id, category_id=category.id,
            description="kopi", amount=15_000,
        ))
    engine.dispose()
    monkeypatch.setenv("PL_MCP_DB_PATH", str(path))
    mcp_readonly._factory = None
    mcp_readonly._factory_path = None
    yield path
    mcp_readonly._factory = None
    mcp_readonly._factory_path = None


def test_refuses_non_test_database(tmp_path, monkeypatch):
    prod = tmp_path / "pocket_ledger.db"
    prod.touch()
    monkeypatch.setenv("PL_MCP_DB_PATH", str(prod))
    with pytest.raises(RuntimeError, match="non-TEST"):
        mcp_readonly._db_path()


def test_refuses_missing_token(monkeypatch, dummy_db):
    monkeypatch.delenv("PL_MCP_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="PL_MCP_TOKEN"):
        mcp_readonly.create_app()


def test_tools_read_dummy_data(dummy_db):
    balance = mcp_readonly.get_balance_summary()
    assert balance["environment"] == "TEST"
    assert balance["available_balance_idr"] == 100_000
    assert balance["asset_accounts"][0]["name"] == "Dummy Bank"

    budget = mcp_readonly.get_budget_status()
    assert budget["has_period"] is True

    obligations = mcp_readonly.get_upcoming_obligations(days=30)
    assert obligations["environment"] == "TEST"
    assert obligations["remaining_count"] == 0

    found = mcp_readonly.search_transactions(query="kopi", limit=5)
    assert found["returned"] == 1
    assert found["transactions"][0]["items_total"] == 15_000


def test_connection_is_read_only(dummy_db):
    factory = mcp_readonly.session_factory()
    with factory() as db:
        with pytest.raises(Exception):
            db.execute(
                Transaction.__table__.insert().values(
                    tx_type="EXPENSE", tx_date=date(2026, 12, 28),
                )
            )
            db.commit()
