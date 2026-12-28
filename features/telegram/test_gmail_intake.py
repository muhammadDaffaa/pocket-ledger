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
    assert "destination" in hold.missing()
    labels = [b.text for row in draft_keyboard(hold).inline_keyboard for b in row]
    assert any("🔒 Confirm" in label for label in labels)
    unknown = payload_to_draft(validate_payload({
        **PAYLOAD, "kind": "hold",
        "hold_reason": "Jenis belum dipetakan aman.",
    }))
    assert "hold" in unknown.missing()


def test_debit_online_and_cardless_sources_allowed():
    # Parser fix 27 Dec 2026: Debit Online sender + cardless transfer
    # payload (destination KAS FISIK) validate; spoof still rejected.
    p = validate_payload({**PAYLOAD, "source": "pasporbca@klikbca.com"})
    assert p["source"] == "pasporbca@klikbca.com"
    p = validate_payload({**PAYLOAD, "kind": "transfer",
                          "destination_hint": "KAS FISIK",
                          "merchant": "Tarik Tunai Cardless"})
    assert p["destination_hint"] == "KAS FISIK"
    draft = payload_to_draft(p)
    assert draft.direction == "transfer"
    assert draft.destination_hint == "KAS FISIK"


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
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))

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
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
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


def test_persistent_draft_roundtrip_timestamp_and_remove(tmp_path, monkeypatch):
    # Alex, 23 Dec 2026: unconfirmed Gmail draft persists with its
    # received timestamp until Confirm/Cancel; Resend reopens it.
    from features.telegram.gmail_intake import (
        load_persisted_drafts, persist_draft, remove_draft,
    )
    store = tmp_path / "drafts.json"
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS", str(store))
    draft = payload_to_draft(validate_payload(PAYLOAD))
    draft.description = "Pampers Pinkfong L28 4 bal"
    assert draft.gmail_draft_id == "abc123"
    assert draft.draft_received_at is not None
    body = draft_body(draft, "TEST", format_idr)
    assert "Received:" in body and "WIB" in body
    assert "Status: not recorded yet" in body
    persist_draft(draft)
    loaded = load_persisted_drafts()
    assert len(loaded) == 1
    assert loaded[0].description == "Pampers Pinkfong L28 4 bal"
    assert loaded[0].draft_received_at == draft.draft_received_at
    # Upsert, never duplicate.
    persist_draft(loaded[0])
    assert len(load_persisted_drafts()) == 1
    remove_draft("abc123")
    assert load_persisted_drafts() == []


def test_expired_gmail_draft_typed_text_offers_resend(tmp_path, monkeypatch):
    # Screenshot 23 Dec 2026 19:05: description typed after TTL got
    # "Unknown menu action". Now: clear expiry + Resend button.
    import time as _time
    from features.telegram.gmail_intake import persist_draft
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
    draft = payload_to_draft(validate_payload(PAYLOAD))
    draft.state = "edit_description"
    draft.created_at = _time.monotonic() - 31 * 60
    persist_draft(draft)

    async def exercise():
        message = SimpleNamespace(
            text="Pampers Pinkfong L28 4bal", reply_text=AsyncMock())
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"))
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
            "intake_sessions": {111: draft},
        })
        await menu.menu_text(update, context)
        body = message.reply_text.await_args.args[0]
        assert "expired" in body and "Unknown" not in body
        assert "WIB" in body  # draft timestamp shown
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        labels = [b.text for row in markup.inline_keyboard for b in row]
        assert any("Resend" in label for label in labels)
        # Resend callback reactivates with fresh TTL + edits intact.
        query = SimpleNamespace(
            data="intake:resend:abc123", answer=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()))
        update2 = SimpleNamespace(
            callback_query=query, message=None,
            effective_chat=SimpleNamespace(type="private"),
            effective_user=SimpleNamespace(id=111))
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=[])), \
             patch.object(menu, "get_categories",
                          AsyncMock(return_value=[])), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            await menu.callback(update2, context)
        active = context.bot_data["intake_sessions"][111]
        assert not active.expired()
        resent = query.message.reply_text.await_args.args[0]
        assert "Received:" in resent
    asyncio.run(exercise())


