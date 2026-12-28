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
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetPeriod,
    RecurringObligation,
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
