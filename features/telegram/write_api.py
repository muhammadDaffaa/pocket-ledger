from __future__ import annotations

import os
from typing import Any

import httpx

from features.telegram.service_auth import service_auth_headers


TEST_API_BASE_URL = "http://127.0.0.1:8013"


class TestWriteDisabledError(RuntimeError):
    pass


class TestWriteBaseUrlError(RuntimeError):
    pass


def writes_enabled() -> bool:
    """Generic writes are disabled by default: only explicit "1"."""
    return (os.getenv("POCKET_LEDGER_WRITES_ENABLED")
            or os.getenv("POCKET_LEDGER_TEST_WRITES_ENABLED")) == "1"


def bot_environment() -> str:
    """Explicit bot environment, defaulting safely from API target.

    DEV/TEST are full-feature testing surfaces. Anything else is
    Production, where generic chat writes stay read-only and the
    wife reimbursement claim is the sole write exception.
    """
    raw = os.getenv("POCKET_LEDGER_BOT_ENVIRONMENT", "").strip().lower()
    if raw in {"dev", "development"}:
        return "dev"
    if raw in {"test", "testing"}:
        return "test"
    if raw in {"prod", "production"}:
        return "production"
    return "production" if api_base_url().endswith(":8002") else "test"


def full_feature_enabled() -> bool:
    """Full reply-keyboard writes only on DEV/TEST API :8013."""
    return (
        bot_environment() in {"dev", "test"}
        and writes_enabled()
        and api_base_url() == TEST_API_BASE_URL
    )


ALLOWED_API_BASE_URLS = {TEST_API_BASE_URL, "http://127.0.0.1:8002"}


def api_base_url() -> str:
    url = os.getenv("POCKET_LEDGER_API_URL", TEST_API_BASE_URL)
    if url not in ALLOWED_API_BASE_URLS:
        raise TestWriteBaseUrlError("API URL must be TEST :8013 or Production :8002")
    return url


def assert_test_write_allowed() -> None:
    if not full_feature_enabled():
        raise TestWriteDisabledError(
            "Generic writes are DEV/TEST-only and disabled here")
    api_base_url()


def reimbursement_writes_enabled() -> bool:
    """Wife-claim writes have their own explicit gate.

    Generic transaction writes deliberately do NOT enable claims:
    restarting a bot with generic writes on must never surface or
    accept the claim shortcut before reimbursement itself is
    approved for that environment.
    """
    return os.getenv("POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED") == "1"


def intake_writes_enabled() -> bool:
    """Shortcut-intake writes have their own explicit gate.

    Generic Production chat writes stay read-only; the only intake
    write path is an allowlisted user tapping Confirm on a parsed
    draft. Enabling generic writes never enables intake, and vice
    versa.
    """
    return os.getenv("POCKET_LEDGER_INTAKE_WRITES_ENABLED") == "1"


def assert_intake_write_allowed() -> None:
    if not intake_writes_enabled():
        raise TestWriteDisabledError("Shortcut intake writes are disabled")
    api_base_url()


def assert_reimbursement_write_allowed() -> None:
    if not reimbursement_writes_enabled():
        raise TestWriteDisabledError("Reimbursement claim writes are disabled")
    api_base_url()


async def post_json(path: str, payload: dict[str, Any],
                    idempotency_key: str | None = None,
                    *, reimbursement: bool = False,
                    intake: bool = False,
                    auth_scope: str | None = None) -> dict[str, Any]:
    if intake:
        assert_intake_write_allowed()
    elif reimbursement:
        assert_reimbursement_write_allowed()
    else:
        assert_test_write_allowed()
    async with httpx.AsyncClient(
        base_url=api_base_url(),
        timeout=10.0,
    ) as client:
        scope = auth_scope or ("viewer" if reimbursement else "operator")
        headers = service_auth_headers(scope)
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        response = await client.post(path, json=payload, headers=headers)
        response.raise_for_status()
        body = response.json()
        return body if isinstance(body, dict) else {}


async def create_test_expense(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int,
    item_category_id: int,
    item_amount: int,
    payment_account_id: int,
    description: str,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/expenses",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "items": [
                {
                    "category_id": item_category_id,
                    "amount": item_amount,
                    "description": description,
                }
            ],
            "payments": [
                {
                    "account_id": payment_account_id,
                    "amount": item_amount,
                }
            ],
            "description": description,
        },
        idempotency_key=idempotency_key,
    )


async def create_test_income(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    destination_account_id: int,
    received_amount: int,
    item_category_id: int,
    description: str,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/income",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "destination_account_id": destination_account_id,
            "received_amount": received_amount,
            "items": [
                {
                    "category_id": item_category_id,
                    "amount": received_amount,
                    "description": description,
                }
            ],
            "description": description,
        },
        idempotency_key=idempotency_key,
    )


async def create_test_transfer(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
    description: str,
    allocation_category_id: int | None = None,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/transfers",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "source_account_id": source_account_id,
            "destination_account_id": destination_account_id,
            "amount": amount,
            "description": description,
            "allocation_category_id": allocation_category_id,
        },
        idempotency_key=idempotency_key,
    )


