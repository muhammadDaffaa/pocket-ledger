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
    # Subcategory is optional (Alex, 23 Dec 2026): unpicked never
    # blocks Confirm; detail is clarified in Description instead.
    assert draft.missing() == []
    body = draft_body(draft, "TEST", format_idr)
    assert "67.000" in body and "BCA" in body and "Food" in body
    assert "Subcategory: — none, detail goes in Description —" in body
    assert "Status: not recorded yet" in body


def test_redaction_and_amount_formats():
    assert "1234567890123" not in redact("kartu 1234 5678 9012 3")
    assert "998877" not in redact("OTP 998877 jangan bagikan")
    draft = parse_intake("PLINTAKE:\nPembayaran Rp54.500 di Indomaret via BCA")
    assert draft.amount == 54500
    assert draft.account_hint == "BCA"



JAGO_PASTE = (
    "Jago\nSeseorang melakukan transaksi sebesar Rp32.000 di "
    "Kantong Monthly Tracker. Butuh bantuan? Silakan Tanya Jago "
    "di 1500 746.")
JAGO_ACCOUNTS = [
    # Rent House first on purpose: generic "Jago" hint used to tie
    # and keep whichever account was listed first.
    {"id": 13, "name": "Jago - Rent House", "active": True,
     "currency": "IDR", "description": ""},
    {"id": 2, "name": "Jago - Monthly Tracker", "active": True,
     "currency": "IDR", "description": "Bank Jago"},
]


def test_jago_kantong_paste_becomes_draft():
    # Alex paste 24 Dec 2026 fell through to "Unknown menu action":
    # no classic expense/income signal word in the Jago wording.
    assert looks_like_intake(JAGO_PASTE)
    draft = parse_intake(JAGO_PASTE)
    assert draft.direction == "expense"
    assert draft.amount == 32000
    assert draft.account_hint == "Jago - Monthly Tracker"
    assert draft.description == "Jago pocket: Monthly Tracker"
    resolve_account(draft, JAGO_ACCOUNTS)
    assert draft.account_id == 2
    assert draft.account_name == "Jago - Monthly Tracker"
    # Category is Alex to pick; subcategory optional, detail in
    # Description. Confirm stays locked only on category.
    assert draft.missing() == ["category"]


def test_jago_kantong_rent_house_and_income():
    text = ("Jago: Seseorang melakukan transaksi sebesar "
            "Rp1.500.000 di Kantong Rent House.")
    assert looks_like_intake(text)
    draft = parse_intake(text)
    resolve_account(draft, JAGO_ACCOUNTS)
    assert draft.account_name == "Jago - Rent House"
    income = parse_intake(
        "Jago: Dana masuk Rp100.000 ke Kantong Monthly Tracker.")
    assert income.direction == "income"
    resolve_account(income, JAGO_ACCOUNTS)
    assert income.account_name == "Jago - Monthly Tracker"


def test_jago_paste_menu_flow_and_unknown_amount_fallback():
    async def exercise():
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        update, message = _fake_update(JAGO_PASTE)
        with patch.object(menu, "get_accounts",
                          AsyncMock(return_value=JAGO_ACCOUNTS)),              patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)),              patch.object(menu, "get_history",
                          AsyncMock(return_value={"items": []})):
            await menu.menu_text(update, context)
        draft = context.bot_data["intake_sessions"][111]
        assert draft.amount == 32000
        assert draft.account_name == "Jago - Monthly Tracker"
        body = message.reply_text.await_args.args[0]
        assert "Unknown menu action" not in body
        assert "32.000" in body and "Jago - Monthly Tracker" in body
        # Unrecognised amount-bearing paste: helpful PLINTAKE hint,
        # never the bare unknown-menu dead end.
        context.bot_data["intake_sessions"].clear()
        update2, message2 = _fake_update("Sesuatu Rp32.000")
        await menu.menu_text(update2, context)
        body2 = message2.reply_text.await_args.args[0]
        assert "PLINTAKE:" in body2
        assert "Unknown menu action" not in body2
    asyncio.run(exercise())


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


