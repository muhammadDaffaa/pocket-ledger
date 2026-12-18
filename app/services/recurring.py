"""Recurring obligations calendar (15 Dec 2026 UI upgrade).

Occurrences are mapped onto a budget period window (payday cycle
25th-24th for Alex), never the plain calendar month. An obligation
due on day D occurs once per calendar month touched by the window,
clamped to that month's last day (due 31 -> 28/29 Feb).
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.domain import Category, RecurringObligation, Transaction


class RecurringValidationError(ValueError):
    pass


def occurrence_dates(
    due_day: int, start: date, end: date,
    *, start_date: date | None = None, end_date: date | None = None,
) -> list[date]:
    """Due dates for one obligation inside [start, end].

    Optional start_date/end_date bound the obligation's lifetime:
    occurrences outside them never project. Null bounds preserve
    the original monthly-forever behaviour.
    """
    if start_date is not None:
        start = max(start, start_date)
    if end_date is not None:
        end = min(end, end_date)
    out: list[date] = []
    if start > end:
        return out
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        day = min(due_day, monthrange(year, month)[1])
        due = date(year, month, day)
        if start <= due <= end:
            out.append(due)
        month += 1
        if month > 12:
            month = 1
            year += 1
    return out


def _validate_obligation(
    *, name: str, amount: int, due_day: int,
    start_date: date | None, end_date: date | None,
) -> str:
    name = name.strip()
    if not name:
        raise RecurringValidationError("Name is required.")
    if amount <= 0:
        raise RecurringValidationError("Amount must be above 0.")
    if not 1 <= due_day <= 31:
        raise RecurringValidationError("Due day must be between 1 and 31.")
    if start_date is not None and end_date is not None \
            and start_date > end_date:
        raise RecurringValidationError(
            "Start date must be on or before end date.")
    return name


def create_recurring_obligation(
    *, name: str, amount: int, due_day: int,
    category_id: int | None, session_factory: sessionmaker[Session],
    start_date: date | None = None, end_date: date | None = None,
) -> int:
    name = _validate_obligation(
        name=name, amount=amount, due_day=due_day,
        start_date=start_date, end_date=end_date)
    with session_factory.begin() as db:
        if category_id is not None and db.get(Category, category_id) is None:
            raise RecurringValidationError("That category does not exist.")
        row = RecurringObligation(
            name=name, amount=amount, due_day=due_day,
            category_id=category_id,
            start_date=start_date, end_date=end_date,
        )
        db.add(row)
        db.flush()
        return row.id


def update_recurring_obligation(
    obligation_id: int, *, name: str, amount: int, due_day: int,
    category_id: int | None, session_factory: sessionmaker[Session],
    start_date: date | None = None, end_date: date | None = None,
) -> int:
    name = _validate_obligation(
        name=name, amount=amount, due_day=due_day,
        start_date=start_date, end_date=end_date)
    with session_factory.begin() as db:
        row = db.get(RecurringObligation, obligation_id)
        if row is None:
            raise RecurringValidationError("Recurring obligation not found.")
        if category_id is not None and db.get(Category, category_id) is None:
            raise RecurringValidationError("That category does not exist.")
        row.name = name
        row.amount = amount
        row.due_day = due_day
        row.category_id = category_id
        row.start_date = start_date
        row.end_date = end_date
        db.flush()
        return row.id


def delete_recurring_obligation(
    obligation_id: int, *, session_factory: sessionmaker[Session],
) -> None:
    with session_factory.begin() as db:
        row = db.get(RecurringObligation, obligation_id)
        if row is None:
            raise RecurringValidationError("Recurring obligation not found.")
        db.delete(row)


def recurring_calendar(
    *, period_start: date, period_end: date, today: date,
    session_factory: sessionmaker[Session],
) -> dict:
    """Calendar payload for the Mini App card.

    remaining = occurrences from today to period end (what still has
    to go out this period); days lists every period date so the UI
    can render the 25th-24th grid without date math of its own.
    """
    with session_factory() as db:
        rows = db.scalars(
            select(RecurringObligation)
            .where(RecurringObligation.active.is_(True))
            .order_by(RecurringObligation.due_day, RecurringObligation.name)
        ).all()
        categories = {
            c.id: c.name for c in db.scalars(select(Category)).all()
        }
        items = []
        by_date: dict[date, list[dict]] = {}
        total_period = 0
        total_remaining = 0
        for row in rows:
            occurrences = []
            for due in occurrence_dates(
                    row.due_day, period_start, period_end,
                    start_date=row.start_date, end_date=row.end_date):
                status = ("past" if due < today
                          else "today" if due == today else "upcoming")
                occurrences.append(
                    {"date": due.isoformat(), "status": status})
                by_date.setdefault(due, []).append(
                    {"id": row.id, "name": row.name, "amount": row.amount})
                total_period += row.amount
                if due >= today:
                    total_remaining += row.amount
            items.append({
                "id": row.id,
                "name": row.name,
                "amount": row.amount,
                "due_day": row.due_day,
                "start_date": (row.start_date.isoformat()
                               if row.start_date else None),
                "end_date": (row.end_date.isoformat()
                             if row.end_date else None),
                "category_id": row.category_id,
                "category_name": categories.get(row.category_id),
                "occurrences": occurrences,
                "next_due": next(
                    (o["date"] for o in occurrences
                     if o["status"] != "past"), None),
            })
        # Actual transactions per date (Alex UAT 15 Dec 2026: tapping
        # a calendar date shows that date's transactions, distinct
        # from scheduled obligations).
        tx_by_date: dict[date, list[dict]] = {}
        tx_rows = db.scalars(
            select(Transaction)
            .where(Transaction.tx_date >= period_start,
                   Transaction.tx_date <= period_end)
            .order_by(Transaction.tx_date, Transaction.id)
        ).all()
        for tx in tx_rows:
            deltas = [m.balance_delta for m in tx.movements]
            if tx.tx_type.value == "TRANSFER":
                amount = max((abs(d) for d in deltas), default=0)
            else:
                amount = sum(deltas)
            cat_id = tx.items[0].category_id if tx.items else None
            tx_by_date.setdefault(tx.tx_date, []).append({
                "id": tx.id,
                "tx_type": tx.tx_type.value,
                "description": tx.description or tx.counterparty
                or tx.tx_type.value.title(),
                "raw_description": tx.description or "",
                "amount": amount,
                "category_id": cat_id,
                "category_name": categories.get(cat_id),
                "allocation_category_id": tx.allocation_category_id,
                "movements": [
                    {"account_id": m.account_id,
                     "balance_delta": m.balance_delta}
                    for m in tx.movements],
            })
    days = []
    cursor = period_start
    while cursor <= period_end:
        due_items = by_date.get(cursor, [])
        days.append({
            "date": cursor.isoformat(),
            "day": cursor.day,
            "is_today": cursor == today,
            "is_past": cursor < today,
            "total": sum(i["amount"] for i in due_items),
            "items": due_items,
            "transactions": tx_by_date.get(cursor, []),
        })
        cursor += timedelta(days=1)
    remaining_items = [
        {**item, "occurrences": [o for o in item["occurrences"]
                                 if o["status"] != "past"]}
        for item in items
    ]
    remaining_items = [i for i in remaining_items if i["occurrences"]]
    remaining_items.sort(key=lambda i: i["occurrences"][0]["date"])
    return {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "today": today.isoformat(),
        "total_period": total_period,
        "total_remaining": total_remaining,
        "remaining_count": sum(len(i["occurrences"])
                               for i in remaining_items),
        "items": items,
        "remaining_items": remaining_items,
        "days": days,
    }
