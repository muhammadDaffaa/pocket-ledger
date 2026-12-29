from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Any

import httpx

from features.telegram.service_auth import service_auth_headers


TEST_API_BASE_URL = "http://127.0.0.1:8013"
ALLOWED_API_BASE_URLS = {TEST_API_BASE_URL, "http://127.0.0.1:8002"}


def api_base_url() -> str:
    url = os.getenv("POCKET_LEDGER_API_URL", TEST_API_BASE_URL)
    if url not in ALLOWED_API_BASE_URLS:
        raise TelegramReadBaseUrlError("API URL must be TEST :8013 or Production :8002")
    return url


class TelegramReadBaseUrlError(RuntimeError):
    pass


def assert_test_read_allowed() -> None:
    api_base_url()


async def _get(path: str) -> Any:
    assert_test_read_allowed()
    async with httpx.AsyncClient(
        base_url=api_base_url(),
        timeout=5.0,
    ) as client:
        response = await client.get(path, headers=service_auth_headers())
        response.raise_for_status()
        return response.json()


async def get_accounts() -> list[dict]:
    payload = await _get("/api/v1/accounts")
    accounts = payload if isinstance(payload, list) else []
    position = await get_financial_position()
    balances = {
        row["account_id"]: row["balance_as_of"]
        for row in (
            position.get("asset_accounts", [])
            + position.get("liability_accounts", [])
        )
        if isinstance(row, dict) and "account_id" in row and "balance_as_of" in row
    }
    return [
        {
            **account,
            **(
                {"current_balance": balances[account["id"]]}
                if account.get("id") in balances
                else {}
            ),
        }
        for account in accounts
        if isinstance(account, dict)
    ]


async def get_categories(tx_type: str | None = None) -> list[dict]:
    payload = await _get("/api/v1/categories")
    rows = payload if isinstance(payload, list) else []
    if tx_type is None:
        return rows
    return [row for row in rows
            if row.get("tx_type") == tx_type and row.get("active", True)]


async def get_financial_position(as_of: date | None = None) -> dict:
    value = as_of or datetime.now(ZoneInfo("Asia/Jakarta")).date()
    payload = await _get(
        f"/api/v1/analytics/financial-position?as_of={value.isoformat()}"
    )
    return payload if isinstance(payload, dict) else {}


async def get_investment_summary() -> dict | None:
    """Live investment/Journey summary; None = MISSING/unavailable."""
    try:
        payload = await _get("/api/v1/analytics/investment")
    except Exception:
        return None
    if not isinstance(payload, dict) or not payload.get("enabled"):
        return None
    summary = payload.get("summary")
    return summary if isinstance(summary, dict) else None


async def get_history(page_size: int = 10) -> dict:
    payload = await _get(
        f"/api/v1/transactions/history?page=1&page_size={page_size}"
    )
    return payload if isinstance(payload, dict) else {"items": [], "total": 0}


async def get_transaction(transaction_id: int) -> dict:
    payload = await _get(f"/api/v1/transactions/{transaction_id}")
    return payload if isinstance(payload, dict) else {}


async def get_monthly_summary(as_of: date | None = None) -> dict:
    value = as_of or datetime.now(ZoneInfo("Asia/Jakarta")).date()
    start = value.replace(day=1)
    cash_flow = await _get(
        "/api/v1/analytics/cash-flow"
        f"?as_of={value.isoformat()}&mode=CALENDAR_MONTH&cycles=3"
    )
    funding = await _get(
        "/api/v1/analytics/funding"
        f"?start_date={start.isoformat()}&end_date={value.isoformat()}"
    )
    classification = await _get(
        "/api/v1/analytics/expense-classification"
        f"?start_date={start.isoformat()}&end_date={value.isoformat()}"
    )
    return {
        "cash_flow": cash_flow if isinstance(cash_flow, dict) else {},
        "funding": funding if isinstance(funding, dict) else {},
        "classification": classification if isinstance(classification, dict) else {},
    }


async def get_budget_periods() -> list[dict]:
    """Payday cycles for the inline cycle picker, oldest first."""
    try:
        payload = await _get("/api/v1/budgets")
    except Exception:
        return []
    rows = payload.get("periods") if isinstance(payload, dict) else None
    return [r for r in rows if isinstance(r, dict)] if rows else []


async def get_current_budget_period_id() -> int | None:
    """Resolve the budget period covering today; None when unset."""
    try:
        payload = await _get("/api/v1/budgets/current")
    except Exception:
        return None
    period = payload.get("period") if isinstance(payload, dict) else None
    return period.get("id") if isinstance(period, dict) else None


async def get_reimbursement_claims(
    *, outstanding_only: bool = True,
) -> dict:
    suffix = "?outstanding_only=true" if outstanding_only else ""
    payload = await _get(f"/api/v1/reimbursement/claims{suffix}")
    return payload if isinstance(payload, dict) else {"claims": []}


async def get_current_budget() -> dict | None:
    try:
        payload = await _get("/api/v1/budgets/current")
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


async def get_budget_period_id_for_date(target: date) -> int | None:
    """Period covering target date, probing ids around the current one."""
    current = await get_current_budget()
    period = current.get("period") if isinstance(current, dict) else None
    if not isinstance(period, dict) or not period.get("id"):
        return None
    def covers(row) -> bool:
        try:
            return (date.fromisoformat(str(row["start_date"])[:10]) <= target
                    <= date.fromisoformat(str(row["end_date"])[:10]))
        except Exception:
            return False
    if covers(period):
        return period["id"]
    base = int(period["id"])
    for candidate in [base + d for d in (1, -1, 2, -2, 3, -3)]:
        if candidate < 1:
            continue
        try:
            payload = await _get(f"/api/v1/budgets/{candidate}")
        except Exception:
            continue
        row = payload.get("period") if isinstance(payload, dict) else None
        if isinstance(row, dict) and covers(row):
            return row["id"]
    return None
