"""Live USD->IDR estimated conversion (Alex, 19 Dec 2026).

USD cents stay truth, pure IDR totals unchanged; estimated combined
total assets / net worth carry rate, date, source and stale flag.
"""
import importlib.util
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetCycleType,
    FxRate,
)
from app.services.fx import (
    build_fx_estimate,
    parse_er_api,
    parse_frankfurter,
)
from app.services.kpis import get_financial_position
from app.services.transactions import create_balance_correction
from features.telegram.menu import _balance_body
_reminder_path = (Path(__file__).resolve().parent.parent
                  / "scripts" / "finance_reminder.py")
_reminder_spec = importlib.util.spec_from_file_location(
    "finance_reminder", _reminder_path)
_reminder = importlib.util.module_from_spec(_reminder_spec)
_reminder_spec.loader.exec_module(_reminder)
build_message = _reminder.build_message

TODAY = date(2026, 12, 19)
RATE = 18_420.0
EST_USD_IDR = round(49.99 * RATE)  # 920,816


def _fx(rate_date=date(2026, 12, 18)):
    return {"rate": RATE, "rate_date": rate_date,
            "source": "Frankfurter (ECB)", "fetched_at": "2026-12-19T02:05:00"}


def test_estimate_combines_with_idr_assets_and_net_worth():
    est = build_fx_estimate(
        foreign_assets={"USD": 4999}, foreign_liabilities={},
        tracked_assets=4_269_835, tracked_liabilities=119_745_669,
        fx=_fx(), as_of=TODAY)
    assert est["estimated_usd_idr"] == EST_USD_IDR
    assert est["estimated_total_assets"] == 4_269_835 + EST_USD_IDR
    assert est["estimated_net_worth"] == (
        4_269_835 + EST_USD_IDR - 119_745_669)
    assert est["stale"] is False
    assert est["rate_date"] == "2026-12-18"


def test_estimate_stale_after_three_days_and_none_without_rate():
    est = build_fx_estimate(
        foreign_assets={"USD": 4999}, foreign_liabilities={},
        tracked_assets=0, tracked_liabilities=0,
        fx=_fx(rate_date=date(2026, 12, 15)), as_of=TODAY)
    assert est["stale"] is True
    assert build_fx_estimate(
        foreign_assets={"USD": 4999}, foreign_liabilities={},
        tracked_assets=0, tracked_liabilities=0,
        fx=None, as_of=TODAY) is None
    assert build_fx_estimate(
        foreign_assets={}, foreign_liabilities={},
        tracked_assets=0, tracked_liabilities=0,
        fx=_fx(), as_of=TODAY) is None


def test_parse_sources_and_reject_glitches():
    fx = parse_frankfurter(
        {"amount": 1.0, "base": "USD", "date": "2026-12-18",
         "rates": {"IDR": RATE}}, TODAY)
    assert fx["rate"] == RATE and fx["source"] == "Frankfurter (ECB)"
    fx = parse_er_api(
        {"result": "success",
         "time_last_update_utc": "Sat, 19 Dec 2026 00:02:31 +0000",
         "rates": {"IDR": 18434.01}}, TODAY)
    assert fx["rate_date"] == TODAY
    with pytest.raises(ValueError):
        parse_frankfurter({"date": "2026-12-18", "rates": {"IDR": 18.42}},
                          TODAY)
    with pytest.raises(ValueError):
        parse_frankfurter({"date": "2026-11-01", "rates": {"IDR": RATE}},
                          TODAY)


@pytest.fixture
def usd_ledger_with_fx(session_factory):
    with session_factory.begin() as db:
        bank = Account(name="BCA", kind=AccountKind.ASSET, subtype="BANK",
                       opening_balance=1_000_000,
                       opening_date=date(2026, 11, 1))
        us = Account(name="Investment US Stock", kind=AccountKind.ASSET,
                     subtype="INVESTMENT", currency="USD", opening_balance=0,
                     opening_date=date(2026, 12, 4))
        debt = Account(name="Car Debt", kind=AccountKind.LIABILITY,
                       subtype="LOAN", opening_balance=2_000_000,
                       opening_date=date(2026, 11, 1))
        db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.CALENDAR_MONTH))
        db.add(FxRate(pair="USDIDR", rate=RATE, source="Frankfurter (ECB)",
                      rate_date=date(2026, 12, 18),
                      fetched_at=datetime(2026, 12, 19, 2, 5)))
        db.add_all([bank, us, debt])
        db.flush()
        us_id = us.id
    create_balance_correction(
        tx_date=date(2026, 12, 4), account_id=us_id, amount=4999,
        reason="AMDY", classification="OPENING",
        session_factory=session_factory)
    return us_id


