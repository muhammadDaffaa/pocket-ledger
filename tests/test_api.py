from datetime import date
import json

from sqlalchemy import func, select
from fastapi.testclient import TestClient
import pytest

from app.api.dependencies import get_session_factory
from app.main import app
from app.models.domain import (
    AccountMovement,
    AuditEvent,
    BalanceCorrection,
    Transaction,
    TransactionItem,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_balance_correction,
    create_expense,
)
from app.services.kpis import (
    get_financial_position,
    get_pay_cycle_trend,
    get_expense_funding_analytics,
)


@pytest.fixture
def client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session_factory, None)


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_api_v1_health_and_openapi_contract(client):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    openapi = schema.json()
    assert "/api/v1/health" in openapi["paths"]
    assert any(tag["name"] == "Health" for tag in openapi["tags"])


def test_catalog_dashboard_and_settings_endpoints(client, ledger):
    assert client.get("/api/accounts").status_code == 200
    assert client.get("/api/categories?tx_type=EXPENSE").status_code == 200
    assert client.get("/api/budgets/periods").status_code == 200
    assert client.get("/api/settings").json()["budget"]["payday_anchor"] == 25
    dashboard = client.get("/api/dashboard").json()
    assert set(dashboard) == {"net_worth", "cashflow", "spending", "available_money"}


def test_expense_endpoint_delegates_to_transaction_service(client, ledger, session_factory):
    response = client.post(
        "/api/transactions/expense",
        json={
            "tx_date": "2026-11-23",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 125}],
            "payments": [{"account_id": ledger["bank"], "amount": 125}],
        },
    )
    assert response.status_code == 201
    assert "transaction_id" in response.json()
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 1
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 1


def test_domain_validation_maps_to_422_without_partial_rows(client, ledger, session_factory):
    response = client.post(
        "/api/transactions/expense",
        json={
            "tx_date": "2026-11-23",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 125}],
            "payments": [{"account_id": ledger["bank"], "amount": 100}],
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Expense items and payments must balance"
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_request_shape_errors_return_422(client):
    response = client.post("/api/transactions/transfer", json={"amount": 50})
    assert response.status_code == 422
    assert "detail" in response.json()


def test_apix02_v1_accounts_contract(client, ledger):
    accounts = client.get("/api/v1/accounts", params={"kind": "ASSET", "active": "true"})
    assert accounts.status_code == 200
    assert all(account["kind"] == "ASSET" for account in accounts.json())

    single = client.get(f"/api/v1/accounts/{ledger['bank']}")
    assert single.status_code == 200
    assert single.json()["id"] == ledger["bank"]

    missing = client.get("/api/v1/accounts/999999")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"

    created = client.post(
        "/api/v1/accounts",
        json={
            "name": "APIX Account",
            "kind": "ASSET",
            "subtype": "CASH",
            "opening_balance": 10,
            "opening_date": "2026-11-26",
        },
    )
    assert created.status_code == 201
    account_id = created.json()["id"]

    deactivated = client.patch(
        f"/api/v1/accounts/{account_id}/active",
        json={"active": False},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["active"] is False

    deleted = client.delete(f"/api/v1/accounts/{account_id}")
    assert deleted.status_code == 204


def test_apix02_v1_categories_contract_and_delete_safety(
    client, ledger, session_factory
):
    categories = client.get(
        "/api/v1/categories",
        params={"tx_type": "EXPENSE", "active": "true"},
    )
    assert categories.status_code == 200
    assert all(category["tx_type"] == "EXPENSE" for category in categories.json())

    parent = client.post(
        "/api/v1/categories",
        json={"name": "APIX Parent", "tx_type": "EXPENSE"},
    )
    assert parent.status_code == 201
    parent_id = parent.json()["id"]

    child = client.post(
        "/api/v1/categories",
        json={
            "name": "APIX Child",
            "tx_type": "EXPENSE",
            "parent_category_id": parent_id,
        },
    )
    assert child.status_code == 201
    child_id = child.json()["id"]

    filtered = client.get(
        "/api/v1/categories",
        params={"tx_type": "EXPENSE", "parent_category_id": parent_id},
    )
    assert filtered.status_code == 200
    assert any(category["id"] == child_id for category in filtered.json())

    missing = client.get("/api/v1/categories/999999")
    assert missing.status_code == 404

    child_deleted = client.delete(f"/api/v1/categories/{child_id}")
    assert child_deleted.status_code == 204

    parent_deleted = client.delete(f"/api/v1/categories/{parent_id}")
    assert parent_deleted.status_code == 204

    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )

    referenced = client.delete(f"/api/v1/categories/{ledger['food']}")
    assert referenced.status_code == 409
    assert referenced.json()["code"] == "STATE_CONFLICT"


