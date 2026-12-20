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
    bot_data = {"allowed_user_ids": {123}, "callbacks": {}}
    bot_data.update(extra)
    return SimpleNamespace(bot_data=bot_data)


def _send(context, text):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    update = SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(type="private"),
    )
    asyncio.run(menu_text(update, context))
    return message


def _last(message):
    call = message.reply_text.await_args
    return call.args[0], call.kwargs.get("reply_markup")


def test_main_reply_keyboard_layout_incl_refresh_and_accounts() -> None:
    markup = main_reply_keyboard()
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert not isinstance(markup, InlineKeyboardMarkup)
    assert _rows(markup) == [
        ["➕ Add Transaction", "💰 Check Balance"],
        ["📊 Monthly Summary", "🧾 Recent Activity"],
        ["🏦 Accounts", "⚙️ Settings"],
        ["🔄 Refresh"],
    ]
    assert markup.one_time_keyboard is False
    assert markup.is_persistent is True


def test_refresh_routing_reissues_reply_keyboard() -> None:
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

    monkeypatch.setattr(telegram_menu, "get_financial_position", fake_position)
    monkeypatch.setattr(telegram_menu, "get_history", fake_history)
    context = _context()

    body, markup = _last(_send(context, "💰 Check Balance"))
    assert "🟢 Available · Rp5.000" in body
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert _labels(markup) == _labels(main_reply_keyboard())

    body, markup = _last(_send(context, "🧾 Recent Activity"))
    assert "#7 Bakso" in body
    assert isinstance(markup, ReplyKeyboardMarkup)
    assert not isinstance(markup, InlineKeyboardMarkup)
    assert _labels(markup) == _labels(main_reply_keyboard())


def test_settings_submenu_routing(monkeypatch) -> None:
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
    monkeypatch.setattr(telegram_menu, "writes_enabled", lambda: False)
    context = _context()

    body, markup = _last(_send(context, "⚙️ Settings"))
    assert "⚙️ Settings" in body
    assert _rows(markup) == _rows(settings_reply_keyboard())
    assert "🏠 Main Menu" in _labels(markup)

    body, markup = _last(_send(context, "🏷️ Categories"))
    assert "EXPENSE Cat" in body and "ALLOCATION Cat" in body
    assert _labels(markup) == _labels(settings_reply_keyboard())

    body, markup = _last(_send(context, "📊 Budget"))
    assert "📊 Budget" in body
    assert _labels(markup) == _labels(settings_reply_keyboard())

    body, markup = _last(_send(context, "➕ Expense Category"))
    assert "writes disabled" in body
    assert _labels(markup) == _labels(settings_reply_keyboard())

    body, markup = _last(_send(context, "🏠 Main Menu"))
    assert "Main Menu" in body
    assert _labels(markup) == _labels(main_reply_keyboard())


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
        assert "🔄 Refresh" in _labels(markup)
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


def test_wizard_expense_text_journey_with_duplicate_names(monkeypatch) -> None:
    async def fake_accounts():
        return [{"id": 1, "name": "Cash"}, {"id": 2, "name": "Cash"}]

    async def fake_categories(tx_type):
        assert tx_type == "EXPENSE"
        return [{"id": 10, "name": "Food"}]

    async def fake_period():
        return 42

    monkeypatch.setattr(telegram_menu, "get_accounts", fake_accounts)
    monkeypatch.setattr(telegram_menu, "get_categories", fake_categories)
    monkeypatch.setattr(
        telegram_menu, "get_current_budget_period_id", fake_period)
    monkeypatch.setattr(telegram_menu, "writes_enabled", lambda: True)
    gate = SimpleNamespace(submit_expense=AsyncMock(return_value={"id": 99}))
    context = _context(write_idempotency=gate)

    body, markup = _last(_send(context, "➕ Add Transaction"))
    assert "Choose transaction type" in body
    assert "💸 Expense" in _labels(markup)
    assert isinstance(markup, ReplyKeyboardMarkup)

    body, markup = _last(_send(context, "💸 Expense"))
    assert "Enter a positive whole-Rupiah amount" in body
    assert _labels(markup) == ["❌ Cancel"]

    body, markup = _last(_send(context, "50.000"))
    assert "Choose an account" in body
    # Duplicate account names are disambiguated by id.
    assert "Cash #1" in _labels(markup)
    assert "Cash #2" in _labels(markup)

    body, markup = _last(_send(context, "Cash #2"))
    assert "Choose a category" in body
    assert "Food" in _labels(markup)

    body, markup = _last(_send(context, "Food"))
    assert "description" in body
    assert "⏭️ Skip" in _labels(markup)

    body, markup = _last(_send(context, "⏭️ Skip"))
    assert "Review Transaction" in body
    assert "Account: Cash" in body
    assert "Category: Food" in body
    assert "✅ Confirm" in _labels(markup)

    body, markup = _last(_send(context, "✅ Confirm"))
    assert "Transaction submitted" in body
    assert _labels(markup) == _labels(main_reply_keyboard())
    gate.submit_expense.assert_awaited_once()
    kwargs = gate.submit_expense.await_args.kwargs
    assert kwargs["payment_account_id"] == 2
    assert kwargs["item_category_id"] == 10
    assert kwargs["item_amount"] == 50000
    assert kwargs["budget_period_id"] == 42
    assert context.bot_data["wizard_sessions"] == {}


