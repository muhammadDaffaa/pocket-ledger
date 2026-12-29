"""Gmail intake queue (BCA + Jago + GoPay) for the Pocket Ledger Telegram bot.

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
from datetime import datetime, timedelta
from pathlib import Path

from features.telegram.intake import (
    BALANCE_CORRECTION, CORRECTION_CLASSIFICATIONS,
    CORRECTION_CURRENCIES, JAKARTA, IntakeDraft, jakarta_now, redact,
)
from features.telegram.write_api import TEST_API_BASE_URL, api_base_url, bot_environment

MAX_PAYLOAD_BYTES = 8192
ALLOWED_SOURCES = {"bca@bca.co.id", "kartukreditbca@bca.co.id",
                   "pasporbca@klikbca.com",
                   "noreply@jago.com", "receipts@gotagihan.gojek.com"}
# Jago/GoPay promoted to Production 22 Dec 2026 after DEVTEST UAT + Alex go.
ALLOWED_KINDS = {"expense", "income", "transfer", "repay", "hold",
                 BALANCE_CORRECTION}
# Balance corrections are never created from email: the only
# accepted source is a local operator enqueue (SSH + enqueue
# script, same trust boundary as the poller) carrying explicit
# reason/evidence. A spoofed bank email therefore cannot mint a
# correction draft, and this source cannot mint any other kind.
MANUAL_CORRECTION_SOURCE = "manual:balance-correction"
# SEC-GMAIL-05 (27 Dec 2026): single-draft amount bound. Far above
# any real household transaction (salary ~Rp13,7jt, car installment
# Rp3,21jt); blocks absurd parse/spoof amounts only.
MAX_DRAFT_AMOUNT = 250_000_000
# USD correction bound in cents ($100,000): a rupiah-scale number
# typed into a USD draft is rejected instead of landing as cents.
MAX_USD_CENTS = 10_000_000
# SEC-GMAIL-02: poller-computed sender authenticity verdict.
ALLOWED_SENDER_AUTH = {"pass", "unverified"}


PRODUCTION_API_BASE_URL = "http://127.0.0.1:8002"


def _write_private(path: Path, text: str) -> None:
    """SEC-GMAIL-04: queue/state/draft stores are owner-only.

    Parent dir 0700, file 0600, regardless of umask. Existing
    loose permissions are tightened on every write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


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
    if kind not in ALLOWED_KINDS:
        raise ValueError("kind not allowed")
    correction = kind == BALANCE_CORRECTION
    if correction:
        if source != MANUAL_CORRECTION_SOURCE:
            raise ValueError(
                "balance correction requires manual enqueue source")
    elif source not in ALLOWED_SOURCES:
        raise ValueError("source not allowlisted")
    if not correction and (not message_hash or not fingerprint):
        raise ValueError("dedupe keys missing")
    amount = raw.get("amount")
    if correction:
        # Signed, nonzero, bounded in the account's minor unit
        # (whole rupiah for IDR, cents for USD).
        if (isinstance(amount, bool) or not isinstance(amount, int)
                or amount == 0 or abs(amount) > MAX_DRAFT_AMOUNT):
            raise ValueError("amount invalid")
    elif amount is not None and (isinstance(amount, bool)
                               or not isinstance(amount, int)
                               or amount <= 0
                               or amount > MAX_DRAFT_AMOUNT):
        raise ValueError("amount invalid")
    sender_auth = _clean(raw.get("sender_auth"), 20)
    if sender_auth is not None and sender_auth not in ALLOWED_SENDER_AUTH:
        # "fail" (explicit SPF/DKIM/DMARC failure) never becomes a
        # draft; pollers skip it before enqueue, this is defence
        # in depth at the queue boundary.
        raise ValueError("sender auth not accepted")
    tx_raw = _clean(raw.get("tx_datetime"), 40)
    try:
        tx_datetime = datetime.fromisoformat(tx_raw) if tx_raw else None
    except ValueError as exc:
        raise ValueError("tx_datetime invalid") from exc
    if tx_datetime is None:
        raise ValueError("tx_datetime missing")
    if tx_datetime.tzinfo is None:
        tx_datetime = tx_datetime.replace(tzinfo=JAKARTA)
    # SEC-GMAIL-05: reject future-dated drafts (>1 day ahead allows
    # timezone/clock skew on legitimate bank mail).
    if tx_datetime > jakarta_now() + timedelta(days=1):
        raise ValueError("tx_datetime in future")
    currency = _clean(raw.get("currency"), 10)
    currency = currency.upper() if currency else None
    classification = _clean(
        raw.get("classification")
        or raw.get("correction_classification"), 60)
    classification = classification.upper() if classification else None
    reason = _clean(
        raw.get("reason") or raw.get("correction_reason")
        or raw.get("description"), 240)
    evidence = _clean(
        raw.get("evidence") or raw.get("correction_evidence"), 240)
    if correction:
        if currency not in CORRECTION_CURRENCIES:
            raise ValueError("correction currency invalid")
        if currency == "USD" and abs(amount) > MAX_USD_CENTS:
            raise ValueError("amount invalid")
        if classification not in CORRECTION_CLASSIFICATIONS:
            raise ValueError("correction classification invalid")
        if not reason:
            raise ValueError("correction reason missing")
        if not evidence:
            raise ValueError("correction evidence missing")
        if not _clean(raw.get("account_hint"), 40):
            raise ValueError("correction account_hint missing")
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
        "sender_auth": sender_auth,
        "currency": currency if correction else "IDR",
        "classification": classification if correction else None,
        "reason": reason if correction else None,
        "evidence": evidence if correction else None,
    }
    if correction and (not message_hash or not fingerprint):
        # Deterministic dedupe keys from the correction content:
        # re-enqueueing the identical correction replays into the
        # existing message-hash dedupe instead of a second draft.
        basis = json.dumps({
            "kind": kind, "account_hint": payload["account_hint"],
            "amount": amount, "currency": currency,
            "classification": classification, "reason": reason,
            "evidence": evidence,
            "tx_datetime": payload["tx_datetime"],
        }, sort_keys=True)
        digest = hashlib.sha256(basis.encode()).hexdigest()
        payload["message_hash"] = message_hash or digest
        payload["fingerprint"] = fingerprint or digest[:32]
    if kind != "hold" and not amount:
        raise ValueError("amount missing")
    if kind == "hold" and not payload["hold_reason"]:
        payload["hold_reason"] = "Transaction type is not safe to auto-draft yet."
    return payload


