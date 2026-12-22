import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from features.telegram import menu
from features.telegram.intake import (
    draft_body, looks_like_intake, parse_datetime_text, parse_intake,
    redact, resolve_account, resolve_category,
)
from features.telegram.formatting import format_idr

BCA = "Financial Diary\nYou spent IDR 67,000.00 at Food & Beverage."
ACCOUNTS = [
    {"id": 1, "name": "BCA", "active": True, "currency": "IDR",
     "description": "Bank BCA"},
    {"id": 2, "name": "Jago - Monthly Tracker", "active": True,
     "currency": "IDR", "description": "Bank Jago"},
]
CATEGORIES = [
    {"id": 9, "name": "Food", "tx_type": "EXPENSE",
     "parent_category_id": None, "active": True},
    {"id": 11, "name": "Lunch", "tx_type": "EXPENSE",
     "parent_category_id": 9, "active": True},
    {"id": 17, "name": "Transport", "tx_type": "EXPENSE",
     "parent_category_id": None, "active": True},
]


def test_bca_financial_diary_format():
    assert looks_like_intake(BCA)
    draft = parse_intake(BCA)
    assert draft.direction == "expense"
    assert draft.amount == 67000
    assert draft.account_hint == "BCA"
    assert draft.category_hint == "Food"
    assert draft.datetime_defaulted is True
    resolve_account(draft, ACCOUNTS)
    resolve_category(draft, CATEGORIES)
    assert draft.account_name == "BCA"
    assert draft.category_name == "Food"
    assert draft.has_subcategories is True
    # Subcategory still to pick -> confirm blocked until editable done.
    assert draft.missing() == ["subcategory"]
    body = draft_body(draft, "TEST", format_idr)
    assert "67.000" in body and "BCA" in body and "Food" in body


def test_redaction_and_amount_formats():
    assert "1234567890123" not in redact("kartu 1234 5678 9012 3")
    assert "998877" not in redact("OTP 998877 jangan bagikan")
    draft = parse_intake("PLINTAKE:\nPembayaran Rp54.500 di Indomaret via BCA")
    assert draft.amount == 54500
    assert draft.account_hint == "BCA"


def test_datetime_edit_parse():
    parsed = parse_datetime_text("21-12-2026 17:30")
    assert parsed.strftime("%Y-%m-%d %H:%M") == "2026-12-21 17:30"
    assert parse_datetime_text("bukan tanggal") is None


def _fake_update(text):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=111),
        effective_chat=SimpleNamespace(type="private"),
    ), message


def test_intake_flow_confirm_writes_once():
    async def exercise():
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        update, message = _fake_update(BCA)
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            await menu.menu_text(update, context)
        draft = context.bot_data["intake_sessions"][111]
        assert draft.amount == 67000 and draft.account_name == "BCA"
        # Pick subcategory via inline callback.
        query = SimpleNamespace(
            data="intake:subcategory:11", answer=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()))
        cb_update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"))
        with patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)):
            await menu.callback(cb_update, context)
        assert draft.subcategory_name == "Lunch"
        assert draft.missing() == []
        # Confirm writes exactly once.
        query.data = "intake:confirm"
        create = AsyncMock(return_value={"id": 99})
        with patch.object(menu, "intake_writes_enabled", return_value=True), \
             patch.object(menu, "create_intake_expense", create), \
             patch.object(menu, "get_budget_period_id_for_date",
                          AsyncMock(return_value=7)), \
             patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_financial_position",
                          AsyncMock(return_value={"available_balance": 0})):
            await menu.callback(cb_update, context)
        create.assert_awaited_once()
        kwargs = create.await_args.kwargs
        assert kwargs["item_amount"] == 67000
        assert kwargs["item_category_id"] == 11
        assert kwargs["payment_account_id"] == 1
        assert 111 not in context.bot_data["intake_sessions"]
    asyncio.run(exercise())


