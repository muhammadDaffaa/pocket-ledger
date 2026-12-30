"""TG-UX-01 IDR formatting tests (presentation only)."""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from features.telegram import menu
from features.telegram.formatting import format_idr


@pytest.mark.parametrize(
    "amount,expected",
    [
        (1487500, "Rp1.487.500"),
        (510000, "Rp510.000"),
        (977500, "Rp977.500"),
        (12500, "Rp12.500"),
        (-12500, "-Rp12.500"),
        (0, "Rp0"),
        (999, "Rp999"),
        (1234567890123, "Rp1.234.567.890.123"),
        (-1234567890123, "-Rp1.234.567.890.123"),
        (Decimal("12500"), "Rp12.500"),
        (Decimal("12500.50"), "Rp12.500,50"),
        (Decimal("-0.50"), "-Rp0,50"),
        ("1487500", "Rp1.487.500"),
    ],
)
def test_format_idr_examples(amount, expected) -> None:
    assert format_idr(amount) == expected


@pytest.mark.parametrize(
    "amount",
    [None, "", "abc", "12.500.000", True, float("nan"), float("inf"), [], {}],
)
def test_format_idr_invalid_or_missing_is_safe(amount) -> None:
    assert format_idr(amount) == "Rp-"


def test_check_balance_menu_renders_account_breakdown(monkeypatch) -> None:
    async def fake_position():
        return {
            "available_balance": 0,
            "tracked_assets": 4269835,
            "tracked_liabilities": 115560000,
            "tracked_net_worth": -111290165,
            "asset_accounts": [
                {"name": "BCA", "subtype": "SAVINGS", "balance_as_of": 0,
                 "active": True, "reserved": False},
                {"name": "Calm Fund", "subtype": "SAVINGS", "balance_as_of": 0,
                 "active": True, "reserved": False},
                {"name": "Anak’s Saving", "subtype": "SAVINGS",
                 "balance_as_of": 0, "active": True, "reserved": True},
                {"name": "Investment RDPU", "subtype": "SAVINGS_FUND",
                 "balance_as_of": 164943, "active": True, "reserved": False},
                {"name": "Investment Indonesia Stock", "subtype": "SAVINGS_FUND",
                 "balance_as_of": 4104892, "active": True, "reserved": False},
                {"name": "KAS FISIK", "subtype": "CASH", "balance_as_of": 0,
                 "active": True, "reserved": False},
            ],
            "liability_accounts": [
                {"name": "CC BCA", "subtype": "CREDIT_CARD", "balance_as_of": 0,
                 "active": True, "reserved": False},
                {"name": "Car Debt", "subtype": "LOAN", "balance_as_of": 115560000,
                 "active": True, "reserved": False},
            ],
        }

    monkeypatch.setattr(menu, "get_financial_position", fake_position)
    message = SimpleNamespace(text="💰 Check Balance", reply_text=AsyncMock())
    update = SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(type="private"),
    )
    context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
    asyncio.run(menu.menu_text(update, context))
    body = message.reply_text.await_args.args[0]
    assert "🟢 Available (liquid): Rp0" in body
    assert "KAS FISIK: Rp0" in body
    assert "🏦 Saving (reserved, not available): Rp0" in body
    assert "BCA: Rp0" in body
    assert "Anak’s Saving: Rp0" in body
    assert "📈 Investment (not available)" in body
    assert "📈 Investment:" not in body  # no group subtotal (duplicates Total assets)
    assert "Investment RDPU: Rp164.943" in body
    assert "Investment Indonesia Stock: Rp4.104.892" in body
    assert "🔴 Liabilities: Rp115.560.000" in body
    assert "Car Debt: Rp115.560.000" in body
    assert "CC BCA: Rp0" in body
    assert body.index("Investment Indonesia Stock") < body.index(chr(10) + "Investment RDPU:")
    assert body.index("Car Debt") < body.index("CC BCA")
    assert "Total assets (IDR, incl. investment recorded cost): Rp4.269.835" in body
    assert "Net worth (IDR): -Rp111.290.165" in body


def test_balance_body_excludes_inactive_and_keeps_summary_fallback() -> None:
    body = menu._balance_body({
        "available_balance": 1000,
        "tracked_assets": 1000,
        "tracked_liabilities": 0,
        "tracked_net_worth": 1000,
        "asset_accounts": [
            {"name": "Cash", "subtype": "CASH", "balance_as_of": 1000,
             "active": True, "reserved": False},
            {"name": "Old Bank", "subtype": "CHECKING", "balance_as_of": 999000,
             "active": False, "reserved": False},
        ],
        "liability_accounts": [],
    })
    assert "Cash: Rp1.000" in body
    assert "Old Bank" not in body
    assert "🔴 Liabilities" not in body

    fallback = menu._balance_body({
        "available_balance": 1487500,
        "tracked_net_worth": -12500,
    })
    assert "Available: Rp1.487.500" in fallback
    assert "Tracked net worth: -Rp12.500" in fallback