def test_draft_gmail_menu_lists_with_timestamp(tmp_path, monkeypatch):
    from features.telegram.gmail_intake import persist_draft
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
    persist_draft(payload_to_draft(validate_payload(PAYLOAD)))
    assert menu.normalize_menu_text("📨 Gmail Drafts") == "Gmail Drafts"

    async def exercise():
        message = SimpleNamespace(
            text="📨 Gmail Drafts", reply_text=AsyncMock())
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"))
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        await menu.menu_text(update, context)
        body = message.reply_text.await_args.args[0]
        assert "Gmail Drafts: 1 waiting" in body and "WIB" in body
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        data = [b.callback_data for row in markup.inline_keyboard
                for b in row]
        assert data == ["intake:resend:abc123"]
    asyncio.run(exercise())


def test_resend_callback_fits_telegram_64_byte_limit(tmp_path, monkeypatch):
    # Regression 24 Dec 2026: real gmail_draft_id is a 64-char
    # sha256; "intake:resend:" + full id = 78 bytes > Telegram
    # 64-byte callback_data limit -> Button_data_invalid, the
    # Draft Gmail button silently did nothing. Prefix must fit
    # and still reactivate the right draft.
    from features.telegram.gmail_intake import persist_draft
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
    payload = dict(PAYLOAD)
    payload["message_hash"] = "a" * 64
    payload["fingerprint"] = "b" * 64
    persist_draft(payload_to_draft(validate_payload(payload)))

    async def exercise():
        message = SimpleNamespace(
            text="📨 Gmail Drafts", reply_text=AsyncMock())
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"))
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        await menu.menu_text(update, context)
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        data = [b.callback_data for row in markup.inline_keyboard
                for b in row]
        assert len(data) == 1
        assert len(data[0].encode()) <= 64
        query = SimpleNamespace(
            data=data[0], answer=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()))
        update2 = SimpleNamespace(
            callback_query=query, message=None,
            effective_chat=SimpleNamespace(type="private"),
            effective_user=SimpleNamespace(id=111))
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=[])), \
             patch.object(menu, "get_categories",
                          AsyncMock(return_value=[])), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            await menu.callback(update2, context)
        active = context.bot_data["intake_sessions"][111]
        assert active.gmail_draft_id == "a" * 64
        assert not active.expired()
    asyncio.run(exercise())


def test_repeat_fingerprint_survives_with_warning(tmp_path, monkeypatch):
    # SEC-GMAIL-01 (27 Dec 2026): two legitimate Grab Rp9.000 same
    # day share a fingerprint; second draft must survive with a
    # visible duplicate warning, not be silently unlinked. Replay
    # of the same email (same message_hash) still dedupes.
    inbox = tmp_path / "inbox"
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_INBOX", str(inbox))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_STATE",
                       str(tmp_path / "state.json"))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
    first = {**PAYLOAD, "message_hash": "grab1", "fingerprint": "fpgrab",
             "amount": 9000, "merchant": "Grab"}
    second = {**first, "message_hash": "grab2"}
    enqueue_payload(first, inbox)
    enqueue_payload(second, inbox)

    async def exercise():
        context = SimpleNamespace(
            bot_data={"ordered_allowed_user_ids": [111]},
            bot=SimpleNamespace(send_message=AsyncMock()),
        )
        with patch.object(menu, "gmail_intake_enabled", return_value=True), \
             patch.object(menu, "get_accounts", AsyncMock(return_value=[
                 {"id": 2, "name": "BCA", "active": True,
                  "currency": "IDR"}])), \
             patch.object(menu, "get_categories", AsyncMock(return_value=[
                 {"id": 4, "name": "Food", "parent_category_id": None}])), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            assert await menu.process_gmail_intake_queue(context) == 2
            # Replay of first email: message-hash dedupe, no draft.
            enqueue_payload(first, inbox)
            assert await menu.process_gmail_intake_queue(context) == 0
        pending = context.bot_data.get("gmail_pending_drafts", [])
        active = context.bot_data["intake_sessions"][111]
        drafts = [active] + list(pending)
        warned = [d for d in drafts if d.duplicate_warning]
        assert len(drafts) == 2
        assert len(warned) == 1
        assert "Possible repeat" in warned[0].duplicate_warning
        assert warned[0].duplicate_override is False
    asyncio.run(exercise())