def test_duplicate_requires_override():
    async def exercise():
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        update, _ = _fake_update(BCA)
        history = {"items": [{
            "id": 5, "tx_date": parse_intake(BCA).tx_datetime.date().isoformat(),
            "description": "Food & Beverage",
            "items": [{"amount": 67000}],
        }]}
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value=history)):
            await menu.menu_text(update, context)
        draft = context.bot_data["intake_sessions"][111]
        assert draft.duplicate_warning
        draft.subcategory_id, draft.subcategory_name = 11, "Lunch"
        message = SimpleNamespace(reply_text=AsyncMock())
        create = AsyncMock(return_value={"id": 100})
        with patch.object(menu, "intake_writes_enabled", return_value=True), \
             patch.object(menu, "create_intake_expense", create), \
             patch.object(menu, "get_budget_period_id_for_date",
                          AsyncMock(return_value=7)), \
             patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_financial_position",
                          AsyncMock(return_value={})):
            await menu._submit_intake(message, context, 111, draft)
            create.assert_not_awaited()          # first tap = override
            await menu._submit_intake(message, context, 111, draft)
            create.assert_awaited_once()          # second tap writes
    asyncio.run(exercise())


def _cb_update(data, user_id=111):
    query = SimpleNamespace(
        data=data, answer=AsyncMock(),
        message=SimpleNamespace(reply_text=AsyncMock(),
                                edit_text=AsyncMock()))
    return SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type="private")), query


def test_edit_prompt_has_back_inline_and_back_preserves_draft():
    async def exercise():
        from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111, 222},
            "ordered_allowed_user_ids": [111, 222],
        })
        update, _ = _fake_update(BCA)
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)), \
             patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            await menu.menu_text(update, context)
        draft = context.bot_data["intake_sessions"][111]
        # Tap Datetime: prompt edits in place, inline Back/Cancel,
        # never a ReplyKeyboardMarkup (that raised the keyboard).
        cb, query = _cb_update("intake:edit_datetime")
        await menu.callback(cb, context)
        assert draft.state == "edit_datetime"
        query.message.edit_text.assert_awaited_once()
        markup = query.message.edit_text.await_args.kwargs["reply_markup"]
        assert isinstance(markup, InlineKeyboardMarkup)
        assert not isinstance(markup, ReplyKeyboardMarkup)
        labels = [b.text for row in markup.inline_keyboard for b in row]
        assert any("Back" in label for label in labels)
        assert any("Cancel draft" in label for label in labels)
        # Back returns to review; draft and amount survive.
        cb, query = _cb_update("intake:back")
        await menu.callback(cb, context)
        assert draft.state == "review"
        assert draft.amount == 67000
        assert context.bot_data["intake_sessions"][111] is draft
        # Typed Back from a stale reply keyboard also preserves.
        draft.state = "edit_amount"
        back_update, _ = _fake_update("⬅️ Back")
        handled = await menu._handle_intake_edit_text(
            back_update, context, 111, draft, "⬅️ Back")
        assert handled and draft.state == "review"
        assert context.bot_data["intake_sessions"][111] is draft
    asyncio.run(exercise())


def test_wife_notified_only_in_production_after_approve():
    async def exercise():
        draft = parse_intake(BCA)
        resolve_account(draft, ACCOUNTS)
        resolve_category(draft, CATEGORIES)
        draft.subcategory_id, draft.subcategory_name = 11, "Lunch"
        send = AsyncMock(return_value=SimpleNamespace(message_id=5))
        context = SimpleNamespace(
            bot_data={"allowed_user_ids": {111, 222},
                      "ordered_allowed_user_ids": [111, 222]},
            bot=SimpleNamespace(send_message=send))
        # TEST: wife is Production-only, never messaged.
        with patch.object(menu, "bot_environment", return_value="test"):
            assert await menu._notify_wife_intake_approved(
                context, 111, draft, "") is None
        send.assert_not_awaited()
        # Production: wife (second allowlist entry) gets one message,
        # no reply markup so her keyboard is not raised.
        with patch.object(menu, "bot_environment",
                          return_value="production"):
            assert await menu._notify_wife_intake_approved(
                context, 111, draft, "\nTotal liquid: Rp0") is True
        send.assert_awaited_once()
        kwargs = send.await_args.kwargs
        assert kwargs["chat_id"] == 222
        assert "67.000" in kwargs["text"]
        assert "reply_markup" not in kwargs
        # Wife approving her own draft does not notify herself.
        send.reset_mock()
        with patch.object(menu, "bot_environment",
                          return_value="production"):
            assert await menu._notify_wife_intake_approved(
                context, 222, draft, "") is None
        send.assert_not_awaited()
    asyncio.run(exercise())