def test_wizard_transfer_allocation_journey(monkeypatch) -> None:
    async def fake_accounts():
        return [{"id": 1, "name": "BCA"}, {"id": 3, "name": "Calm Fund"}]

    async def fake_categories(tx_type):
        assert tx_type == "ALLOCATION"
        return [
            {"id": 20, "name": "Debt Car", "suggested_accounts": []},
            {"id": 21, "name": "Saving",
             "suggested_accounts": [{"id": 3}]},
        ]

    monkeypatch.setattr(telegram_menu, "get_accounts", fake_accounts)
    monkeypatch.setattr(telegram_menu, "get_categories", fake_categories)
    monkeypatch.setattr(telegram_menu, "writes_enabled", lambda: True)
    gate = SimpleNamespace(submit_transfer=AsyncMock(return_value={"id": 100}))
    context = _context(write_idempotency=gate)

    _send(context, "➕ Add Transaction")
    _send(context, "🔁 Transfer")
    body, markup = _last(_send(context, "1000000"))
    assert "source account" in body

    # Invalid choice re-prompts with the same keyboard, no state change.
    body, markup = _last(_send(context, "Nope"))
    assert "choose an account" in body.lower()
    assert "BCA" in _labels(markup) and "Calm Fund" in _labels(markup)

    body, markup = _last(_send(context, "BCA"))
    assert "destination" in body
    assert "Calm Fund" in _labels(markup)
    assert "BCA" not in _labels(markup)

    body, markup = _last(_send(context, "Calm Fund"))
    assert "Allocation" in body
    labels = _labels(markup)
    assert "— none —" in labels
    assert "⭐ Saving" in labels
    assert labels.index("⭐ Saving") < labels.index("🟣 Debt Car")

    _send(context, "⭐ Saving")
    body, markup = _last(_send(context, "monthly saving"))
    assert "Review Transaction" in body
    assert "Allocation: Saving" in body
    assert "Destination: Calm Fund" in body

    body, markup = _last(_send(context, "✅ Confirm"))
    assert "Transaction submitted" in body
    gate.submit_transfer.assert_awaited_once()
    kwargs = gate.submit_transfer.await_args.kwargs
    assert kwargs["source_account_id"] == 1
    assert kwargs["destination_account_id"] == 3
    assert kwargs["allocation_category_id"] == 21
    assert kwargs["description"] == "monthly saving"
    assert context.bot_data["wizard_sessions"] == {}


def test_wizard_cancel_at_any_step_returns_main_keyboard(monkeypatch) -> None:
    async def fake_accounts():
        return [{"id": 1, "name": "BCA"}, {"id": 3, "name": "Calm Fund"}]

    monkeypatch.setattr(telegram_menu, "get_accounts", fake_accounts)
    context = _context()

    _send(context, "➕ Add Transaction")
    body, markup = _last(_send(context, "❌ Cancel"))
    assert "cancelled" in body.lower()
    assert _labels(markup) == _labels(main_reply_keyboard())
    assert context.bot_data["wizard_sessions"] == {}

    _send(context, "➕ Add Transaction")
    _send(context, "🔁 Transfer")
    _send(context, "500000")
    _send(context, "BCA")
    body, markup = _last(_send(context, "❌ Cancel"))
    assert "cancelled" in body.lower()
    assert _labels(markup) == _labels(main_reply_keyboard())
    assert context.bot_data["wizard_sessions"] == {}