def test_position_pure_idr_unchanged_plus_estimate(
        session_factory, usd_ledger_with_fx):
    pos = get_financial_position(as_of=TODAY, session_factory=session_factory)
    assert pos["tracked_assets"] == 1_000_000
    assert pos["tracked_liabilities"] == 2_000_000
    assert pos["tracked_net_worth"] == -1_000_000
    assert pos["foreign_assets"] == {"USD": 4999}
    est = pos["fx_estimate"]
    assert est["estimated_total_assets"] == 1_000_000 + EST_USD_IDR
    assert est["estimated_net_worth"] == 1_000_000 + EST_USD_IDR - 2_000_000

    body = _balance_body(pos)
    assert "Total assets — Rp1.000.000" in body
    assert "US assets — $49.99 ≈ Rp920.816 (est.)" in body
    assert "Est. total assets — Rp1.920.816" in body
    assert "Est. net worth — -Rp79.184" in body
    assert "USD/IDR 18.420 · 18 Dec 2026 · Frankfurter (ECB)" in body


def _load_fetch_script():
    path = Path(__file__).resolve().parent.parent / "scripts" / "fetch_fx_rate.py"
    spec = importlib.util.spec_from_file_location("fetch_fx_rate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fetch_script_store_upsert_and_failure_keeps_last(tmp_path):
    script = _load_fetch_script()
    db_path = tmp_path / "fx.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE fx_rates (id INTEGER PRIMARY KEY, pair VARCHAR(6), "
        "rate FLOAT, source VARCHAR(80), rate_date DATE, "
        "fetched_at DATETIME, UNIQUE(pair, rate_date))")
    conn.commit()
    conn.close()

    fx = {"pair": "USDIDR", "rate": RATE, "source": "Frankfurter (ECB)",
          "rate_date": date(2026, 12, 18)}
    script.store_rate(db_path, fx, datetime(2026, 12, 19, 2, 5))
    fx["rate"] = 18_500.0
    script.store_rate(db_path, fx, datetime(2026, 12, 19, 3, 5))
    rows = sqlite3.connect(db_path).execute(
        "SELECT rate FROM fx_rates").fetchall()
    assert rows == [(18_500.0,)]  # upsert, one row per pair+date

    def boom(*args, **kwargs):
        raise RuntimeError("all FX sources failed: down")

    script.fetch_rate = boom
    assert script.main(["--db", str(db_path)]) == 1
    rows = sqlite3.connect(db_path).execute(
        "SELECT rate FROM fx_rates").fetchall()
    assert rows == [(18_500.0,)]  # failure keeps last rate


def test_reminder_message_estimated_lines():
    snapshot = {
        "today": TODAY, "tx_today": 0, "last_tx_date": date(2026, 12, 18),
        "available_balance": 0, "total_assets": 4_269_835,
        "total_liabilities": 119_745_669, "net_worth": -115_475_834,
        "foreign_assets": {"USD": 4999},
        "fx_estimate": {
            "rate": RATE, "source": "Frankfurter (ECB)",
            "rate_date": date(2026, 12, 18), "stale": False,
            "usd_cents": 4999, "estimated_usd_idr": EST_USD_IDR,
            "estimated_total_assets": 4_269_835 + EST_USD_IDR,
            "estimated_net_worth": 4_269_835 + EST_USD_IDR - 119_745_669,
        },
        "income_today": 0, "expense_today": 0, "period": None,
        "payday_anchor": 25, "tx_total": 16,
    }
    message = build_message(snapshot)
    assert "Aset US <b>$49.99</b> ≈ <b>Rp920.816</b> (estimasi)" in message
    assert "Total aset estimasi <b>Rp5.190.651</b>" in message
    assert "Net worth estimasi <b>-Rp114.555.018</b>" in message
    assert "Kurs USD/IDR 18.420" in message
    assert "tidak dikonversi" not in message
