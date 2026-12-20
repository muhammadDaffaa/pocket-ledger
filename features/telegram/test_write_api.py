import asyncio
from unittest.mock import AsyncMock

import pytest

import features.telegram.write_api as write_api
from features.telegram.write_api import TestWriteIdempotency as WriteIdempotency


def test_writes_are_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POCKET_LEDGER_TEST_WRITES_ENABLED", raising=False)
    with pytest.raises(write_api.TestWriteDisabledError):
        write_api.assert_test_write_allowed()


def test_writes_reject_non_test_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "1")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8012")
    with pytest.raises(write_api.TestWriteBaseUrlError):
        write_api.assert_test_write_allowed()


def test_double_confirmation_posts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    async def exercise() -> None:
        monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "1")
        monkeypatch.delenv("POCKET_LEDGER_TEST_API_URL", raising=False)
        poster = AsyncMock(return_value={"id": 42})
        monkeypatch.setattr(write_api, "create_test_expense", poster)
        gate = WriteIdempotency()
        expense = {
            "tx_date": "2026-12-10",
            "budget_period_id": 1,
            "item_category_id": 1,
            "item_amount": 12500,
            "payment_account_id": 1,
            "description": "TGB-06 synthetic",
        }
        first = await gate.submit_expense("chat:123:message:1", **expense)
        second = await gate.submit_expense("chat:123:message:1", **expense)
        assert first == {"id": 42}
        assert second == {"id": 42}
        assert poster.await_count == 1

    asyncio.run(exercise())


def test_double_transfer_confirmation_posts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    async def exercise() -> None:
        monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "1")
        monkeypatch.delenv("POCKET_LEDGER_TEST_API_URL", raising=False)
        poster = AsyncMock(return_value={"id": 43})
        monkeypatch.setattr(write_api, "create_test_transfer", poster)
        gate = WriteIdempotency()
        transfer = {
            "tx_date": "2026-12-10",
            "source_account_id": 1,
            "destination_account_id": 2,
            "amount": 10000,
            "description": "TGB-07 synthetic",
        }
        first = await gate.submit_transfer("chat:123:confirm:2", **transfer)
        second = await gate.submit_transfer("chat:123:confirm:2", **transfer)
        assert first == {"id": 43}
        assert second == {"id": 43}
        assert poster.await_count == 1

    asyncio.run(exercise())


def test_writes_disabled_by_default(monkeypatch) -> None:
    from features.telegram.write_api import writes_enabled

    monkeypatch.delenv("POCKET_LEDGER_TEST_WRITES_ENABLED", raising=False)
    assert writes_enabled() is False
    monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "0")
    assert writes_enabled() is False
    monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "yes")
    assert writes_enabled() is False
    monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "1")
    assert writes_enabled() is True


def test_reimbursement_write_flag_is_separate(monkeypatch) -> None:
    monkeypatch.delenv("POCKET_LEDGER_TEST_WRITES_ENABLED", raising=False)
    monkeypatch.delenv("POCKET_LEDGER_WRITES_ENABLED", raising=False)
    monkeypatch.setenv("POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED", "1")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8013")
    assert write_api.reimbursement_writes_enabled() is True
    write_api.assert_reimbursement_write_allowed()
    with pytest.raises(write_api.TestWriteDisabledError):
        write_api.assert_test_write_allowed()


def test_double_claim_confirmation_posts_once(monkeypatch) -> None:
    async def exercise() -> None:
        monkeypatch.setenv("POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED", "1")
        poster = AsyncMock(return_value={"id": 44})
        monkeypatch.setattr(
            write_api, "create_reimbursement_claim", poster)
        gate = WriteIdempotency()
        claim = {
            "amount": 300000,
            "purchase_date": "2026-12-20",
            "category_id": 11,
            "description": "belanja dapur",
            "actor_telegram_id": 456,
        }
        first = await gate.submit_reimbursement_claim("claim-key-1", **claim)
        second = await gate.submit_reimbursement_claim("claim-key-1", **claim)
        assert first == second == {"id": 44}
        assert poster.await_count == 1

    asyncio.run(exercise())


def test_generic_writes_do_not_enable_reimbursement(monkeypatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_WRITES_ENABLED", "1")
    monkeypatch.setenv("POCKET_LEDGER_TEST_WRITES_ENABLED", "1")
    monkeypatch.delenv(
        "POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED", raising=False)
    assert write_api.writes_enabled() is True
    assert write_api.reimbursement_writes_enabled() is False
    with pytest.raises(write_api.TestWriteDisabledError):
        write_api.assert_reimbursement_write_allowed()


def test_full_feature_only_dev_test(monkeypatch) -> None:
    monkeypatch.setenv("POCKET_LEDGER_WRITES_ENABLED", "1")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8013")
    for env in ("dev", "test"):
        monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", env)
        assert write_api.bot_environment() == env
        assert write_api.full_feature_enabled() is True
        write_api.assert_test_write_allowed()
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "production")
    assert write_api.full_feature_enabled() is False
    with pytest.raises(write_api.TestWriteDisabledError):
        write_api.assert_test_write_allowed()
    # Even a mislabelled DEV bot cannot generic-write to Production API.
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "dev")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8002")
    assert write_api.full_feature_enabled() is False
