"""TG-UX-03 navigation tests: no duplicate menus, safe stale/duplicate."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from features.telegram.menu import (
    CALLBACK_TTL_SECONDS,
    callback,
    context_inline_keyboard,
    main_reply_keyboard,
    recent_inline_keyboard,
)
from features.telegram.wizard import wizard_type_keyboard


def _buttons(markup):
    return [b.text for row in markup.inline_keyboard for b in row]


def _update(query, user_id=123, chat_type="private"):
    return SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type=chat_type),
    )


def _context():
    return SimpleNamespace(bot_data={"allowed_user_ids": {123}, "callbacks": {}})


def test_readonly_context_keyboard_has_no_cancel() -> None:
    assert _buttons(context_inline_keyboard()) == ["⬅️ Back", "🏠 Main Menu"]
    assert not any("Cancel" in b for b in _buttons(recent_inline_keyboard([])))


def test_wizard_keyboard_keeps_cancel() -> None:
    assert "❌ Cancel" in _buttons(wizard_type_keyboard())


def test_reply_keyboard_is_persistent() -> None:
    markup = main_reply_keyboard()
    assert markup.one_time_keyboard is False
    assert markup.resize_keyboard is True


def test_back_edits_message_instead_of_new_menu() -> None:
    async def exercise():
        query = SimpleNamespace(
            id="q-back", data="action:back",
            answer=AsyncMock(), edit_message_text=AsyncMock(),
        )
        await callback(_update(query), _context())
        query.answer.assert_awaited_with("Back.")
        query.edit_message_text.assert_awaited_once()
        assert query.edit_message_text.await_args.args[0] == "Main Menu"

    asyncio.run(exercise())


def test_duplicate_callback_processed_once() -> None:
    async def exercise():
        query = SimpleNamespace(
            id="q-dup", data="action:main",
            answer=AsyncMock(), edit_message_text=AsyncMock(),
        )
        context = _context()
        await callback(_update(query), context)
        await callback(_update(query), context)
        assert query.edit_message_text.await_count == 1
        query.answer.assert_awaited_with("ℹ️ Already processed.", show_alert=True)

    asyncio.run(exercise())


def test_stale_callback_expires_safely() -> None:
    async def exercise():
        old = datetime.now(timezone.utc) - timedelta(seconds=CALLBACK_TTL_SECONDS + 60)
        query = SimpleNamespace(
            id="q-stale", data="menu:accounts",
            answer=AsyncMock(), edit_message_text=AsyncMock(),
            message=SimpleNamespace(date=old, reply_text=AsyncMock()),
        )
        await callback(_update(query), _context())
        query.answer.assert_awaited_with(
            "⏰ This button has expired. Fresh menu sent below.",
            show_alert=True,
        )
        # A brand-new menu message is sent (fresh TTL) and the expired
        # message loses its dead buttons.
        query.message.reply_text.assert_awaited_once()
        fresh = query.message.reply_text.await_args
        assert fresh.args[0] == "🏠 Main Menu"
        labels = _buttons(fresh.kwargs["reply_markup"])
        assert "💰 Check Balance" in labels
        assert "🏦 Accounts" in labels
        assert "🔄 Refresh Menu" in labels
        assert query.edit_message_text.await_args.args[0].startswith("⏰ Menu expired")
        assert query.edit_message_text.await_args.kwargs["reply_markup"] is None

    asyncio.run(exercise())


def test_stale_recovery_buttons_still_work() -> None:
    async def exercise():
        old = datetime.now(timezone.utc) - timedelta(hours=5)
        for action in ("action:main", "action:back", "action:refresh"):
            query = SimpleNamespace(
                id=f"q-stale-{action}", data=action,
                answer=AsyncMock(), edit_message_text=AsyncMock(),
                message=SimpleNamespace(date=old, reply_text=AsyncMock()),
            )
            await callback(_update(query), _context())
            query.answer.assert_awaited_with("🔄 Fresh menu sent below.")
            query.message.reply_text.assert_awaited_once()
            assert "🔄 Refresh Menu" in _buttons(
                query.message.reply_text.await_args.kwargs["reply_markup"]
            )

    asyncio.run(exercise())


def test_edit_failure_sends_no_duplicate() -> None:
    async def exercise():
        query = SimpleNamespace(
            id="q-edit-fail", data="action:back",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(side_effect=RuntimeError("cannot edit")),
        )
        await callback(_update(query), _context())  # must not raise
        query.answer.assert_awaited_with("Back.")

    asyncio.run(exercise())


def test_unauthorized_and_group_callbacks_rejected() -> None:
    async def exercise():
        for user_id, chat_type in [(999, "private"), (123, "group")]:
            query = SimpleNamespace(
                id=f"q-{user_id}-{chat_type}", data="menu:accounts",
                answer=AsyncMock(), edit_message_text=AsyncMock(),
            )
            await callback(_update(query, user_id, chat_type), _context())
            query.answer.assert_awaited_with("🚫 Access denied.", show_alert=True)
            query.edit_message_text.assert_not_awaited()

    asyncio.run(exercise())


def test_stale_with_not_modified_edit_still_recovers() -> None:
    async def exercise():
        old = datetime.now(timezone.utc) - timedelta(seconds=CALLBACK_TTL_SECONDS + 600)
        query = SimpleNamespace(
            id="q-stale-nomod", data="action:back",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(
                side_effect=RuntimeError("Message is not modified")
            ),
            message=SimpleNamespace(
                date=old, edit_date=None, reply_text=AsyncMock()
            ),
        )
        await callback(_update(query), _context())
        # Even when retiring the old message fails, the fresh menu lands.
        query.answer.assert_awaited_with("🔄 Fresh menu sent below.")
        query.message.reply_text.assert_awaited_once()

    asyncio.run(exercise())


def test_recently_edited_old_message_is_not_stale() -> None:
    async def exercise():
        now = datetime.now(timezone.utc)
        query = SimpleNamespace(
            id="q-edited", data="action:back",
            answer=AsyncMock(), edit_message_text=AsyncMock(),
            message=SimpleNamespace(
                date=now - timedelta(hours=2), edit_date=now
            ),
        )
        await callback(_update(query), _context())
        query.answer.assert_awaited_with("Back.")

    asyncio.run(exercise())


# --- TG-UX-04 unified labels ---
from features.telegram.menu import (
    MAIN_LABELS,
    MENU_ITEMS,
    main_inline_keyboard,
    menu_label,
    menu_text,
    normalize_menu_text,
)


def test_reply_and_inline_labels_consistent() -> None:
    reply_texts = [
        button.text
        for row in main_reply_keyboard().keyboard
        for button in row
    ]
    inline_texts = _buttons(main_inline_keyboard())
    expected = [menu_label(label) for label in MAIN_LABELS]
    assert reply_texts == expected
    assert inline_texts[: len(expected)] == expected
    assert all(any(not ch.isalnum() for ch in text[:2]) for text in expected)


def test_normalize_icon_and_legacy_text() -> None:
    for label, icon, _cb in MENU_ITEMS:
        assert normalize_menu_text(label) == label
        assert normalize_menu_text(f"{icon} {label}") == label
        assert normalize_menu_text(f"  {icon}  {label}  ") == label
    assert normalize_menu_text("hello") is None
    assert normalize_menu_text("") is None
    assert normalize_menu_text("💰 Money") is None


def _text_update(text, user_id=123, chat_type="private"):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    return SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type=chat_type),
    )


def test_menu_text_emoji_and_legacy_route_same() -> None:
    async def exercise():
        for text in ("⚙️ Settings", "Settings"):
            update = _text_update(text)
            await menu_text(update, _context())
            body = update.message.reply_text.await_args.args[0]
            assert "⚙️ Settings" in body

    asyncio.run(exercise())


def test_menu_text_unknown_and_unauthorized_safe() -> None:
    async def exercise():
        update = _text_update("random text")
        await menu_text(update, _context())
        assert "Unknown menu action" in update.message.reply_text.await_args.args[0]

        for user_id, chat_type in [(999, "private"), (123, "group")]:
            update = _text_update("💰 Check Balance", user_id, chat_type)
            await menu_text(update, _context())
            body = update.message.reply_text.await_args.args[0]
            assert "Access denied" in body

    asyncio.run(exercise())
