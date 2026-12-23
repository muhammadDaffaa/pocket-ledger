"""Reply-keyboard-only navigation tests.

One button surface: the persistent bottom reply keyboard. Inline
keyboards are retired; legacy inline taps recover to the reply
keyboard without executing anything.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup

from features.telegram.menu import (
    CLAIM_LABEL,
    MAIN_LABELS,
    MENU_ITEMS,
    callback,
    main_reply_keyboard,
    menu_label,
    menu_text,
    normalize_menu_text,
    normalize_settings_text,
    settings_reply_keyboard,
)
from features.telegram.wizard import wizard_type_keyboard


def _labels(markup):
    return [b.text for row in markup.keyboard for b in row]


def _context():
    return SimpleNamespace(bot_data={
        "allowed_user_ids": {123, 456},
        "ordered_allowed_user_ids": [456, 123],
        "callbacks": {},
    })


def _text_update(text, user_id=123, chat_type="private"):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type=chat_type),
    )


def test_reply_keyboard_is_persistent() -> None:
    markup = main_reply_keyboard()
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert markup.one_time_keyboard is False
    assert markup.resize_keyboard is True
    assert markup.is_persistent is True


def test_wizard_type_keyboard_is_reply_with_cancel() -> None:
    markup = wizard_type_keyboard()
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert not isinstance(markup, InlineKeyboardMarkup)
    assert "❌ Cancel" in _labels(markup)


def test_main_labels_and_refresh_on_reply_keyboard(monkeypatch) -> None:
    import features.telegram.menu as telegram_menu
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    monkeypatch.setattr(telegram_menu, "full_feature_enabled", lambda: False)
    labels = _labels(main_reply_keyboard())
    expected = [menu_label(label) for label in (
        "Check Balance", "Monthly Summary", "Recent Activity",
        "Accounts", "Budget", "Categories", "Show Reimburse")]
    assert labels == expected + ["🔄 Refresh", "📨 Draft Gmail"]
    assert all(any(not ch.isalnum() for ch in text[:2]) for text in expected)


def test_settings_keyboard_is_flattened_readonly_alias(monkeypatch) -> None:
    import features.telegram.menu as telegram_menu
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    assert _labels(settings_reply_keyboard(456, [456, 123])) == [
        "💰 Check Balance", "📊 Monthly Summary",
        "🧾 Recent Activity", "🏦 Accounts",
        "📊 Budget", "🏷️ Categories", "🧾 Show Reimburse",
        "🔄 Refresh", "📨 Draft Gmail",
    ]


def test_normalize_icon_and_legacy_text() -> None:
    for label, icon in MENU_ITEMS:
        assert normalize_menu_text(label) == label
        assert normalize_menu_text(f"{icon} {label}") == label
        assert normalize_menu_text(f"  {icon}  {label}  ") == label
    assert normalize_menu_text("🔄 Refresh") == "Refresh"
    assert normalize_menu_text("Refresh") == "Refresh"
    assert normalize_menu_text("hello") is None
    assert normalize_menu_text("") is None
    assert normalize_menu_text("💰 Money") is None


def test_normalize_settings_text() -> None:
    assert normalize_settings_text("🏷️ Categories") == "Categories"
    assert normalize_settings_text("Budget") == "Budget"
    assert normalize_settings_text("🏠 Main Menu") == "Main Menu"
    assert normalize_settings_text("➕ Allocation Category") == (
        "Add Allocation Category")
    assert normalize_settings_text("random") is None


def test_menu_text_settings_emoji_and_legacy_route_same(monkeypatch) -> None:
    import features.telegram.menu as telegram_menu
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)

    async def exercise():
        for text in ("⚙️ Settings", "Settings"):
            update = _text_update(text)
            await menu_text(update, _context())
            body = update.message.reply_text.await_args.args[0]
            assert "Main Menu" in body
            markup = update.message.reply_text.await_args.kwargs["reply_markup"]
            assert _labels(markup) == _labels(
                main_reply_keyboard(123, [456, 123]))

    asyncio.run(exercise())


def test_menu_text_unknown_and_unauthorized_safe(monkeypatch) -> None:
    import features.telegram.menu as telegram_menu
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    async def exercise():
        update = _text_update("random text")
        await menu_text(update, _context())
        assert "Unknown menu action" in update.message.reply_text.await_args.args[0]
        markup = update.message.reply_text.await_args.kwargs["reply_markup"]
        assert _labels(markup) == _labels(
            main_reply_keyboard(123, [456, 123]))

        for user_id, chat_type in [(999, "private"), (123, "group")]:
            update = _text_update("💰 Check Balance", user_id, chat_type)
            await menu_text(update, _context())
            body = update.message.reply_text.await_args.args[0]
            assert "Access denied" in body

    asyncio.run(exercise())


def test_legacy_inline_tap_recovers_to_reply_keyboard() -> None:
    async def exercise():
        for data in ("menu:balance", "action:main", "settings:budget",
                     "tx:7", "wizard:cancel", "invalid:action"):
            query = SimpleNamespace(
                id=f"q-{data}", data=data,
                answer=AsyncMock(), edit_message_text=AsyncMock(),
                message=SimpleNamespace(reply_text=AsyncMock()),
            )
            update = SimpleNamespace(
                callback_query=query,
                effective_user=SimpleNamespace(id=123),
                effective_chat=SimpleNamespace(type="private"),
            )
            await callback(update, _context())
            assert "Inline menu retired" in query.answer.await_args.args[0]
            query.message.reply_text.assert_awaited_once()
            markup = query.message.reply_text.await_args.kwargs["reply_markup"]
            assert isinstance(markup, ReplyKeyboardMarkup)
            assert "🔄 Refresh" in _labels(markup)
            assert query.edit_message_text.await_args.kwargs[
                "reply_markup"] is None

    asyncio.run(exercise())


def test_legacy_inline_without_message_reply_still_safe() -> None:
    async def exercise():
        query = SimpleNamespace(
            id="q-nomsg", data="menu:accounts",
            answer=AsyncMock(), edit_message_text=AsyncMock(),
            message=SimpleNamespace(),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="private"),
        )
        await callback(update, _context())
        assert "Inline menu retired" in query.answer.await_args.args[0]
        body = query.edit_message_text.await_args.args[0]
        assert "Refresh" in body
        assert query.edit_message_text.await_args.kwargs["reply_markup"] is None

    asyncio.run(exercise())
