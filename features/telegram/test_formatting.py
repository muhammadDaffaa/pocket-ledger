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
                {"name": "Hamzah’s Saving", "subtype": "SAVINGS",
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
    assert "🟢 Available · Rp0" in body
    assert "💵 KAS FISIK — Rp0" in body
    assert "🏦 Saving · Rp0" in body
    assert "🏦 BCA — Rp0" in body
    assert "🔒 Hamzah’s Saving — Rp0" in body
    assert "📈 Investment ·" not in body  # no group subtotal (duplicates Total assets)
    assert "📈 Investment RDPU — Rp164.943" in body
    assert "📈 Investment Indonesia Stock — Rp4.104.892" in body
    assert "🔴 Liabilities · Rp115.560.000" in body
    assert "🚗 Car Debt — Rp115.560.000" in body
    assert "💳 CC BCA — Rp0" in body
    assert body.index("Investment Indonesia Stock") < body.index(chr(10) + "📈 Investment RDPU —")
    assert body.index("Car Debt") < body.index("CC BCA")
    assert "Total assets — Rp4.269.835" in body
    assert "Net worth — -Rp111.290.165" in body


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
    assert "💵 Cash — Rp1.000" in body
    assert "Old Bank" not in body
    assert "🔴 Liabilities" not in body

    fallback = menu._balance_body({
        "available_balance": 1487500,
        "tracked_net_worth": -12500,
    })
    assert "Available\n   Rp1.487.500" in fallback
    assert "Tracked net worth\n   -Rp12.500" in fallback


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
    assert "▸ Cash\n   Rp510.000" in message.reply_text.await_args.args[0]
