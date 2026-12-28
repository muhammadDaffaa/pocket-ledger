"""Insights expense-by-category endpoint (chart upgrade, 28 Dec
2026): additive read-only monthly EXPENSE stacked by parent
category, top 5 + Other. Transfers/income never count."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import (
    BudgetConfig, BudgetCycleType, BudgetPeriod,
    Category, CategoryType, Transaction, TransactionItem,
    TransactionType,
)
from app.services.kpis import KPIQueryError, get_expense_by_category

TODAY = date(2026, 12, 28)


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})


def _seed(session_factory):
    with session_factory.begin() as db:
        config = BudgetConfig(id=1,
                              cycle_type=BudgetCycleType.CALENDAR_MONTH)
        db.add(config)
        db.flush()
        period = BudgetPeriod(budget_config_id=1,
                              start_date=date(2026, 1, 1),
                              end_date=date(2027, 12, 31), overall_limit=0)
        db.add(period)
        db.flush()
        parents = {}
        for i, name in enumerate(
                ["Living", "Transport", "Baby", "Health", "Fun",
                 "Small A", "Small B"]):
            cat = Category(name=name, tx_type=CategoryType.EXPENSE)
            db.add(cat)
            db.flush()
            parents[name] = cat
        groceries = Category(name="Groceries",
                             tx_type=CategoryType.EXPENSE,
                             parent_category_id=parents["Living"].id)
        db.add(groceries)
        db.flush()

        def tx(tx_type, tx_date, items):
            row = Transaction(tx_type=tx_type, tx_date=tx_date,
                              description=tx_type.value,
                              budget_period_id=period.id)
            db.add(row)
            db.flush()
            for category_id, amount in items:
                db.add(TransactionItem(transaction_id=row.id,
                                       category_id=category_id,
                                       amount=amount))

        # Dec: Living via subcategory rollup + direct parent item.
        tx(TransactionType.EXPENSE, date(2026, 12, 10),
           [(groceries.id, 300_000), (parents["Living"].id, 100_000),
            (parents["Transport"].id, 200_000)])
        # Nov: the rest of the ranking.
        tx(TransactionType.EXPENSE, date(2026, 11, 5),
           [(parents["Baby"].id, 150_000),
            (parents["Health"].id, 120_000),
            (parents["Fun"].id, 90_000),
            (parents["Small A"].id, 40_000),
            (parents["Small B"].id, 10_000)])
        # Never counted: transfer + income with expense category.
        tx(TransactionType.TRANSFER, date(2026, 12, 11),
           [(parents["Living"].id, 9_999_999)])
        tx(TransactionType.INCOME, date(2026, 12, 12),
           [(parents["Living"].id, 8_888_888)])
        # Outside the 12-month window (Dec 2025 is month 13 back).
        tx(TransactionType.EXPENSE, date(2025, 12, 15),
           [(parents["Living"].id, 7_777_777)])


def test_parent_rollup_top5_other_and_exclusions(session_factory):
    _seed(session_factory)
    result = get_expense_by_category(as_of=TODAY, months=12,
                                     session_factory=session_factory)
    assert len(result["buckets"]) == 12
    assert [c["name"] for c in result["categories"]] == [
        "Living", "Transport", "Baby", "Health", "Fun", "Other"]
    assert result["categories"][0]["total"] == 400_000
    assert result["categories"][-1] == {
        "category_id": None, "name": "Other", "total": 50_000}
    dec, nov = result["buckets"][-1], result["buckets"][-2]
    assert dec["month"] == "2026-12" and dec["is_partial"] is True
    assert dec["total"] == 600_000
    assert {s["name"]: s["amount"] for s in dec["segments"]} == {
        "Living": 400_000, "Transport": 200_000, "Baby": 0,
        "Health": 0, "Fun": 0, "Other": 0}
    assert nov["total"] == 410_000
    assert {s["name"]: s["amount"] for s in nov["segments"]}["Other"] \
        == 50_000
    for bucket in result["buckets"]:
        assert sum(s["amount"] for s in bucket["segments"]) \
            == bucket["total"]
    assert result["total"] == 1_010_000


def test_empty_is_zero_buckets(session_factory):
    result = get_expense_by_category(as_of=TODAY, months=3,
                                     session_factory=session_factory)
    assert len(result["buckets"]) == 3
    assert result["categories"] == []
    assert result["total"] == 0
    assert all(b["total"] == 0 and b["segments"] == []
               for b in result["buckets"])


def test_months_validation_and_endpoint_shape(session_factory):
    with pytest.raises(KPIQueryError):
        get_expense_by_category(as_of=TODAY, months=25,
                                session_factory=session_factory)
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_insights_expense_by_category(
            months=0, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 422
    _seed(session_factory)
    # Endpoint uses date.today(); only shape is asserted so the
    # test stays valid whenever it runs.
    result = miniapp.miniapp_insights_expense_by_category(
        months=12, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["months"] == 12
    assert len(result["buckets"]) == 12
    assert all(isinstance(b["period_start"], str)
               for b in result["buckets"])