def payload_to_draft(payload: dict) -> IntakeDraft:
    kind = payload["kind"]
    # Legacy hold payloads that are really Repay/Transfer become
    # editable dynamic drafts; only unknown kinds stay HOLD.
    hold = payload.get("hold_reason") if kind == "hold" else None
    note = payload.get("type_note")
    if payload.get("sender_auth") == "unverified":
        # SEC-GMAIL-02 fail-open-with-warning: authenticity could
        # not be proven (missing/unparseable Authentication-Results),
        # so the draft stays but is visibly flagged for Alex.
        warning = ("⚠️ Pengirim email tidak terverifikasi "
                   "(SPF/DKIM/DMARC tidak terbukti pass). "
                   "Check it before you tap Confirm.")
        note = f"{warning} {note}" if note else warning
    if kind == "hold" and hold:
        low = hold.lower()
        if "repay" in low:
            kind, note, hold = "repay", hold, None
        elif "transfer" in low:
            kind, note, hold = "transfer", hold, None
    draft = IntakeDraft(
        direction=kind if kind != "hold" else "expense",
        amount=payload.get("amount"),
        currency=payload.get("currency") or "IDR",
        correction_classification=payload.get("classification"),
        correction_reason=payload.get("reason"),
        correction_evidence=payload.get("evidence"),
        account_hint=payload.get("account_hint"),
        destination_hint=payload.get("destination_hint"),
        type_note=note,
        category_hint=payload.get("category_hint"),
        tx_datetime=datetime.fromisoformat(payload["tx_datetime"]),
        datetime_defaulted=False,
        description=(payload.get("reason")
                     if kind == BALANCE_CORRECTION else
                     payload.get("description")
                     or payload.get("merchant")),
        merchant=payload.get("merchant"),
        raw_text_redacted=(
            "Manual balance-correction payload (no raw source stored)"
            if kind == BALANCE_CORRECTION else
            "Gmail normalized payload (raw email not stored)"),
        source_label=(
            ("🚀 PRODUCTION — Balance correction draft"
             if bot_environment() == "production" else
             "🧪 TEST — Balance correction draft")
            if kind == BALANCE_CORRECTION else
            f"🚀 PRODUCTION — Gmail draft · {payload['source']}"
            if bot_environment() == "production" else
            f"🧪 TEST — Gmail draft · {payload['source']}"),
        hold_reason=hold,
        gmail_draft_id=payload.get("message_hash"),
        draft_received_at=jakarta_now(),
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
    _write_private(path, json.dumps({
        "message_hashes": list(state.get("message_hashes") or [])[-1000:],
        "fingerprints": list(state.get("fingerprints") or [])[-1000:],
    }, indent=2))


def enqueue_payload(raw: dict, directory: Path | None = None) -> Path:
    payload = validate_payload(raw)
    directory = directory or inbox_dir()
    name = hashlib.sha256(payload["message_hash"].encode()).hexdigest()[:24]
    path = directory / f"{name}.json"
    _write_private(path, json.dumps(payload, indent=2))
    return path

# -------------------------------------------------------------------
# Persistent unconfirmed Gmail drafts (Alex, 23 Dec 2026).
# A Gmail draft survives TTL expiry and bot restart until Alex taps
# Confirm (recorded) or Cancel (discarded). The 📨 Draft Gmail menu
# button lists them with their received timestamp and a Resend
# button each. Records hold only the normalized draft fields —
# never raw email, account/card numbers, or credentials.
_DRAFT_FIELDS = (
    "direction", "amount", "currency", "account_currency",
    "correction_classification", "correction_reason",
    "correction_evidence", "account_id", "account_name",
    "account_hint", "account_kind", "destination_account_id",
    "destination_account_name", "destination_hint",
    "destination_kind", "allocation_category_id",
    "allocation_category_name", "type_note", "category_id",
    "category_name", "category_hint", "subcategory_id",
    "subcategory_name", "has_subcategories", "budget_period_id",
    "budget_period_label", "datetime_defaulted", "description",
    "merchant", "duplicate_warning", "source_label", "hold_reason",
    "raw_text_redacted", "confirmation_key", "gmail_draft_id",
)


def drafts_path() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_DRAFTS", "").strip()
    if raw:
        return Path(raw)
    name = ("gmail-drafts-prod.json" if bot_environment() == "production"
            else "gmail-drafts-test.json")
    return Path("data") / name


def draft_to_record(draft: IntakeDraft) -> dict:
    record = {k: getattr(draft, k) for k in _DRAFT_FIELDS}
    record["tx_datetime"] = draft.tx_datetime.astimezone(JAKARTA).isoformat()
    record["draft_received_at"] = (
        draft.draft_received_at.astimezone(JAKARTA).isoformat()
        if draft.draft_received_at else None)
    return record


def record_to_draft(record: dict) -> IntakeDraft:
    kwargs = {k: record.get(k) for k in _DRAFT_FIELDS}
    kwargs["tx_datetime"] = datetime.fromisoformat(record["tx_datetime"])
    received = record.get("draft_received_at")
    kwargs["draft_received_at"] = (
        datetime.fromisoformat(received) if received else None)
    draft = IntakeDraft(**kwargs)
    draft.state = "review"
    draft.confirmed = False
    return draft


def load_draft_records(path: Path | None = None) -> list[dict]:
    path = path or drafts_path()
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    rows = data.get("drafts") if isinstance(data, dict) else None
    return [r for r in (rows or []) if isinstance(r, dict)
            and r.get("gmail_draft_id")]


def _save_draft_records(records: list[dict],
                        path: Path | None = None) -> None:
    path = path or drafts_path()
    _write_private(path, json.dumps({"drafts": records}, indent=2))


def persist_draft(draft: IntakeDraft,
                  path: Path | None = None) -> None:
    """Upsert one unconfirmed Gmail draft (no-op for Shortcut)."""
    if not draft.gmail_draft_id:
        return
    records = [r for r in load_draft_records(path)
               if r.get("gmail_draft_id") != draft.gmail_draft_id]
    records.append(draft_to_record(draft))
    records.sort(key=lambda r: r.get("draft_received_at") or "")
    _save_draft_records(records[-50:], path)


def remove_draft(gmail_draft_id: str | None,
                 path: Path | None = None) -> None:
    if not gmail_draft_id:
        return
    records = load_draft_records(path)
    kept = [r for r in records
            if r.get("gmail_draft_id") != gmail_draft_id]
    if len(kept) != len(records):
        _save_draft_records(kept, path)


def load_persisted_drafts(path: Path | None = None) -> list[IntakeDraft]:
    drafts = []
    for record in load_draft_records(path):
        try:
            drafts.append(record_to_draft(record))
        except Exception:
            continue
    return drafts

