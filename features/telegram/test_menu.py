import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup

from features.telegram import menu as telegram_menu
from features.telegram.menu import (
    callback,
    main_reply_keyboard,
    menu_text,
    settings_reply_keyboard,
)


def _labels(markup):
    return [button.text for row in markup.keyboard for button in row]


def _rows(markup):
    return [[button.text for button in row] for row in markup.keyboard]


def _context(**extra):
    # Ordered allowlist convention: 456 = Alex (owner), 123 = wife.
    bot_data = {
        "allowed_user_ids": {123, 456},
        "ordered_allowed_user_ids": [456, 123],
        "callbacks": {},
    }
    bot_data.update(extra)
    return SimpleNamespace(bot_data=bot_data)


def _send(context, text, user_id=123):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    update = SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(type="private"),
    )
    asyncio.run(menu_text(update, context))
    return message


def _last(message):
    call = message.reply_text.await_args
    return call.args[0], call.kwargs.get("reply_markup")


def test_production_alex_quick_insight_keyboard(monkeypatch) -> None:
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    markup = main_reply_keyboard(456, [456, 123])
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert not isinstance(markup, InlineKeyboardMarkup)
    assert _rows(markup) == [
        ["💰 Check Balance", "📊 Monthly Summary"],
        ["📊 Budget", "📈 Investment"],
        ["🧾 Show Reimburse"],
        ["📨 Gmail Drafts"],
    ]
    wife_labels = _labels(main_reply_keyboard(123, [456, 123]))
    assert "📨 Gmail Drafts" not in wife_labels
    # Journey is wife-visible (Alex, 27 Dec 2026).
    assert "📈 Investment" in wife_labels
    assert "🧺 Claim Reimbursement" in wife_labels
    assert "➕ Add Transaction" not in wife_labels
    assert markup.one_time_keyboard is False
    assert markup.is_persistent is True


def test_refresh_routing_reissues_reply_keyboard(monkeypatch) -> None:
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    context = _context()
    for text in ("🔄 Refresh", "Refresh"):
        body, markup = _last(_send(context, text))
        assert "Menu refreshed" in body
        assert _labels(markup) == _labels(main_reply_keyboard())


def test_readonly_screens_use_reply_keyboard_not_inline(monkeypatch) -> None:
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

    async def fake_history():
        return {"items": [
            {"id": 7, "tx_type": "EXPENSE", "description": "Bakso",
             "items": [{"amount": 15000}]},
        ]}

    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    monkeypatch.setattr(telegram_menu, "get_financial_position", fake_position)
    monkeypatch.setattr(telegram_menu, "get_history", fake_history)
    context = _context()

    body, markup = _last(_send(context, "💰 Check Balance"))
    assert "🟢 Available (liquid): Rp5.000" in body
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert _labels(markup) == _labels(main_reply_keyboard())

    body, markup = _last(_send(context, "🧾 Recent Activity"))
    assert "moved to the Mini App" in body
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert not isinstance(markup, InlineKeyboardMarkup)
    assert _labels(markup) == _labels(main_reply_keyboard())


def test_settings_flattened_into_readonly_keyboard(monkeypatch) -> None:
    async def fake_categories(tx_type):
        return [{"id": 1, "name": f"{tx_type} Cat", "tx_type": tx_type}]

    async def fake_budget():
        return {
            "period": {"start_date": "2026-12-25", "end_date": "2027-01-24",
                       "overall_limit": 1000000},
            "parents": [],
        }

    monkeypatch.setattr(telegram_menu, "get_categories", fake_categories)
    monkeypatch.setattr(telegram_menu, "get_current_budget", fake_budget)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    context = _context()
    expected = _labels(main_reply_keyboard(123, [456, 123]))

    for legacy in ("⚙️ Settings", "Settings", "🏠 Main Menu"):
        body, markup = _last(_send(context, legacy))
        assert "Main Menu" in body
        assert _labels(markup) == expected

    body, markup = _last(_send(context, "🏷️ Categories"))
    assert "moved to the Mini App" in body
    assert _labels(markup) == expected

    body, markup = _last(_send(context, "📊 Budget"))
    assert "📊 Budget" in body
    assert _labels(markup) == expected

    for legacy_write in (
            "➕ Add Transaction", "Add Transaction",
            "➕ Expense Category", "Add Income Category",
            "➕ Allocation Category"):
        body, markup = _last(_send(context, legacy_write))
        assert "read-only" in body
        assert "Mini App" in body
        assert _labels(markup) == expected
    assert context.bot_data.get("wizard_sessions", {}) == {}
    assert context.bot_data.get("settings_pending", {}) == {}


