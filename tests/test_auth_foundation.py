"""S2-A authentication foundation tests.

All credentials here are disposable test fixtures. No real database,
DEV/Production service, Telegram bot, or financial write is touched:
the protected probe performs no DB access and settings are injected
through FastAPI dependency overrides.
"""

from __future__ import annotations

import json
import logging
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security.auth import (
    AuthMode,
    AuthSettings,
    AuthenticationError,
    Environment,
    Permission,
    Principal,
    Role,
    ServiceCredential,
    authenticate_bearer,
    authorize,
    get_auth_settings,
    hash_service_token,
    is_test_database_identity,
)
from features.telegram.authorization import is_authorized_private_update

VIEWER_TOKEN = "disposable-viewer-token-for-tests"
ADMIN_TOKEN = "disposable-admin-token-for-tests"
TEST_DB_URL = "sqlite:////tmp/disposable/data/pocket-ledger-telegram-test.db"


def make_settings(
    *,
    environment: Environment | None = Environment.TEST,
    mode: AuthMode = AuthMode.ENFORCE,
    database_url: str | None = TEST_DB_URL,
    expires_at: datetime | None = None,
    credential_environment: Environment = Environment.TEST,
) -> AuthSettings:
    return AuthSettings(
        environment=environment,
        mode=mode,
        database_url=database_url,
        credentials=(
            ServiceCredential(
                subject="svc:telegram-test",
                display_name="Telegram TEST",
                roles=frozenset({Role.VIEWER}),
                environment=credential_environment,
                channel="telegram_bot",
                token_sha256=hash_service_token(VIEWER_TOKEN),
                expires_at=expires_at,
            ),
            ServiceCredential(
                subject="svc:test-admin",
                display_name="TEST Admin",
                roles=frozenset({Role.ADMIN}),
                environment=credential_environment,
                channel="api",
                token_sha256=hash_service_token(ADMIN_TOKEN),
                expires_at=expires_at,
            ),
        ),
    )


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def override_settings(settings: AuthSettings) -> None:
    app.dependency_overrides[get_auth_settings] = lambda: settings


# --- Unit: authentication -------------------------------------------------


def test_valid_scoped_credential_authenticates_immutable_principal() -> None:
    principal = authenticate_bearer(
        VIEWER_TOKEN, make_settings(), correlation_id="corr-1"
    )
    assert principal.subject == "svc:telegram-test"
    assert principal.roles == frozenset({Role.VIEWER})
    assert principal.environment is Environment.TEST
    with pytest.raises(FrozenInstanceError):
        principal.subject = "svc:attacker"  # type: ignore[misc]


def test_missing_and_invalid_credentials_rejected() -> None:
    settings = make_settings()
    with pytest.raises(AuthenticationError) as missing:
        authenticate_bearer(None, settings, correlation_id="corr-2")
    assert missing.value.code == "missing_credentials"
    assert missing.value.status_code == 401
    with pytest.raises(AuthenticationError) as invalid:
        authenticate_bearer("wrong-token", settings, correlation_id="corr-3")
    assert invalid.value.code == "invalid_credentials"


def test_environment_mismatch_rejected() -> None:
    settings = make_settings(credential_environment=Environment.PRODUCTION)
    with pytest.raises(AuthenticationError) as exc:
        authenticate_bearer(VIEWER_TOKEN, settings, correlation_id="corr-4")
    assert exc.value.code == "environment_mismatch"
    assert exc.value.status_code == 403


def test_expired_credential_rejected() -> None:
    now = datetime.now(timezone.utc)
    settings = make_settings(expires_at=now - timedelta(minutes=1))
    with pytest.raises(AuthenticationError) as exc:
        authenticate_bearer(VIEWER_TOKEN, settings, correlation_id="corr-5", now=now)
    assert exc.value.code == "credential_expired"
    valid = make_settings(expires_at=now + timedelta(hours=1))
    assert authenticate_bearer(
        VIEWER_TOKEN, valid, correlation_id="corr-6", now=now
    ).subject == "svc:telegram-test"


def test_unconfigured_auth_fails_closed() -> None:
    settings = AuthSettings(
        environment=Environment.TEST, mode=AuthMode.ENFORCE, credentials=()
    )
    with pytest.raises(AuthenticationError) as exc:
        authenticate_bearer(VIEWER_TOKEN, settings, correlation_id="corr-7")
    assert exc.value.code == "auth_not_configured"
    assert exc.value.status_code == 503


def test_settings_from_env_parses_hashes_only() -> None:
    settings = AuthSettings.from_env(
        {
            "POCKET_LEDGER_ENV": "test",
            "POCKET_LEDGER_AUTH_MODE": "enforce",
            "DATABASE_URL": TEST_DB_URL,
            "POCKET_LEDGER_SERVICE_CREDENTIALS_JSON": json.dumps(
                [
                    {
                        "subject": "svc:telegram-test",
                        "display_name": "Telegram TEST",
                        "roles": ["viewer"],
                        "environment": "test",
                        "channel": "telegram_bot",
                        "token_sha256": hash_service_token(VIEWER_TOKEN),
                        "expires_at": "2027-01-01T00:00:00Z",
                    },
                    {"subject": "broken", "token_sha256": "not-a-hash"},
                ]
            ),
        }
    )
    assert settings.environment is Environment.TEST
    assert len(settings.credentials) == 1
    assert VIEWER_TOKEN not in repr(settings)


# --- Unit: authorization (default deny) -----------------------------------


