"""Service-credential header for the Telegram TEST API client (S2-A3/S2-B).

The token value lives only in ignored runtime configuration: the
POCKET_LEDGER_TEST_SERVICE_TOKEN environment variable, or the
mode-600 ``telegram-test.env`` file beside this module (overridable
via POCKET_LEDGER_TEST_SERVICE_TOKEN_FILE for tests). It is never
logged or returned. Financial writes remain governed by the existing
TEST-only write guard and are not activated by this module.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values


def _load_token() -> str:
    token = os.getenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", "").strip()
    if token:
        return token
    env_file = os.getenv("POCKET_LEDGER_TEST_SERVICE_TOKEN_FILE", "").strip()
    path = Path(env_file) if env_file else Path(__file__).with_name("telegram-test.env")
    if not path.is_file():
        return ""
    value = dotenv_values(path).get("POCKET_LEDGER_TEST_SERVICE_TOKEN")
    return value.strip() if isinstance(value, str) else ""


def service_auth_headers() -> dict[str, str]:
    token = _load_token()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}
