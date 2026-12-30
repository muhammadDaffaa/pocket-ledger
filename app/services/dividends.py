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

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.domain import (
    Account, AccountKind, AccountMovement,
    DividendRecord, DividendSettings, DividendStatus,
    StockHoldingSnapshot)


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
        holdings = db.scalars(select(StockHoldingSnapshot)).all()
        savings = _savings_buckets(db)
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
        "journey": _journey_summary(rows),
        "calendar": _calendar_summary(rows, today),
        "next_dividend": _next_dividend(expected, today),
        "savings": savings,
        "holdings": _holdings_summary(holdings),
    }


def _next_dividend(expected, today: date) -> dict | None:
    """Widget-equivalent next-dividend card data: the earliest
    EXPECTED schedule (by pay date, undated last). Countdowns are
    plain date arithmetic; a missing date stays MISSING (None),
    never guessed. An EXPECTED row whose pay date already passed
    is flagged overdue -- it is still not RECEIVED."""
    if not expected:
        return None
    r = expected[0]
    return {
        **_row(r),
        "days_until_cum": ((r.cum_date - today).days
                           if r.cum_date else None),
        "days_until_pay": ((r.pay_date - today).days
                           if r.pay_date else None),
        "overdue": bool(r.pay_date and r.pay_date < today),
    }


def _calendar_summary(rows, today: date) -> dict:
    """Dividend calendar: EXPECTED (announced/scheduled) and
    RECEIVED kept in separate buckets per month -- never summed
    together. Projection basis is stated explicitly: announced
    EXPECTED rows with a pay date inside the next 12 months,
    spread over 12. Without such rows there is NO estimate
    (monthly_idr=None); received history is never extrapolated
    into a promise."""
    months: dict[str, dict] = {}

    def bucket(d: date) -> dict:
        key = d.strftime("%Y-%m")
        return months.setdefault(key, {
            "month": key,
            "expected_idr": 0, "expected_count": 0,
            "received_idr": 0, "received_count": 0,
            "expected": [], "received": [],
        })

    horizon = date(today.year + 1, today.month, today.day) \
        if not (today.month == 2 and today.day == 29) \
        else date(today.year + 1, 2, 28)
    projected = 0
    projected_count = 0
    undated_expected = 0
    for r in rows:
        if r.status == DividendStatus.RECEIVED and r.received_date:
            b = bucket(r.received_date)
            b["received_idr"] += r.amount_idr
            b["received_count"] += 1
            b["received"].append(_row(r))
        elif r.status == DividendStatus.EXPECTED:
            when = r.pay_date or r.cum_date
            if when is None:
                undated_expected += 1
                continue
            b = bucket(when)
            b["expected_idr"] += r.amount_idr
            b["expected_count"] += 1
            b["expected"].append(_row(r))
            if r.pay_date and today <= r.pay_date <= horizon:
                projected += r.amount_idr
                projected_count += 1
    if projected_count:
        projection = {
            "status": "ESTIMATE",
            "basis": ("Announced EXPECTED dividends with a pay date "
                      "in the next 12 months, spread over 12 months. "
                      "Not received, not a promise."),
            "next_12m_expected_idr": projected,
            "announced_count": projected_count,
            "monthly_idr": round(projected / 12),
        }
    else:
        projection = {
            "status": "NO_ESTIMATE",
            "basis": ("No announced EXPECTED dividend with a pay "
                      "date in the next 12 months, so no estimate "
                      "is shown."),
            "next_12m_expected_idr": 0,
            "announced_count": 0,
            "monthly_idr": None,
        }
    return {
        "months": [months[k] for k in sorted(months)],
        "undated_expected_count": undated_expected,
        "projection": projection,
    }