def test_legacy_inline_callback_recovers_without_executing() -> None:
    async def exercise() -> None:
        wizard = telegram_menu.TransactionWizard(type="expense", state="review")
        context = _context(wizard_sessions={123: wizard})
        query = SimpleNamespace(
            id="q-legacy",
            data="wizard:confirm",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="private"),
        )
        await callback(update, context)
        query.answer.assert_awaited_once()
        assert "Inline menu retired" in query.answer.await_args.args[0]
        query.message.reply_text.assert_awaited_once()
        markup = query.message.reply_text.await_args.kwargs["reply_markup"]
        assert isinstance(markup, ReplyKeyboardMarkup)
        assert "💰 Check Balance" in _labels(markup)
        assert query.edit_message_text.await_args.kwargs["reply_markup"] is None
        # Nothing executed: wizard untouched, still awaiting text Confirm.
        assert wizard.confirmed is False
        assert context.bot_data["wizard_sessions"][123] is wizard

    asyncio.run(exercise())


def test_unauthorized_legacy_callback_rejected() -> None:
    async def exercise() -> None:
        query = SimpleNamespace(
            id="q-denied",
            data="menu:accounts",
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=999),
            effective_chat=SimpleNamespace(type="private"),
        )
        await callback(update, _context())
        query.answer.assert_awaited_with("🚫 Access denied.", show_alert=True)
        query.message.reply_text.assert_not_awaited()
        query.edit_message_text.assert_not_awaited()

    asyncio.run(exercise())


def test_legacy_generic_wizard_session_cleared_without_write(monkeypatch) -> None:
    monkeypatch.setattr(telegram_menu, "writes_enabled", lambda: True)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    gate = SimpleNamespace(
        submit_expense=AsyncMock(), submit_income=AsyncMock(),
        submit_transfer=AsyncMock())
    wizard = telegram_menu.TransactionWizard(type="expense", state="review")
    context = _context(
        write_idempotency=gate, wizard_sessions={456: wizard})
    body, markup = _last(_send(context, "✅ Confirm", user_id=456))
    assert "read-only" in body
    assert "Mini App" in body
    assert context.bot_data["wizard_sessions"] == {}
    gate.submit_expense.assert_not_awaited()
    gate.submit_income.assert_not_awaited()
    gate.submit_transfer.assert_not_awaited()
    assert "➕ Add Transaction" not in _labels(markup)


def test_legacy_settings_pending_cleared_without_category_write() -> None:
    context = _context(settings_pending={456: "EXPENSE"})
    body, markup = _last(_send(context, "Kategori Baru", user_id=456))
    assert "read-only" in body
    assert context.bot_data["settings_pending"] == {}
    assert "➕ Expense Category" not in _labels(markup)


def test_alex_cannot_start_or_continue_claim(monkeypatch) -> None:
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    context = _context()
    assert "🧺 Claim Reimbursement" not in _labels(
        main_reply_keyboard(456, [456, 123]))
    body, markup = _last(_send(
        context, "🧺 Claim Reimbursement", user_id=456))
    assert "for Alex's wife" in body
    assert context.bot_data.get("wizard_sessions", {}) == {}
    assert "🧺 Claim Reimbursement" not in _labels(markup)

    stale = telegram_menu.TransactionWizard(
        type="reimbursement_claim", state="claim_amount")
    context = _context(wizard_sessions={456: stale})
    body, _markup = _last(_send(context, "300000", user_id=456))
    assert "for Alex's wife" in body
    assert context.bot_data["wizard_sessions"] == {}


