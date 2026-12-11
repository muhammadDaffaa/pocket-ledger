"""TEST-only protected principal probe (S2-A3).

This router is additive and deliberately narrow:
- It exposes no financial data and performs no financial mutation.
- It is active only when the server process is configured as
  POCKET_LEDGER_ENV=test with POCKET_LEDGER_AUTH_MODE=enforce AND the
  server-side database identity is the dedicated Telegram TEST database.
- In DEV/Production (or any other configuration) the route behaves as
  not found, so existing DEV/Production behavior is unchanged.
- Existing financial endpoints are untouched and remain unenforced
  until a later explicitly approved checkpoint.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.security.auth import (
    AuthMode,
    AuthSettings,
    Environment,
    Permission,
    Principal,
    get_auth_settings,
    is_test_database_identity,
    require_permission,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Security"])


def _require_test_boundary(
    settings: AuthSettings = Depends(get_auth_settings),
) -> AuthSettings:
    if (
        settings.environment is not Environment.TEST
        or settings.mode is not AuthMode.ENFORCE
    ):
        raise HTTPException(status_code=404, detail="Not found")
    if not is_test_database_identity(settings.database_url):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "test_database_identity_mismatch",
                "message": "TEST database identity could not be verified",
            },
        )
    return settings


@router.get("/principal")
def read_principal(
    _boundary: AuthSettings = Depends(_require_test_boundary),
    principal: Principal = Depends(require_permission(Permission.FINANCIAL_READ)),
) -> dict:
    """Return the authenticated principal for a valid scoped credential."""
    return {"principal": principal.public_dict()}


@router.get("/admin-check")
def admin_check(
    _boundary: AuthSettings = Depends(_require_test_boundary),
    principal: Principal = Depends(require_permission(Permission.AUDIT_READ)),
) -> dict:
    """Admin-only probe proving role enforcement without financial data."""
    return {"principal": principal.public_dict(), "admin": True}
