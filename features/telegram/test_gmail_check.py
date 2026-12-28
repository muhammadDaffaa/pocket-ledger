"""On-demand Check Gmail bridge tests (27 Dec 2026)."""
from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timedelta, timezone

import pytest

from features.telegram import gmail_check
from features.telegram.menu import (
    GMAIL_CHECK_LABEL, main_reply_keyboard, normalize_menu_text,
)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "POCKET_LEDGER_GMAIL_CHECK_REQUEST",
        str(tmp_path / "gmail-check-test-request.json"))
    monkeypatch.setenv(
        "POCKET_LEDGER_GMAIL_CHECK_RESULT",
        str(tmp_path / "gmail-check-test-result.json"))
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "test")
    return tmp_path


def test_create_request_private_and_single_run(store):
    request = gmail_check.create_request(111)
    assert request["target"] == "test"
    assert request["requested_by"] == 111
    mode = stat.S_IMODE(os.stat(gmail_check.request_path()).st_mode)
    assert mode == 0o600
    # Double-tap while pending never double-runs.
    assert gmail_check.create_request(111) is None


def test_stale_request_can_be_replaced(store):
    old = {
        "request_id": "old",
        "target": "test",
        "requested_by": 111,
        "requested_at": (
            datetime.now(timezone.utc) - timedelta(minutes=11)
        ).isoformat(),
    }
    gmail_check.request_path().write_text(json.dumps(old))
    assert gmail_check.pending_request() is None
    assert gmail_check.create_request(111)["request_id"] != "old"


def test_result_must_match_request(store):
    request = gmail_check.create_request(111)
    gmail_check.result_path().write_text(json.dumps(
        {"request_id": "other", "bca": {"queued": 1}}))
    assert gmail_check.read_result(request["request_id"]) is None
    gmail_check.result_path().write_text(json.dumps(
        {"request_id": request["request_id"],
         "bca": {"queued": 1}}))
    assert gmail_check.read_result(
        request["request_id"])["bca"]["queued"] == 1


def test_create_request_clears_stale_result(store):
    gmail_check.result_path().write_text(json.dumps(
        {"request_id": "stale", "bca": {"queued": 9}}))
    gmail_check.create_request(111)
    assert not gmail_check.result_path().exists()


def test_summary_success_warning_and_empty():
    text = gmail_check.format_summary({
        "bca": {"queued": 2, "watermark": "2026-12-27T06:30:00+07:00",
                "warning": "watermark lag 2.0 hari"},
        "jago_gopay": {"queued": 0,
                       "watermark": "2026-12-27T06:31:00+07:00"},
    })
    assert "BCA: 2 new draft(s)" in text
    assert "Jago/GoPay: 0 new draft(s)" in text
    assert "⚠️ BCA" in text
    assert "Waiting: 2 draft(s) in Gmail Drafts" in text
    assert "Status: not recorded yet" in text
    empty = gmail_check.format_summary({
        "bca": {"queued": 0}, "jago_gopay": {"queued": 0}})
    assert "No new transactions." in empty


def test_summary_error_keeps_watermark_note():
    text = gmail_check.format_summary({
        "bca": {"error": "Gmail API rc=5"},
        "jago_gopay": {"queued": 1,
                       "watermark": "2026-12-27T06:31:00+07:00"},
    })
    assert "❌ BCA: failed" in text
    assert "Watermark held before the failed email" in text
    assert "Waiting: 1 draft(s) in Gmail Drafts" in text


def test_label_normalizes():
    assert normalize_menu_text(GMAIL_CHECK_LABEL) == "Check Gmail"
    assert normalize_menu_text("Cek Gmail") == "Check Gmail"


def _labels(keyboard):
    return [button.text for row in keyboard.keyboard for button in row]


def test_keyboard_gated_and_wife_never_sees_button(monkeypatch):
    from features.telegram import menu as telegram_menu
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "production")
    monkeypatch.delenv("POCKET_LEDGER_GMAIL_ON_DEMAND", raising=False)
    assert GMAIL_CHECK_LABEL not in _labels(
        main_reply_keyboard(111, [111, 222]))
    monkeypatch.setenv("POCKET_LEDGER_GMAIL_ON_DEMAND", "1")
    assert GMAIL_CHECK_LABEL in _labels(
        main_reply_keyboard(111, [111, 222]))
    # Wife keyboard unchanged: no Check Gmail, no Gmail Drafts.
    wife = _labels(main_reply_keyboard(222, [111, 222]))
    assert GMAIL_CHECK_LABEL not in wife
    assert "📨 Gmail Drafts" not in wife
