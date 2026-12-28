"""On-demand Gmail intake check (Alex, 27 Dec 2026): no cron polling.

The Telegram bot runs on the Pi; the Gmail pollers run on the Muse
VM (Gmail connector credentials live there, and the VM is
outbound-only, so the Pi cannot invoke them directly). Bridge =
request/result files in the same owner-only store as the draft
queue:

- Tap "Check Gmail" -> bot writes data/gmail-check-<env>-request.json
  (0600) and waits for the matching result file.
- The VM-side runner (hidden_files/gmail-bca-intake/
  run_on_demand.py) sees the request over SSH, runs BOTH existing
  pollers once with the Production cron flags, enqueues drafts via
  the existing path, writes data/gmail-check-<env>-result.json and
  removes the request.
- Bot replies with a compact summary. Draft-only/Confirm-only and
  dedupe/duplicate_warning behaviour are unchanged; this module
  never writes a transaction.

Gated by POCKET_LEDGER_GMAIL_ON_DEMAND=1 so the button stays dark
in Production until Alex's explicit cutover go.
"""
from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from features.telegram.gmail_intake import _write_private
from features.telegram.write_api import bot_environment

# A request older than this is treated as abandoned (runner down)
# and may be replaced by a fresh tap.
STALE_AFTER = timedelta(minutes=10)
SOURCE_LABELS = {"bca": "BCA", "jago_gopay": "Jago/GoPay"}


def on_demand_enabled() -> bool:
    return os.getenv("POCKET_LEDGER_GMAIL_ON_DEMAND") == "1"


def _env_tag() -> str:
    return "prod" if bot_environment() == "production" else "test"


def request_path() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_CHECK_REQUEST", "").strip()
    return Path(raw) if raw else Path(
        f"data/gmail-check-{_env_tag()}-request.json")


def result_path() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_CHECK_RESULT", "").strip()
    return Path(raw) if raw else Path(
        f"data/gmail-check-{_env_tag()}-result.json")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def pending_request(path: Path | None = None) -> dict | None:
    """Fresh (non-stale) pending request, else None."""
    data = _read_json(path or request_path())
    if not data:
        return None
    try:
        requested = datetime.fromisoformat(str(data.get("requested_at")))
    except ValueError:
        return None
    if requested.tzinfo is None:
        requested = requested.replace(tzinfo=timezone.utc)
    if _now() - requested > STALE_AFTER:
        return None
    return data


def create_request(user_id: int,
                   path: Path | None = None) -> dict | None:
    """Write a check request unless one is already pending.

    Returns the request dict, or None when a fresh request already
    exists (double-tap / tap while running never double-runs).
    Any previous result is cleared so the waiter cannot read a
    stale summary.
    """
    path = path or request_path()
    if pending_request(path) is not None:
        return None
    request = {
        "request_id": secrets.token_hex(8),
        "target": "production" if _env_tag() == "prod" else "test",
        "requested_by": int(user_id),
        "requested_at": _now().isoformat(),
    }
    try:
        result_path().unlink()
    except OSError:
        pass
    _write_private(path, json.dumps(request, indent=2))
    return request


def read_result(request_id: str,
                path: Path | None = None) -> dict | None:
    """Result for exactly this request, else None."""
    data = _read_json(path or result_path())
    if not data or data.get("request_id") != request_id:
        return None
    return data


def _watermark_label(raw) -> str:
    try:
        moment = datetime.fromisoformat(str(raw))
    except ValueError:
        return "-"
    return moment.strftime("%d %b %H:%M")


def format_summary(result: dict) -> str:
    """Compact Telegram summary of one on-demand run."""
    lines = ["🔍 Check Gmail: done", "━━━━━━━━━━━━━━━"]
    total = 0
    for key, label in SOURCE_LABELS.items():
        entry = result.get(key) or {}
        if entry.get("error"):
            lines.append(
                f"❌ {label}: failed — {str(entry['error'])[:160]}")
            lines.append(
                "Watermark held before the failed email. "
                "Tap Check Gmail again later.")
            continue
        queued = entry.get("queued")
        queued = queued if isinstance(queued, int) else 0
        total += queued
        lines.append(
            f"{label}: {queued} new draft(s) "
            f"(watermark {_watermark_label(entry.get('watermark'))})")
        if entry.get("warning"):
            lines.append(f"⚠️ {label}: {str(entry['warning'])[:200]}")
    if total:
        lines.append(
            f"📨 Waiting: {total} draft(s) in Gmail Drafts\n"
            "Status: not recorded yet\n"
            "Tap Confirm on a draft to save it.")
    elif not any((result.get(k) or {}).get("error")
                 for k in SOURCE_LABELS):
        lines.append("No new transactions.")
    return "\n".join(lines)
