"""Recurring obligations calendar + Due safety (19 Dec 2026).

Occurrences map onto a budget-period window for the calendar grid,
but Due safety is global: the nearest unpaid occurrence (60-day
horizon) and unpaid overdue occurrences (60-day lookback) are
computed across windows, so a bill due 03 Jan is visible from the
December view.

Paid matching, in order:
1. Explicit link: tap-to-pay stores recurring_obligation_id +
   recurring_due_date on the transaction. Linked payments always
   count toward that occurrence; partials sum.
2. Strict legacy match for unlinked payments: only when exactly
   one active obligation maps to the payment destination (liability
   account for Repay/transfer-to-liability, expense category for
   Expense), the payment date is within 31 days of the due date,
   and payments are allocated chronologically to the earliest
   unsettled occurrence without reusing a transaction. Anything
   ambiguous stays Unpaid — never a false Paid.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.domain import (
    Account,
    AccountKind,
    Category,
    RecurringObligation,
    Transaction,
    TransactionType,
)

HORIZON_DAYS = 60
LEGACY_WINDOW_DAYS = 31


class RecurringValidationError(ValueError):
    pass


def occurrence_dates(
    due_day: int, start: date, end: date,
    *, start_date: date | None = None, end_date: date | None = None,
) -> list[date]:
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


def _validate_refs(db, category_id, account_id) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise RecurringValidationError("That category does not exist.")
    if account_id is not None:
        account = db.get(Account, account_id)
        if account is None or account.kind is not AccountKind.LIABILITY:
            raise RecurringValidationError(
                "Pay-to account must be a liability account.")


def create_recurring_obligation(
    *, name: str, amount: int, due_day: int,
    category_id: int | None, session_factory: sessionmaker[Session],
    start_date: date | None = None, end_date: date | None = None,
    account_id: int | None = None,
) -> int:
    name = _validate_obligation(
        name=name, amount=amount, due_day=due_day,
        start_date=start_date, end_date=end_date)
    with session_factory.begin() as db:
        _validate_refs(db, category_id, account_id)
        row = RecurringObligation(
            name=name, amount=amount, due_day=due_day,
            category_id=category_id, account_id=account_id,
            start_date=start_date, end_date=end_date,
        )
        db.add(row)
        db.flush()
        return row.id


def update_recurring_obligation(
    obligation_id: int, *, name: str, amount: int, due_day: int,
    category_id: int | None, session_factory: sessionmaker[Session],
    start_date: date | None = None, end_date: date | None = None,
    account_id: int | None = None,
) -> int:
    name = _validate_obligation(
        name=name, amount=amount, due_day=due_day,
        start_date=start_date, end_date=end_date)
    with session_factory.begin() as db:
        row = db.get(RecurringObligation, obligation_id)
        if row is None:
            raise RecurringValidationError("Recurring obligation not found.")
        _validate_refs(db, category_id, account_id)
        row.name = name
        row.amount = amount
        row.due_day = due_day
        row.category_id = category_id
        row.account_id = account_id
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


def resolve_pay_account(row: RecurringObligation,
                        accounts: list[Account]) -> Account | None:
    """Liability this obligation pays: explicit account_id, else a
    unique liability whose name appears in the obligation name
    (e.g. legacy 'CC BCA — maks bayar…' -> account 'CC BCA')."""
    liabilities = [a for a in accounts
                   if a.kind is AccountKind.LIABILITY and a.active]
    if row.account_id is not None:
        return next((a for a in liabilities if a.id == row.account_id),
                    None)
    named = [a for a in liabilities
             if a.name and a.name.lower() in row.name.lower()]
    return named[0] if len(named) == 1 else None


def _payment_amount(tx: Transaction, accounts_by_id: dict) -> int:
    """Positive amount paid by one transaction."""
    if tx.tx_type is TransactionType.EXPENSE:
        return sum(item.amount for item in tx.items)
    # Repay is stored as TRANSFER asset -> liability; both movements
    # are negative SOURCE rows, so count only the liability leg.
    return sum(-m.balance_delta for m in tx.movements
               if m.balance_delta < 0
               and accounts_by_id.get(m.account_id) is not None
               and accounts_by_id[m.account_id].kind
               is AccountKind.LIABILITY)


def _is_repay(tx: Transaction, accounts_by_id: dict) -> int | None:
    """Liability account id if tx is a repayment, else None."""
    if tx.tx_type is not TransactionType.TRANSFER:
        return None
    for m in tx.movements:
        account = accounts_by_id.get(m.account_id)
        if account is not None \
                and account.kind is AccountKind.LIABILITY \
                and m.balance_delta < 0:
            return account.id
    return None


def recurring_calendar(
    *, period_start: date, period_end: date, today: date,
    session_factory: sessionmaker[Session],
) -> dict:
    global_start = today - timedelta(days=HORIZON_DAYS)
    global_end = today + timedelta(days=HORIZON_DAYS)
    range_start = min(period_start, global_start)
    range_end = max(period_end, global_end)
    with session_factory() as db:
        rows = db.scalars(
            select(RecurringObligation)
            .where(RecurringObligation.active.is_(True))
            .order_by(RecurringObligation.due_day, RecurringObligation.name)
        ).all()
        categories = {c.id: c.name
                      for c in db.scalars(select(Category)).all()}
        accounts = db.scalars(select(Account)).all()
        accounts_by_id = {a.id: a for a in accounts}
        pay_account = {row.id: resolve_pay_account(row, accounts)
                       for row in rows}

        # Every occurrence we may need to judge: window + global.
        occ: dict[tuple[int, date], dict] = {}
        for row in rows:
            for due in occurrence_dates(
                    row.due_day, range_start, range_end,
                    start_date=row.start_date, end_date=row.end_date):
                occ[(row.id, due)] = {
                    "obligation_id": row.id, "name": row.name,
                    "amount": row.amount, "date": due,
                    "paid_amount": 0,
                    "settles": False,
                    "paid_dates": [],
                    "category_id": row.category_id,
                    "account_id": (pay_account[row.id].id
                                   if pay_account[row.id] else None),
                }

        txs = db.scalars(
            select(Transaction)
            .where(Transaction.tx_date >= range_start
                   - timedelta(days=LEGACY_WINDOW_DAYS),
                   Transaction.tx_date <= range_end
                   + timedelta(days=LEGACY_WINDOW_DAYS))
            .order_by(Transaction.tx_date, Transaction.id)
        ).all()

        # 1) Explicit links always count.
        linked_ids = set()
        for tx in txs:
            if tx.recurring_obligation_id is None:
                continue
            linked_ids.add(tx.id)
            key = (tx.recurring_obligation_id, tx.recurring_due_date)
            if key in occ:
                occ[key]["paid_amount"] += _payment_amount(tx, accounts_by_id)
                occ[key]["paid_dates"].append(tx.tx_date)
                if getattr(tx, "recurring_settles", False):
                    occ[key]["settles"] = True

        # 2) Strict legacy match. A destination/category shared by
        # more than one active obligation is ambiguous: no match.
        by_account: dict[int, list[int]] = {}
        by_category: dict[int, list[int]] = {}
        for row in rows:
            account = pay_account[row.id]
            if account is not None:
                by_account.setdefault(account.id, []).append(row.id)
            elif row.category_id is not None:
                by_category.setdefault(row.category_id, []).append(row.id)

        candidates: list[tuple[date, int, int, int]] = []
        # (tx_date, tx_id, obligation_id, amount)
        for tx in txs:
            if tx.id in linked_ids:
                continue
            repay_to = _is_repay(tx, accounts_by_id)
            if repay_to is not None:
                owners = by_account.get(repay_to, [])
                if len(owners) == 1:
                    candidates.append((tx.tx_date, tx.id, owners[0],
                                       _payment_amount(tx, accounts_by_id)))
            elif tx.tx_type is TransactionType.EXPENSE and tx.items:
                cat_ids = {item.category_id for item in tx.items}
                if len(cat_ids) == 1:
                    owners = by_category.get(cat_ids.pop(), [])
                    if len(owners) == 1:
                        candidates.append((tx.tx_date, tx.id, owners[0],
                                           _payment_amount(tx, accounts_by_id)))
        # Allocate each payment to the unsettled occurrence nearest
        # its date (19th payment for a 20th monthly bill settles
        # this month, not last month late), spilling chronologically.
        for tx_date, _tx_id, obligation_id, amount in sorted(candidates):
            left = amount
            targets = sorted(
                (o for o in occ.values()
                 if o["obligation_id"] == obligation_id
                 and abs((o["date"] - tx_date).days) <= LEGACY_WINDOW_DAYS
                 and not o["settles"]
                 and o["paid_amount"] < o["amount"]),
                key=lambda o: (abs((o["date"] - tx_date).days),
                               o["date"]))
            for target in targets:
                if left <= 0:
                    break
                take = min(left, target["amount"] - target["paid_amount"])
                target["paid_amount"] += take
                target["paid_dates"].append(tx_date)
                left -= take

        def occurrence_payload(o: dict) -> dict:
            actual = o["paid_amount"]
            settled = bool(o["settles"]) or actual >= o["amount"]
            paid = min(actual, o["amount"])
            remaining = 0 if settled else o["amount"] - paid
            status = ("paid" if settled
                      else "partial" if actual > 0 else "unpaid")
            overdue = o["date"] < today and remaining > 0
            paid_date = max(o["paid_dates"]) if o["paid_dates"] else None
            return {
                "obligation_id": o["obligation_id"],
                "name": o["name"],
                "date": o["date"].isoformat(),
                "amount": o["amount"],
                "paid_amount": paid,
                "actual_paid_amount": actual,
                "savings_amount": (max(0, o["amount"] - actual)
                                   if settled else 0),
                "remaining_amount": remaining,
                "payment_status": status,
                "paid_date": (paid_date.isoformat()
                              if paid_date else None),
                "paid_early_days": (
                    max(0, (o["date"] - paid_date).days)
                    if settled and paid_date else 0),
                "next_due_date": None,
                "status": ("past" if o["date"] < today
                           else "today" if o["date"] == today
                           else "upcoming"),
                "overdue": overdue,
                "days_late": (today - o["date"]).days if overdue else 0,
                "category_id": o["category_id"],
                "account_id": o["account_id"],
                "pay_type": ("LIABILITY_REPAYMENT" if o["account_id"]
                             else "EXPENSE"),
            }

        all_occ = [occurrence_payload(o) for o in occ.values()]
        global_next = next(
            (o for o in sorted(all_occ, key=lambda x: x["date"])
             if o["remaining_amount"] > 0
             and today.isoformat() <= o["date"]
             <= global_end.isoformat()),
            None)
        overdue = [o for o in sorted(all_occ, key=lambda x: x["date"])
                   if o["overdue"]
                   and o["date"] >= global_start.isoformat()]

        items = []
        by_date: dict[date, list[dict]] = {}
        total_period = 0
        total_remaining = 0
        for row in rows:
            occurrences = []
            for due in occurrence_dates(
                    row.due_day, period_start, period_end,
                    start_date=row.start_date, end_date=row.end_date):
                payload = occurrence_payload(occ[(row.id, due)])
                occurrences.append(payload)
                by_date.setdefault(due, []).append(payload)
                total_period += row.amount
                # Still due = unpaid/partial remainder in window,
                # including overdue past occurrences.
                total_remaining += payload["remaining_amount"]
            account = pay_account[row.id]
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
                "account_id": account.id if account else None,
                "account_name": account.name if account else None,
                "occurrences": occurrences,
                "next_due": next(
                    (x["date"] for x in sorted(
                        (y for y in all_occ
                         if y["obligation_id"] == row.id),
                        key=lambda y: y["date"])
                     if x["remaining_amount"] > 0
                     and x["date"] >= today.isoformat()), None),
            })

        tx_by_date: dict[date, list[dict]] = {}
        for tx in txs:
            if not (period_start <= tx.tx_date <= period_end):
                continue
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
    remaining_items = []
    for item in items:
        open_occ = [o for o in item["occurrences"]
                    if o["remaining_amount"] > 0]
        if open_occ:
            remaining_items.append({**item, "occurrences": open_occ})
    remaining_items.sort(key=lambda i: i["occurrences"][0]["date"])
    # One display status per bill for Home "Bills due": an overdue
    # or upcoming unpaid occurrence, or the paid-early occurrence
    # (grey) with the following due date. A paid occurrence whose
    # due date already passed gives way to the next unpaid one.
    bill_statuses = []
    for row in rows:
        mine = sorted(
            (o for o in all_occ if o["obligation_id"] == row.id),
            key=lambda x: x["date"])
        unpaid = [o for o in mine if o["remaining_amount"] > 0]
        overdue_mine = [o for o in unpaid if o["overdue"]]
        paid_future = [o for o in mine
                       if o["payment_status"] == "paid"
                       and o["date"] >= today.isoformat()]
        upcoming = [o for o in unpaid
                    if o["date"] >= today.isoformat()]
        if overdue_mine:
            chosen = overdue_mine[0]
        elif paid_future and (not upcoming
                              or paid_future[0]["date"]
                              < upcoming[0]["date"]):
            chosen = dict(paid_future[0])
            chosen["next_due_date"] = next(
                (o["date"] for o in unpaid
                 if o["date"] > chosen["date"]), None)
        elif upcoming:
            chosen = upcoming[0]
        elif paid_future:
            chosen = dict(paid_future[0])
        else:
            continue
        bill_statuses.append(chosen)
    bill_statuses.sort(key=lambda o: (
        0 if o["overdue"] else 2 if o["payment_status"] == "paid"
        else 1, o["date"]))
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
        "global_next_due": global_next,
        "overdue": overdue,
        "bill_statuses": bill_statuses,
    }