def _savings_buckets(db) -> dict:
    """Saving sekarang (Alex, 24 Dec 2026): RDN + akun Saving
    (RDPU/IDX/US) dibaca LIVE dari akun ledger -- bukan seed
    statis yang basi. IDX/US balance = modal tercatat (cost),
    nilai pasar ada di holdings; jangan dijumlah dobel.
    USD disimpan cents, ditampilkan dollar."""
    accounts = db.scalars(
        select(Account).where(
            Account.active.is_(True),
            Account.kind == AccountKind.ASSET,
            or_(Account.name == "RDN",
                Account.name.like("%Saving%")))).all()
    deltas = dict(db.execute(
        select(AccountMovement.account_id,
               func.coalesce(func.sum(
                   AccountMovement.balance_delta), 0))
        .group_by(AccountMovement.account_id)).all())

    def label(name: str) -> str:
        if name == "RDN":
            return "Settlement broker (cash)"
        if name.endswith("RDPU"):
            return "Reksa dana pasar uang"
        if name.endswith("IDX"):
            return "Saham IDX · modal tercatat"
        if name.endswith("US"):
            return "Saham US · modal tercatat"
        return "Saving"

    def order(name: str) -> int:
        for i, suffix in enumerate(("RDN", "RDPU", "IDX", "US")):
            if name == suffix or name.endswith(suffix):
                return i
        return 9

    items = []
    for a in sorted(accounts, key=lambda x: (order(x.name), x.name)):
        minor = a.opening_balance + int(deltas.get(a.id, 0))
        balance = round(minor / 100, 2) if a.currency == "USD" else minor
        items.append({
            "name": a.name, "label": label(a.name),
            "currency": a.currency, "balance": balance,
            "is_reserved": bool(a.is_reserved),
            "description": a.description,
        })
    totals: dict[str, float] = {}
    for it in items:
        totals[it["currency"]] = round(
            totals.get(it["currency"], 0) + it["balance"], 2)
    return {"items": items, "totals": totals, "count": len(items)}


def _journey_summary(rows) -> dict:
    """Perjalanan (Alex, 24 Dec 2026): ringkasan perjalanan
    dividen dari record RECEIVED terverifikasi saja -- total
    all-time, kumulatif per bulan, milestone otomatis.
    EXPECTED/estimate tidak pernah masuk sini."""
    received = sorted(
        (r for r in rows if r.status == DividendStatus.RECEIVED
         and r.received_date),
        key=lambda r: (r.received_date, r.id))
    monthly: dict[str, int] = {}
    # Additive (chart upgrade, 28 Dec 2026): per-month segments by
    # ticker so the Journey bars can stack by ticker. RECEIVED
    # only, same rows as the monthly totals — segment amounts sum
    # exactly to amount_idr.
    by_ticker: dict[str, dict[str, int]] = {}
    ticker_totals: dict[str, int] = {}
    for r in received:
        key = r.received_date.strftime("%Y-%m")
        monthly[key] = monthly.get(key, 0) + r.amount_idr
        seg = by_ticker.setdefault(key, {})
        seg[r.ticker] = seg.get(r.ticker, 0) + r.amount_idr
        ticker_totals[r.ticker] = (ticker_totals.get(r.ticker, 0)
                                   + r.amount_idr)
    cumulative = []
    running = 0
    for month in sorted(monthly):
        running += monthly[month]
        cumulative.append({
            "month": month,
            "amount_idr": monthly[month],
            "cumulative_idr": running,
            "segments": [
                {"ticker": ticker, "amount_idr": amount}
                for ticker, amount in sorted(
                    by_ticker[month].items(),
                    key=lambda kv: (-kv[1], kv[0]))],
        })
    best = (max(cumulative, key=lambda m: m["amount_idr"])
            if cumulative else None)
    first = received[0] if received else None
    return {
        "total_received_idr": running,
        "received_count": len(received),
        "months_active": len(cumulative),
        "monthly": cumulative,
        "tickers": [
            {"ticker": ticker, "total_idr": total}
            for ticker, total in sorted(
                ticker_totals.items(), key=lambda kv: (-kv[1], kv[0]))],
        "first_received": (
            {"date": first.received_date.isoformat(),
             "ticker": first.ticker,
             "amount_idr": first.amount_idr} if first else None),
        "best_month": (
            {"month": best["month"],
             "amount_idr": best["amount_idr"]} if best else None),
    }


