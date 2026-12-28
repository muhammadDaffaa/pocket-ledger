"""Dividend card Variant A gates: Received != Expected != Estimate."""
from datetime import date

import pytest

from app.services.dividends import (
    DividendValidationError,
    create_dividend,
    get_dividend_summary,
    mark_dividend_received,
    set_dividend_target,
)

TODAY = date(2026, 12, 22)


def _seed(session_factory):
    create_dividend(ticker="dummy-c", amount_idr=600_000,
                    status="RECEIVED", cum_date=None, pay_date=None,
                    received_date=date(2026, 6, 10), note=None,
                    actor="TEST", session_factory=session_factory)
    create_dividend(ticker="DUMMY-D", amount_idr=650_000,
                    status="RECEIVED", cum_date=None, pay_date=None,
                    received_date=date(2026, 9, 10), note=None,
                    actor="TEST", session_factory=session_factory)
    a = create_dividend(ticker="DUMMY-A", amount_idr=250_000,
                        status="EXPECTED", cum_date=date(2027, 1, 10),
                        pay_date=date(2027, 1, 28), received_date=None,
                        note=None, actor="TEST",
                        session_factory=session_factory)
    create_dividend(ticker="DUMMY-B", amount_idr=170_000,
                    status="EXPECTED", cum_date=date(2027, 2, 14),
                    pay_date=date(2027, 3, 5), received_date=None,
                    note=None, actor="TEST",
                    session_factory=session_factory)
    return a


def test_summary_separates_received_expected_estimate(session_factory):
    _seed(session_factory)
    set_dividend_target(target_idr=5_000_000,
                        session_factory=session_factory)
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    assert s["received_ytd_idr"] == 1_250_000
    assert s["expected_total_idr"] == 420_000
    assert s["target_percent"] == 25
    assert s["estimate_monthly_idr"] == round(1_670_000 / 12)
    assert s["yield_status"] == "MISSING"
    assert [n["ticker"] for n in s["next"]] == ["DUMMY-A", "DUMMY-B"]


def test_target_missing_until_set(session_factory):
    _seed(session_factory)
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    assert s["target_idr"] is None
    assert s["target_percent"] is None


def test_mark_received_idempotent_no_double_count(session_factory):
    a = _seed(session_factory)
    first = mark_dividend_received(
        record_id=a["id"], received_date=date(2026, 12, 22),
        session_factory=session_factory)
    second = mark_dividend_received(
        record_id=a["id"], received_date=date(2026, 12, 22),
        session_factory=session_factory)
    assert first["already_received"] is False
    assert second["already_received"] is True
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    assert s["received_ytd_idr"] == 1_500_000
    assert s["expected_total_idr"] == 170_000


def test_validation(session_factory):
    with pytest.raises(DividendValidationError):
        create_dividend(ticker=" ", amount_idr=1000, status="EXPECTED",
                        cum_date=None, pay_date=None, received_date=None,
                        note=None, actor="TEST",
                        session_factory=session_factory)
    with pytest.raises(DividendValidationError):
        create_dividend(ticker="X", amount_idr=0, status="EXPECTED",
                        cum_date=None, pay_date=None, received_date=None,
                        note=None, actor="TEST",
                        session_factory=session_factory)
    with pytest.raises(DividendValidationError):
        create_dividend(ticker="X", amount_idr=1000, status="RECEIVED",
                        cum_date=None, pay_date=None, received_date=None,
                        note=None, actor="TEST",
                        session_factory=session_factory)


def test_holdings_growth_dividend_and_missing_price(session_factory):
    from datetime import date as d
    from app.models.domain import StockHoldingSnapshot
    with session_factory.begin() as db:
        db.add_all([
            StockHoldingSnapshot(ticker="AMDY", market="US", currency="USD", quantity=1.414987226, avg_cost=35.22, cost_basis=49.99, last_price=37.71, price_date=d(2026,12,18), dividend_received=0.89),
            StockHoldingSnapshot(ticker="BEEF", market="IDX", currency="IDR", quantity=21, avg_cost=142.98),
        ])
    s = get_dividend_summary(today=TODAY, session_factory=session_factory)
    groups = {g["currency"]: g for g in s["holdings"]["groups"]}
    amdy = groups["USD"]["items"][0]
    assert amdy["market_value"] == 53.36
    assert amdy["growth"] == 3.37
    assert amdy["dividend_received"] == 0.89
    assert amdy["total_return"] == 4.26
    beef = groups["IDR"]["items"][0]
    assert beef["last_price"] is None and beef["market_value"] is None
    assert groups["IDR"]["missing_price_count"] == 1


