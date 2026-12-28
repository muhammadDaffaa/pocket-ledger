"""PortoQ-concept adoption (original implementation, 29 Dec 2026):
dividend calendar/projection, next-dividend card data, holdings
total return, Stockbit PDF import draft/confirm. Synthetic dummy
data only."""
import zlib
from datetime import date

import pytest
from sqlalchemy import select

from app.models.domain import StockHoldingSnapshot
from app.services.dividends import create_dividend, get_dividend_summary
from app.services.stockbit_import import (
    StockbitImportError, build_draft, confirm_import,
    extract_pdf_text, parse_stockbit_text)

TODAY = date(2026, 12, 29)


def _div(session_factory, **kw):
    base = dict(ticker="DUMY", amount_idr=100_000, status="EXPECTED",
                cum_date=None, pay_date=None, received_date=None,
                note=None, actor="TEST",
                session_factory=session_factory)
    base.update(kw)
    return create_dividend(**base)


def test_calendar_separates_expected_received_and_projects(
        session_factory):
    _div(session_factory, ticker="DUMA", amount_idr=600_000,
         status="RECEIVED", received_date=date(2026, 6, 10))
    _div(session_factory, ticker="DUMB", amount_idr=240_000,
         pay_date=date(2027, 1, 28), cum_date=date(2027, 1, 10))
    _div(session_factory, ticker="DUMC", amount_idr=120_000,
         pay_date=date(2027, 6, 15))
    _div(session_factory, ticker="DUMD", amount_idr=50_000)  # undated
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    months = {m["month"]: m for m in s["calendar"]["months"]}
    assert months["2026-06"]["received_idr"] == 600_000
    assert months["2026-06"]["expected_idr"] == 0
    assert months["2027-01"]["expected_idr"] == 240_000
    assert months["2027-01"]["received_idr"] == 0
    assert s["calendar"]["undated_expected_count"] == 1
    proj = s["calendar"]["projection"]
    assert proj["status"] == "ESTIMATE"
    assert proj["next_12m_expected_idr"] == 360_000
    assert proj["monthly_idr"] == 30_000
    assert "Not received" in proj["basis"]
    nxt = s["next_dividend"]
    assert nxt["ticker"] == "DUMB"
    assert nxt["days_until_pay"] == 30
    assert nxt["overdue"] is False


def test_no_estimate_without_announced_pay_date(session_factory):
    _div(session_factory, amount_idr=600_000, status="RECEIVED",
         received_date=date(2026, 6, 10))
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    proj = s["calendar"]["projection"]
    assert proj["status"] == "NO_ESTIMATE"
    assert proj["monthly_idr"] is None
    assert s["next_dividend"] is None


def test_next_dividend_overdue_flagged_not_received(session_factory):
    _div(session_factory, pay_date=date(2026, 12, 1))
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    assert s["next_dividend"]["overdue"] is True
    assert s["received_ytd_idr"] == 0


def _holding(session_factory, **kw):
    base = dict(ticker="DUMA", market="IDX", currency="IDR",
                quantity=1000.0, avg_cost=1000.0, cost_basis=None,
                last_price=1200.0, price_date=date(2026, 12, 23),
                dividend_received=50_000.0, source_note="dummy")
    base.update(kw)
    with session_factory.begin() as db:
        db.add(StockHoldingSnapshot(**base))


def test_group_total_return_and_snapshot_date(session_factory):
    _holding(session_factory)
    _holding(session_factory, ticker="DUMB", quantity=500.0,
             avg_cost=2000.0, last_price=None, price_date=None,
             dividend_received=None)
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    g = s["holdings"]["groups"][0]
    # Priced only: 1,200,000 + 50,000 - 1,000,000.
    assert g["total_return"] == 250_000
    assert g["total_return_percent"] == 25.0
    assert g["snapshot_date"] == "2026-12-23"
    assert g["missing_price_count"] == 1
    assert g["unpriced_cost_basis"] == 1_000_000


def test_group_total_return_missing_when_dividend_unknown(
        session_factory):
    _holding(session_factory, dividend_received=None)
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    g = s["holdings"]["groups"][0]
    assert g["total_return"] is None
    assert g["missing_dividend_count"] == 1
    assert g["growth"] == 200_000  # price growth still honest