def test_wife_claim_session_preserved_across_inputs(monkeypatch) -> None:
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    context = _context()
    body, _markup = _last(_send(context, "🧺 Claim Reimbursement"))
    assert "Step 1 of 5: Amount" in body
    assert "How much did you pay?" in body
    wizard = context.bot_data["wizard_sessions"][123]
    body, _markup = _last(_send(context, "bukan angka"))
    assert "Enter a positive amount" in body
    assert context.bot_data["wizard_sessions"][123] is wizard


def test_claim_reimburse_reply_button_journey(monkeypatch) -> None:
    async def fake_categories(tx_type):
        assert tx_type == "EXPENSE"
        return [
            {"id": 10, "name": "Food", "parent_category_id": None},
            {"id": 11, "name": "Groceries", "parent_category_id": 10},
        ]

    async def fake_claims(outstanding_only=True):
        return {"claims": [{
            "id": 7, "amount": 300000,
            "purchase_date": (telegram_menu._jakarta_today()
                              .fromordinal(
                                  telegram_menu._jakarta_today()
                                  .toordinal() - 1)).isoformat(),
            "description": "belanja dapur",
        }]}

    monkeypatch.setattr(telegram_menu, "get_categories", fake_categories)
    monkeypatch.setattr(
        telegram_menu, "get_reimbursement_claims", fake_claims)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    gate = SimpleNamespace(submit_reimbursement_claim=AsyncMock(
        return_value={
            "id": 8, "outstanding_total": 600000,
            "outstanding_count": 2, "duplicate_warning": {"claim_ids": [7]},
        }))
    bot = SimpleNamespace(send_message=AsyncMock(
        return_value=SimpleNamespace(message_id=99)))
    context = SimpleNamespace(
        bot=bot,
        bot_data={
            "allowed_user_ids": {123, 456},
            "ordered_allowed_user_ids": [456, 123],
            "callbacks": {},
            "write_idempotency": gate,
        })

    assert "🧺 Claim Reimbursement" in _labels(
        main_reply_keyboard(123, [456, 123]))
    body, markup = _last(_send(context, "🧺 Claim Reimbursement"))
    assert "Step 1 of 5: Amount" in body
    assert "How much did you pay?" in body
    assert _labels(markup) == ["❌ Cancel"]

    body, markup = _last(_send(context, "bukan angka"))
    assert "Enter a positive amount" in body
    body, markup = _last(_send(context, "300rb"))
    assert "Step 2 of 5: What for" in body
    assert "⬅️ Back" in _labels(markup)

    body, markup = _last(_send(context, "⬅️ Back"))
    assert "Step 1 of 5: Amount" in body
    assert "How much did you pay?" in body
    _send(context, "Rp300.000")
    body, markup = _last(_send(context, "belanja dapur"))
    assert "Step 3 of 5: Purchase date" in body
    assert "When was the purchase?" in body
    assert "📅 Today" in _labels(markup)
    assert "📅 Yesterday" in _labels(markup)

    # Future and garbage dates are rejected, session survives.
    body, markup = _last(_send(context, "01-01-2099"))
    assert "cannot be in the future" in body
    body, markup = _last(_send(context, "kemarin sore"))
    assert "Date not readable" in body

    # Backdated typed date (yesterday) is accepted.
    from datetime import timedelta
    yesterday = telegram_menu._jakarta_today() - timedelta(days=1)
    body, markup = _last(_send(
        context, yesterday.strftime("%d-%m-%Y")))
    assert "Step 4 of 5: Category" in body
    assert "Choose a category" in body
    assert "Food › Groceries" in _labels(markup)

    body, markup = _last(_send(context, "Food › Groceries"))
    assert "Review Reimbursement Claim" in body
    assert "Amount: Rp300.000" in body
    assert "What for: belanja dapur" in body
    assert f"Purchase date: {yesterday.isoformat()}" in body
    assert "similar claim already exists" in body
    assert "your balance is not tracked" in body
    assert "Step 5 of 5: Check and Confirm" in body
    assert "Status: not recorded yet" in body
    assert "✅ Confirm" in _labels(markup)

    body, markup = _last(_send(context, "✅ Confirm"))
    assert "Reimbursement claim recorded" in body
    assert f"Purchase date: {yesterday.isoformat()}" in body
    assert "Total outstanding: Rp600.000 (2 claims)" in body
    assert "Notification sent" in body
    assert _labels(markup) == _labels(
        main_reply_keyboard(123, [456, 123]))
    gate.submit_reimbursement_claim.assert_awaited_once()
    kwargs = gate.submit_reimbursement_claim.await_args.kwargs
    assert kwargs["amount"] == 300000
    assert kwargs["category_id"] == 11
    assert kwargs["description"] == "belanja dapur"
    assert kwargs["actor_telegram_id"] == 123
    assert kwargs["purchase_date"] == yesterday.isoformat()
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["chat_id"] == 456
    assert yesterday.isoformat() in bot.send_message.await_args.kwargs["text"]
    assert context.bot_data["wizard_sessions"] == {}