def test_accounts_menu_renders_formatted_amounts(monkeypatch) -> None:
    async def fake_accounts():
        return [{"name": "Cash", "current_balance": 510000}]

    monkeypatch.setattr(menu, "get_accounts", fake_accounts)
    message = SimpleNamespace(text="Accounts", reply_text=AsyncMock())
    update = SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(type="private"),
    )
    context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
    asyncio.run(menu.menu_text(update, context))
    assert "moved to the Mini App" in message.reply_text.await_args.args[0]


def test_reply_outputs_carry_live_freshness_and_current_values() -> None:
    monthly = menu._monthly_body({
        "label": "Dec 2026", "is_partial": True,
        "income": 1000, "expense": 400, "surplus": 600})
    assert "Updated:" in monthly and "live data" in monthly
    assert "Month: Dec 2026 (month to date)" in monthly

    key = menu._jakarta_now().strftime("%Y-%m")
    summary = {"cash_flow": {"buckets": [
        {"month_key": "2020-01", "income": 1},
        {"month_key": key, "income": 2},
        {"month_key": "2999-01", "income": 3}]}}
    assert menu._current_month_bucket(summary)["income"] == 2

    budget = menu._budget_body({
        "period": {"start_date": "2026-12-25", "end_date": "2027-01-24",
                   "overall_limit": 0},
        "parents": [
            {"name": "Transport", "tx_type": "EXPENSE", "ceiling": 400000,
             "actual": 514000, "remaining": -114000, "utilization": 128.5},
            {"name": "Food", "tx_type": "EXPENSE", "ceiling": 0,
             "actual": 766400},
            {"name": "Quiet", "tx_type": "EXPENSE", "ceiling": 0,
             "actual": 0}]})
    assert "Period: 25 Dec 2026 → 24 Jan 2027" in budget
    assert "over by Rp114.000" in budget and "128% used" in budget
    assert "Food: Rp766.400 spent, no ceiling set" in budget
    assert "Quiet" not in budget

    accounts = menu._accounts_body([
        {"name": "Cash", "kind": "ASSET", "active": True,
         "current_balance": 1000, "currency": "IDR"},
        {"name": "Old", "kind": "ASSET", "active": False,
         "current_balance": 999000, "currency": "IDR"},
        {"name": "Card", "kind": "LIABILITY", "active": True,
         "current_balance": 5000, "currency": "IDR"}])
    assert "Cash: Rp1.000" in accounts and "Old" not in accounts
    assert "Card (liability): Rp5.000" in accounts

    recent = menu._recent_body([{
        "id": 7, "tx_type": "BALANCE_CORRECTION", "tx_date": "2026-12-29",
        "description": "Fix", "items": [{"amount": 1000}]}])
    assert "#7 29 Dec 2026 · Balance Correction · Fix - Rp1.000" in recent

    cats = menu._categories_body([
        {"id": 1, "name": "Food", "tx_type": "EXPENSE",
         "parent_category_id": None},
        {"id": 2, "name": "Coffee", "tx_type": "EXPENSE",
         "parent_category_id": 1}])
    assert "Food\n  ↳ Coffee" in cats

    balance = menu._balance_body({
        "available_balance": 0, "tracked_assets": 0,
        "tracked_liabilities": 1787354, "tracked_net_worth": -1787354,
        "asset_accounts": [],
        "liability_accounts": [{
            "name": "Card", "subtype": "CREDIT_CARD",
            "balance_as_of": 1787354, "active": True, "reserved": False,
            "credit_limit": 7000000, "available_limit": 5212646,
            "utilization_pct": 25.53}]})
    assert "Updated:" in balance
    assert "Limit Rp7.000.000 · used 25.5%" in balance
    assert "100.0% of whole debt" in balance
    assert "Debt vs assets" in balance
    car = menu._balance_body({
        "available_balance": 0, "tracked_assets": 7231208,
        "tracked_liabilities": 115637354,
        "tracked_net_worth": -108406146, "asset_accounts": [],
        "liability_accounts": [{
            "account_id": 1, "name": "Car Debt", "subtype": "LOAN",
            "balance_as_of": 112350000, "active": True,
            "currency": "IDR"}],
        "debt_health": {"debt_items": [{
            "account_id": 1, "share_pct": 97.2,
            "remaining_pct": 72.9,
            "installment": {"amount": 3210000, "remaining_count": 35,
                            "total_count": 48, "paid_count": 13}}]}})
    assert "Installment 13/48 paid · 35 left" in car
    assert "Paid off 27.1%" in car and "72.9% left" in car
    assert "15.99x assets" in car and "cover 6.3% of debt" in car
