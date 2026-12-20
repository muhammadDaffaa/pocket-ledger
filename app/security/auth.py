"""Additive FastAPI authentication foundation (S2-A).

Scope and safety boundaries:
- This module is NOT enforced globally. Outside TEST enforce mode,
  existing legacy, v1, web/HTMX, and React routes keep their current
  behavior; DEV/Production enforcement needs a later checkpoint.
- Protected today: the TEST-only principal probe plus, in TEST
  enforce mode only, financial routes classified in
  ``app.security.middleware`` (S2-B).
- No credential value is hardcoded, logged, or returned. Server-side
  configuration stores only SHA-256 hashes of service tokens.
- Client-supplied actor identity is never trusted; an ``X-Actor`` header
  is rejected instead of being propagated.
- No database schema, financial service, or multi-tenancy change.

Configuration (values live only in ignored runtime files, mode 600):
    POCKET_LEDGER_ENV=dev|test|production
    POCKET_LEDGER_AUTH_MODE=disabled_local|observe|enforce
    POCKET_LEDGER_SERVICE_CREDENTIALS_JSON=[
      {"subject": "svc:telegram-test", "display_name": "Telegram TEST",
       "roles": ["viewer"], "environment": "test",
       "channel": "telegram_bot",
       "token_sha256": "<hex sha256 of the bearer token>",
       "expires_at": "2027-01-01T00:00:00Z"}
    ]
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Mapping

from fastapi import Depends, HTTPException, Request

logger = logging.getLogger("pocket_ledger.security")

TEST_DATABASE_FILENAME = "pocket-ledger-telegram-test.db"
_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class Environment(str, Enum):
    DEV = "dev"
    TEST = "test"
    PRODUCTION = "production"


class AuthMode(str, Enum):
    DISABLED_LOCAL = "disabled_local"
    OBSERVE = "observe"
    ENFORCE = "enforce"


class Role(str, Enum):
    VIEWER = "viewer"
    CLAIM_OPERATOR = "claim_operator"
    OPERATOR = "operator"
    ADMIN = "admin"


class Permission(str, Enum):
    HEALTH_READ = "health:read"
    FINANCIAL_READ = "financial:read"
    FINANCIAL_WRITE = "financial:write"
    REIMBURSEMENT_WRITE = "reimbursement:write"
    FINANCIAL_EDIT_DELETE = "financial:edit_delete"
    MASTER_DATA_MANAGE = "master_data:manage"
    BUDGETS_MANAGE = "budgets:manage"
    AUDIT_READ = "audit:read"
    CREDENTIALS_MANAGE = "credentials:manage"


# Default-deny role policy, per docs/security/S1_SECURITY_FOUNDATION_DESIGN.md.
# "Configurable" operator capabilities in S1 (edit/delete, budgets) default
# to denied until an explicit configuration decision grants them.
ROLE_PERMISSIONS: Mapping[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.HEALTH_READ, Permission.FINANCIAL_READ}),
    Role.CLAIM_OPERATOR: frozenset(
        {Permission.HEALTH_READ, Permission.FINANCIAL_READ,
         Permission.REIMBURSEMENT_WRITE}
    ),
    Role.OPERATOR: frozenset(
        {Permission.HEALTH_READ, Permission.FINANCIAL_READ, Permission.FINANCIAL_WRITE,
         Permission.REIMBURSEMENT_WRITE}
    ),
    Role.ADMIN: frozenset(Permission),
}


@dataclass(frozen=True)
class Principal:
    """Immutable authenticated principal (S1 principal model)."""

    subject: str
    display_name: str
    roles: frozenset[Role]
    auth_method: str
    channel: str
    environment: Environment
    correlation_id: str
    session_id: str | None = None

    def has_permission(self, permission: Permission) -> bool:
        # Default deny: unknown/unmapped permissions are never granted.
        if not isinstance(permission, Permission):
            return False
        return any(
            permission in ROLE_PERMISSIONS.get(role, frozenset())
            for role in self.roles
        )

    def public_dict(self) -> dict:
        """Non-sensitive representation safe to return to the caller."""
        return {
            "subject": self.subject,
            "display_name": self.display_name,
            "roles": sorted(role.value for role in self.roles),
            "auth_method": self.auth_method,
            "channel": self.channel,
            "environment": self.environment.value,
            "correlation_id": self.correlation_id,
        }


class AuthenticationError(Exception):
    """Explicit authentication failure with a stable machine code."""

    def __init__(self, code: str, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ServiceCredential:
    subject: str
    display_name: str
    roles: frozenset[Role]
    environment: Environment
    channel: str
    token_sha256: str = field(repr=False)
    expires_at: datetime | None = None


@dataclass(frozen=True)
class AuthSettings:
    environment: Environment | None
    mode: AuthMode
    credentials: tuple[ServiceCredential, ...]
    database_url: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "AuthSettings":
        env = os.environ if environ is None else environ
        raw_environment = (env.get("POCKET_LEDGER_ENV") or "").strip().lower()
        try:
            environment = Environment(raw_environment) if raw_environment else None
        except ValueError:
            environment = None
        raw_mode = (env.get("POCKET_LEDGER_AUTH_MODE") or "").strip().lower()
        try:
            mode = AuthMode(raw_mode) if raw_mode else AuthMode.DISABLED_LOCAL
        except ValueError:
            # Unknown mode fails closed for protected routes.
            mode = AuthMode.ENFORCE
        return cls(
            environment=environment,
            mode=mode,
            credentials=_parse_credentials(
                env.get("POCKET_LEDGER_SERVICE_CREDENTIALS_JSON")
            ),
            database_url=env.get("DATABASE_URL"),
        )


def _parse_credentials(raw: str | None) -> tuple[ServiceCredential, ...]:
    if not raw or not raw.strip():
        return ()
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return ()
    if not isinstance(parsed, list):
        return ()
    credentials: list[ServiceCredential] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        subject = item.get("subject")
        token_sha256 = item.get("token_sha256")
        if not isinstance(subject, str) or not subject.strip():
            continue
        if not isinstance(token_sha256, str) or not _SHA256_HEX_RE.match(
            token_sha256.strip().lower()
        ):
            continue
        try:
            environment = Environment(str(item.get("environment", "")).lower())
            roles = frozenset(Role(str(role).lower()) for role in item.get("roles", []))
        except ValueError:
            continue
        if not roles:
            continue
        expires_at = _parse_expiry(item.get("expires_at"))
        if item.get("expires_at") is not None and expires_at is None:
            continue
        credentials.append(
            ServiceCredential(
                subject=subject.strip(),
                display_name=str(item.get("display_name") or subject).strip(),
                roles=roles,
                environment=environment,
                channel=str(item.get("channel") or "api").strip(),
                token_sha256=token_sha256.strip().lower(),
                expires_at=expires_at,
            )
        )
    return tuple(credentials)


def _parse_expiry(raw: object) -> datetime | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def hash_service_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _log_security_event(
    *,
    outcome: str,
    reason: str,
    environment: Environment | None,
    correlation_id: str,
    subject: str | None = None,
    permission: Permission | None = None,
) -> None:
    """Structured, secret-free security log line."""
    logger.info(
        "security_event %s",
        json.dumps(
            {
                "event": "authentication",
                "outcome": outcome,
                "reason": reason,
                "environment": environment.value if environment else None,
                "subject": subject,
                "permission": permission.value if permission else None,
                "correlation_id": correlation_id,
            },
            sort_keys=True,
        ),
    )


def new_correlation_id(candidate: str | None) -> str:
    if candidate and _CORRELATION_ID_RE.match(candidate.strip()):
        return candidate.strip()
    return uuid.uuid4().hex


def authenticate_bearer(
    token: str | None,
    settings: AuthSettings,
    *,
    correlation_id: str,
    now: datetime | None = None,
) -> Principal:
    """Validate an environment-scoped bearer service credential.

    Raises AuthenticationError with an explicit code on every failure;
    never returns an anonymous or partially trusted principal.
    """
    current = now or datetime.now(timezone.utc)
    if settings.environment is None:
        _log_security_event(
            outcome="denied",
            reason="environment_not_configured",
            environment=None,
            correlation_id=correlation_id,
        )
        raise AuthenticationError(
            "environment_not_configured",
            "Authentication environment is not configured",
            status_code=503,
        )
    if not token:
        _log_security_event(
            outcome="denied",
            reason="missing_credentials",
            environment=settings.environment,
            correlation_id=correlation_id,
        )
        raise AuthenticationError("missing_credentials", "Missing credentials")
    if not settings.credentials:
        _log_security_event(
            outcome="denied",
            reason="auth_not_configured",
            environment=settings.environment,
            correlation_id=correlation_id,
        )
        raise AuthenticationError(
            "auth_not_configured",
            "Authentication is not configured",
            status_code=503,
        )
    presented_hash = hash_service_token(token)
    matched: ServiceCredential | None = None
    for credential in settings.credentials:
        if hmac.compare_digest(presented_hash, credential.token_sha256):
            matched = credential
            break
    if matched is None:
        _log_security_event(
            outcome="denied",
            reason="invalid_credentials",
            environment=settings.environment,
            correlation_id=correlation_id,
        )
        raise AuthenticationError("invalid_credentials", "Invalid credentials")
    if matched.environment is not settings.environment:
        _log_security_event(
            outcome="denied",
            reason="environment_mismatch",
            environment=settings.environment,
            correlation_id=correlation_id,
            subject=matched.subject,
        )
        raise AuthenticationError(
            "environment_mismatch",
            "Credential is not scoped to this environment",
            status_code=403,
        )
    if matched.expires_at is not None and matched.expires_at <= current:
        _log_security_event(
            outcome="denied",
            reason="credential_expired",
            environment=settings.environment,
            correlation_id=correlation_id,
            subject=matched.subject,
        )
        raise AuthenticationError("credential_expired", "Credential has expired")
    principal = Principal(
        subject=matched.subject,
        display_name=matched.display_name,
        roles=matched.roles,
        auth_method="service_bearer",
        channel=matched.channel,
        environment=settings.environment,
        correlation_id=correlation_id,
    )
    _log_security_event(
        outcome="allowed",
        reason="authenticated",
        environment=settings.environment,
        correlation_id=correlation_id,
        subject=principal.subject,
    )
    return principal


def authorize(principal: Principal, permission: Permission) -> None:
    """Default-deny authorization check."""
    if principal.has_permission(permission):
        return
    _log_security_event(
        outcome="denied",
        reason="insufficient_role",
        environment=principal.environment,
        correlation_id=principal.correlation_id,
        subject=principal.subject,
        permission=permission if isinstance(permission, Permission) else None,
    )
    raise AuthenticationError(
        "insufficient_role",
        "Principal does not have the required permission",
        status_code=403,
    )


def is_test_database_identity(database_url: str | None) -> bool:
    """Server-side TEST database identity check.

    The TEST boundary requires the process to be bound to the dedicated
    Telegram TEST SQLite file, not merely a client-side flag or URL.
    """
    if not database_url:
        return False
    text = database_url.strip()
    if not text.startswith("sqlite:///"):
        return False
    path = Path(text[len("sqlite:///"):].split("?", 1)[0])
    return path.name == TEST_DATABASE_FILENAME and path.parent.name == "data"


def _extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def get_auth_settings() -> AuthSettings:
    """Dependency seam: tests may override via dependency_overrides."""
    return AuthSettings.from_env()


def require_permission(permission: Permission):
    """FastAPI dependency factory enforcing one explicit permission."""

    def dependency(
        request: Request,
        settings: AuthSettings = Depends(get_auth_settings),
    ) -> Principal:
        correlation_id = new_correlation_id(request.headers.get("x-correlation-id"))
        try:
            if "x-actor" in request.headers:
                _log_security_event(
                    outcome="denied",
                    reason="client_actor_not_trusted",
                    environment=settings.environment,
                    correlation_id=correlation_id,
                    permission=permission,
                )
                raise AuthenticationError(
                    "client_actor_not_trusted",
                    "Client-supplied actor identity is not trusted",
                    status_code=400,
                )
            principal = authenticate_bearer(
                _extract_bearer_token(request),
                settings,
                correlation_id=correlation_id,
            )
            authorize(principal, permission)
            return principal
        except AuthenticationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
                headers={"WWW-Authenticate": "Bearer"}
                if exc.status_code == 401
                else None,
            ) from exc

    return dependency