def test_wizard_confirm_disabled_when_writes_off(monkeypatch) -> None:
    async def fake_accounts():
        return [{"id": 1, "name": "Cash"}]

    async def fake_categories(tx_type):
        return [{"id": 10, "name": "Food"}]

    monkeypatch.setattr(telegram_menu, "get_accounts", fake_accounts)
    monkeypatch.setattr(telegram_menu, "get_categories", fake_categories)
    monkeypatch.setattr(telegram_menu, "writes_enabled", lambda: False)
    gate = SimpleNamespace(submit_expense=AsyncMock())
    context = _context(write_idempotency=gate)

    _send(context, "➕ Add Transaction")
    _send(context, "💸 Expense")
    _send(context, "10000")
    _send(context, "Cash")
    _send(context, "Food")
    body, markup = _last(_send(context, "⏭️ Skip"))
    assert "🔒 Confirm (disabled)" in _labels(markup)

    body, markup = _last(_send(context, "🔒 Confirm (disabled)"))
    assert "preview-only" in body
    gate.submit_expense.assert_not_awaited()
    # Wizard survives so Edit/Cancel still work.
    assert 123 in context.bot_data["wizard_sessions"]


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
            "callbacks": {},
            "write_idempotency": gate,
        })

    assert "🧺 Claim Reimburse Istri" in _labels(main_reply_keyboard())
    body, markup = _last(_send(context, "🧺 Claim Reimburse Istri"))
    assert "Berapa nominalnya" in body
    assert _labels(markup) == ["❌ Cancel"]

    body, markup = _last(_send(context, "bukan angka"))
    assert "Masukkan nominal positif" in body
    body, markup = _last(_send(context, "300rb"))
    assert "Untuk apa" in body
    assert "⬅️ Back" in _labels(markup)

    body, markup = _last(_send(context, "⬅️ Back"))
    assert "Berapa nominalnya" in body
    _send(context, "Rp300.000")
    body, markup = _last(_send(context, "belanja dapur"))
    assert "Tanggal transaksinya kapan" in body
    assert "📅 Hari ini" in _labels(markup)
    assert "📅 Kemarin" in _labels(markup)

    # Future and garbage dates are rejected, session survives.
    body, markup = _last(_send(context, "01-01-2099"))
    assert "tidak boleh di masa depan" in body
    body, markup = _last(_send(context, "kemarin sore"))
    assert "Tanggal belum kebaca" in body

    # Backdated typed date (yesterday) is accepted.
    from datetime import timedelta
    yesterday = telegram_menu._jakarta_today() - timedelta(days=1)
    body, markup = _last(_send(
        context, yesterday.strftime("%d-%m-%Y")))
    assert "Pilih kategori" in body
    assert "Food › Groceries" in _labels(markup)

    body, markup = _last(_send(context, "Food › Groceries"))
    assert "Review Claim Reimburse Istri" in body
    assert "Nominal: Rp300.000" in body
    assert "Untuk apa: belanja dapur" in body
    assert f"Tanggal transaksi: {yesterday.isoformat()}" in body
    assert "Klaim mirip sudah ada" in body
    assert "Saldo istri tidak dilacak" in body
    assert "✅ Confirm" in _labels(markup)

    body, markup = _last(_send(context, "✅ Confirm"))
    assert "Klaim reimburse istri tercatat" in body
    assert f"Tanggal transaksi: {yesterday.isoformat()}" in body
    assert "Total belum dibayar: Rp600.000 (2 klaim)" in body
    assert "Notifikasi terkirim" in body
    assert _labels(markup) == _labels(main_reply_keyboard())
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
    assert "🧺 Claim Reimburse Istri" not in _labels(main_reply_keyboard())
    body, markup = _last(_send(_context(), "🧺 Claim Reimburse Istri"))
    assert "belum diaktifkan" in body
    assert _labels(markup) == _labels(main_reply_keyboard())