def test_claim_button_hidden_and_disabled_without_flag(monkeypatch) -> None:
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: False)
    assert "🧺 Claim Reimbursement" not in _labels(
        main_reply_keyboard(123, [456, 123]))
    body, markup = _last(_send(_context(), "🧺 Claim Reimbursement"))
    assert "not enabled" in body
    assert _labels(markup) == _labels(
        main_reply_keyboard(123, [456, 123]))


def test_production_wife_claim_and_show_layout(monkeypatch) -> None:
    monkeypatch.setattr(telegram_menu, "full_feature_enabled", lambda: False)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    assert _rows(main_reply_keyboard(123, [456, 123])) == [
        ["🧺 Claim Reimbursement", "🧾 Show Reimburse"],
        ["💰 Check Balance", "📊 Monthly Summary"],
        ["📈 Investment"],
    ]


def test_dev_test_full_feature_layout_and_settings(monkeypatch) -> None:
    monkeypatch.setattr(telegram_menu, "full_feature_enabled", lambda: True)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    for user_id in (456, 123):
        assert _rows(main_reply_keyboard(user_id, [456, 123])) == [
            ["➕ Add Transaction", "💰 Check Balance"],
            ["📊 Monthly Summary", "🧾 Recent Activity"],
            ["🏦 Accounts", "📊 Budget"],
            ["🏷️ Categories", "⚙️ Settings"],
            ["📈 Investment", "🧺 Claim Reimbursement",
             "🧾 Show Reimburse"],
            ["📨 Gmail Drafts", "🔄 Refresh"],
        ]
    assert _labels(settings_reply_keyboard(456, [456, 123])) == [
        "🏷️ Categories", "📊 Budget", "➕ Expense Category",
        "➕ Income Category", "➕ Allocation Category",
        "🏠 Main Menu", "🔄 Refresh",
    ]


def test_show_reimburse_reads_claims(monkeypatch) -> None:
    async def fake_claims(outstanding_only=True):
        assert outstanding_only is False
        return {
            "outstanding_total": 100000, "outstanding_count": 1,
            "claims": [{
                "id": 3, "amount": 300000, "outstanding_amount": 100000,
                "status_label": "Dibayar sebagian",
                "description": "belanja dapur", "category_name": "Groceries",
                "purchase_date": "2026-12-19",
            }],
        }
    monkeypatch.setattr(telegram_menu, "full_feature_enabled", lambda: False)
    monkeypatch.setattr(
        telegram_menu, "get_reimbursement_claims", fake_claims)
    body, markup = _last(_send(_context(), "🧾 Show Reimburse", user_id=456))
    assert "Outstanding: Rp100.000 (1 claims)" in body
    assert "Claim: #3" in body
    assert "Status: Dibayar sebagian" in body
    assert "Amount: Rp300.000" in body
    assert "Remaining: Rp100.000" in body
    assert "🧾 Show Reimburse" in _labels(markup)


