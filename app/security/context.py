"""Trusted actor context (S2-C).

The authenticated principal is derived server-side by the TEST auth
middleware and carried in a context variable. Client-supplied actor
identity is never trusted (X-Actor is rejected by the middleware).
Outside an authenticated request there is no principal and audit
attribution remains UNKNOWN, preserving DEV/Production behavior.
"""

from __future__ import annotations

from contextvars import ContextVar, Token

from app.security.auth import Principal

_current_principal: ContextVar[Principal | None] = ContextVar(
    "pocket_ledger_current_principal", default=None
)


def set_current_principal(principal: Principal | None) -> Token:
    return _current_principal.set(principal)


def reset_current_principal(token: Token) -> None:
    _current_principal.reset(token)


def current_principal() -> Principal | None:
    return _current_principal.get()


def audit_actor() -> str:
    principal = _current_principal.get()
    return principal.subject if principal is not None else "UNKNOWN"


def audit_correlation_id() -> str | None:
    principal = _current_principal.get()
    return principal.correlation_id if principal is not None else None