def test_v1_transaction_activity_contract(client, ledger):
    created = client.post(
        "/api/v1/transactions/transfers",
        json={
            "tx_date": "2026-12-14",
            "source_account_id": ledger["bank"],
            "destination_account_id": ledger["cash"],
            "amount": 250,
            "description": "Activity fixture",
        },
    )
    assert created.status_code == 201
    transaction_id = created.json()["id"]

    activity = client.get(
        f"/api/v1/transactions/{transaction_id}/activity",
        params={"limit": 20},
    )
    assert activity.status_code == 200
    events = activity.json()
    assert events
    assert events[0]["event_type"] == "TRANSACTION_CREATED"
    assert events[0]["occurred_at"]

    missing = client.get("/api/v1/transactions/999999/activity")
    assert missing.status_code == 404


def test_v1_history_contract_supports_filters_sort_and_pagination(client, ledger):
    first = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 125, "description": "Nasi Padang"}],
            "payments": [{"account_id": ledger["bank"], "amount": 125}],
            "description": "Lunch",
        },
    )
    assert first.status_code == 201

    asc = client.get(
        "/api/v1/transactions/history",
        params={"date_sort": "asc", "page": 1, "page_size": 5},
    )
    assert asc.status_code == 200
    payload = asc.json()
    assert payload["total"] == 1
    assert payload["pages"] == 1
    assert payload["page"] == 1
    assert payload["items"][0]["description"] == "Lunch"
    assert "classification" in payload["items"][0]["items"][0]

    search = client.get(
        "/api/v1/transactions/history",
        params={"search": "Padang", "tx_type": "EXPENSE"},
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1


def test_apix03_v1_expense_and_collection_contract(client, ledger):
    created = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 125}],
            "payments": [{"account_id": ledger["bank"], "amount": 125}],
        },
    )
    assert created.status_code == 201
    transaction_id = created.json()["id"]

    single = client.get(f"/api/v1/transactions/{transaction_id}")
    assert single.status_code == 200
    assert single.json()["tx_type"] == "EXPENSE"
    assert single.json()["items"][0]["amount"] == 125

    collection = client.get(
        "/api/v1/transactions",
        params={
            "tx_type": "EXPENSE",
            "start_date": "2026-11-01",
            "end_date": "2026-11-30",
            "limit": 10,
            "offset": 0,
        },
    )
    assert collection.status_code == 200
    assert any(row["id"] == transaction_id for row in collection.json())

    missing = client.get("/api/v1/transactions/999999")
    assert missing.status_code == 404


def test_apix03_v1_transfer_and_liability_contracts(client, ledger, session_factory):
    transfer = client.post(
        "/api/v1/transactions/transfers",
        json={
            "tx_date": "2026-11-26",
            "source_account_id": ledger["bank"],
            "destination_account_id": ledger["cash"],
            "amount": 50,
        },
    )
    assert transfer.status_code == 201

    disbursement = client.post(
        "/api/v1/liabilities/disbursements",
        json={
            "tx_date": "2026-11-26",
            "liability_account_id": ledger["debt"],
            "destination_asset_account_id": ledger["bank"],
            "amount": 100,
        },
    )
    assert disbursement.status_code == 201

    repayment = client.post(
        "/api/v1/liabilities/repayments",
        json={
            "tx_date": "2026-11-27",
            "asset_account_id": ledger["bank"],
            "liability_account_id": ledger["debt"],
            "amount": 50,
        },
    )
    assert repayment.status_code == 201

    with session_factory() as db:
        rows = db.scalars(select(Transaction)).all()
        assert all(row.tx_type.value == "TRANSFER" for row in rows)