def test_dynamic_type_switch_clears_incompatible_and_compact_keyboard():
    from features.telegram.intake import draft_keyboard, picker_keyboard
    draft = parse_intake(BCA)
    resolve_account(draft, ACCOUNTS)
    resolve_category(draft, CATEGORIES)
    draft.subcategory_id, draft.subcategory_name = 11, "Lunch"
    kb = draft_keyboard(draft)
    # Cycle row (Alex, 23 Dec 2026) + 3 compact field rows.
    assert len(kb.inline_keyboard) == 4
    assert len(kb.inline_keyboard[0]) == 1
    assert "Cycle" in kb.inline_keyboard[0][0].text
    assert all(len(row) == 3 for row in kb.inline_keyboard[1:])
    draft.set_type("repay")
    assert draft.category_id is None and draft.subcategory_id is None
    assert draft.missing() == ["destination"]
    draft.destination_account_id, draft.destination_account_name = 9, "CC BCA"
    draft.destination_kind = "LIABILITY"
    assert draft.missing() == []
    draft.set_type("transfer")  # liability destination incompatible
    assert draft.destination_account_id is None
    assert draft.missing() == ["destination"]
    rows = [{"id": i, "name": f"Cat {i}"} for i in range(20)]
    page0 = picker_keyboard("category", rows, 0)
    labels = [b.text for row in page0.inline_keyboard for b in row]
    assert "Cat 7" in labels and "Cat 8" not in labels
    assert any("1/3" in label for label in labels)
    assert any("Next" in label for label in labels)
    page2 = picker_keyboard("category", rows, 2)
    labels2 = [b.text for row in page2.inline_keyboard for b in row]
    assert "Cat 19" in labels2 and any("Prev" in label for label in labels2)


def test_transfer_and_repay_submit_use_dynamic_write_paths():
    async def exercise():
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
        })
        message = SimpleNamespace(reply_text=AsyncMock())
        for direction, fn_name, kwargs_key in (
                ("transfer", "create_intake_transfer", "destination_account_id"),
                ("repay", "create_intake_repay", "liability_account_id")):
            draft = parse_intake(BCA)
            draft.set_type(direction)
            draft.account_id, draft.account_name = 1, "BCA"
            draft.account_kind = "ASSET"
            draft.destination_account_id = 9
            draft.destination_account_name = "Tujuan"
            draft.allocation_category_id = 5
            draft.allocation_category_name = "Saving"
            context.bot_data["intake_sessions"] = {111: draft}
            create = AsyncMock(return_value={"id": 42})
            with patch.object(menu, "intake_writes_enabled", return_value=True), \
                 patch.object(menu, fn_name, create), \
                 patch.object(menu, "get_accounts",
                              AsyncMock(return_value=ACCOUNTS)), \
                 patch.object(menu, "get_financial_position",
                              AsyncMock(return_value={})):
                await menu._submit_intake(message, context, 111, draft)
            create.assert_awaited_once()
            assert create.await_args.kwargs[kwargs_key] == 9
            assert create.await_args.kwargs["allocation_category_id"] == 5
            assert 111 not in context.bot_data["intake_sessions"]
    asyncio.run(exercise())


def test_gmail_legacy_hold_becomes_dynamic_draft():
    from features.telegram.gmail_intake import payload_to_draft, validate_payload
    payload = validate_payload({
        "source": "bca@bca.co.id", "kind": "hold",
        "message_hash": "h1", "fingerprint": "f1", "amount": 50900,
        "tx_datetime": "2026-12-22T15:00:00+07:00",
        "merchant": "Kartu Kredit BCA", "description": "CC payment",
        "account_hint": "BCA",
        "hold_reason": "Pembayaran tagihan CC adalah Repay, bukan expense.",
    })
    draft = payload_to_draft(payload)
    assert draft.direction == "repay"
    assert draft.hold_reason is None
    assert draft.type_note


