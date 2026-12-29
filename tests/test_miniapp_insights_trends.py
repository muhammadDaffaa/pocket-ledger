"""Insights trend visualization (29 Dec 2026): expense-by-category
Cycle/Month toggle + read-only account/balance trend.

Cycle mode buckets EXPENSE by assigned budget_period_id (aligned
with budget ceilings); Month mode buckets by calendar tx_date.
Balance trend reconstructs opening + movements: Available vs
Total assets vs Debt stay distinct, non-IDR accounts are excluded
from IDR totals, and balance corrections are counted per bucket
so seeding is labelled recorded balance, not growth.
"""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import (
    Account, AccountKind, AccountMovement, BudgetConfig,
    BudgetCycleType, BudgetPeriod, Category, CategoryType,
    MovementRole, Transaction, TransactionItem, TransactionType,
)
from app.services.kpis import (
    KPIQueryError, get_account_trend, get_expense_by_category,
    get_financial_position,
)

AS_OF = date(2026, 12, 29)


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _periods(db):
    db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY,
                        payday_anchor=25))
    db.flush()
    old = BudgetPeriod(budget_config_id=1, start_date=date(2026, 11, 25),
                       end_date=date(2026, 12, 24), overall_limit=0)
    cur = BudgetPeriod(budget_config_id=1, start_date=date(2026, 12, 25),
                       end_date=date(2027, 1, 24), overall_limit=0)
    future = BudgetPeriod(budget_config_id=1,
                          start_date=date(2027, 1, 25),
                          end_date=date(2027, 2, 24), overall_limit=0)
    db.add_all([old, cur, future])
    db.flush()
    return old, cur, future


def _expense(db, period_id, tx_date, category_id, amount,
             tx_type=TransactionType.EXPENSE):
    tx = Transaction(tx_type=tx_type, tx_date=tx_date,
                     description="t", budget_period_id=period_id)
    db.add(tx)
    db.flush()
    db.add(TransactionItem(transaction_id=tx.id,
                           category_id=category_id, amount=amount))
    return tx


def test_expense_cycle_buckets_by_budget_period_not_tx_date(
        session_factory):
    with session_factory.begin() as db:
        old, cur, _future = _periods(db)
        living = Category(name="Living", tx_type=CategoryType.EXPENSE)
        db.add(living)
        db.flush()
        # Paid 23 Dec but assigned to the current cycle: cycle mode
        # counts it in the current cycle, month mode in December.
        _expense(db, cur.id, date(2026, 12, 23), living.id, 300_000)
        _expense(db, old.id, date(2026, 12, 10), living.id, 100_000)
        # Never counted: transfer item + future-dated expense.
        _expense(db, cur.id, date(2026, 12, 26), living.id, 9_999_999,
                 tx_type=TransactionType.TRANSFER)
        _expense(db, cur.id, date(2027, 1, 10), living.id, 8_888_888)

    cycle = get_expense_by_category(as_of=AS_OF, mode="cycle",
                                    cycles=6,
                                    session_factory=session_factory)
    # Future period excluded; only the two started cycles appear.
    assert [b["budget_period_id"] for b in cycle["buckets"]] == [
        old.id, cur.id]
    assert [b["total"] for b in cycle["buckets"]] == [100_000, 300_000]
    assert cycle["buckets"][-1]["is_partial"] is True
    assert cycle["buckets"][0]["is_partial"] is False
    assert cycle["active_buckets"] == 2
    assert cycle["avg_per_active_bucket"] == 200_000

    month = get_expense_by_category(as_of=AS_OF, mode="month",
                                    months=12,
                                    session_factory=session_factory)
    assert len(month["buckets"]) == 12
    dec = month["buckets"][-1]
    assert dec["key"] == "2026-12" and dec["total"] == 400_000
    # Average divides by active months (1), not the 12-month window.
    assert month["active_buckets"] == 1
    assert month["avg_per_active_bucket"] == 400_000
    assert month["total"] == cycle["total"] == 400_000


