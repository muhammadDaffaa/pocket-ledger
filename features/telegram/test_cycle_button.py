"""Inline cycle button on intake drafts (Alex, 23 Dec 2026)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from features.telegram import menu
from features.telegram.intake import draft_body, draft_keyboard, parse_intake
from features.telegram.formatting import format_idr

PERIODS = [
    {"id": 2, "start_date": "2026-11-25", "end_date": "2026-12-24",
     "label": "25 Nov 2026–24 Dec 2026", "is_current": True},
    {"id": 1, "start_date": "2026-12-25", "end_date": "2027-01-24",
     "label": "25 Dec 2026–24 Jan 2027", "is_current": False},
]


def test_draft_shows_cycle_button_and_auto_default():
    draft = parse_intake("PLINTAKE:\nGaji masuk Rp13.726.774 via BCA")
    labels = [b.text for row in draft_keyboard(draft).inline_keyboard
              for b in row]
    callbacks = [b.callback_data
                 for row in draft_keyboard(draft).inline_keyboard
                 for b in row]
    assert any("Cycle: Auto" in label for label in labels)
    assert "intake:edit_cycle" in callbacks
    assert "Cycle: Auto (ikut tanggal)" in draft_body(
        draft, "TEST", format_idr)


def test_pick_next_cycle_then_confirm_passes_it():
    async def exercise():
        draft = parse_intake("PLINTAKE:\nGaji masuk Rp13.726.774 via BCA")
        draft.direction = "income"
        draft.account_id, draft.account_name = 1, "BCA"
        draft.category_id, draft.category_name = 9, "Salary"
        context = SimpleNamespace(bot_data={
            "allowed_user_ids": {111},
            "ordered_allowed_user_ids": [111],
            "intake_sessions": {111: draft},
        })

        def cb(data):
            query = SimpleNamespace(
                data=data, answer=AsyncMock(),
                message=SimpleNamespace(reply_text=AsyncMock(),
                                        edit_text=AsyncMock()))
            return SimpleNamespace(
                callback_query=query,
                effective_user=SimpleNamespace(id=111),
                effective_chat=SimpleNamespace(type="private")), query

        update, query = cb("intake:edit_cycle")
        with patch.object(menu, "get_budget_periods",
                          AsyncMock(return_value=PERIODS)):
            await menu.callback(update, context)
        markup = query.message.edit_text.await_args.kwargs["reply_markup"]
        labels = [b.text for row in markup.inline_keyboard for b in row]
        assert any("25 Dec 2026–24 Jan 2027" in label for label in labels)

        update, _ = cb("intake:cycle:1")
        with patch.object(menu, "get_budget_periods",
                          AsyncMock(return_value=PERIODS)):
            await menu.callback(update, context)
        assert draft.budget_period_id == 1
        assert draft.budget_period_label == "25 Dec 2026–24 Jan 2027"
        assert "Cycle: 25 Dec 2026–24 Jan 2027" in draft_body(
            draft, "TEST", format_idr)

        create = AsyncMock(return_value={"id": 21})
        update, _ = cb("intake:confirm")
        with patch.object(menu, "intake_writes_enabled",
                          return_value=True), \
             patch.object(menu, "create_intake_income", create), \
             patch.object(menu, "get_accounts", AsyncMock(return_value=[
                 {"id": 1, "name": "BCA", "active": True,
                  "currency": "IDR", "kind": "ASSET",
                  "current_balance": 13_726_774}])), \
             patch.object(menu, "get_financial_position",
                          AsyncMock(return_value={
                              "available_balance": 13_726_774})):
            await menu.callback(update, context)
        create.assert_awaited_once()
        assert create.await_args.kwargs["budget_period_id"] == 1
    asyncio.run(exercise())