def _synthetic_pdf(lines: list[str]) -> bytes:
    content = "BT /F1 12 Tf 72 720 Td " + " ".join(
        f"({line}) Tj 0 -16 Td" for line in lines) + " ET"
    stream = zlib.compress(content.encode())
    return (b"%PDF-1.4\n1 0 obj<</Length " + str(len(stream)).encode()
            + b"/Filter/FlateDecode>>stream\n" + stream
            + b"\nendstream endobj\n%%EOF")


SAMPLE_LINES = [
    "Transaction History (synthetic dummy)",
    "05/01/2026 DUMA BUY 10 lot @ 1.000",
    "12/02/2026 DUMA BUY 500 lembar @ 1.200",
    "03/03/2026 DUMA SELL 5 lot @ 1.500",
    "03/03/2026 DUMA SELL 5 lot @ 1.500",  # exact duplicate
    "20/03/2026 DUMB BELI 2 lot @ 2.500,00",
]


def test_pdf_extract_and_parse_synthetic():
    text = extract_pdf_text(_synthetic_pdf(SAMPLE_LINES))
    parsed = parse_stockbit_text(text)
    assert len(parsed["rows"]) == 5
    first = parsed["rows"][0]
    assert first["quantity_shares"] == 1000  # 10 lot
    assert first["price"] == 1000  # 1.000 Indonesian grouping
    assert parsed["rows"][3]["duplicate_in_file"] is True
    assert parsed["rows"][4]["side"] == "BUY"  # BELI
    assert parsed["rows"][4]["price"] == 2500.0


def test_draft_writes_nothing_then_confirm_upserts(session_factory):
    draft = build_draft(data=_synthetic_pdf(SAMPLE_LINES),
                        session_factory=session_factory)
    assert draft["writes_performed"] is False
    assert draft["already_imported"] is False
    with session_factory() as db:
        assert db.scalars(select(StockHoldingSnapshot)).all() == []
    pos = {p["ticker"]: p for p in draft["positions"]}
    # DUMA: 1000@1000 + 500@1200 - sell 500 at avg 1066.67
    assert pos["DUMA"]["quantity_shares"] == 1000
    assert pos["DUMA"]["avg_cost"] == pytest.approx(1066.6667)
    result = confirm_import(rows=draft["rows"], today=TODAY,
                            session_factory=session_factory)
    assert result["updated_tickers"] == ["DUMA", "DUMB"]
    with session_factory() as db:
        snaps = {s.ticker: s for s in db.scalars(
            select(StockHoldingSnapshot)).all()}
    assert snaps["DUMA"].quantity == 1000
    assert snaps["DUMA"].last_price is None  # MISSING, not invented
    # Dedupe: same batch again is rejected, nothing rewritten.
    with pytest.raises(StockbitImportError, match="already imported"):
        confirm_import(rows=draft["rows"], today=TODAY,
                       session_factory=session_factory)
    draft2 = build_draft(data=_synthetic_pdf(SAMPLE_LINES),
                         session_factory=session_factory)
    assert draft2["already_imported"] is True


def test_partial_history_sell_blocked(session_factory):
    lines = ["05/01/2026 DUMA SELL 10 lot @ 1.000"]
    draft = build_draft(data=_synthetic_pdf(lines),
                        session_factory=session_factory)
    assert draft["positions"][0]["blocked"] is True
    result = confirm_import(rows=draft["rows"], today=TODAY,
                            session_factory=session_factory)
    assert result["updated_tickers"] == []
    assert result["skipped"][0]["ticker"] == "DUMA"


def test_non_pdf_and_empty_rows(session_factory):
    with pytest.raises(StockbitImportError):
        extract_pdf_text(b"not a pdf")
    draft = build_draft(data=_synthetic_pdf(["hello world"]),
                        session_factory=session_factory)
    assert draft["rows"] == []
    assert any("No transaction rows" in w for w in draft["warnings"])


def test_import_endpoints_devtest_only(session_factory, monkeypatch):
    """Production gate: 404 before any parsing/writing. Auth is
    stubbed; the gate itself is what is under test."""
    from fastapi import HTTPException

    from app.api import miniapp

    monkeypatch.setattr(miniapp, "_authorize", lambda _d: {"id": 1})
    monkeypatch.setenv("POCKET_LEDGER_ENV", "production")
    monkeypatch.setenv("POCKET_LEDGER_DIVIDEND_ENABLED", "1")
    with pytest.raises(HTTPException) as exc:
        miniapp._require_stockbit_import()
    assert exc.value.status_code == 404
    monkeypatch.setenv("POCKET_LEDGER_ENV", "test")
    miniapp._require_stockbit_import()  # DEVTEST: allowed
