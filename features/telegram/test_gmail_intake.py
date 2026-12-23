import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from features.telegram import menu
from features.telegram.gmail_intake import (
    enqueue_payload, gmail_intake_enabled, payload_to_draft, validate_payload,
)
from features.telegram.intake import draft_body, draft_keyboard
from features.telegram.formatting import format_idr

PAYLOAD = {
    "source": "bca@bca.co.id",
    "kind": "expense",
    "message_hash": "abc123",
    "fingerprint": "fp123",
    "amount": 67000,
    "tx_datetime": "2026-12-21T12:56:39+07:00",
    "merchant": "ESB Restaurant Tech D",
    "description": "QRIS Payment - ESB Restaurant Tech D",
    "account_hint": "BCA",
    "category_hint": "Food",
    "email_date": "2026-12-21T12:56:44+07:00",
    "tx_type_label": "QRIS Payment",
}


def test_validate_and_draft():
    payload = validate_payload(PAYLOAD)
    draft = payload_to_draft(payload)
    assert draft.amount == 67000
    assert draft.source_label.startswith("🧪 TEST — Gmail draft")
    assert "Gmail draft" in draft_body(draft, "TEST", format_idr)


def test_rejects_spoof_source_and_dynamic_hold():
    with pytest.raises(ValueError):
        validate_payload({**PAYLOAD, "source": "bca@evil.example"})
    hold = payload_to_draft(validate_payload({
        **PAYLOAD, "kind": "hold",
        "hold_reason": "CC bill payment is Repay, not expense.",
    }))
    # Legacy CC-payment hold becomes an editable Repay draft;
    # Confirm stays locked until account + liability are picked.
    assert hold.direction == "repay"
    assert hold.hold_reason is None
    assert "tujuan" in hold.missing()
    labels = [b.text for row in draft_keyboard(hold).inline_keyboard for b in row]
    assert any("🔒 Confirm" in label for label in labels)
    unknown = payload_to_draft(validate_payload({
        **PAYLOAD, "kind": "hold",
        "hold_reason": "Jenis belum dipetakan aman.",
    }))
    assert "hold" in unknown.missing()


def test_gate_fail_closed(monkeypatch):
    monkeypatch.delenv("POCKET_LEDGER_GMAIL_INTAKE_ENABLED", raising=False)
    assert gmail_intake_enabled() is False
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_ENABLED", "1")
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "test")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8013")
    assert gmail_intake_enabled() is True
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "production")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8002")
    assert gmail_intake_enabled() is True
    draft = payload_to_draft(validate_payload(PAYLOAD))
    assert draft.source_label.startswith("🚀 PRODUCTION — Gmail draft")
    # Mismatched environment/API pairs fail closed.
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8013")
    assert gmail_intake_enabled() is False
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "test")
    monkeypatch.setenv("POCKET_LEDGER_API_URL", "http://127.0.0.1:8002")
    assert gmail_intake_enabled() is False


def test_queue_dedupe_and_activate(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    state = tmp_path / "state.json"
    enqueue_payload(PAYLOAD, inbox)
    enqueue_payload(PAYLOAD, inbox)  # same file/hash
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_INBOX", str(inbox))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_STATE", str(state))

    async def exercise():
        context = SimpleNamespace(
            bot_data={"ordered_allowed_user_ids": [111]},
            bot=SimpleNamespace(send_message=AsyncMock()),
        )
        with patch.object(menu, "gmail_intake_enabled", return_value=True), \
             patch.object(menu, "get_accounts", AsyncMock(return_value=[
                 {"id": 2, "name": "Bank", "active": True, "currency": "IDR"}])), \
             patch.object(menu, "get_categories", AsyncMock(return_value=[
                 {"id": 4, "name": "Food", "parent_category_id": None}])), \
             patch.object(menu, "get_history", AsyncMock(return_value={"items": []})):
            assert await menu.process_gmail_intake_queue(context) == 1
            # Re-enqueue same payload: dedupe state blocks second draft.
            enqueue_payload(PAYLOAD, inbox)
            assert await menu.process_gmail_intake_queue(context) == 0
        context.bot.send_message.assert_awaited_once()
        draft = context.bot_data["intake_sessions"][111]
        assert draft.amount == 67000
        assert draft.category_name == "Food"
        assert json.loads(state.read_text())["message_hashes"] == ["abc123"]
    asyncio.run(exercise())


def test_jago_gopay_sources_allowed_test_and_production(monkeypatch):
    # Promoted 22 Dec 2026 after DEVTEST UAT + Alex go-prod.
    for env in ("test", "production"):
        monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", env)
        for src in ("noreply@jago.com", "receipts@gotagihan.gojek.com"):
            assert validate_payload({**PAYLOAD, "source": src})["source"] == src


def test_expired_session_unblocks_pending_and_ttl_restarts(tmp_path, monkeypatch):
    # Alex 23 Dec 2026: expired active draft blocked pending Gmail
    # drafts, and pending drafts expired while waiting in queue.
    import time as _time
    from features.telegram.intake import IntakeDraft
    inbox = tmp_path / "inbox"
    state = tmp_path / "state.json"
    enqueue_payload(PAYLOAD, inbox)
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_INBOX", str(inbox))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_STATE", str(state))
    stale = IntakeDraft(direction="expense", amount=1)
    stale.created_at = _time.monotonic() - 31 * 60

    async def exercise():
        context = SimpleNamespace(
            bot_data={"ordered_allowed_user_ids": [111],
                      "intake_sessions": {111: stale}},
            bot=SimpleNamespace(send_message=AsyncMock()),
        )
        with patch.object(menu, "gmail_intake_enabled", return_value=True),              patch.object(menu, "get_accounts", AsyncMock(return_value=[
                 {"id": 2, "name": "Bank", "active": True, "currency": "IDR"}])),              patch.object(menu, "get_categories", AsyncMock(return_value=[
                 {"id": 4, "name": "Food", "parent_category_id": None}])),              patch.object(menu, "get_history", AsyncMock(return_value={"items": []})):
            assert await menu.process_gmail_intake_queue(context) == 1
        draft = context.bot_data["intake_sessions"][111]
        assert draft.amount == 67000 and not draft.expired()
        context.bot.send_message.assert_awaited_once()
    asyncio.run(exercise())
