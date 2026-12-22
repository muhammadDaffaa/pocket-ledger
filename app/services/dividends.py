"""Dividend card (Variant A) service -- catatan tabungan saham.

Gates (Alex, 22 Dec 2026): Received != Expected != Estimate.
Only RECEIVED counts toward YTD; EXPECTED is a schedule note;
monthly estimate is labelled ESTIMATE with its inputs shown;
yield is MISSING until a verified cost basis exists (no field
yet, so never computed). Records are notes only: no ledger
transaction, no balance movement. Entry is draft -> Confirm in
the Mini App; marking received is idempotent (double-tap safe).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.domain import DividendRecord, DividendSettings, DividendStatus


class DividendValidationError(ValueError):
    pass


def _row(r: DividendRecord) -> dict:
    return {
        "id": r.id,
        "ticker": r.ticker,
        "amount_idr": r.amount_idr,
        "status": r.status.value,
        "cum_date": r.cum_date.isoformat() if r.cum_date else None,
        "pay_date": r.pay_date.isoformat() if r.pay_date else None,
        "received_date": (r.received_date.isoformat()
                          if r.received_date else None),
        "note": r.note,
    }


def get_dividend_summary(*, today: date,
                         session_factory: sessionmaker[Session]) -> dict:
    with session_factory() as db:
        rows = db.scalars(select(DividendRecord)).all()
        settings = db.get(DividendSettings, 1)
    received = [r for r in rows if r.status == DividendStatus.RECEIVED
                and r.received_date and r.received_date.year == today.year]
    expected = sorted(
        (r for r in rows if r.status == DividendStatus.EXPECTED),
        key=lambda r: (r.pay_date or date.max, r.id))
    received_ytd = sum(r.amount_idr for r in received)
    expected_total = sum(r.amount_idr for r in expected)
    target = settings.target_idr if settings else None
    return {
        "year": today.year,
        "received_ytd_idr": received_ytd,
        "expected_total_idr": expected_total,
        "target_idr": target,
        "target_percent": (round(received_ytd * 100 / target)
                           if target else None),
        # ESTIMATE only: (received YTD + expected) spread over 12
        # months. Inputs returned so the UI can label it honestly.
        "estimate_monthly_idr": round((received_ytd + expected_total) / 12),
        "estimate_inputs": {"received_ytd_idr": received_ytd,
                            "expected_total_idr": expected_total,
                            "months": 12},
        "yield_status": "MISSING",
        "next": [_row(r) for r in expected[:5]],
        "received_count": len(received),
    }


def create_dividend(*, ticker: str, amount_idr: int, status: str,
                    cum_date: date | None, pay_date: date | None,
                    received_date: date | None, note: str | None,
                    actor: str,
                    session_factory: sessionmaker[Session]) -> dict:
    ticker = (ticker or "").strip().upper()
    if not ticker:
        raise DividendValidationError("Ticker wajib diisi.")
    if amount_idr <= 0:
        raise DividendValidationError("Nominal dividen harus > 0.")
    try:
        st = DividendStatus(status)
    except ValueError:
        raise DividendValidationError(
            "Status harus EXPECTED atau RECEIVED.") from None
    if st == DividendStatus.RECEIVED and received_date is None:
        raise DividendValidationError(
            "Dividen RECEIVED wajib tanggal terima.")
    if st == DividendStatus.EXPECTED:
        received_date = None
    with session_factory.begin() as db:
        row = DividendRecord(
            ticker=ticker, amount_idr=amount_idr, status=st,
            cum_date=cum_date, pay_date=pay_date,
            received_date=received_date,
            note=(note or "").strip() or None,
            created_by_actor=actor)
        db.add(row)
        db.flush()
        return _row(row)


def mark_dividend_received(*, record_id: int, received_date: date,
                           session_factory: sessionmaker[Session]) -> dict:
    """Idempotent: already-RECEIVED returns unchanged (no double
    count on double-tap/retry)."""
    with session_factory.begin() as db:
        row = db.get(DividendRecord, record_id)
        if row is None:
            raise DividendValidationError("Catatan dividen tidak ditemukan.")
        if row.status == DividendStatus.RECEIVED:
            return {**_row(row), "already_received": True}
        row.status = DividendStatus.RECEIVED
        row.received_date = received_date
        row.updated_at = datetime.now()
        db.flush()
        return {**_row(row), "already_received": False}


def set_dividend_target(*, target_idr: int | None,
                        session_factory: sessionmaker[Session]) -> dict:
    if target_idr is not None and target_idr <= 0:
        raise DividendValidationError("Target dividen harus > 0.")
    with session_factory.begin() as db:
        settings = db.get(DividendSettings, 1)
        if settings is None:
            settings = DividendSettings(id=1)
            db.add(settings)
        settings.target_idr = target_idr
        settings.updated_at = datetime.now()
        db.flush()
        return {"target_idr": settings.target_idr}