def test_queue_state_draft_files_owner_only(tmp_path, monkeypatch):
    # SEC-GMAIL-04: created stores are 0600 in a 0700 directory.
    import os
    import stat as _stat
    from features.telegram.gmail_intake import persist_draft, save_state
    store_dir = tmp_path / "data"
    inbox = store_dir / "inbox"
    path = enqueue_payload(PAYLOAD, inbox)
    state = store_dir / "state.json"
    save_state({"message_hashes": [], "fingerprints": []}, state)
    drafts = store_dir / "drafts.json"
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS", str(drafts))
    persist_draft(payload_to_draft(validate_payload(PAYLOAD)))
    for f in (path, state, drafts):
        assert _stat.S_IMODE(os.stat(f).st_mode) == 0o600, f
    assert _stat.S_IMODE(os.stat(store_dir).st_mode) == 0o700
    assert _stat.S_IMODE(os.stat(inbox).st_mode) == 0o700



# SEC-GMAIL-02/05/06 (27 Dec 2026)
def test_validate_amount_bound_and_future_rejected():
    from datetime import datetime, timedelta
    from features.telegram.gmail_intake import MAX_DRAFT_AMOUNT
    from features.telegram.intake import jakarta_now
    with pytest.raises(ValueError):
        validate_payload(dict(PAYLOAD, amount=MAX_DRAFT_AMOUNT + 1))
    future = (jakarta_now() + timedelta(days=2)).isoformat()
    with pytest.raises(ValueError):
        validate_payload(dict(PAYLOAD, tx_datetime=future))
    # salary-scale amount and near-future skew still pass
    validate_payload(dict(PAYLOAD, amount=13_726_774))
    skew = (jakarta_now() + timedelta(hours=12)).isoformat()
    validate_payload(dict(PAYLOAD, tx_datetime=skew))


def test_sender_auth_fail_rejected_unverified_flagged():
    with pytest.raises(ValueError):
        validate_payload(dict(PAYLOAD, sender_auth="fail"))
    draft = payload_to_draft(validate_payload(
        dict(PAYLOAD, sender_auth="unverified")))
    assert "tidak terverifikasi" in (draft.type_note or "")
    draft = payload_to_draft(validate_payload(
        dict(PAYLOAD, sender_auth="pass")))
    assert "tidak terverifikasi" not in (draft.type_note or "")


def test_invalid_payload_pruned_after_30_days(tmp_path, monkeypatch):
    import os
    import time as _time
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    old = inbox / "old.invalid"
    old.write_text("{}")
    past = _time.time() - 31 * 86400
    os.utime(old, (past, past))
    fresh = inbox / "fresh.invalid"
    fresh.write_text("{}")
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_INBOX", str(inbox))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_INTAKE_STATE",
                       str(tmp_path / "state.json"))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_DRAFTS",
                       str(tmp_path / "drafts.json"))
    context = SimpleNamespace(
        bot_data={"ordered_allowed_user_ids": [111],
                  "gmail_drafts_restored": True},
        bot=SimpleNamespace(send_message=AsyncMock()))
    with patch.object(menu, "gmail_intake_enabled", return_value=True):
        asyncio.run(menu.process_gmail_intake_queue(context))
    assert not old.exists()
    assert fresh.exists()