class TestWriteIdempotency:
    def __init__(self) -> None:
        self._results: dict[str, dict[str, Any]] = {}

    async def submit_expense(
        self,
        confirmation_key: str,
        **expense: Any,
    ) -> dict[str, Any]:
        if confirmation_key in self._results:
            return self._results[confirmation_key]
        result = await create_test_expense(idempotency_key=confirmation_key, **expense)
        self._results[confirmation_key] = result
        return result

    async def submit_income(
        self,
        confirmation_key: str,
        **income: Any,
    ) -> dict[str, Any]:
        if confirmation_key in self._results:
            return self._results[confirmation_key]
        result = await create_test_income(idempotency_key=confirmation_key, **income)
        self._results[confirmation_key] = result
        return result

    async def submit_reimbursement_claim(
        self,
        confirmation_key: str,
        **claim: Any,
    ) -> dict[str, Any]:
        if confirmation_key in self._results:
            return self._results[confirmation_key]
        result = await create_reimbursement_claim(
            idempotency_key=confirmation_key, **claim)
        self._results[confirmation_key] = result
        return result

    async def submit_transfer(
        self,
        confirmation_key: str,
        **transfer: Any,
    ) -> dict[str, Any]:
        if confirmation_key in self._results:
            return self._results[confirmation_key]
        result = await create_test_transfer(idempotency_key=confirmation_key, **transfer)
        self._results[confirmation_key] = result
        return result


async def create_reimbursement_claim(
    *,
    idempotency_key: str | None = None,
    amount: int,
    purchase_date: str,
    category_id: int,
    description: str,
    actor_telegram_id: int,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/reimbursement/claims",
        {
            "amount": amount,
            "purchase_date": purchase_date,
            "category_id": category_id,
            "description": description,
            "actor_telegram_id": actor_telegram_id,
            "idempotency_key": idempotency_key,
        },
        idempotency_key=idempotency_key,
        reimbursement=True,
    )


async def create_category(*, name: str, tx_type: str) -> dict[str, Any]:
    return await post_json(
        "/api/v1/categories", {"name": name, "tx_type": tx_type},
        auth_scope="admin",
    )


def mode_label() -> str:
    """Human label for the environment this bot instance serves."""
    env = bot_environment()
    if env == "production":
        return "🚀 PRODUCTION"
    return "🧪 DEV MODE" if env == "dev" else "🧪 TEST MODE"


async def create_intake_expense(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int | None,
    item_category_id: int,
    item_amount: int,
    payment_account_id: int,
    description: str,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/expenses",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "items": [{
                "category_id": item_category_id,
                "amount": item_amount,
                "description": description,
            }],
            "payments": [{
                "account_id": payment_account_id,
                "amount": item_amount,
            }],
            "description": description,
        },
        idempotency_key=idempotency_key,
        intake=True,
    )


async def create_intake_income(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int | None = None,
    destination_account_id: int,
    received_amount: int,
    item_category_id: int,
    description: str,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/income",
        {
            "tx_date": tx_date,
            "destination_account_id": destination_account_id,
            "received_amount": received_amount,
            "items": [{
                "category_id": item_category_id,
                "amount": received_amount,
                "description": description,
            }],
            "description": description,
        },
        idempotency_key=idempotency_key,
        intake=True,
    )


async def create_intake_transfer(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int | None = None,
    source_account_id: int,
    destination_account_id: int,
    amount: int,
    description: str,
    allocation_category_id: int | None = None,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/transactions/transfers",
        {
            "tx_date": tx_date,
            "source_account_id": source_account_id,
            "destination_account_id": destination_account_id,
            "amount": amount,
            "description": description,
            "allocation_category_id": allocation_category_id,
        },
        idempotency_key=idempotency_key,
        intake=True,
    )


async def create_intake_repay(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int | None = None,
    asset_account_id: int,
    liability_account_id: int,
    amount: int,
    description: str,
    allocation_category_id: int | None = None,
) -> dict[str, Any]:
    return await post_json(
        "/api/v1/liabilities/repayments",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "asset_account_id": asset_account_id,
            "liability_account_id": liability_account_id,
            "amount": amount,
            "description": description,
            "allocation_category_id": allocation_category_id,
        },
        idempotency_key=idempotency_key,
        intake=True,
    )


async def create_intake_balance_correction(
    *,
    idempotency_key: str | None = None,
    tx_date: str,
    budget_period_id: int | None = None,
    account_id: int,
    amount: int,
    reason: str,
    classification: str,
    evidence: str | None = None,
    currency: str,
) -> dict[str, Any]:
    """Confirm-only balance correction (signed minor units).

    amount is whole rupiah for IDR and cents for USD; currency is
    always sent so the backend can reject a currency mismatch
    instead of landing cents as rupiah. Intake gate + idempotency
    key match the other Confirm-only write paths.
    """
    return await post_json(
        "/api/v1/transactions/balance-corrections",
        {
            "tx_date": tx_date,
            "budget_period_id": budget_period_id,
            "account_id": account_id,
            "amount": amount,
            "reason": reason,
            "classification": classification,
            "evidence": evidence,
            "currency": currency,
        },
        idempotency_key=idempotency_key,
        intake=True,
    )
