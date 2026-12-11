"""Service-credential header for the Telegram TEST API client (S2-A3).

The token value lives only in ignored runtime configuration
(POCKET_LEDGER_TEST_SERVICE_TOKEN). It is never logged or returned.
When unset, no header is sent and existing TEST read behavior is
unchanged; financial writes remain governed by the existing TEST-only
write guard and are not activated by this module.
"""

from __future__ import annotations

import os


def service_auth_headers() -> dict[str, str]:
    token = os.getenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", "").strip()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}
