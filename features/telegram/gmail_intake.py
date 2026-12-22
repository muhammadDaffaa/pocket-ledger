"""Gmail BCA intake queue for the Pocket Ledger Telegram bot.

The Muse-side poller parses allowlisted BCA mail deterministically and
enqueues a normalized JSON payload over SSH. This module validates that
payload again inside the bot, dedupes by message hash/fingerprint, and
turns it into the existing editable IntakeDraft. It never writes a
transaction itself; Confirm in menu.py remains the only write path.
TEST and Production use separate inbox/state paths and matching API
targets, so a queue can never cross environments.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from features.telegram.intake import JAKARTA, IntakeDraft, redact
from features.telegram.write_api import TEST_API_BASE_URL, api_base_url, bot_environment

MAX_PAYLOAD_BYTES = 8192
ALLOWED_SOURCES = {"bca@bca.co.id", "kartukreditbca@bca.co.id",
                   "noreply@jago.com", "receipts@gotagihan.gojek.com"}
# Jago/GoPay pilot is DEVTEST-only until Alex UAT + explicit Production go.
TEST_ONLY_SOURCES = {"noreply@jago.com", "receipts@gotagihan.gojek.com"}
ALLOWED_KINDS = {"expense", "income", "transfer", "repay", "hold"}


PRODUCTION_API_BASE_URL = "http://127.0.0.1:8002"


def gmail_intake_enabled() -> bool:
    """Fail closed: explicit gate + environment/API pair must match."""
    if os.getenv("POCKET_LEDGER_GMAIL_INTAKE_ENABLED") != "1":
        return False
    env = bot_environment()
    return (
        (env == "test" and api_base_url() == TEST_API_BASE_URL)
        or (env == "production"
            and api_base_url() == PRODUCTION_API_BASE_URL)
    )


def _default_queue_paths() -> tuple[Path, Path]:
    if bot_environment() == "production":
        return (Path("data/gmail-intake-prod-inbox"),
                Path("data/gmail-intake-prod-state.json"))
    return (Path("data/gmail-intake-inbox"),
            Path("data/gmail-intake-state.json"))


def inbox_dir() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_INTAKE_INBOX", "").strip()
    return Path(raw) if raw else _default_queue_paths()[0]


def state_path() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_INTAKE_STATE", "").strip()
    return Path(raw) if raw else _default_queue_paths()[1]


def _clean(value, limit=160) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(redact(value).split())[:limit].strip()
    return text or None


def validate_payload(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("payload must be an object")
    if len(json.dumps(raw).encode()) > MAX_PAYLOAD_BYTES:
        raise ValueError("payload too large")
    source = _clean(raw.get("source"), 80)
    kind = _clean(raw.get("kind"), 20)
    message_hash = _clean(raw.get("message_hash"), 80)
    fingerprint = _clean(raw.get("fingerprint"), 80)
    if source not in ALLOWED_SOURCES:
        raise ValueError("source not allowlisted")
    if source in TEST_ONLY_SOURCES and bot_environment() != "test":
        raise ValueError("source is DEVTEST-only")
    if kind not in ALLOWED_KINDS:
        raise ValueError("kind not allowed")
    if not message_hash or not fingerprint:
        raise ValueError("dedupe keys missing")
    amount = raw.get("amount")
    if amount is not None and (not isinstance(amount, int) or amount <= 0):
        raise ValueError("amount invalid")
    tx_raw = _clean(raw.get("tx_datetime"), 40)
    try:
        tx_datetime = datetime.fromisoformat(tx_raw) if tx_raw else None
    except ValueError as exc:
        raise ValueError("tx_datetime invalid") from exc
    if tx_datetime is None:
        raise ValueError("tx_datetime missing")
    if tx_datetime.tzinfo is None:
        tx_datetime = tx_datetime.replace(tzinfo=JAKARTA)
    payload = {
        "source": source,
        "kind": kind,
        "message_hash": message_hash,
        "fingerprint": fingerprint,
        "amount": amount,
        "tx_datetime": tx_datetime.astimezone(JAKARTA).isoformat(),
        "merchant": _clean(raw.get("merchant")),
        "description": _clean(raw.get("description"), 200),
        "account_hint": _clean(raw.get("account_hint"), 40),
        "destination_hint": _clean(raw.get("destination_hint"), 40),
        "type_note": _clean(raw.get("type_note"), 240),
        "category_hint": _clean(raw.get("category_hint"), 40),
        "hold_reason": _clean(raw.get("hold_reason"), 240),
        "email_date": _clean(raw.get("email_date"), 40),
        "tx_type_label": _clean(raw.get("tx_type_label"), 80),
    }
    if kind != "hold" and not amount:
        raise ValueError("amount missing")
    if kind == "hold" and not payload["hold_reason"]:
        payload["hold_reason"] = "Jenis transaksi belum aman untuk draft otomatis."
    return payload


def payload_to_draft(payload: dict) -> IntakeDraft:
    kind = payload["kind"]
    # Legacy hold payloads that are really Repay/Transfer become
    # editable dynamic drafts; only unknown kinds stay HOLD.
    hold = payload.get("hold_reason") if kind == "hold" else None
    note = payload.get("type_note")
    if kind == "hold" and hold:
        low = hold.lower()
        if "repay" in low:
            kind, note, hold = "repay", hold, None
        elif "transfer" in low:
            kind, note, hold = "transfer", hold, None
    draft = IntakeDraft(
        direction=kind if kind != "hold" else "expense",
        amount=payload.get("amount"),
        account_hint=payload.get("account_hint"),
        destination_hint=payload.get("destination_hint"),
        type_note=note,
        category_hint=payload.get("category_hint"),
        tx_datetime=datetime.fromisoformat(payload["tx_datetime"]),
        datetime_defaulted=False,
        description=payload.get("description") or payload.get("merchant"),
        merchant=payload.get("merchant"),
        raw_text_redacted="Gmail BCA normalized payload (raw email not stored)",
        source_label=(
            f"🚀 PRODUCTION — Gmail draft · {payload['source']}"
            if bot_environment() == "production" else
            f"🧪 TEST — Gmail draft · {payload['source']}"),
        hold_reason=hold,
    )
    return draft


def load_state(path: Path | None = None) -> dict:
    path = path or state_path()
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"message_hashes": [], "fingerprints": []}
    return {
        "message_hashes": list(data.get("message_hashes") or [])[-1000:],
        "fingerprints": list(data.get("fingerprints") or [])[-1000:],
    }


def save_state(state: dict, path: Path | None = None) -> None:
    path = path or state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "message_hashes": list(state.get("message_hashes") or [])[-1000:],
        "fingerprints": list(state.get("fingerprints") or [])[-1000:],
    }, indent=2))
    tmp.replace(path)


def enqueue_payload(raw: dict, directory: Path | None = None) -> Path:
    payload = validate_payload(raw)
    directory = directory or inbox_dir()
    directory.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(payload["message_hash"].encode()).hexdigest()[:24]
    path = directory / f"{name}.json"
    tmp = directory / f".{name}.tmp"
    tmp.write_text(json.dumps(payload, indent=2))
    tmp.replace(path)
    return path
