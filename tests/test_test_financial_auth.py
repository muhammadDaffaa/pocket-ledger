"""S2-B TEST-only financial API protection tests.

Disposable credentials and an in-memory session factory only: rejected
requests never reach a handler, and authorized mutation checks use
invalid payloads (422) so no financial write is performed anywhere.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_session_factory
from app.main import app
from app.security.auth import Permission, hash_service_token
from app.security.middleware import required_permission_for_route

TOKENS = {
    "viewer": "disposable-s2b-viewer-token",
    "operator": "disposable-s2b-operator-token",
    "admin": "disposable-s2b-admin-token",
    "expired": "disposable-s2b-expired-token",
    "wrong_env": "disposable-s2b-wrong-env-token",
}
TEST_DB_URL = "sqlite:////tmp/disposable/data/pocket-ledger-telegram-test.db"


def _credentials_json() -> str:
    def cred(subject, role, token, environment="test", expires=None):
        item = {
            "subject": subject,
            "display_name": subject,
            "roles": [role],
            "environment": environment,
            "channel": "telegram_bot",
            "token_sha256": hash_service_token(token),
        }
        if expires:
            item["expires_at"] = expires
        return item

    return json.dumps(
        [
            cred("svc:viewer", "viewer", TOKENS["viewer"]),
            cred("svc:operator", "operator", TOKENS["operator"]),
            cred("svc:admin", "admin", TOKENS["admin"]),
            cred("svc:expired", "viewer", TOKENS["expired"], expires="2020-01-01T00:00:00Z"),
            cred("svc:prod", "viewer", TOKENS["wrong_env"], environment="production"),
        ]
    )


@pytest.fixture
def test_env(monkeypatch, session_factory, ledger):
    monkeypatch.setenv("POCKET_LEDGER_ENV", "test")
    monkeypatch.setenv("POCKET_LEDGER_AUTH_MODE", "enforce")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("POCKET_LEDGER_SERVICE_CREDENTIALS_JSON", _credentials_json())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def auth(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[role]}"}


# --- Protection matrix -----------------------------------------------------


@pytest.mark.parametrize(
    "method,path,expected",
    [
        ("GET", "/health", None),
        ("GET", "/api/v1/health", None),
        ("GET", "/static/app.css", None),
        ("GET", "/api/v1/auth/principal", None),  # own S2-A boundary
        ("GET", "/docs", Permission.AUDIT_READ),
        ("GET", "/openapi.json", Permission.AUDIT_READ),
        ("GET", "/api/v1/accounts", Permission.FINANCIAL_READ),
        ("GET", "/api/v1/transactions/history", Permission.FINANCIAL_READ),
        ("GET", "/api/v1/analytics/cash-flow", Permission.FINANCIAL_READ),
        ("GET", "/api/v1/audit-events", Permission.AUDIT_READ),
        ("GET", "/api/v1/transactions/7/activity", Permission.AUDIT_READ),
        ("POST", "/api/v1/transactions/expenses", Permission.FINANCIAL_WRITE),
        ("POST", "/api/v1/transactions/batch", Permission.FINANCIAL_WRITE),
        ("POST", "/api/v1/liabilities/repayments", Permission.FINANCIAL_WRITE),
        ("POST", "/api/v1/valuations", Permission.FINANCIAL_WRITE),
        ("PUT", "/api/v1/transactions/7", Permission.FINANCIAL_EDIT_DELETE),
        ("DELETE", "/api/v1/transactions/7", Permission.FINANCIAL_EDIT_DELETE),
        ("POST", "/api/v1/accounts", Permission.MASTER_DATA_MANAGE),
        ("PATCH", "/api/v1/categories/3/active", Permission.MASTER_DATA_MANAGE),
        ("DELETE", "/api/v1/accounts/3", Permission.MASTER_DATA_MANAGE),
        ("GET", "/api/accounts", Permission.FINANCIAL_READ),
        ("GET", "/api/dashboard", Permission.FINANCIAL_READ),
        ("POST", "/api/transactions/expense", Permission.FINANCIAL_WRITE),
        ("POST", "/api/transactions/balance-correction", Permission.FINANCIAL_WRITE),
        ("POST", "/api/budgets/periods", Permission.BUDGETS_MANAGE),
        ("GET", "/", Permission.FINANCIAL_READ),
        ("GET", "/transactions", Permission.FINANCIAL_READ),
        ("GET", "/budgeting", Permission.FINANCIAL_READ),
        ("GET", "/settings", Permission.FINANCIAL_READ),
        ("POST", "/transactions/preview", Permission.FINANCIAL_READ),
        ("POST", "/transactions", Permission.FINANCIAL_WRITE),
        ("POST", "/transactions/7/delete", Permission.FINANCIAL_EDIT_DELETE),
        ("POST", "/budgeting/goals", Permission.BUDGETS_MANAGE),
        ("POST", "/settings/accounts", Permission.MASTER_DATA_MANAGE),
        # Default deny for unclassified routes.
        ("GET", "/api/v1/future-report", Permission.FINANCIAL_READ),
        ("POST", "/api/v1/future-thing", Permission.CREDENTIALS_MANAGE),
        ("POST", "/future-web-mutation", Permission.CREDENTIALS_MANAGE),
    ],
)
def test_protection_matrix(method, path, expected) -> None:
    assert required_permission_for_route(method, path) is expected


# --- Unauthorized / invalid / expired / wrong environment ------------------


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/accounts"),          # v1 read
        ("GET", "/api/accounts"),             # legacy read
        ("GET", "/api/dashboard"),            # legacy read
        ("GET", "/"),                         # web read
        ("GET", "/transactions"),             # web read
        ("POST", "/api/v1/transactions/expenses"),  # v1 mutation
        ("POST", "/api/transactions/expense"),      # legacy mutation
        ("POST", "/transactions"),            # web mutation
        ("POST", "/budgeting/goals"),         # web mutation
        ("POST", "/settings/accounts"),       # web mutation
        ("DELETE", "/api/v1/transactions/7"),
        ("GET", "/api/v1/audit-events"),
        ("GET", "/openapi.json"),
    ],
)
def test_unauthorized_requests_rejected_401(test_env, method, path) -> None:
    response = test_env.request(method, path)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "missing_credentials"
    assert response.headers.get("www-authenticate") == "Bearer"


def test_invalid_expired_wrong_environment_rejected(test_env) -> None:
    invalid = test_env.get(
        "/api/v1/accounts", headers={"Authorization": "Bearer nope"}
    )
    assert invalid.status_code == 401
    assert invalid.json()["detail"]["code"] == "invalid_credentials"

    expired = test_env.get("/api/v1/accounts", headers=auth("expired"))
    assert expired.status_code == 401
    assert expired.json()["detail"]["code"] == "credential_expired"

    wrong_env = test_env.get("/api/v1/accounts", headers=auth("wrong_env"))
    assert wrong_env.status_code == 403
    assert wrong_env.json()["detail"]["code"] == "environment_mismatch"


def test_client_actor_header_rejected_on_financial_route(test_env) -> None:
    response = test_env.get(
        "/api/v1/accounts", headers={**auth("viewer"), "X-Actor": "admin"}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "client_actor_not_trusted"


# --- Authorized reads, role enforcement ------------------------------------


def test_valid_viewer_reads_v1_and_legacy(test_env) -> None:
    v1 = test_env.get("/api/v1/accounts", headers=auth("viewer"))
    assert v1.status_code == 200
    assert isinstance(v1.json(), list) and v1.json()
    legacy = test_env.get("/api/accounts", headers=auth("viewer"))
    assert legacy.status_code == 200
    assert isinstance(legacy.json(), list)


def test_viewer_cannot_mutate_or_read_audit(test_env) -> None:
    for method, path in [
        ("POST", "/api/v1/transactions/expenses"),
        ("POST", "/api/transactions/expense"),
        ("POST", "/transactions"),
        ("POST", "/api/v1/accounts"),
        ("POST", "/budgeting/goals"),
        ("DELETE", "/api/v1/transactions/7"),
        ("GET", "/api/v1/audit-events"),
        ("GET", "/openapi.json"),
    ]:
        response = test_env.request(method, path, headers=auth("viewer"), json={})
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["detail"]["code"] == "insufficient_role"


def test_operator_authorized_for_write_route_without_writing(test_env) -> None:
    # Invalid payload -> 422 after auth passes; no financial write occurs.
    response = test_env.post(
        "/api/v1/transactions/expenses", headers=auth("operator"), json={}
    )
    assert response.status_code == 422
    # Operator still cannot manage master data or budgets (admin-only).
    assert (
        test_env.post("/api/v1/accounts", headers=auth("operator"), json={}).status_code
        == 403
    )
    assert (
        test_env.post("/budgeting/goals", headers=auth("operator"), json={}).status_code
        == 403
    )


def test_health_stays_public_in_test(test_env) -> None:
    assert test_env.get("/health").status_code == 200
    assert test_env.get("/api/v1/health").status_code == 200


# --- Isolation: DEV / Production configuration is inert --------------------


@pytest.mark.parametrize("environment", ["dev", "production"])
def test_middleware_inert_outside_test(
    monkeypatch, session_factory, ledger, environment
) -> None:
    monkeypatch.setenv("POCKET_LEDGER_ENV", environment)
    monkeypatch.setenv("POCKET_LEDGER_AUTH_MODE", "enforce")
    monkeypatch.setenv("POCKET_LEDGER_SERVICE_CREDENTIALS_JSON", _credentials_json())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    try:
        with TestClient(app) as client:
            # Existing behavior preserved: no credential required.
            assert client.get("/api/v1/accounts").status_code == 200
            assert client.get("/api/accounts").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_test_mode_fails_closed_on_database_identity_mismatch(
    monkeypatch, session_factory, ledger
) -> None:
    monkeypatch.setenv("POCKET_LEDGER_ENV", "test")
    monkeypatch.setenv("POCKET_LEDGER_AUTH_MODE", "enforce")
    monkeypatch.setenv(
        "DATABASE_URL",
        "sqlite:////srv/pocket-ledger/production-data/pocket_ledger.db",
    )
    monkeypatch.setenv("POCKET_LEDGER_SERVICE_CREDENTIALS_JSON", _credentials_json())
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/accounts", headers=auth("viewer"))
            assert response.status_code == 503
            assert (
                response.json()["detail"]["code"]
                == "test_database_identity_mismatch"
            )
    finally:
        app.dependency_overrides.clear()
