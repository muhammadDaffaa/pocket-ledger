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
    # Internet (5 Dec) is past; Pulsa today + PLN 20 Dec remain.
    assert cal["total_remaining"] == 560_000
    assert cal["remaining_count"] == 2
    assert [i["name"] for i in cal["remaining_items"]] == ["Pulsa", "PLN"]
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