def test_expense_mode_validation_and_endpoint(session_factory):
    with pytest.raises(KPIQueryError):
        get_expense_by_category(as_of=AS_OF, mode="week",
                                session_factory=session_factory)
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_insights_expense_by_category(
            mode="week", x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422
    with session_factory.begin() as db:
        _periods(db)
    result = miniapp.miniapp_insights_expense_by_category(
        mode="cycle", x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["mode"] == "cycle"
    assert result["bucket_count"] == 2
    assert all(isinstance(b["period_end"], str)
               for b in result["buckets"])


def _accounts(db):
    bank = Account(name="Bank", kind=AccountKind.ASSET, subtype="BANK",
                   opening_balance=1_000_000,
                   opening_date=date(2026, 12, 1))
    reserved = Account(name="Reserved", kind=AccountKind.ASSET,
                       subtype="SAVINGS", is_reserved=True,
                       opening_balance=500_000,
                       opening_date=date(2026, 12, 1))
    invest = Account(name="Invest", kind=AccountKind.ASSET,
                     subtype="RDPU", opening_balance=200_000,
                     opening_date=date(2026, 12, 20))
    usd = Account(name="USD acct", kind=AccountKind.ASSET,
                  subtype="BROKERAGE", currency="USD", is_reserved=True,
                  opening_balance=5_000,  # $50.00 in cents
                  opening_date=date(2026, 12, 1))
    card = Account(name="Card", kind=AccountKind.LIABILITY,
                   subtype="CREDIT_CARD", opening_balance=300_000,
                   opening_date=date(2026, 12, 1))
    db.add_all([bank, reserved, invest, usd, card])
    db.flush()
    return bank, reserved, invest, usd, card


def _move(db, tx_type, tx_date, legs, period_id=None):
    tx = Transaction(tx_type=tx_type, tx_date=tx_date, description="t",
                     budget_period_id=period_id)
    db.add(tx)
    db.flush()
    for account_id, delta in legs:
        db.add(AccountMovement(
            transaction_id=tx.id, account_id=account_id,
            role=MovementRole.CORRECTION
            if tx_type is TransactionType.BALANCE_CORRECTION
            else MovementRole.SOURCE,
            balance_delta=delta))
    return tx


def _seed_trend(session_factory):
    with session_factory.begin() as db:
        old, cur, _future = _periods(db)
        bank, reserved, invest, usd, card = _accounts(db)
        # Seeding correction on the bank, 17 Dec.
        _move(db, TransactionType.BALANCE_CORRECTION, date(2026, 12, 17),
              [(bank.id, 250_000)])
        # CC expense counted once (card up); repay is a transfer
        # (bank down, card down), never a second expense.
        _move(db, TransactionType.EXPENSE, date(2026, 12, 26),
              [(card.id, 100_000)], period_id=cur.id)
        _move(db, TransactionType.TRANSFER, date(2026, 12, 27),
              [(bank.id, -100_000), (card.id, -100_000)])
        ids = {"bank": bank.id, "usd": usd.id, "invest": invest.id,
               "old": old.id, "cur": cur.id}
    return ids


def test_account_trend_30d_series_distinct_and_usd_excluded(
        session_factory):
    ids = _seed_trend(session_factory)
    result = get_account_trend(as_of=AS_OF, range_="30d",
                               account_id=ids["bank"],
                               session_factory=session_factory)
    assert len(result["buckets"]) == 30
    assert result["excluded_currencies"] == [
        {"currency": "USD", "account_count": 1}]
    by_date = {b["snapshot_date"]: b for b in result["buckets"]}
    # 16 Dec: before seeding + before Invest opened.
    before = by_date[date(2026, 12, 16)]
    assert before["available"] == 1_000_000
    assert before["total_assets"] == 1_500_000  # + reserved, no USD
    assert before["debt"] == 300_000
    assert before["balance_corrections"] == 0
    # 17 Dec: seeding correction annotated on that bucket.
    seeded = by_date[date(2026, 12, 17)]
    assert seeded["balance_corrections"] == 1
    assert seeded["available"] == 1_250_000
    assert seeded["account_balance"] == 1_250_000
    # Latest bucket matches the hero position definition exactly.
    latest = result["buckets"][-1]
    position = get_financial_position(
        as_of=AS_OF, clamp_negative_liabilities=True,
        session_factory=session_factory)
    assert latest["available"] == position["available_balance"]
    assert latest["total_assets"] == position["tracked_assets"]
    assert latest["debt"] == position["tracked_liabilities"]
    # Available excludes reserved + investment; Total includes them.
    assert latest["available"] == 1_150_000
    assert latest["total_assets"] == 1_850_000
    assert latest["debt"] == 300_000
    assert latest["is_partial"] is True


def test_account_trend_cycles_and_native_usd_line(session_factory):
    ids = _seed_trend(session_factory)
    result = get_account_trend(as_of=AS_OF, range_="cycles",
                               account_id=ids["usd"],
                               session_factory=session_factory)
    # Only started cycles; future cycle excluded.
    assert [b["budget_period_id"] for b in result["buckets"]] == [
        ids["old"], ids["cur"]]
    old_bucket, cur_bucket = result["buckets"]
    assert old_bucket["snapshot_date"] == date(2026, 12, 24)
    assert old_bucket["is_partial"] is False
    assert old_bucket["balance_corrections"] == 1
    assert cur_bucket["snapshot_date"] == AS_OF
    assert cur_bucket["is_partial"] is True
    # Selected USD account: native cents, never in IDR totals.
    assert cur_bucket["account_balance"] == 5_000
    assert result["selected_account"]["currency"] == "USD"
    usd_row = next(a for a in result["accounts"]
                   if a["id"] == ids["usd"])
    assert usd_row["included_in_idr_totals"] is False

    # Account opened mid-window: null before opening, not fake zero.
    invest = get_account_trend(as_of=AS_OF, range_="30d",
                               account_id=ids["invest"],
                               session_factory=session_factory)
    by_date = {b["snapshot_date"]: b for b in invest["buckets"]}
    assert by_date[date(2026, 12, 19)]["account_balance"] is None
    assert by_date[date(2026, 12, 20)]["account_balance"] == 200_000


def test_account_trend_validation_and_endpoint(session_factory):
    _seed_trend(session_factory)
    with pytest.raises(KPIQueryError):
        get_account_trend(as_of=AS_OF, range_="90d",
                          session_factory=session_factory)
    with pytest.raises(KPIQueryError):
        get_account_trend(as_of=AS_OF, account_id=999_999,
                          session_factory=session_factory)
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_insights_account_trend(
            range="90d", x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422
    result = miniapp.miniapp_insights_account_trend(
        range="cycles", x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["range"] == "cycles"
    assert all(isinstance(b["snapshot_date"], str)
               for b in result["buckets"])
