"""Monthly assets-vs-liabilities snapshots (phase 2, 12 Dec 2026).

Buckets must carry month-end position from the same
get_financial_position logic as the hero: income raises assets,
expense on a card raises liabilities, repay/transfer/disbursement
move assets and liabilities without changing net worth, accounts
opened mid-range appear from their opening month, the current month
is a partial as-of-today snapshot, and assets=0 yields a safe ratio.
"""
from datetime import date

from app.models.domain import Account, AccountKind
from app.services.kpis import (
    get_cash_flow_months,
    get_financial_position,
    get_pay_cycle_trend,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_expense,
    create_income,
    create_liability_disbursement,
    create_liability_repayment,
    create_transfer,
)

AS_OF = date(2026, 12, 12)


def _scenario(session_factory, ledger):
    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ledger["bank"],
        received_amount=3_000,
        items=[ItemInput(ledger["salary"], 3_000)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 23),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 1_000)],
        payments=[PaymentInput(ledger["bank"], 600),
                  PaymentInput(ledger["card"], 400)],
        session_factory=session_factory,
    )
    # December: transfer between assets, repay card, new disbursement.
    # None of these change net worth.
    create_transfer(
        tx_date=date(2026, 12, 5),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=800,
        session_factory=session_factory,
    )
    create_liability_repayment(
        tx_date=date(2026, 12, 6),
        asset_account_id=ledger["bank"],
        liability_account_id=ledger["card"],
        amount=400,
        session_factory=session_factory,
    )
    create_liability_disbursement(
        tx_date=date(2026, 12, 7),
        liability_account_id=ledger["debt"],
        destination_asset_account_id=ledger["bank"],
        amount=2_000,
        session_factory=session_factory,
    )


def test_monthly_position_snapshots(session_factory, ledger):
    _scenario(session_factory, ledger)
    trend = get_pay_cycle_trend(
        as_of=AS_OF, mode="CALENDAR_MONTH", cycle_count=6,
        session_factory=session_factory,
    )
    buckets = trend["buckets"]
    assert [b["month_key"] for b in buckets] == [
        "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12",
    ]
    # Accounts opened 1 Nov: earlier months are honestly zero, ratio safe.
    for bucket in buckets[:4]:
        assert bucket["tracked_assets"] == 0
        assert bucket["tracked_liabilities"] == 0
        assert bucket["tracked_net_worth"] == 0
        assert bucket["debt_to_asset_ratio"] is None
        assert bucket["is_partial"] is False
    assert buckets[0]["net_worth_change"] is None

    nov = buckets[4]
    assert nov["snapshot_date"] == date(2026, 11, 30)
    assert nov["income"] == 3_000 and nov["expense"] == 1_000
    assert nov["tracked_assets"] == 14_900
    assert nov["tracked_liabilities"] == 6_400
    assert nov["tracked_net_worth"] == 8_500
    assert nov["net_worth_change"] == 8_500
    assert nov["debt_to_asset_ratio"] == round(6_400 / 14_900, 4)

    dec = buckets[5]
    assert dec["is_partial"] is True
    assert dec["snapshot_date"] == AS_OF
    # Transfer + repay + disbursement: assets/liabilities move, net same.
    assert dec["tracked_assets"] == 16_500
    assert dec["tracked_liabilities"] == 8_000
    assert dec["tracked_net_worth"] == 8_500
    assert dec["net_worth_change"] == 0
    assert dec["debt_to_asset_ratio"] == round(8_000 / 16_500, 4)

    # Snapshot equals the hero position logic on the same date.
    position = get_financial_position(as_of=AS_OF, session_factory=session_factory)
    assert dec["tracked_assets"] == position["tracked_assets"]
    assert dec["tracked_liabilities"] == position["tracked_liabilities"]
    assert dec["available_balance"] == position["available_balance"]


def test_cash_flow_months_carry_same_snapshots(session_factory, ledger):
    _scenario(session_factory, ledger)
    months = get_cash_flow_months(as_of=AS_OF, session_factory=session_factory)["months"]
    dec = months[-1]
    assert dec["month_key"] == "2026-12"
    assert dec["tracked_assets"] == 16_500
    assert dec["tracked_liabilities"] == 8_000
    assert dec["tracked_net_worth"] == 8_500
    assert dec["is_partial"] is True


def test_negative_net_worth_snapshot(session_factory, ledger):
    with session_factory.begin() as db:
        db.add(Account(
            name="Big Loan", kind=AccountKind.LIABILITY, subtype="PERSONAL_DEBT",
            opening_balance=20_000, opening_date=date(2026, 12, 1),
        ))
    trend = get_pay_cycle_trend(
        as_of=AS_OF, mode="CALENDAR_MONTH", cycle_count=6,
        session_factory=session_factory,
    )
    dec = trend["buckets"][-1]
    assert dec["tracked_assets"] == 12_500
    assert dec["tracked_liabilities"] == 26_000
    assert dec["tracked_net_worth"] == -13_500
    assert dec["debt_to_asset_ratio"] == round(26_000 / 12_500, 4)


def test_overpaid_liability_snapshot_does_not_crash(session_factory, ledger):
    # Transfer more than the card balance: liability goes negative.
    # The monthly snapshot clamps it to zero debt instead of raising.
    create_transfer(
        tx_date=date(2026, 12, 3),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=6_000,
        session_factory=session_factory,
    )
    trend = get_pay_cycle_trend(
        as_of=AS_OF, mode="CALENDAR_MONTH", cycle_count=6,
        session_factory=session_factory,
    )
    dec = trend["buckets"][-1]
    assert dec["tracked_liabilities"] == 5_000  # debt only; card clamped
    assert dec["tracked_assets"] == 6_500
    assert dec["tracked_net_worth"] == 1_500
