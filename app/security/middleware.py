"""TEST-only financial API protection (S2-B).

Isolation contract:
- This middleware is inert unless the server process is configured as
  POCKET_LEDGER_ENV=test with POCKET_LEDGER_AUTH_MODE=enforce. DEV and
  Production processes (which do not set that configuration) keep their
  existing behavior exactly; this is not global enforcement.
- In TEST enforce mode it additionally requires the server-side
  database identity to be the dedicated Telegram TEST database;
  otherwise protected routes fail closed with 503.
- It protects financial read and mutation routes (legacy, v1, and
  web/HTMX) before any handler runs, so rejected requests perform no
  financial write. It does not enable financial writes: the Telegram
  write guard and credential roles still apply independently.
- Health endpoints and static assets stay public in TEST; the S2-A
  auth probes keep their own dependency-level boundary.
"""

from __future__ import annotations

import json
import re

from app.security.auth import (
    AuthMode,
    AuthSettings,
    AuthenticationError,
    Environment,
    Permission,
    authenticate_bearer,
    authorize,
    is_test_database_identity,
    new_correlation_id,
)
from app.security.context import reset_current_principal, set_current_principal

_PUBLIC_PATHS = {"/health", "/api/v1/health", "/favicon.ico"}
_PUBLIC_PREFIXES = ("/static/", "/miniapp/", "/api/miniapp/")
_DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
_WEB_READ_PATHS = {
    "/",
    "/transactions",
    "/transactions/new",
    "/transactions/cycle-context",
    "/budgeting",
    "/settings",
}
_V1_WRITE_PATHS = {
    "/api/v1/transactions/expenses",
    "/api/v1/transactions/income",
    "/api/v1/transactions/transfers",
    "/api/v1/transactions/batch",
    "/api/v1/liabilities/repayments",
    "/api/v1/liabilities/disbursements",
    "/api/v1/valuations",
    "/api/v1/reimbursement/claims",
}
_AUDIT_RE = re.compile(r"^/api/v1/transactions/\d+/activity$")
_V1_TRANSACTION_RE = re.compile(r"^/api/v1/transactions/\d+$")
_WEB_DELETE_RE = re.compile(r"^/transactions/\d+/delete$")
_WEB_DELETE_PREVIEW_RE = re.compile(r"^/transactions/\d+/delete-preview$")


def required_permission_for_route(method: str, path: str) -> Permission | None:
    """Route-level protection matrix. None means public in TEST.

    Default deny: unclassified API reads require financial:read and
    unclassified mutations require an admin-only permission, so a new
    route cannot silently become an unauthenticated bypass in TEST.
    """
    verb = method.upper()
    if verb == "HEAD":
        verb = "GET"
    if path in _PUBLIC_PATHS or path.startswith(_PUBLIC_PREFIXES):
        return None
    if path.startswith("/api/v1/auth/"):
        return None  # S2-A probe: own dependency + boundary checks
    if path in _DOCS_PATHS:
        return Permission.AUDIT_READ  # admin-only in TEST
    if verb == "GET" and (path == "/api/v1/audit-events" or _AUDIT_RE.match(path)):
        return Permission.AUDIT_READ

    # API v1
    if path.startswith("/api/v1/"):
        if verb == "POST" and path == "/api/v1/reimbursement/claims":
            return Permission.REIMBURSEMENT_WRITE
        if verb == "GET":
            return Permission.FINANCIAL_READ
        if path in _V1_WRITE_PATHS:
            return Permission.FINANCIAL_WRITE
        if verb in {"PUT", "PATCH", "DELETE"} and _V1_TRANSACTION_RE.match(path):
            return Permission.FINANCIAL_EDIT_DELETE
        if path.startswith(("/api/v1/accounts", "/api/v1/categories")):
            return Permission.MASTER_DATA_MANAGE
        return Permission.CREDENTIALS_MANAGE

    # Legacy API
    if path.startswith("/api/"):
        if verb == "GET":
            return Permission.FINANCIAL_READ
        if path.startswith("/api/transactions/"):
            return Permission.FINANCIAL_WRITE
        if path.startswith("/api/budgets"):
            return Permission.BUDGETS_MANAGE
        return Permission.CREDENTIALS_MANAGE

    # Web / HTMX
    if verb == "GET" and (path in _WEB_READ_PATHS or _WEB_DELETE_PREVIEW_RE.match(path)):
        return Permission.FINANCIAL_READ
    if verb == "POST" and path == "/transactions/preview":
        return Permission.FINANCIAL_READ  # non-persistent preview
    if verb == "POST" and path == "/transactions":
        return Permission.FINANCIAL_WRITE
    if verb == "POST" and _WEB_DELETE_RE.match(path):
        return Permission.FINANCIAL_EDIT_DELETE
    if verb == "POST" and path.startswith("/budgeting/"):
        return Permission.BUDGETS_MANAGE
    if verb == "POST" and path.startswith("/settings/"):
        return Permission.MASTER_DATA_MANAGE
    if verb != "GET":
        return Permission.CREDENTIALS_MANAGE
    return None


class TestFinancialAuthMiddleware:
    """Pure ASGI middleware enforcing the matrix only in TEST."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        settings = AuthSettings.from_env()
        if (
            settings.environment is not Environment.TEST
            or settings.mode is not AuthMode.ENFORCE
        ):
            await self.app(scope, receive, send)
            return
        permission = required_permission_for_route(
            scope.get("method", "GET"), scope.get("path", "/")
        )
        if permission is None:
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        correlation_id = new_correlation_id(headers.get("x-correlation-id"))
        try:
            if not is_test_database_identity(settings.database_url):
                raise AuthenticationError(
                    "test_database_identity_mismatch",
                    "TEST database identity could not be verified",
                    status_code=503,
                )
            if "x-actor" in headers:
                raise AuthenticationError(
                    "client_actor_not_trusted",
                    "Client-supplied actor identity is not trusted",
                    status_code=400,
                )
            token = None
            authorization = headers.get("authorization", "")
            scheme, _, value = authorization.partition(" ")
            if scheme.lower() == "bearer" and value.strip():
                token = value.strip()
            principal = authenticate_bearer(
                token, settings, correlation_id=correlation_id
            )
            authorize(principal, permission)
        except AuthenticationError as exc:
            await self._send_error(send, exc, correlation_id)
            return
        scope.setdefault("state", {})["principal"] = principal
        token = set_current_principal(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_principal(token)

    @staticmethod
    async def _send_error(send, exc: AuthenticationError, correlation_id: str) -> None:
        body = json.dumps(
            {
                "code": exc.code,
                "message": exc.message,
                "details": None,
                "detail": {"code": exc.code, "message": exc.message},
            }
        ).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"x-correlation-id", correlation_id.encode("ascii")),
        ]
        if exc.status_code == 401:
            headers.append((b"www-authenticate", b"Bearer"))
        await send(
            {
                "type": "http.response.start",
                "status": exc.status_code,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})
