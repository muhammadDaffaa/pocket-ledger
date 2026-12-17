import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from features.telegram import menu as telegram_menu
from features.telegram.menu import (
    CALLBACK_TTL_SECONDS,
    callback,
    callback_is_expired,
    context_inline_keyboard,
    main_inline_keyboard,
    main_reply_keyboard,
    menu_text,
)


def test_main_keyboards_are_button_first() -> None:
    reply = main_reply_keyboard()
    inline = main_inline_keyboard()
    assert len(reply.keyboard) == 3
    assert any(button.text == "➕ Add Transaction" for row in inline.inline_keyboard for button in row)
    assert any(button.text == "🧾 Recent Activity" for row in inline.inline_keyboard for button in row)
    assert any(button.text == "🏦 Accounts" for row in inline.inline_keyboard for button in row)
    assert any(button.text == "🏦 Accounts" for row in reply.keyboard for button in row)


def test_menu_text_routes_without_writes() -> None:
    async def exercise() -> None:
        message = SimpleNamespace(
            text="Check Balance",
            reply_text=AsyncMock(),
        )
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
        await menu_text(update, context)
        args = message.reply_text.await_args.args
        assert "💰 Your Balance" in args[0]

    asyncio.run(exercise())


def test_invalid_callback_is_safe_and_context_actions_route() -> None:
    async def exercise() -> None:
        query = SimpleNamespace(
            id="q1",
            data="invalid:action",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
        await callback(update, context)
        query.answer.assert_awaited_with("⚠️ Invalid action.", show_alert=True)
        assert "Invalid callback" in query.edit_message_text.await_args.args[0]

        query.id = "q1-cancel"  # each real tap has a unique query id
        query.data = "action:cancel"
        await callback(update, context)
        query.answer.assert_awaited_with("Cancelled.")
        assert "Cancelled" in query.edit_message_text.await_args.args[0]

    asyncio.run(exercise())


def test_unauthorized_callback_is_rejected() -> None:
    async def exercise() -> None:
        query = SimpleNamespace(
            id="q2",
            data="menu:accounts",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=999),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
        await callback(update, context)
        query.answer.assert_awaited_with("🚫 Access denied.", show_alert=True)
        query.edit_message_text.assert_not_awaited()

    asyncio.run(exercise())


def test_callback_expiration_uses_ttl() -> None:
    context = SimpleNamespace(bot_data={"callbacks": {"q:old": time.monotonic() - CALLBACK_TTL_SECONDS - 1}})
    assert callback_is_expired(context, "q:old")
    assert callback_is_expired(context, "q:new")


def test_balance_inline_callback_renders_breakdown(monkeypatch) -> None:
    async def fake_position():
        return {
            "available_balance": 5000,
            "tracked_assets": 5000,
            "tracked_liabilities": 0,
            "tracked_net_worth": 5000,
            "asset_accounts": [
                {"name": "Cash", "subtype": "CASH", "balance_as_of": 5000,
                 "active": True, "reserved": False},
            ],
            "liability_accounts": [],
        }

    monkeypatch.setattr(telegram_menu, "get_financial_position", fake_position)

    async def exercise() -> None:
        query = SimpleNamespace(
            id="q-balance",
            data="menu:balance",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})
        await callback(update, context)
        body = query.edit_message_text.await_args.args[0]
        assert "🟢 Available · Rp5.000" in body
        assert "💵 Cash — Rp5.000" in body
        assert "Net worth — Rp5.000" in body

    asyncio.run(exercise())
