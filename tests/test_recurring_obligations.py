"""Recurring obligations calendar (15 Dec 2026 UI upgrade)."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.services.recurring import (
    RecurringValidationError,
    create_recurring_obligation,
    delete_recurring_obligation,
    occurrence_dates,
    recurring_calendar,
    update_recurring_obligation,
)

START, END, TODAY = date(2026, 11, 25), date(2026, 12, 24), date(2026, 12, 15)


def test_occurrence_dates_payday_window():
    # Due 26th occurs once (26 Nov); due 10th once (10 Dec);
    # due 25th is the period start itself.
    assert occurrence_dates(26, START, END) == [date(2026, 11, 26)]
    assert occurrence_dates(10, START, END) == [date(2026, 12, 10)]
    assert occurrence_dates(25, START, END) == [date(2026, 11, 25)]
    assert occurrence_dates(24, START, END) == [date(2026, 12, 24)]


def test_occurrence_dates_clamps_short_month():
    assert occurrence_dates(31, date(2027, 1, 25), date(2027, 2, 24)) == [
        date(2027, 1, 31)
    ]
    assert occurrence_dates(31, date(2027, 2, 1), date(2027, 2, 28)) == [
        date(2027, 2, 28)
    ]


def test_calendar_remaining_total_and_days(session_factory, ledger):
    create_recurring_obligation(
        name="PLN", amount=500_000, due_day=20, category_id=None,
        session_factory=session_factory)
    create_recurring_obligation(
        name="Internet", amount=350_000, due_day=5, category_id=None,
        session_factory=session_factory)
    create_recurring_obligation(
        name="Pulsa", amount=60_000, due_day=15, category_id=None,
        session_factory=session_factory)
    cal = recurring_calendar(period_start=START, period_end=END,
                             today=TODAY, session_factory=session_factory)
    assert cal["total_period"] == 910_000
    # Internet (5 Dec) is overdue unpaid: still due counts it too.
    assert cal["total_remaining"] == 910_000
    assert cal["remaining_count"] == 3
    assert [i["name"] for i in cal["remaining_items"]] == [
        "Internet", "Pulsa", "PLN"]
    assert len(cal["days"]) == 30
    assert cal["days"][0]["date"] == "2026-11-25"
    assert cal["days"][-1]["date"] == "2026-12-24"
    due = {d["date"]: d["total"] for d in cal["days"] if d["total"]}
    assert due == {"2026-12-05": 350_000, "2026-12-15": 60_000,
                   "2026-12-20": 500_000}
    today_row = next(d for d in cal["days"] if d["is_today"])
    assert today_row["date"] == "2026-12-15"


def test_create_validation_and_delete(session_factory, ledger):
    with pytest.raises(RecurringValidationError):
        create_recurring_obligation(
            name=" ", amount=1, due_day=1, category_id=None,
            session_factory=session_factory)
    with pytest.raises(RecurringValidationError):
        create_recurring_obligation(
            name="X", amount=0, due_day=1, category_id=None,
            session_factory=session_factory)
    with pytest.raises(RecurringValidationError):
        create_recurring_obligation(
            name="X", amount=1, due_day=32, category_id=None,
            session_factory=session_factory)
    with pytest.raises(RecurringValidationError):
        create_recurring_obligation(
            name="X", amount=1, due_day=1, category_id=99999,
            session_factory=session_factory)
    oid = create_recurring_obligation(
        name="XL Satu", amount=300_000, due_day=22, category_id=None,
        session_factory=session_factory)
    delete_recurring_obligation(oid, session_factory=session_factory)
    cal = recurring_calendar(period_start=START, period_end=END,
                             today=TODAY, session_factory=session_factory)
    assert cal["items"] == [] and cal["total_remaining"] == 0
    with pytest.raises(RecurringValidationError):
        delete_recurring_obligation(oid, session_factory=session_factory)


def test_endpoints_require_auth_and_writes(session_factory, ledger,
                                           monkeypatch):
    payload = miniapp.MiniAppRecurringObligation(
        name="PLN", amount=500_000, due_day=20)
    monkeypatch.setattr(miniapp, "_authorize", lambda _d: {"id": 1})
    monkeypatch.delenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED",
                       raising=False)
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_create_recurring_obligation(
            payload, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 403
    monkeypatch.setenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "1")
    created = miniapp.miniapp_create_recurring_obligation(
        payload, x_telegram_init_data="x",
        session_factory=session_factory)
    assert created["id"] > 0
    assert miniapp.miniapp_delete_recurring_obligation(
        created["id"], x_telegram_init_data="x",
        session_factory=session_factory) == {"deleted": True}
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_delete_recurring_obligation(
            created["id"], x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 404


def test_calendar_month_window(session_factory, ledger):
    # Calendar view (default after Alex UAT): 1-31 Dec 2026; a due-5th
    # obligation is past by 15 Dec, due-20th still remaining.
    create_recurring_obligation(
        name="Internet", amount=350_000, due_day=5, category_id=None,
        session_factory=session_factory)
    create_recurring_obligation(
        name="PLN", amount=500_000, due_day=20, category_id=None,
        session_factory=session_factory)
    cal = recurring_calendar(period_start=date(2026, 12, 1),
                             period_end=date(2026, 12, 31),
                             today=TODAY, session_factory=session_factory)
    assert len(cal["days"]) == 31
    assert cal["total_period"] == 850_000
    # Overdue unpaid Internet (5 Dec) still counts as still due.
    assert cal["total_remaining"] == 850_000
    assert [i["name"] for i in cal["remaining_items"]] == [
        "Internet", "PLN"]


def test_calendar_includes_actual_transactions(session_factory, ledger):
    from datetime import date as _date

    from app.models.domain import Transaction, TransactionType

    with session_factory.begin() as db:
        db.add(Transaction(tx_type=TransactionType.INCOME,
                           tx_date=_date(2026, 12, 20),
                           description="Salary"))
        db.add(Transaction(tx_type=TransactionType.INCOME,
                           tx_date=_date(2026, 12, 28),
                           description="Outside window"))
    cal = recurring_calendar(period_start=START, period_end=END,
                             today=TODAY, session_factory=session_factory)
    by_date = {d["date"]: d["transactions"] for d in cal["days"]
               if d["transactions"]}
    assert list(by_date) == ["2026-12-20"]
    assert by_date["2026-12-20"][0]["description"] == "Salary"
    assert by_date["2026-12-20"][0]["tx_type"] == "INCOME"


def test_recurring_calendar_endpoint_month_selection(
        session_factory, ledger, monkeypatch):
    # Alex 15 Dec 2026: selectable calendar months + payday offsets.
    monkeypatch.setattr(miniapp, "_authorize", lambda _d: {"id": 1})
    create_recurring_obligation(
        name="PLN", amount=500_000, due_day=20, category_id=None,
        session_factory=session_factory)
    jan = miniapp.miniapp_recurring_calendar(
        view="calendar", month="2027-01", offset=0,
        x_telegram_init_data="x", session_factory=session_factory)
    assert jan["view"] == "calendar" and jan["month"] == "2027-01"
    assert jan["period_start"] == "2027-01-01"
    assert jan["period_end"] == "2027-01-31"
    assert len(jan["days"]) == 31
    assert jan["total_period"] == 500_000
    assert jan["is_current"] is False
    due = {d["date"]: d["total"] for d in jan["days"] if d["total"]}
    assert due == {"2027-01-20": 500_000}
    # Offset shifts from the given month.
    feb = miniapp.miniapp_recurring_calendar(
        view="calendar", month="2027-01", offset=1,
        x_telegram_init_data="x", session_factory=session_factory)
    assert feb["period_start"] == "2027-02-01"
    assert feb["period_end"] == "2027-02-28"
    # Payday offset moves one 25th-24th cycle ahead of the current one
    # (anchor falls back to 25 with no payday config in the fixture).
    nxt = miniapp.miniapp_recurring_calendar(
        view="payday", month="", offset=1,
        x_telegram_init_data="x", session_factory=session_factory)
    cur = miniapp.miniapp_recurring_calendar(
        view="payday", month="", offset=0,
        x_telegram_init_data="x", session_factory=session_factory)
    assert cur["is_current"] is True and nxt["is_current"] is False
    assert nxt["period_start"] > cur["period_end"]
    # Validation.
    for kwargs in ({"view": "weekly"}, {"view": "calendar",
                    "month": "2027-13"}, {"view": "calendar",
                    "month": "Jan 2027"}, {"view": "calendar",
                    "month": "1999-01"}, {"view": "payday",
                    "month": "2027-01"}, {"view": "calendar",
                    "offset": 25}):
        with pytest.raises(HTTPException) as exc:
            miniapp.miniapp_recurring_calendar(
                x_telegram_init_data="x",
                session_factory=session_factory, **kwargs)
        assert exc.value.status_code == 422


def test_bounded_obligation_only_occurs_on_its_date(
        session_factory, ledger):
    # Alex correction 19 Dec 2026: a bill due 03 Jan 2027 must not
    # project onto 03 Dec 2026 or 03 Feb 2027.
    due = date(2027, 1, 3)
    oid = create_recurring_obligation(
        name="CC BCA — maks bayar 03 Jan 2027", amount=4_185_669,
        due_day=3, category_id=None, start_date=due, end_date=due,
        session_factory=session_factory)
    assert occurrence_dates(
        3, date(2026, 12, 1), date(2026, 12, 31),
        start_date=due, end_date=due) == []
    assert occurrence_dates(
        3, date(2026, 12, 25), date(2027, 1, 24),
        start_date=due, end_date=due) == [due]
    assert occurrence_dates(
        3, date(2027, 2, 1), date(2027, 2, 28),
        start_date=due, end_date=due) == []
    for start, end, expected in (
            (date(2026, 12, 1), date(2026, 12, 31), 0),
            (date(2026, 12, 25), date(2027, 1, 24), 4_185_669),
            (date(2027, 2, 1), date(2027, 2, 28), 0)):
        cal = recurring_calendar(
            period_start=start, period_end=end, today=date(2026, 12, 19),
            session_factory=session_factory)
        assert cal["total_period"] == expected
        item = next(i for i in cal["items"] if i["id"] == oid)
        assert item["start_date"] == "2027-01-03"
        assert item["end_date"] == "2027-01-03"
    # Updating an existing monthly row to bounded keeps its id.
    monthly = create_recurring_obligation(
        name="Monthly", amount=100_000, due_day=3, category_id=None,
        session_factory=session_factory)
    assert update_recurring_obligation(
        monthly, name="Monthly", amount=100_000, due_day=3,
        category_id=None, start_date=due, end_date=due,
        session_factory=session_factory) == monthly
    dec = recurring_calendar(
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
        today=date(2026, 12, 19), session_factory=session_factory)
    assert dec["total_period"] == 0
    with pytest.raises(RecurringValidationError):
        create_recurring_obligation(
            name="Bad bounds", amount=1, due_day=3, category_id=None,
            start_date=date(2027, 1, 4), end_date=due,
            session_factory=session_factory)


def test_unbounded_obligation_still_repeats_monthly(
        session_factory, ledger):
    create_recurring_obligation(
        name="PLN", amount=500_000, due_day=3, category_id=None,
        session_factory=session_factory)
    for start, end in ((date(2026, 12, 1), date(2026, 12, 31)),
                       (date(2027, 1, 1), date(2027, 1, 31)),
                       (date(2027, 2, 1), date(2027, 2, 28))):
        cal = recurring_calendar(
            period_start=start, period_end=end, today=date(2026, 12, 19),
            session_factory=session_factory)
        assert cal["total_period"] == 500_000


def _dec_cal(session_factory, today=date(2026, 12, 19)):
    return recurring_calendar(
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
        today=today, session_factory=session_factory)


def test_global_next_due_cross_month_and_overdue(session_factory, ledger):
    due = date(2027, 1, 3)
    create_recurring_obligation(
        name="Test Card — maks bayar 03 Jan 2027", amount=900,
        due_day=3, category_id=None, start_date=due, end_date=due,
        session_factory=session_factory)
    create_recurring_obligation(
        name="Late bill", amount=100, due_day=10, category_id=None,
        start_date=date(2026, 12, 10), end_date=date(2026, 12, 10),
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    # December window has no CC occurrence, global strip still sees it.
    assert cal["global_next_due"]["date"] == "2027-01-03"
    assert cal["global_next_due"]["account_id"] == ledger["card"]
    assert cal["global_next_due"]["pay_type"] == "LIABILITY_REPAYMENT"
    assert [o["name"] for o in cal["overdue"]] == ["Late bill"]
    assert cal["overdue"][0]["days_late"] == 9


def test_explicit_link_partial_then_paid_advances(session_factory, ledger):
    from app.services.transactions import create_liability_repayment
    due = date(2027, 1, 3)
    oid = create_recurring_obligation(
        name="Card bill", amount=900, due_day=3, category_id=None,
        account_id=ledger["card"], start_date=due, end_date=due,
        session_factory=session_factory)
    create_recurring_obligation(
        name="Next bill", amount=50, due_day=10, category_id=None,
        start_date=date(2027, 1, 10), end_date=date(2027, 1, 10),
        session_factory=session_factory)
    create_liability_repayment(
        tx_date=date(2026, 12, 19), asset_account_id=ledger["bank"],
        liability_account_id=ledger["card"], amount=400,
        recurring_obligation_id=oid, recurring_due_date=due,
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    assert cal["global_next_due"]["payment_status"] == "partial"
    assert cal["global_next_due"]["remaining_amount"] == 500
    create_liability_repayment(
        tx_date=date(2026, 12, 19), asset_account_id=ledger["bank"],
        liability_account_id=ledger["card"], amount=500,
        recurring_obligation_id=oid, recurring_due_date=due,
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    assert cal["global_next_due"]["name"] == "Next bill"


def test_legacy_match_unique_only_ambiguous_unpaid(session_factory, ledger):
    from app.services.transactions import create_expense, ItemInput, PaymentInput
    # Unique category owner: legacy expense settles it.
    create_recurring_obligation(
        name="Food bill", amount=100, due_day=20,
        category_id=ledger["food"], session_factory=session_factory)
    create_expense(
        tx_date=date(2026, 12, 19), budget_period_id=ledger["period"],
        items=[ItemInput(category_id=ledger["food"], amount=100)],
        payments=[PaymentInput(account_id=ledger["bank"], amount=100)],
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    occ = cal["items"][0]["occurrences"][0]
    assert occ["payment_status"] == "paid"
    # Second obligation sharing the category makes legacy ambiguous:
    # a further unlinked expense must not false-Paid either.
    create_recurring_obligation(
        name="Food bill 2", amount=100, due_day=21,
        category_id=ledger["food"], session_factory=session_factory)
    create_expense(
        tx_date=date(2026, 12, 19), budget_period_id=ledger["period"],
        items=[ItemInput(category_id=ledger["food"], amount=100)],
        payments=[PaymentInput(account_id=ledger["bank"], amount=100)],
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    statuses = {i["name"]: i["occurrences"][0]["payment_status"]
                for i in cal["items"]}
    assert statuses == {"Food bill": "unpaid", "Food bill 2": "unpaid"}


def test_paid_early_cheaper_settles_with_savings(session_factory, ledger):
    from app.services.transactions import (
        ItemInput, PaymentInput, create_expense)
    oid = create_recurring_obligation(
        name="Internet", amount=300_000, due_day=5,
        category_id=ledger["food"], start_date=date(2027, 1, 5),
        session_factory=session_factory)
    # Actual cheaper amount paid before the 05 Jan due date,
    # explicitly marked paid in full.
    create_expense(
        tx_date=date(2026, 12, 30), budget_period_id=ledger["period"],
        items=[ItemInput(category_id=ledger["food"], amount=253_690)],
        payments=[PaymentInput(account_id=ledger["bank"],
                               amount=253_690)],
        recurring_obligation_id=oid,
        recurring_due_date=date(2027, 1, 5),
        recurring_settles=True,
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    status = cal["bill_statuses"][0]
    assert status["payment_status"] == "paid"
    assert status["remaining_amount"] == 0
    assert status["actual_paid_amount"] == 253_690
    assert status["savings_amount"] == 46_310
    assert status["paid_date"] == "2026-12-30"
    assert status["paid_early_days"] == 6
    assert status["next_due_date"] == "2027-02-05"
    assert cal["items"][0]["next_due"] == "2027-02-05"


def test_cheaper_without_settles_flag_stays_partial(
        session_factory, ledger):
    from app.services.transactions import (
        ItemInput, PaymentInput, create_expense)
    oid = create_recurring_obligation(
        name="Internet", amount=300_000, due_day=5,
        category_id=ledger["food"], start_date=date(2027, 1, 5),
        session_factory=session_factory)
    create_expense(
        tx_date=date(2026, 12, 30), budget_period_id=ledger["period"],
        items=[ItemInput(category_id=ledger["food"], amount=253_690)],
        payments=[PaymentInput(account_id=ledger["bank"],
                               amount=253_690)],
        recurring_obligation_id=oid,
        recurring_due_date=date(2027, 1, 5),
        session_factory=session_factory)
    cal = _dec_cal(session_factory)
    status = cal["bill_statuses"][0]
    assert status["payment_status"] == "partial"
    assert status["remaining_amount"] == 46_310
    assert status["savings_amount"] == 0