def test_apix04_v1_budgets_and_savings_goals(client, ledger):
    budget = client.get(f"/api/v1/budgets/{ledger['period']}")
    assert budget.status_code == 200
    payload = budget.json()
    assert payload["period"]["id"] == ledger["period"]
    assert "parents" in payload

    missing_budget = client.get("/api/v1/budgets/999999")
    assert missing_budget.status_code == 404
    assert missing_budget.json()["code"] == "NOT_FOUND"

    goals = client.get("/api/v1/savings-goals")
    assert goals.status_code == 200
    assert isinstance(goals.json(), list)


def test_apix05_v1_analytics_matches_services(client, session_factory):
    as_of = date(2026, 11, 30)

    position = client.get(
        "/api/v1/analytics/financial-position",
        params={"as_of": as_of.isoformat()},
    )
    assert position.status_code == 200
    position_service = get_financial_position(
        as_of=as_of,
        session_factory=session_factory,
    )
    position_json = position.json()
    assert position_json["tracked_net_worth"] == (
        position_json["tracked_assets"] - position_json["tracked_liabilities"]
    )
    assert position_json["tracked_assets"] == position_service["tracked_assets"]
    assert position_json["tracked_liabilities"] == position_service["tracked_liabilities"]
    assert position_json["available_balance"] == position_service["available_balance"]

    cash_flow = client.get(
        "/api/v1/analytics/cash-flow",
        params={
            "as_of": as_of.isoformat(),
            "mode": "CALENDAR_MONTH",
            "cycles": 6,
        },
    )
    assert cash_flow.status_code == 200
    cash_service = get_pay_cycle_trend(
        as_of=as_of,
        mode="CALENDAR_MONTH",
        cycle_count=6,
        session_factory=session_factory,
    )
    cash_json = cash_flow.json()
    assert cash_json["mode"] == cash_service["mode"]
    assert len(cash_json["buckets"]) == len(cash_service["buckets"])
    assert cash_json["buckets"][-1]["income"] == cash_service["buckets"][-1]["income"]
    assert cash_json["buckets"][-1]["expense"] == cash_service["buckets"][-1]["expense"]

    funding = client.get(
        "/api/v1/analytics/funding",
        params={
            "start_date": "2026-11-01",
            "end_date": "2026-12-01",
        },
    )
    assert funding.status_code == 200
    funding_json = funding.json()
    funding_service = get_expense_funding_analytics(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 12, 1),
        session_factory=session_factory,
    )
    assert funding_json["total_expense"] == funding_service["total_expense"]
    assert funding_json["cash_debit_amount"] == funding_service["cash_debit_amount"]
    assert funding_json["credit_card_amount"] == funding_service["credit_card_amount"]
    assert (
        funding_json["cash_debit_amount"]
        + funding_json["credit_card_amount"]
        + funding_json["paylater_amount"]
        + funding_json["other_debt_amount"]
        + funding_json["unknown_amount"]
        == funding_json["total_expense"]
    )


def test_h02_v1_expense_edit_preserves_identity_and_atomicity(
    client, ledger, session_factory
):
    created = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 125}],
            "payments": [{"account_id": ledger["bank"], "amount": 125}],
        },
    )
    assert created.status_code == 201
    transaction_id = created.json()["id"]
    before = client.get(f"/api/v1/transactions/{transaction_id}")
    assert before.status_code == 200
    edit_token = before.json()["edit_token"]

    edited = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={
            "expected_edit_token": edit_token,
            "mode": "EXPENSE",
            "tx_date": "2026-11-27",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["household"], "amount": 150}],
            "payments": [{"account_id": ledger["cash"], "amount": 150}],
            "counterparty": "Edited merchant",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["id"] == transaction_id
    after = client.get(f"/api/v1/transactions/{transaction_id}")
    assert after.status_code == 200
    fresh_token = after.json()["edit_token"]

    invalid = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={
            "expected_edit_token": fresh_token,
            "mode": "EXPENSE",
            "tx_date": "2026-11-27",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["household"], "amount": 200}],
            "payments": [{"account_id": ledger["cash"], "amount": 100}],
        },
    )
    assert invalid.status_code == 422

    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        assert transaction is not None
        assert transaction.tx_date == date(2026, 11, 27)
        assert transaction.counterparty == "Edited merchant"
        assert len(transaction.items) == 1
        assert transaction.items[0].amount == 150
        assert len(transaction.movements) == 1
        assert transaction.movements[0].account_id == ledger["cash"]


