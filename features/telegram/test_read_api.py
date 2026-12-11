import asyncio
from pathlib import Path

import pytest
from dotenv import dotenv_values

from features.telegram import read_api
from features.telegram.read_api import (
    TelegramReadBaseUrlError,
    assert_test_read_allowed,
    get_accounts,
    get_financial_position,
    get_history,
    get_monthly_summary,
)


def test_test_api_read_contracts_are_typed_after_synthetic_write(monkeypatch) -> None:
    # S2-B: TEST financial reads require the approved service credential,
    # loaded from the ignored runtime env file (value never printed).
    runtime_env = Path(__file__).with_name("telegram-test.env")
    token = dotenv_values(runtime_env).get("POCKET_LEDGER_TEST_SERVICE_TOKEN")
    if isinstance(token, str) and token:
        monkeypatch.setenv("POCKET_LEDGER_TEST_SERVICE_TOKEN", token)
    async def exercise() -> None:
        accounts = await get_accounts()
        history = await get_history()
        position = await get_financial_position()
        monthly = await get_monthly_summary()
        assert isinstance(accounts, list)
        assert isinstance(history, dict)
        assert history["total"] >= 1
        assert isinstance(history["items"], list)
        assert history["items"][0]["tx_type"] in {"EXPENSE", "TRANSFER", "INCOME"}
        assert isinstance(position, dict)
        assert isinstance(monthly, dict)
        assert set(monthly) == {"cash_flow", "funding", "classification"}

    asyncio.run(exercise())


def test_read_api_rejects_non_test_base_url(monkeypatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8012")
    with pytest.raises(TelegramReadBaseUrlError, match="TEST :8013 or Production :8002"):
        assert_test_read_allowed()


def test_get_accounts_merges_current_balance(monkeypatch) -> None:
    async def fake_get(path: str):
        if path == "/api/v1/accounts":
            return [{"id": 7, "name": "Cash", "opening_balance": 1000}]
        if path.startswith("/api/v1/analytics/financial-position"):
            return {
                "asset_accounts": [{"account_id": 7, "balance_as_of": 750}],
                "liability_accounts": [],
            }
        raise AssertionError(path)

    monkeypatch.setattr(read_api, "_get", fake_get)
    accounts = asyncio.run(get_accounts())
    assert accounts == [
        {"id": 7, "name": "Cash", "opening_balance": 1000, "current_balance": 750}
    ]