def test_journey_received_only_cumulative_and_milestones(session_factory):
    _seed(session_factory)
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    j = s["journey"]
    # EXPECTED 420k never enters the journey.
    assert j["total_received_idr"] == 1_250_000
    assert j["received_count"] == 2
    assert j["months_active"] == 2
    assert j["monthly"] == [
        {"month": "2026-06", "amount_idr": 600_000,
         "cumulative_idr": 600_000,
         "segments": [{"ticker": "DUMMY-C", "amount_idr": 600_000}]},
        {"month": "2026-09", "amount_idr": 650_000,
         "cumulative_idr": 1_250_000,
         "segments": [{"ticker": "DUMMY-D", "amount_idr": 650_000}]},
    ]
    # Segments sum to the month total; ticker totals ranked desc;
    # EXPECTED tickers never appear.
    for m in j["monthly"]:
        assert sum(s["amount_idr"] for s in m["segments"]) == m["amount_idr"]
    assert j["tickers"] == [
        {"ticker": "DUMMY-D", "total_idr": 650_000},
        {"ticker": "DUMMY-C", "total_idr": 600_000},
    ]
    assert j["first_received"] == {
        "date": "2026-06-10", "ticker": "DUMMY-C",
        "amount_idr": 600_000}
    assert j["best_month"] == {"month": "2026-09",
                               "amount_idr": 650_000}


def test_journey_empty_is_zero_not_missing(session_factory):
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    j = s["journey"]
    assert j["total_received_idr"] == 0
    assert j["monthly"] == []
    assert j["first_received"] is None
    assert j["best_month"] is None


def test_savings_buckets_live_from_accounts(session_factory):
    from app.models.domain import Account, AccountKind
    with session_factory.begin() as db:
        db.add_all([
            Account(name="RDN", kind=AccountKind.ASSET,
                    subtype="SAVINGS", opening_balance=60_355,
                    opening_date=date(2026, 12, 23)),
            Account(name="Anak\u2019s Saving RDPU",
                    kind=AccountKind.ASSET, subtype="SAVINGS_FUND",
                    is_reserved=True, opening_balance=164_943,
                    opening_date=date(2026, 12, 21)),
            Account(name="Anak\u2019s Saving IDX",
                    kind=AccountKind.ASSET, subtype="SAVINGS_FUND",
                    is_reserved=True, opening_balance=4_066_992,
                    opening_date=date(2026, 12, 21)),
            Account(name="Anak\u2019s Saving US",
                    kind=AccountKind.ASSET, subtype="SAVINGS_FUND",
                    currency="USD", is_reserved=True,
                    opening_balance=4_999,
                    opening_date=date(2026, 12, 21)),
            # Excluded: daily bank + inactive saving.
            Account(name="BCA", kind=AccountKind.ASSET,
                    subtype="SAVINGS", opening_balance=999,
                    opening_date=date(2026, 12, 21)),
            Account(name="Old Saving", kind=AccountKind.ASSET,
                    subtype="SAVINGS_FUND", active=False,
                    opening_balance=777,
                    opening_date=date(2026, 12, 21)),
        ])
    s = get_dividend_summary(today=TODAY,
                             session_factory=session_factory)
    items = s["savings"]["items"]
    assert [i["name"] for i in items] == [
        "RDN", "Anak\u2019s Saving RDPU",
        "Anak\u2019s Saving IDX", "Anak\u2019s Saving US"]
    assert items[0]["balance"] == 60_355
    assert items[3]["balance"] == 49.99  # cents -> dollar
    assert s["savings"]["totals"] == {
        "IDR": 60_355 + 164_943 + 4_066_992, "USD": 49.99}