def test_his_edit_stale_transfer_and_before_after_audit(
    client, ledger, session_factory
):
    created = client.post(
        "/api/v1/transactions/transfers",
        json={
            "tx_date": "2026-11-26",
            "source_account_id": ledger["bank"],
            "destination_account_id": ledger["cash"],
            "amount": 125,
            "description": "Before",
        },
    )
    assert created.status_code == 201
    transaction_id = created.json()["id"]

    before = client.get(f"/api/v1/transactions/{transaction_id}")
    edit_token = before.json()["edit_token"]
    stale = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={
            "expected_edit_token": "stale-token",
            "mode": "TRANSFER",
            "tx_date": "2026-11-27",
            "source_account_id": ledger["bank"],
            "destination_account_id": ledger["cash"],
            "amount": 150,
            "description": "Stale attempt",
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "STALE_TRANSACTION"

    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        assert transaction is not None
        assert transaction.tx_date == date(2026, 11, 26)
        assert transaction.description == "Before"
        assert [(movement.account_id, movement.role.value, movement.balance_delta)
                for movement in transaction.movements] == [
            (ledger["bank"], "SOURCE", -125),
            (ledger["cash"], "DESTINATION", 125),
        ]
        audit_before = db.scalar(
            select(func.count()).select_from(AuditEvent).where(
                AuditEvent.operation == "TRANSACTION_EDIT",
                AuditEvent.entity_id == transaction_id,
            )
        )

    edited = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={
            "expected_edit_token": edit_token,
            "mode": "TRANSFER",
            "tx_date": "2026-11-27",
            "source_account_id": ledger["bank"],
            "destination_account_id": ledger["reserved"],
            "amount": 150,
            "description": "After",
        },
    )
    assert edited.status_code == 200

    with session_factory() as db:
        transaction = db.get(Transaction, transaction_id)
        assert transaction is not None
        assert transaction.tx_date == date(2026, 11, 27)
        assert transaction.description == "After"
        assert sorted(
            (movement.account_id, movement.role.value, movement.balance_delta)
            for movement in transaction.movements
        ) == sorted([
            (ledger["bank"], "SOURCE", -150),
            (ledger["reserved"], "DESTINATION", 150),
        ])
        audit_events = db.scalars(
            select(AuditEvent).where(
                AuditEvent.operation == "TRANSACTION_EDIT",
                AuditEvent.entity_id == transaction_id,
            )
        ).all()
        assert len(audit_events) == audit_before + 1
        payload = json.loads(audit_events[-1].payload)
        assert payload["transaction_type"] == "TRANSFER"
        assert payload["before"]["description"] == "Before"
        assert payload["after"]["description"] == "After"
        assert len(payload["before"]["movements"]) == 2
        assert len(payload["after"]["movements"]) == 2