def test_dev_test_add_transaction_category_and_alex_claim(monkeypatch) -> None:
    monkeypatch.setattr(telegram_menu, "full_feature_enabled", lambda: True)
    monkeypatch.setattr(
        telegram_menu, "reimbursement_writes_enabled", lambda: True)
    created = AsyncMock(return_value={"id": 99, "name": "Dummy Cat"})
    monkeypatch.setattr(telegram_menu, "create_category", created)
    context = _context()
    body, markup = _last(_send(context, "➕ Add Transaction", user_id=456))
    assert "Choose a type" in body
    assert context.bot_data["wizard_sessions"][456].state == "type"
    context.bot_data["wizard_sessions"].clear()
    body, markup = _last(_send(context, "⚙️ Settings", user_id=456))
    assert "➕ Expense Category" in _labels(markup)
    body, markup = _last(_send(context, "➕ Expense Category", user_id=456))
    assert "Type the new category name" in body
    body, markup = _last(_send(context, "Dummy Cat", user_id=456))
    assert "Category created" in body
    created.assert_awaited_once_with(name="Dummy Cat", tx_type="EXPENSE")
    body, markup = _last(_send(
        context, "🧺 Claim Reimbursement", user_id=456))
    assert "Step 1 of 5: Amount" in body
    assert "How much did you pay?" in body


def _investment_position():
    return {
        "available_balance": 1416852,
        "asset_accounts": [
            {"name": "BCA", "subtype": "SAVINGS", "balance_as_of": 39724,
             "active": True, "reserved": False, "currency": "IDR"},
            {"name": "RDN", "subtype": "SAVINGS", "balance_as_of": 333148,
             "active": True, "reserved": False, "currency": "IDR"},
            {"name": "Saving RDPU", "subtype": "SAVINGS_FUND",
             "balance_as_of": -23136, "active": True, "reserved": True,
             "currency": "IDR"},
            {"name": "Saving IDX", "subtype": "SAVINGS_FUND",
             "balance_as_of": 3918308, "active": True, "reserved": True,
             "currency": "IDR"},
            {"name": "Saving US", "subtype": "SAVINGS_FUND",
             "balance_as_of": 4999, "active": True, "reserved": True,
             "currency": "USD"},
        ],
        "liability_accounts": [],
        "foreign_assets": {"USD": 4999},
    }


def _investment_summary():
    return {
        "year": 2026, "received_ytd_idr": 50000, "received_count": 2,
        "expected_total_idr": 25000,
        "journey": {"total_received_idr": 120000, "received_count": 5},
        "next_dividend": {
            "ticker": "POWR", "amount_idr": 25000,
            "cum_date": "2027-01-06", "pay_date": "2027-01-20",
            "overdue": False},
        "holdings": {"count": 3, "groups": [
            {"currency": "IDR", "snapshot_date": "2026-12-23",
             "priced_cost_basis": 1000000, "priced_market_value": 800000,
             "growth": -200000, "total_return": None,
             "missing_price_count": 1,
             "items": [
                 {"ticker": "CDIA", "quantity": 3500, "avg_cost": 285.71,
                  "cost_basis": 1000000, "market_value": 800000,
                  "growth": -200000, "growth_percent": -20.0,
                  "dividend_received": None, "total_return": None},
                 {"ticker": "BEEF", "quantity": 21, "avg_cost": 142.98,
                  "cost_basis": 3002.58, "market_value": None,
                  "growth": None, "growth_percent": None,
                  "dividend_received": None, "total_return": None},
             ]},
            {"currency": "USD", "snapshot_date": "2026-12-23",
             "priced_cost_basis": 49.99, "priced_market_value": 51.09,
             "growth": 1.10, "total_return": 1.99,
             "missing_price_count": 0,
             "items": [
                 {"ticker": "AMDY", "quantity": 1.415, "avg_cost": 35.22,
                  "cost_basis": 49.99, "market_value": 51.09,
                  "growth": 1.10, "growth_percent": 2.2,
                  "dividend_received": 0.89, "total_return": 1.99},
             ]},
        ]},
    }


