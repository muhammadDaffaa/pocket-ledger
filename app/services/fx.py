"""USD->IDR estimated conversion (Alex, 19 Dec 2026).

The USD balance stays the truth in cents and is never added to the
pure IDR totals. When a stored FX rate exists, displays additionally
show an *estimated* combined figure: IDR assets + estimated USD in
IDR = estimated total assets; estimated net worth = estimated total
assets - IDR liabilities. The rate, its date and source always travel
with the estimate, and a rate older than STALE_DAYS is flagged stale
instead of being presented as live.
"""
from __future__ import annotations

from datetime import date, datetime

STALE_DAYS = 3
PAIR = "USDIDR"
# Sanity band: reject provider glitches instead of poisoning totals.
MIN_RATE = 5_000.0
MAX_RATE = 50_000.0


def validate_rate(rate: float, rate_date: date, today: date) -> float:
    if not (MIN_RATE < rate < MAX_RATE):
        raise ValueError(f"implausible USD/IDR rate: {rate}")
    if (rate_date - today).days > 1:
        raise ValueError(f"FX rate date in the future: {rate_date}")
    if (today - rate_date).days > 30:
        raise ValueError(f"FX rate too old: {rate_date}")
    return rate


def parse_frankfurter(payload: dict, today: date) -> dict:
    """Frankfurter (ECB reference rates), no key required."""
    rate = float(payload["rates"]["IDR"])
    rate_date = date.fromisoformat(payload["date"])
    return {
        "pair": PAIR,
        "rate": validate_rate(rate, rate_date, today),
        "rate_date": rate_date,
        "source": "Frankfurter (ECB)",
    }


def parse_er_api(payload: dict, today: date) -> dict:
    """ExchangeRate-API open endpoint, no key required (fallback)."""
    if payload.get("result") != "success":
        raise ValueError("er-api result not success")
    rate = float(payload["rates"]["IDR"])
    updated = datetime.strptime(
        payload["time_last_update_utc"], "%a, %d %b %Y %H:%M:%S %z"
    )
    rate_date = updated.date()
    return {
        "pair": PAIR,
        "rate": validate_rate(rate, rate_date, today),
        "rate_date": rate_date,
        "source": "ExchangeRate-API",
    }


def estimate_idr(cents: int, rate: float) -> int:
    return int(round(cents / 100 * rate))


def build_fx_estimate(
    *,
    foreign_assets: dict,
    foreign_liabilities: dict,
    tracked_assets: int,
    tracked_liabilities: int,
    fx: dict | None,
    as_of: date,
) -> dict | None:
    """Combined estimate, or None when no USD balance or no rate."""
    usd_cents = int((foreign_assets or {}).get("USD") or 0)
    usd_liability_cents = int((foreign_liabilities or {}).get("USD") or 0)
    if not usd_cents and not usd_liability_cents:
        return None
    if not fx:
        return None
    rate = float(fx["rate"])
    rate_date = fx["rate_date"]
    if isinstance(rate_date, str):
        rate_date = date.fromisoformat(rate_date)
    est_assets_idr = estimate_idr(usd_cents, rate)
    est_liabilities_idr = estimate_idr(usd_liability_cents, rate)
    estimated_total_assets = tracked_assets + est_assets_idr
    return {
        "pair": PAIR,
        "rate": rate,
        "rate_date": rate_date.isoformat(),
        "source": fx.get("source") or "unknown",
        "fetched_at": fx.get("fetched_at"),
        "stale": (as_of - rate_date).days > STALE_DAYS,
        "usd_cents": usd_cents,
        "usd_liability_cents": usd_liability_cents,
        "estimated_usd_idr": est_assets_idr,
        "estimated_usd_liabilities_idr": est_liabilities_idr,
        "estimated_total_assets": estimated_total_assets,
        "estimated_net_worth": (
            estimated_total_assets - tracked_liabilities - est_liabilities_idr
        ),
    }
