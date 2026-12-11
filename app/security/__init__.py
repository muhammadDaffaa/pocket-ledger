"""Pocket Ledger security foundation (additive, not globally enforced)."""

from app.security.middleware import (
    TestFinancialAuthMiddleware,
    required_permission_for_route,
)
from app.security.auth import (
    AuthMode,
    AuthSettings,
    AuthenticationError,
    Environment,
    Permission,
    Principal,
    Role,
    authenticate_bearer,
    authorize,
    get_auth_settings,
    hash_service_token,
    is_test_database_identity,
    require_permission,
)

__all__ = [
    "AuthMode",
    "AuthSettings",
    "AuthenticationError",
    "Environment",
    "Permission",
    "Principal",
    "Role",
    "authenticate_bearer",
    "authorize",
    "get_auth_settings",
    "hash_service_token",
    "is_test_database_identity",
    "require_permission",
    "TestFinancialAuthMiddleware",
    "required_permission_for_route",
]