def test_investment_body_separates_and_labels_missing() -> None:
    body = telegram_menu._investment_body(
        _investment_summary(), _investment_position())
    assert "📈 Investment" in body
    assert "Not counted in Available" in body
    assert "broker-reported IDR" in body
    # Investment accounts shown; liquid accounts are not investment.
    assert "Saving IDX: Rp3.918.308" in body
    assert "Saving US: $49.99" in body
    assert "BCA:" not in body and "RDN:" not in body
    # Negative RDPU flagged, never presented as spendable.
    assert "Saving RDPU: -Rp23.136" in body
    assert "⚠️ negative balance" in body
    # Holdings: snapshot dated, MISSING honest, USD native dollars.
    assert "price snapshot: 23 Dec 2026" in body
    assert "CDIA: 3.500 sh" in body
    assert "P/L -Rp200.000 (-20.00%)" in body
    assert "BEEF:" in body and "price MISSING" in body
    assert "AMDY:" in body and "value $51.09" in body
    assert "dividends received: $0.89" in body
    # Received vs expected separate, never summed.
    assert "Received 2026 YTD: Rp50.000 (2 payments)" in body
    assert "Received all-time: Rp120.000 (5 payments)" in body
    assert "Next expected (separate, not received): POWR Rp25.000" in body
    assert "Expected total (separate, never added to received): Rp25.000" in body
    assert "Rp75.000" not in body


def test_investment_body_missing_summary_is_honest() -> None:
    body = telegram_menu._investment_body(None, _investment_position())
    assert "Saving IDX: Rp3.918.308" in body
    assert "Holdings & dividends: MISSING" in body


def test_investment_button_handler_wife_visible(monkeypatch) -> None:
    async def fake_summary():
        return _investment_summary()

    async def fake_position():
        return _investment_position()

    monkeypatch.setattr(
        telegram_menu, "get_investment_summary", fake_summary)
    monkeypatch.setattr(
        telegram_menu, "get_financial_position", fake_position)
    # Wife (123) may open Investment; it is read-only.
    body, markup = _last(_send(_context(), "📈 Investment", user_id=123))
    assert "📈 Investment" in body
    assert "📈 Investment" in _labels(markup)


def test_balance_body_investment_not_in_available_no_fx() -> None:
    position = _investment_position()
    position.update({
        "tracked_assets": 5311896, "tracked_liabilities": 0,
        "tracked_net_worth": 5311896,
        "fx_estimate": {"usd_cents": 4999, "estimated_usd_idr": 900000,
                        "estimated_total_assets": 6211896,
                        "estimated_net_worth": 6211896,
                        "rate": 18000, "rate_date": "2026-12-29",
                        "source": "test", "stale": False},
    })
    body = telegram_menu._balance_body(position)
    assert "🟢 Available (liquid): Rp1.416.852" in body
    assert "📈 Investment (not available)" in body
    assert "Saving RDPU: -Rp23.136" in body
    assert "⚠️ negative balance" in body
    assert "Saving US: $49.99" in body
    assert "USD assets: $49.99 (separate, not converted, not available)" in body
    # No FX estimate pollutes Balance anymore.
    assert "est." not in body and "USD/IDR" not in body
    assert "Rp900.000" not in body


def test_balance_and_investment_show_broker_idr_not_dollar() -> None:
    # Alex, 30 Dec 2026: Ajaib shows AMDY Rp327.023; reply buttons
    # must show that IDR figure, not $17.70, and RDN stays Rp0.
    position = _investment_position()
    for row in position["asset_accounts"]:
        if row["name"] == "RDN":
            row["balance_as_of"] = 0
        if row["name"] == "Saving US":
            row["balance_as_of"] = 1770
            row["display_idr_value"] = 327023
            row["display_idr_date"] = "2026-12-30"
    body = telegram_menu._balance_body(position)
    assert "RDN: Rp0" in body
    assert "Saving US: Rp327.023" in body
    assert "$17.70" not in body and "USD assets" not in body

    summary = _investment_summary()
    usd = summary["holdings"]["groups"][1]
    usd["market_value_idr"] = 327023
    usd["items"][0].update({
        "market_value_idr": 327023, "cost_basis_idr": 327226,
        "growth_idr": -203})
    body = telegram_menu._investment_body(summary, position)
    assert "Saving US: Rp327.023" in body
    assert "AMDY:" in body and "value Rp327.023" in body
    assert "P/L -Rp203" in body