def test_unresolved_account_hint_not_shown_as_selected():
    # Alex UAT 22 Dec 2026: GoPay hint, no GoPay account in TEST.
    from features.telegram.intake import IntakeDraft
    draft = IntakeDraft(amount=30000, account_hint="GoPay",
                        description="dummy")
    resolve_account(draft, [{"id": 1, "name": "Cash", "kind": "ASSET",
                             "active": True, "currency": "IDR"}])
    assert draft.account_id is None
    assert "account" in draft.missing()
    body = draft_body(draft, "TEST", format_idr)
    assert "Account: GoPay" not in body
    assert "hint: GoPay, no match yet" in body


def test_bca_hint_prefers_asset_over_cc_liability():
    from features.telegram.intake import IntakeDraft
    draft = IntakeDraft(amount=1000, account_hint="BCA")
    resolve_account(draft, [
        {"id": 9, "name": "CC BCA", "kind": "LIABILITY",
         "active": True, "currency": "IDR", "description": "BCA"},
        {"id": 1, "name": "BCA", "kind": "ASSET",
         "active": True, "currency": "IDR", "description": "Bank BCA"},
    ])
    assert draft.account_id == 1 and draft.account_name == "BCA"


def test_confirm_missing_alerts_without_resend():
    async def exercise():
        from features.telegram.intake import IntakeDraft
        draft = IntakeDraft(amount=30000, account_hint="GoPay",
                            description="dummy")
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
            "intake_sessions": {111: draft},
        })
        cb, query = _cb_update("intake:confirm")
        await menu._intake_callback(cb, context, 111, "intake:confirm")
        query.answer.assert_awaited_once()
        args, kwargs = query.answer.await_args
        assert kwargs.get("show_alert") is True
        assert "account" in args[0] and "category" in args[0]
        # No edit, no resend: draft message untouched.
        query.message.edit_text.assert_not_awaited()
        query.message.reply_text.assert_not_awaited()
        assert context.bot_data["intake_sessions"][111] is draft
    asyncio.run(exercise())


def test_edit_not_modified_never_resends():
    async def exercise():
        message = SimpleNamespace(
            edit_text=AsyncMock(side_effect=Exception(
                "Bad Request: message is not modified")),
            reply_text=AsyncMock())
        await menu._intake_message(message, "same", None, edit=True)
        message.reply_text.assert_not_awaited()
    asyncio.run(exercise())


def test_subcategory_optional_tanpa_subcat_confirm_writes_root():
    """Picker offers No subcategory; clearing a pick keeps Confirm
    open and the write uses the parent category id."""
    async def exercise():
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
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
        draft.subcategory_id, draft.subcategory_name = 11, "Lunch"
        with patch.object(menu, "get_categories",
                          AsyncMock(return_value=CATEGORIES)):
            title, rows = await menu._intake_picker_rows(
                draft, "subcategory")
        assert "optional" in title
        assert rows[0] == {"id": 0, "name": "— No subcategory —"}
        assert [r["id"] for r in rows[1:]] == [11]
        # Tap No subcategory -> pick cleared, Confirm still open.
        query = SimpleNamespace(
            data="intake:subcategory:0", answer=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()))
        cb_update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"))
        await menu.callback(cb_update, context)
        assert draft.subcategory_id is None
        assert draft.subcategory_name is None
        assert draft.missing() == []
        # Confirm writes once against the parent category (id 9).
        query.data = "intake:confirm"
        create = AsyncMock(return_value={"id": 101})
        with patch.object(menu, "intake_writes_enabled",
                          return_value=True), \
             patch.object(menu, "create_intake_expense", create), \
             patch.object(menu, "get_budget_period_id_for_date",
                          AsyncMock(return_value=7)), \
             patch.object(menu, "get_accounts",
                          AsyncMock(return_value=ACCOUNTS)), \
             patch.object(menu, "get_financial_position",
                          AsyncMock(return_value={"available_balance": 0})):
            await menu.callback(cb_update, context)
        create.assert_awaited_once()
        assert create.await_args.kwargs["item_category_id"] == 9
        assert 111 not in context.bot_data["intake_sessions"]
    asyncio.run(exercise())
