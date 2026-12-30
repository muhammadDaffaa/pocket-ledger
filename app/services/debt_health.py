"""Debt health vs income (Alex, 28 Dec 2026).

Deterministic, zero-token: pure SQL/code over recorded ledger data,
no LLM/API calls at runtime.

Formulas (labelled in UI, thresholds are proposals Alex can change):
- total_debt = sum of active IDR liability account balances
  (CC owed + car/loan/other debt) + wife reimbursement outstanding
  (Alex, 28 Dec 2026: whole debt includes it, own labelled
  component). Outstanding = claims - repayments - waived/cancelled
  as of today, via reimbursement_payable_as_of.
- monthly_income = INCOME transactions in the current budget cycle;
  if none recorded yet, the most recent earlier cycle with income
  (labelled with its period). No income anywhere -> ratios None.
- monthly_debt_service = recurring obligations that pay a liability
  (e.g. car installment) + CC component. CC component is the
  recurring obligation paying the CC when one exists, otherwise an
  ESTIMATE of 10% of recorded CC owed (assumption, labelled).
  CC owed itself (stock) is never added to debt service (flow),
  so there is no double count. Wife reimbursement has no recurring
  obligation, so it does not enter monthly debt service / DSR.
- debt_service_ratio_pct = monthly_debt_service / monthly_income.
  Proposal: <30 healthy, 30-40 watch, >40 heavy.
- total_debt_income_multiple = total_debt / monthly_income.
  Proposal: <=6 light, 6-12 moderate, >12 heavy.
- debt_items (visual sisa hutang, 28 Dec 2026): one row per active
  IDR liability + wife reimbursement, share of whole debt, and a
  remaining-progress basis ONLY when recorded: CC owed vs credit
  limit; other debt owed vs recorded principal (opening balance +
  positive movements, labelled "tercatat awal" - not the original
  loan tenor); wife outstanding vs total claims net of
  waived/cancelled. Installments remaining = ceil(owed / linked
  recurring amount); window total only when the recurring has
  start+end bounds. Missing basis -> remaining_pct None, UI shows
  the remaining balance only. Nothing is invented.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetPeriod,
    RecurringObligation,
    ReimbursementClaim,
    Transaction,
    TransactionItem,
    TransactionType,
)

CC_MINIMUM_ESTIMATE_PCT = 10


def _balances(db: Session) -> dict[int, int]:
    totals = dict(db.execute(
        select(AccountMovement.account_id,
               func.coalesce(func.sum(AccountMovement.balance_delta), 0))
        .group_by(AccountMovement.account_id)).all())
    return totals


def _movement_splits(db: Session) -> dict[int, tuple[int, int]]:
    """account_id -> (positive sum, negative sum) of movements."""
    rows = db.execute(
        select(AccountMovement.account_id,
               AccountMovement.balance_delta)).all()
    splits: dict[int, tuple[int, int]] = {}
    for account_id, delta in rows:
        pos, neg = splits.get(account_id, (0, 0))
        if delta > 0:
            pos += delta
        else:
            neg += delta
        splits[account_id] = (pos, neg)
    return splits


def _next_due(row: RecurringObligation, today: date) -> date | None:
    """Next occurrence of a monthly due_day on/after today, bounded."""
    year, month = today.year, today.month
    for _ in range(240):
        day = min(row.due_day, calendar.monthrange(year, month)[1])
        cand = date(year, month, day)
        if cand >= today and (row.start_date is None
                              or cand >= row.start_date):
            if row.end_date is not None and cand > row.end_date:
                return None
            return cand
        month += 1
        if month > 12:
            month, year = 1, year + 1
    return None


def _window_total(row: RecurringObligation) -> int | None:
    """Occurrences in a bounded recurring window, else None."""
    if row.start_date is None or row.end_date is None:
        return None
    months = ((row.end_date.year - row.start_date.year) * 12
              + row.end_date.month - row.start_date.month + 1)
    return months if months > 0 else None


def _pct(part: int, whole: int) -> float | None:
    if not whole:
        return None
    return round(part * 100 / whole, 1)


def _cycle_income(db: Session, today: date):
    """(income, period_label, is_current) or (None, None, False)."""
    periods = db.scalars(
        select(BudgetPeriod)
        .where(BudgetPeriod.start_date <= today)
        .order_by(BudgetPeriod.start_date.desc())).all()
    for period in periods:
        income = db.scalar(
            select(func.coalesce(func.sum(TransactionItem.amount), 0))
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .where(Transaction.tx_type == TransactionType.INCOME,
                   Transaction.tx_date >= period.start_date,
                   Transaction.tx_date <= period.end_date)) or 0
        if income > 0:
            label = (f"{period.start_date:%d %b %Y} – "
                     f"{period.end_date:%d %b %Y}")
            return int(income), label, period.start_date <= today <= period.end_date
    return None, None, False


def get_debt_health(*, today: date | None = None,
                    session_factory: sessionmaker[Session] = SessionLocal) -> dict:
    today = today or date.today()
    with session_factory() as db:
        accounts = db.scalars(select(Account)).all()
        totals = _balances(db)
        liabilities = [
            a for a in accounts
            if a.kind is AccountKind.LIABILITY and a.active
            and (a.currency or "IDR") == "IDR"]
        owed = {a.id: max(0, a.opening_balance + totals.get(a.id, 0))
                for a in liabilities}
        cc_owed = sum(v for a, v in
                      ((a, owed[a.id]) for a in liabilities)
                      if a.subtype.upper() == "CREDIT_CARD")
        other_debt = sum(owed.values()) - cc_owed
        from app.services.reimbursement import (
            reimbursement_payable_as_of)
        wife_payable = reimbursement_payable_as_of(db, today)
        wife_reimburse_owed = int(wife_payable["amount"])
        wife_reimburse_claim_count = int(wife_payable["claim_count"])
        total_debt = cc_owed + other_debt + wife_reimburse_owed

        from app.services.recurring import resolve_pay_account
        obligations = db.scalars(
            select(RecurringObligation)
            .where(RecurringObligation.active.is_(True))).all()
        fixed_service = 0
        cc_recurring = 0
        service_items = []
        for row in obligations:
            # Monthly-forever or bounded window covering today.
            if row.start_date and today < row.start_date:
                continue
            if row.end_date and today > row.end_date:
                continue
            pay = resolve_pay_account(row, accounts)
            if pay is None:
                continue
            if pay.subtype.upper() == "CREDIT_CARD":
                cc_recurring += row.amount
                kind = "cc_recurring"
            else:
                fixed_service += row.amount
                kind = "installment"
            service_items.append({"name": row.name, "amount": row.amount,
                                  "kind": kind, "account": pay.name})
        if cc_recurring:
            cc_service = cc_recurring
            cc_service_basis = "recurring"
        elif cc_owed:
            cc_service = round(cc_owed * CC_MINIMUM_ESTIMATE_PCT / 100)
            cc_service_basis = "estimate_10pct"
        else:
            cc_service = 0
            cc_service_basis = "none"
        monthly_debt_service = fixed_service + cc_service

        income, income_period, income_is_current = _cycle_income(db, today)

        # Wife claim basis: total claimed net of waived/cancelled.
        wife_total_claimed = 0
        for claim in db.scalars(select(ReimbursementClaim).where(
                ReimbursementClaim.purchase_date <= today)).all():
            waived = claim.waived_amount if claim.waived_at \
                and claim.waived_at.date() <= today else 0
            cancelled = claim.cancelled_amount if claim.cancelled_at \
                and claim.cancelled_at.date() <= today else 0
            wife_total_claimed += max(
                0, claim.amount - waived - cancelled)
        wife_paid = max(0, wife_total_claimed - wife_reimburse_owed)

        splits = _movement_splits(db)
        linked: dict[int, RecurringObligation] = {}
        for row in obligations:
            if row.account_id is not None and \
                    row.account_id not in linked:
                linked[row.account_id] = row
        debt_items = []
        for a in liabilities:
            balance = owed[a.id]
            if balance <= 0:
                continue
            subtype = a.subtype.upper()
            pos, neg = splits.get(a.id, (0, 0))
            item = {
                "account_id": a.id, "name": a.name, "subtype": subtype,
                "owed": balance,
                "share_pct": _pct(balance, total_debt),
                "credit_limit": a.credit_limit,
                "utilization_pct": (
                    _pct(balance, a.credit_limit)
                    if subtype == "CREDIT_CARD" and a.credit_limit
                    else None),
                "available_limit": (
                    a.credit_limit - balance
                    if subtype == "CREDIT_CARD" and a.credit_limit
                    else None),
                "recorded_principal": None, "paid_recorded": None,
                "remaining_pct": None, "installment": None,
            }
            if subtype != "CREDIT_CARD":
                principal = a.opening_balance + pos
                if principal > 0 and balance <= principal:
                    item["recorded_principal"] = principal
                    item["paid_recorded"] = principal - balance
                    item["remaining_pct"] = _pct(balance, principal)
            row = linked.get(a.id)
            if row is not None and row.amount > 0:
                remaining_count = ceil(balance / row.amount)
                # Tenor recorded in obligation/account label, e.g.
                # "12/48, sisa 36x": total principal = 48 x amount,
                # paid count derives from remaining balance count.
                m = re.search(r"(\d+)\s*/\s*(\d+)",
                              f"{row.name} {a.description or ''}")
                total_count = int(m.group(2)) if m else None
                if total_count and subtype != "CREDIT_CARD":
                    principal = row.amount * total_count
                    if balance <= principal:
                        item["recorded_principal"] = principal
                        item["paid_recorded"] = principal - balance
                        item["remaining_pct"] = _pct(balance, principal)
                # Next due anchored to final due date minus remaining
                # installments, so an early-paid month is skipped.
                nxt = _next_due(row, today)
                if row.end_date is not None and remaining_count > 0:
                    y = row.end_date.year
                    mo = row.end_date.month - (remaining_count - 1)
                    while mo <= 0:
                        mo += 12; y -= 1
                    anchored = date(y, mo, min(
                        row.due_day, calendar.monthrange(y, mo)[1]))
                    if anchored >= today:
                        nxt = anchored
                item["installment"] = {
                    "amount": row.amount, "due_day": row.due_day,
                    "remaining_count": remaining_count,
                    "total_count": total_count,
                    "paid_count": (total_count - remaining_count
                                   if total_count else None),
                    "window_total": _window_total(row),
                    "next_due": nxt.isoformat() if nxt else None,
                }
            debt_items.append(item)
        if wife_reimburse_owed > 0:
            debt_items.append({
                "account_id": None, "name": "Reimburse istri",
                "subtype": "WIFE_REIMBURSE",
                "owed": wife_reimburse_owed,
                "share_pct": _pct(wife_reimburse_owed, total_debt),
                "credit_limit": None, "utilization_pct": None,
                "available_limit": None,
                "recorded_principal": wife_total_claimed or None,
                "paid_recorded": wife_paid,
                "remaining_pct": _pct(wife_reimburse_owed,
                                      wife_total_claimed),
                "installment": None,
            })
        debt_items.sort(key=lambda i: i["owed"], reverse=True)
        basis_items = [i for i in debt_items
                       if i["recorded_principal"]]
        basis_owed = sum(i["owed"] for i in basis_items)
        basis_principal = sum(i["recorded_principal"]
                              for i in basis_items)
        debt_remaining = {
            "owed_with_basis": basis_owed,
            "recorded_principal": basis_principal or None,
            "paid_recorded": (basis_principal - basis_owed
                              if basis_principal else None),
            "remaining_pct": _pct(basis_owed, basis_principal),
            "paid_pct": _pct(basis_principal - basis_owed,
                             basis_principal),
            "basis_coverage_pct": _pct(basis_owed, total_debt),
            "total_debt": total_debt,
        }

    dsr = (round(monthly_debt_service * 100 / income, 1)
           if income else None)
    multiple = round(total_debt / income, 1) if income else None
    return {
        "cc_owed": cc_owed,
        "other_debt": other_debt,
        "wife_reimburse_owed": wife_reimburse_owed,
        "wife_reimburse_claim_count": wife_reimburse_claim_count,
        "debt_breakdown": [
            {"label": "CC", "amount": cc_owed},
            {"label": "Lain", "amount": other_debt},
            {"label": "Reimburse istri",
             "amount": wife_reimburse_owed,
             "claim_count": wife_reimburse_claim_count},
        ],
        "total_debt": total_debt,
        "debt_items": debt_items,
        "debt_remaining": debt_remaining,
        "wife_reimburse_total_claimed": wife_total_claimed,
        "wife_reimburse_paid": wife_paid,
        "monthly_income": income,
        "income_period": income_period,
        "income_is_current_cycle": income_is_current,
        "fixed_debt_service": fixed_service,
        "cc_debt_service": cc_service,
        "cc_service_basis": cc_service_basis,
        "cc_minimum_estimate_pct": CC_MINIMUM_ESTIMATE_PCT,
        "monthly_debt_service": monthly_debt_service,
        "debt_service_ratio_pct": dsr,
        "dsr_status": (None if dsr is None else
                       "healthy" if dsr < 30 else
                       "watch" if dsr <= 40 else "heavy"),
        "total_debt_income_multiple": multiple,
        "multiple_status": (None if multiple is None else
                            "light" if multiple <= 6 else
                            "moderate" if multiple <= 12 else "heavy"),
        "service_items": service_items,
        "thresholds_proposal": {
            "dsr_healthy_below_pct": 30, "dsr_watch_up_to_pct": 40,
            "multiple_light_up_to": 6, "multiple_moderate_up_to": 12},
    }