def test_h03_v1_atomic_batch_valid_and_rollback(
    client, ledger, session_factory
):
    valid = client.post(
        "/api/v1/transactions/batch",
        json={
            "operations": [
                {
                    "operation_type": "EXPENSE",
                    "tx_date": "2026-11-26",
                    "budget_period_id": ledger["period"],
                    "items": [{"category_id": ledger["food"], "amount": 125}],
                    "payments": [{"account_id": ledger["bank"], "amount": 125}],
                },
                {
                    "operation_type": "TRANSFER",
                    "tx_date": "2026-11-26",
                    "source_account_id": ledger["bank"],
                    "destination_transfer_account_id": ledger["cash"],
                    "amount": 50,
                },
            ]
        },
    )
    assert valid.status_code == 201
    assert len(valid.json()["transaction_ids"]) == 2

    with session_factory() as db:
        before = db.scalar(select(func.count()).select_from(Transaction))

    invalid = client.post(
        "/api/v1/transactions/batch",
        json={
            "operations": [
                {
                    "operation_type": "EXPENSE",
                    "tx_date": "2026-11-27",
                    "budget_period_id": ledger["period"],
                    "items": [{"category_id": ledger["food"], "amount": 100}],
                    "payments": [{"account_id": ledger["bank"], "amount": 100}],
                },
                {
                    "operation_type": "TRANSFER",
                    "tx_date": "2026-11-27",
                    "source_account_id": ledger["bank"],
                    "destination_transfer_account_id": ledger["bank"],
                    "amount": 50,
                },
            ]
        },
    )
    assert invalid.status_code == 422

    with session_factory() as db:
        after = db.scalar(select(func.count()).select_from(Transaction))
        assert after == before


def test_fin04_v1_expense_classification_and_inheritance(
    client, ledger, session_factory
):
    classified = client.patch(
        f"/api/v1/categories/{ledger['food']}/expense-classification",
        json={"classification": "ESSENTIAL"},
    )
    assert classified.status_code == 200
    assert classified.json()["expense_classification"] == "ESSENTIAL"

    child = client.post(
        "/api/v1/categories",
        json={
            "name": "FIN04 Grocery Child",
            "tx_type": "EXPENSE",
            "parent_category_id": ledger["food"],
        },
    )
    assert child.status_code == 201
    child_id = child.json()["id"]

    expense = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": child_id, "amount": 300}],
            "payments": [{"account_id": ledger["bank"], "amount": 300}],
        },
    )
    assert expense.status_code == 201

    summary = client.get(
        "/api/v1/analytics/expense-classification",
        params={"start_date": "2026-11-01", "end_date": "2026-11-30"},
    )
    assert summary.status_code == 200
    assert summary.json()["essential_expense"] >= 300


def test_fin03_v1_emergency_fund_and_valuation(
    client, ledger, session_factory
):
    eligible = client.patch(
        f"/api/v1/accounts/{ledger['cash']}/emergency-eligible",
        json={"is_emergency_eligible": True},
    )
    assert eligible.status_code == 200

    coverage = client.get(
        "/api/v1/analytics/emergency-fund",
        params={"start_date": "2026-11-01", "end_date": "2026-11-30"},
    )
    assert coverage.status_code == 200
    assert coverage.json()["month_count"] == 1

    valuation = client.post(
        "/api/v1/valuations",
        json={
            "account_id": ledger["bank"],
            "value": 777,
            "valuation_date": "2026-11-30",
            "source_type": "MANUAL",
            "note": "Test valuation",
        },
    )
    assert valuation.status_code == 201

    at_date = client.get(
        "/api/v1/valuations",
        params={"account_id": ledger["bank"], "as_of": "2026-11-30"},
    )
    assert at_date.status_code == 200
    assert at_date.json()[0]["value"] == 777
    assert at_date.json()[0]["valuation_date"] == "2026-11-30"

    future = client.get(
        "/api/v1/valuations",
        params={"account_id": ledger["bank"], "as_of": "2026-11-01"},
    )
    assert future.status_code == 200
    assert future.json() == []

    position = client.get(
        "/api/v1/analytics/financial-position",
        params={"as_of": "2026-11-30"},
    )
    assert position.status_code == 200
    bank = next(
        account
        for account in position.json()["asset_accounts"]
        if account["account_id"] == ledger["bank"]
    )
    assert bank["balance_as_of"] == 777


def test_aud01_v1_valuation_audit_event(client, ledger, session_factory):
    valuation = client.post(
        "/api/v1/valuations",
        json={
            "account_id": ledger["bank"],
            "value": 888,
            "valuation_date": "2026-11-29",
            "source_type": "MANUAL",
        },
    )
    assert valuation.status_code == 201

    audit = client.get("/api/v1/audit-events")
    assert audit.status_code == 200
    assert any(
        event["operation"] == "ASSET_VALUATION_CREATED"
        for event in audit.json()
    )