def _holdings_summary(rows) -> dict:
    groups = {}
    for r in rows:
        cost = r.cost_basis if r.cost_basis is not None else r.quantity * r.avg_cost
        market = (r.quantity * r.last_price
                  if r.last_price is not None else None)
        growth = market - cost if market is not None else None
        total = (market + (r.dividend_received or 0) - cost
                 if market is not None and r.dividend_received is not None
                 else None)
        item = {
            "ticker": r.ticker, "market": r.market,
            "currency": r.currency, "quantity": r.quantity,
            "avg_cost": r.avg_cost, "cost_basis": round(cost, 2),
            "last_price": r.last_price,
            "price_date": r.price_date.isoformat() if r.price_date else None,
            "market_value": round(market, 2) if market is not None else None,
            "growth": round(growth, 2) if growth is not None else None,
            "growth_percent": (round(growth * 100 / cost, 2)
                               if growth is not None and cost else None),
            "dividend_received": r.dividend_received,
            "dividend_yield_on_cost_percent": (
                round(r.dividend_received * 100 / cost, 2)
                if r.dividend_received is not None and cost else None),
            "total_return": round(total, 2) if total is not None else None,
            "total_return_percent": (round(total * 100 / cost, 2)
                                     if total is not None and cost else None),
            "market_value_idr": getattr(r, "market_value_idr", None),
            "cost_basis_idr": getattr(r, "cost_basis_idr", None),
            "growth_idr": (
                r.market_value_idr - r.cost_basis_idr
                if getattr(r, "market_value_idr", None) is not None
                and getattr(r, "cost_basis_idr", None) is not None
                else None),
            "source_note": r.source_note,
        }
        groups.setdefault(r.currency, []).append(item)
    out = []
    for currency in sorted(groups):
        items = sorted(groups[currency],
                       key=lambda x: x["market_value"] or -1, reverse=True)
        priced = [x for x in items if x["market_value"] is not None]
        cost = sum(x["cost_basis"] for x in priced)
        market = sum(x["market_value"] for x in priced)
        for x in items:
            x["allocation_percent"] = (
                round(x["market_value"] * 100 / market, 1)
                if x["market_value"] is not None and market else None)
        # Total return incl. received dividends, priced rows only.
        # If any priced row has no recorded dividend figure the
        # group total return is MISSING (None) -- a partial sum
        # would understate it silently. Unpriced rows are excluded
        # and counted, never valued at cost or zero.
        priced_div_missing = [x for x in priced
                              if x["dividend_received"] is None]
        priced_div = sum(x["dividend_received"] for x in priced
                         if x["dividend_received"] is not None)
        total_return = (round(market + priced_div - cost, 2)
                        if priced and not priced_div_missing else None)
        price_dates = [x["price_date"] for x in priced
                       if x["price_date"]]
        out.append({
            "currency": currency, "items": items,
            "priced_cost_basis": round(cost, 2),
            "priced_market_value": round(market, 2),
            "growth": round(market - cost, 2),
            "growth_percent": round((market - cost) * 100 / cost, 2) if cost else None,
            "dividend_received": (round(sum(x["dividend_received"] for x in items if x["dividend_received"] is not None), 2)
                                  if any(x["dividend_received"] is not None for x in items) else None),
            "priced_dividend_received": (
                round(priced_div, 2) if priced
                and not priced_div_missing else None),
            "total_return": total_return,
            "total_return_percent": (
                round(total_return * 100 / cost, 2)
                if total_return is not None and cost else None),
            "market_value_idr": (
                sum(x["market_value_idr"] for x in items)
                if items and all(x["market_value_idr"] is not None
                                 for x in items) else None),
            "cost_basis_idr": (
                sum(x["cost_basis_idr"] for x in items)
                if items and all(x["cost_basis_idr"] is not None
                                 for x in items) else None),
            "missing_dividend_count": len(priced_div_missing),
            # Snapshot label: latest verified price date in group.
            "snapshot_date": max(price_dates) if price_dates else None,
            "unpriced_cost_basis": round(
                sum(x["cost_basis"] for x in items
                    if x["market_value"] is None), 2),
            "missing_price_count": len(items) - len(priced),
        })
    return {"groups": out, "count": len(rows)}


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
