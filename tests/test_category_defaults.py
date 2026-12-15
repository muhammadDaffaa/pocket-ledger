from datetime import date

import pytest
from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.api.dependencies import get_session_factory
from app.db import SessionLocal
from app.main import app
from app.models.domain import Category, CategoryType, Transaction, TransactionItem
from app.seed import run
from app.services.transactions import ItemInput, PaymentInput, create_expense


def test_default_categories_are_additive_idempotent_and_keep_inactive_state(session_factory, ledger):
    with session_factory.begin() as db:
        db.add(Category(name="User-created", tx_type=CategoryType.EXPENSE))
        salary = db.scalar(
            select(Category).where(
                Category.name == "Salary",
                Category.tx_type == CategoryType.INCOME,
            )
        )
        salary.active = False

    run(session_factory=session_factory)
    run(session_factory=session_factory)

    expected = {
        ("Salary", CategoryType.INCOME),
        ("Core Living", CategoryType.EXPENSE),
        ("Food", CategoryType.EXPENSE),
        ("Groceries", CategoryType.EXPENSE),
        ("Transport", CategoryType.EXPENSE),
        ("Lifestyle", CategoryType.EXPENSE),
        ("Obligation", CategoryType.EXPENSE),
        ("Health", CategoryType.EXPENSE),
        ("Financial Allocation", CategoryType.ALLOCATION),
        ("Future / Sinking Fund", CategoryType.ALLOCATION),
        ("Baby Needs", CategoryType.EXPENSE),
        ("Charity", CategoryType.EXPENSE),
        ("User-created", CategoryType.EXPENSE),
    }
    with session_factory() as db:
        categories = db.scalars(select(Category)).all()
        pairs = [(category.name, category.tx_type) for category in categories]
        assert expected <= set(pairs)
        assert len(pairs) == len(set(pairs))
        assert db.scalar(
            select(func.count()).select_from(Category).where(
                Category.name == "Salary",
                Category.tx_type == CategoryType.INCOME,
            )
        ) == 1
        assert not db.scalar(
            select(Category.active).where(
                Category.name == "Salary",
                Category.tx_type == CategoryType.INCOME,
            )
        )


@pytest.fixture
def category_source_client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_session_factory, None)


def test_category_master_drives_transaction_and_spending_plan_flows(
    category_source_client,
    ledger,
    session_factory,
):
    period = category_source_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert period.status_code == 303
    created = category_source_client.post(
        "/settings/categories",
        data={"name": "Pet Care", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        category = db.scalar(
            select(Category).where(
                Category.name == "Pet Care",
                Category.tx_type == CategoryType.EXPENSE,
            )
        )
        assert category is not None and category.active
        category_id = category.id

    transaction_form = category_source_client.get("/transactions/new")
    spending_plan = category_source_client.get("/budgeting")
    assert "Pet Care" in transaction_form.text
    assert "Pet Care" in spending_plan.text

    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(category_id, 125)],
        payments=[PaymentInput(ledger["bank"], 125)],
        session_factory=session_factory,
    )
    deactivated = category_source_client.post(
        f"/settings/categories/{category_id}",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert deactivated.status_code == 303

    assert "Pet Care" not in category_source_client.get("/transactions/new").text
    assert "Pet Care" not in category_source_client.get("/budgeting").text
    history = category_source_client.get("/transactions", params={"tx_type": "EXPENSE"})
    assert history.status_code == 200 and "Pet Care" in history.text
    with session_factory() as db:
        item = db.scalar(
            select(TransactionItem).where(TransactionItem.category_id == category_id)
        )
        assert item is not None
        assert db.get(Transaction, item.transaction_id).budget_period_id == ledger["period"]