def _principal(role: Role) -> Principal:
    return Principal(
        subject="svc:test",
        display_name="Test",
        roles=frozenset({role}),
        auth_method="service_bearer",
        channel="api",
        environment=Environment.TEST,
        correlation_id="corr-role",
    )


def test_role_permission_mapping_default_deny() -> None:
    viewer, operator, admin = (
        _principal(Role.VIEWER),
        _principal(Role.OPERATOR),
        _principal(Role.ADMIN),
    )
    assert viewer.has_permission(Permission.FINANCIAL_READ)
    assert not viewer.has_permission(Permission.FINANCIAL_WRITE)
    assert operator.has_permission(Permission.FINANCIAL_WRITE)
    assert not operator.has_permission(Permission.AUDIT_READ)
    assert not operator.has_permission(Permission.MASTER_DATA_MANAGE)
    assert admin.has_permission(Permission.CREDENTIALS_MANAGE)
    # Unknown permission values are denied, never granted.
    assert not admin.has_permission("financial:everything")  # type: ignore[arg-type]
    with pytest.raises(AuthenticationError) as exc:
        authorize(viewer, Permission.AUDIT_READ)
    assert exc.value.code == "insufficient_role"
    assert exc.value.status_code == 403


def test_security_log_never_contains_token(caplog) -> None:
    with caplog.at_level(logging.INFO, logger="pocket_ledger.security"):
        authenticate_bearer(VIEWER_TOKEN, make_settings(), correlation_id="corr-log")
        with pytest.raises(AuthenticationError):
            authenticate_bearer("wrong-token", make_settings(), correlation_id="corr-log2")
    assert VIEWER_TOKEN not in caplog.text
    assert "wrong-token" not in caplog.text
    assert "svc:telegram-test" in caplog.text


# --- TEST database identity -----------------------------------------------


def test_test_database_identity_server_side() -> None:
    assert is_test_database_identity(TEST_DB_URL)
    assert not is_test_database_identity(
        "sqlite:////srv/pocket-ledger/data/pocket_ledger.db"
    )
    assert not is_test_database_identity(
        "sqlite:////srv/pocket-ledger/production-data/pocket_ledger.db"
    )
    assert not is_test_database_identity("sqlite://")
    assert not is_test_database_identity(None)


# --- Integration: TEST-only protected probe -------------------------------


def test_probe_rejects_missing_and_invalid_credentials(client) -> None:
    override_settings(make_settings())
    missing = client.get("/api/v1/auth/principal")
    assert missing.status_code == 401
    invalid = client.get(
        "/api/v1/auth/principal", headers={"Authorization": "Bearer wrong-token"}
    )
    assert invalid.status_code == 401


def test_probe_accepts_valid_scoped_credential(client) -> None:
    override_settings(make_settings())
    response = client.get(
        "/api/v1/auth/principal",
        headers={"Authorization": f"Bearer {VIEWER_TOKEN}"},
    )
    assert response.status_code == 200
    principal = response.json()["principal"]
    assert principal["subject"] == "svc:telegram-test"
    assert principal["roles"] == ["viewer"]
    assert principal["environment"] == "test"
    assert VIEWER_TOKEN not in response.text


def test_probe_role_violation_rejected_admin_accepted(client) -> None:
    override_settings(make_settings())
    viewer = client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": f"Bearer {VIEWER_TOKEN}"},
    )
    assert viewer.status_code == 403
    admin = client.get(
        "/api/v1/auth/admin-check",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )
    assert admin.status_code == 200
    assert admin.json()["admin"] is True


def test_probe_inactive_outside_test_enforce(client) -> None:
    for settings in (
        make_settings(environment=Environment.DEV),
        make_settings(environment=Environment.PRODUCTION),
        make_settings(mode=AuthMode.DISABLED_LOCAL),
        make_settings(environment=None),
    ):
        override_settings(settings)
        response = client.get(
            "/api/v1/auth/principal",
            headers={"Authorization": f"Bearer {VIEWER_TOKEN}"},
        )
        assert response.status_code == 404


def test_probe_fails_closed_on_database_identity_mismatch(client) -> None:
    override_settings(
        make_settings(
            database_url="sqlite:////srv/pocket-ledger/production-data/pocket_ledger.db"
        )
    )
    response = client.get(
        "/api/v1/auth/principal",
        headers={"Authorization": f"Bearer {VIEWER_TOKEN}"},
    )
    assert response.status_code == 503


def test_client_supplied_actor_header_rejected(client) -> None:
    override_settings(make_settings())
    response = client.get(
        "/api/v1/auth/principal",
        headers={
            "Authorization": f"Bearer {VIEWER_TOKEN}",
            "X-Actor": "admin",
        },
    )
    assert response.status_code == 400


def test_existing_health_endpoints_unchanged(client) -> None:
    override_settings(make_settings())
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/v1/health").json() == {"status": "ok"}


# --- Telegram authorization: numeric ID + private chat only ---------------


def _update(user_id: int, chat_type: str, username: str | None = None):
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, username=username),
        effective_chat=SimpleNamespace(type=chat_type),
    )


def test_telegram_authorization_ignores_username() -> None:
    allowed = {424242}
    assert is_authorized_private_update(_update(424242, "private"), allowed)
    # A familiar username never substitutes for the numeric allowlist.
    assert not is_authorized_private_update(
        _update(999999, "private", username="owner"), allowed
    )
    assert not is_authorized_private_update(_update(424242, "group"), allowed)
    assert not is_authorized_private_update(_update(424242, "private"), set())