def test_his_edit_rejects_balance_correction_linked_transaction(
    client, ledger, session_factory
):
    related_id = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 100}],
            "payments": [{"account_id": ledger["card"], "amount": 100}],
        },
    ).json()["id"]
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id,
                AccountMovement.account_id == ledger["card"],
            )
        )
    create_balance_correction(
        tx_date=date(2026, 11, 27),
        account_id=ledger["card"],
        amount=-100,
        reason="HIS edit synthetic correction",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )

    before = client.get(f"/api/v1/transactions/{related_id}")
    rejected = client.patch(
        f"/api/v1/transactions/{related_id}",
        json={
            "expected_edit_token": before.json()["edit_token"],
            "mode": "EXPENSE",
            "tx_date": "2026-11-27",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["household"], "amount": 100}],
            "payments": [{"account_id": ledger["bank"], "amount": 100}],
        },
    )
    assert rejected.status_code == 422
    assert "referenced by a balance correction" in str(rejected.json())


def test_txdel_api_preview_correction_only_and_both(
    client, ledger, session_factory
):
    related_id = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 100}],
            "payments": [{"account_id": ledger["card"], "amount": 100}],
        },
    ).json()["id"]
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id,
                AccountMovement.account_id == ledger["card"],
            )
        )
    correction_id = create_balance_correction(
        tx_date=date(2026, 11, 27),
        account_id=ledger["card"],
        amount=-100,
        reason="API TXDEL",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    preview = client.get(
        f"/api/v1/transactions/{related_id}/delete-preview"
    )
    assert preview.status_code == 200
    assert preview.json()["has_balance_correction"] is True
    assert preview.json()["correction_id"] is not None
    assert preview.json()["correction_transaction_id"] == correction_id
    assert "CORRECTION_ONLY" in preview.json()["allowed_modes"]
    assert "BOTH" in preview.json()["allowed_modes"]

    correction_only = client.request(
        "DELETE",
        f"/api/v1/transactions/{related_id}",
        json={
            "mode": "CORRECTION_ONLY",
            "expected_correction_id": preview.json()["correction_id"],
            "expected_referenced_transaction_id": related_id,
            "expected_related_movement_id": movement.id,
        },
    )
    assert correction_only.status_code == 200
    assert correction_only.json()["deleted"] is True
    assert correction_only.json()["mode"] == "CORRECTION_ONLY"

    missing = client.get(
        "/api/v1/transactions/999999/delete-preview"
    )
    assert missing.status_code == 404


def test_txdel_api_stale_and_invalid_modes(client, ledger, session_factory):
    related_id = client.post(
        "/api/v1/transactions/expenses",
        json={
            "tx_date": "2026-11-26",
            "budget_period_id": ledger["period"],
            "items": [{"category_id": ledger["food"], "amount": 100}],
            "payments": [{"account_id": ledger["card"], "amount": 100}],
        },
    ).json()["id"]
    with session_factory() as db:
        movement = db.scalar(
            select(AccountMovement).where(
                AccountMovement.transaction_id == related_id
            )
        )
    correction_id = create_balance_correction(
        tx_date=date(2026, 11, 27),
        account_id=ledger["card"],
        amount=-100,
        reason="API stale",
        classification="DATA_FIXTURE_ARTIFACT",
        related_transaction_id=related_id,
        related_movement_id=movement.id,
        session_factory=session_factory,
    )
    stale = client.request(
        "DELETE",
        f"/api/v1/transactions/{related_id}",
        json={
            "mode": "CORRECTION_ONLY",
            "expected_correction_id": correction_id + 999,
            "expected_referenced_transaction_id": related_id,
            "expected_related_movement_id": movement.id,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "DELETE_CONFLICT"

    invalid = client.request(
        "DELETE",
        f"/api/v1/transactions/{related_id}",
        json={"mode": "INVALID"},
    )
    assert invalid.status_code == 422