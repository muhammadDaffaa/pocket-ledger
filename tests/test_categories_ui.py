from datetime import date

import pytest
from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.api.dependencies import get_session_factory
from app.main import app
from app.models.domain import (
    AccountMovement,
    Category,
    CategoryType,
    Transaction,
    TransactionItem,
)
from app.services.transactions import ItemInput, PaymentInput, create_expense
from app.services.settings import create_category


@pytest.fixture
def category_client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_session_factory, None)


def test_category_creation_defaults_active_and_rejects_duplicate(category_client, session_factory):
    created = category_client.post(
        "/settings/categories",
        data={"name": "Transit", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        category = db.scalar(
            select(Category).where(
                Category.name == "Transit",
                Category.tx_type == CategoryType.EXPENSE,
            )
        )
        assert category is not None and category.active is True

    duplicate = category_client.post(
        "/settings/categories",
        data={"name": "Transit", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert duplicate.status_code == 422
    assert "already exists" in duplicate.text

    same_name_other_type = category_client.post(
        "/settings/categories",
        data={"name": "Transit", "tx_type": "INCOME"},
        follow_redirects=False,
    )
    assert same_name_other_type.status_code == 303

    blank_name = category_client.post(
        "/settings/categories",
        data={"name": "   ", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert blank_name.status_code == 422
    with session_factory() as db:
        matching = db.scalars(select(Category).where(Category.name == "Transit")).all()
        assert len(matching) == 2
        assert {category.tx_type for category in matching} == {
            CategoryType.EXPENSE,
            CategoryType.INCOME,
        }


def test_deactivation_preserves_history_and_rejects_new_transaction(
    category_client,
    ledger,
    session_factory,
):
    create_expense(
        tx_date=date(2026, 11, 23),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )

    deactivated = category_client.post(
        f"/settings/categories/{ledger['food']}",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert deactivated.status_code == 303

    with session_factory() as db:
        category = db.get(Category, ledger["food"])
        assert category is not None and category.active is False
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1
        item = db.scalar(select(TransactionItem))
        assert item.category_id == ledger["food"]

    history = category_client.get(
        "/transactions",
        params={"tx_type": "EXPENSE"},
    )
    assert history.status_code == 200 and "Food" in history.text
    new_transaction_form = category_client.get("/transactions/new")
    assert new_transaction_form.status_code == 200 and "Food" not in new_transaction_form.text
    settings = category_client.get("/settings")
    assert settings.status_code == 200 and "Visible" in settings.text and "Food" in settings.text

    rejected = category_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-24",
            "budget_period_id": str(ledger["period"]),
            "item_category_id": str(ledger["food"]),
            "item_amount": "50",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "50",
        },
    )
    assert rejected.status_code == 422
    assert "Category is inactive" in rejected.text
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 1


def test_category_http_create_supports_child_and_consumers(
    category_client, ledger, session_factory
):
    child_name = "HTTP Milk Child"
    created = category_client.post(
        "/settings/categories/batch",
        data={
            "name": [child_name],
            "tx_type": ["EXPENSE"],
            "parent_category_id": [str(ledger["food"])],
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        child = db.scalar(select(Category).where(Category.name == child_name))
        assert child is not None
        assert child.parent_category_id == ledger["food"]
        child_id = child.id

    settings = category_client.get("/settings")
    assert settings.status_code == 200
    assert "Parent Category" in settings.text
    assert "Edit Category" in settings.text
    assert child_name in settings.text

    transaction_form = category_client.get("/transactions/new")
    assert transaction_form.status_code == 200
    assert f'value="{child_id}" data-parent-category="{ledger["food"]}"' in transaction_form.text

    budgeting = category_client.get(
        "/budgeting",
        params={
            "edit_period": ledger["period"],
            "edit_section": "spending",
            "parent_category_id": ledger["food"],
        },
    )
    assert budgeting.status_code == 200
    assert child_name in budgeting.text
    assert f'name="child_category_id" value="{child_id}"' in budgeting.text


def test_category_http_hierarchy_rejections_are_atomic(
    category_client, ledger, session_factory
):
    inactive = create_category(
        name="Inactive Parent",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    from app.services.settings import update_category_active
    update_category_active(inactive, active=False, session_factory=session_factory)
    existing_child = create_category(
        name="Existing Child",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )

    invalid_requests = [
        {"name": "Missing Parent Child", "tx_type": "EXPENSE", "parent_category_id": "999999"},
        {"name": "Inactive Parent Child", "tx_type": "EXPENSE", "parent_category_id": str(inactive)},
        {"name": "Wrong Type Child", "tx_type": "INCOME", "parent_category_id": str(ledger["food"])},
        {"name": "Grandchild", "tx_type": "EXPENSE", "parent_category_id": str(existing_child)},
    ]
    with session_factory() as db:
        before = db.scalar(select(func.count()).select_from(Category))
    for data in invalid_requests:
        response = category_client.post(
            "/settings/categories", data=data, follow_redirects=False
        )
        assert response.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Category)) == before

    self_parent = category_client.post(
        f"/settings/categories/{ledger['food']}",
        data={
            "name": "Food",
            "tx_type": "EXPENSE",
            "parent_category_id": str(ledger["food"]),
        },
        follow_redirects=False,
    )
    assert self_parent.status_code == 422
    assert "own parent" in self_parent.text

    circular = category_client.post(
        f"/settings/categories/{ledger['food']}",
        data={
            "name": "Food",
            "tx_type": "EXPENSE",
            "parent_category_id": str(existing_child),
        },
        follow_redirects=False,
    )
    assert circular.status_code == 422
    with session_factory() as db:
        assert db.get(Category, ledger["food"]).parent_category_id is None


def test_category_edit_route_updates_valid_child_without_reparenting_automatically(
    category_client, ledger, session_factory
):
    child = create_category(
        name="Editable Child",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    response = category_client.post(
        f"/settings/categories/{child}",
        data={
            "name": "Edited Child",
            "tx_type": "EXPENSE",
            "parent_category_id": str(ledger["food"]),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with session_factory() as db:
        category = db.get(Category, child)
        assert category.name == "Edited Child"
        assert category.parent_category_id == ledger["food"]