from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.db import SessionLocal
from app.services.fx import build_fx_estimate
from app.services.liquidity import NON_LIQUID_SUBTYPES, is_liquid_subtype
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    AssetValuation,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    FxRate,
    SavingsGoal,
    StockHoldingSnapshot,
    Transaction,
    TransactionItem,
)


class KPIQueryError(ValueError):
    pass


# Liquid rule lives in app.services.liquidity (Alex, 23 Dec 2026):
# everything counts except reserved (locked) accounts and
# investment/locked subtypes such as stocks/funds. Re-exported here
# for existing importers/tests.
__all__ = ["NON_LIQUID_SUBTYPES", "is_liquid_subtype"]


CASH_FLOW_MONTH_NAMES = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _shift_month(value: date, offset: int) -> date:
    month_index = value.year * 12 + value.month - 1 + offset
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)



def _position_snapshot(
    *,
    period_end_exclusive: date,
    as_of: date,
    previous_net_worth: int | None,
    session_factory: sessionmaker[Session],
) -> dict:
    """Month-end assets/liabilities/net-worth snapshot for a bucket.

    Reuses get_financial_position so the monthly view can never drift
    from the hero definition. The current (partial) bucket snapshots
    as of today instead of month end. Historical limits of the shared
    logic apply: the account ``active`` flag is today's, and an asset
    valuation replaces the movement-based balance from its date on.
    """
    snapshot_date = min(period_end_exclusive - timedelta(days=1), as_of)
    # Monthly snapshots must not crash the whole summary/dashboard on
    # an overpaid liability (negative balance); clamp it to zero debt
    # for the snapshot totals. The hero keeps the strict default.
    position = get_financial_position(
        as_of=snapshot_date, clamp_negative_liabilities=True,
        session_factory=session_factory)
    assets = position["tracked_assets"]
    liabilities = position["tracked_liabilities"]
    net_worth = position["tracked_net_worth"]
    return {
        "snapshot_date": snapshot_date,
        "is_partial": period_end_exclusive - timedelta(days=1) > as_of,
        "tracked_assets": assets,
        "tracked_liabilities": liabilities,
        "tracked_net_worth": net_worth,
        "available_balance": position["available_balance"],
        "debt_to_asset_ratio": (
            round(liabilities / assets, 4) if assets > 0 else None
        ),
        "net_worth_change": (
            net_worth - previous_net_worth
            if previous_net_worth is not None else None
        ),
    }

def get_cash_flow_months(
    *,
    as_of: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")

    buckets = []
    for offset in range(-5, 1):
        month_start = _shift_month(as_of, offset)
        next_month = _shift_month(month_start, 1)
        month_end = next_month
        buckets.append(
            {
                "month_key": month_start.strftime("%Y-%m"),
                "month_label": f"{CASH_FLOW_MONTH_NAMES[month_start.month - 1]} {month_start.year}",
                "start_date": month_start,
                "end_date": next_month,
            }
        )

    with session_factory() as db:
        for bucket in buckets:
            income = db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == "INCOME",
                    Transaction.tx_date >= bucket["start_date"],
                    Transaction.tx_date < bucket["end_date"],
                )
            )
            expense = db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == "EXPENSE",
                    Transaction.tx_date >= bucket["start_date"],
                    Transaction.tx_date < bucket["end_date"],
                )
            )
            net_cash_flow = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .join(Account, Account.id == AccountMovement.account_id)
                .where(
                    Account.kind == AccountKind.ASSET,
                    Transaction.tx_date >= bucket["start_date"],
                    Transaction.tx_date < bucket["end_date"],
                )
            )
            bucket["income"] = income
            bucket["expense"] = expense
            bucket["net"] = net_cash_flow
            bucket.pop("start_date")
            bucket.pop("end_date")
    previous_net_worth = None
    for bucket in buckets:
        # end_date was popped above; recompute from month_key.
        year, month = map(int, bucket["month_key"].split("-"))
        snapshot = _position_snapshot(
            period_end_exclusive=_shift_month(date(year, month, 1), 1),
            as_of=as_of,
            previous_net_worth=previous_net_worth,
            session_factory=session_factory,
        )
        bucket.update(snapshot)
        previous_net_worth = snapshot["tracked_net_worth"]

    relevant_values = [
        abs(value)
        for bucket in buckets
        for value in (bucket["income"], bucket["expense"], bucket["net"])
    ]
    common_scale = max(relevant_values, default=0)

    for bucket in buckets:
        def visual_percent(value: int) -> float:
            if common_scale <= 0 or not isinstance(value, (int, float)):
                return 0.0
            if value <= 0:
                return 0.0
            percent = round(abs(value) * 100 / common_scale, 2)
            return max(0.0, min(100.0, percent))

        bucket["income_percent"] = visual_percent(bucket["income"])
        bucket["expense_percent"] = visual_percent(bucket["expense"])
        bucket["net_percent"] = visual_percent(abs(bucket["net"]))
        bucket["net_state"] = (
            "positive" if bucket["net"] > 0
            else "negative" if bucket["net"] < 0
            else "zero"
        )

    return {
        "months": buckets,
        "common_scale": common_scale,
    }


def get_spending_insights(
    *,
    as_of: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")

    start_date = date(as_of.year, as_of.month, 1)
    end_date = as_of + timedelta(days=1)

    with session_factory() as db:
        items = db.scalars(
            select(TransactionItem)
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .join(Category, Category.id == TransactionItem.category_id)
            .options(
                selectinload(TransactionItem.category).selectinload(Category.parent)
            )
            .where(
                Transaction.tx_type == "EXPENSE",
                Transaction.tx_date >= start_date,
                Transaction.tx_date < end_date,
            )
        ).all()

    parent_totals: dict[int, dict] = {}
    for item in items:
        category = item.category
        parent = category.parent if category.parent_category_id is not None else category
        parent_id = parent.id
        if parent_id not in parent_totals:
            parent_totals[parent_id] = {
                "id": parent_id,
                "name": parent.name,
                "amount": 0,
                "children": {},
            }
        parent_totals[parent_id]["amount"] += item.amount

        if category.parent_category_id is not None:
            children = parent_totals[parent_id]["children"]
            if category.id not in children:
                children[category.id] = {
                    "id": category.id,
                    "name": category.name,
                    "amount": 0,
                }
            children[category.id]["amount"] += item.amount

    total_expense = sum(parent["amount"] for parent in parent_totals.values())
    categories = []
    for parent in parent_totals.values():
        children = list(parent["children"].values())
        children.sort(key=lambda item: (-item["amount"], item["name"].casefold(), item["id"]))
        percentage = (
            round(parent["amount"] * 100 / total_expense, 2)
            if total_expense > 0
            else 0.0
        )
        categories.append(
            {
                "id": parent["id"],
                "name": parent["name"],
                "amount": parent["amount"],
                "percentage": percentage,
                "width_percent": (
                    round(parent["amount"] * 100 / max(
                        (row["amount"] for row in parent_totals.values()),
                        default=0,
                    ), 2)
                    if parent["amount"] > 0
                    else 0.0
                ),
                "children": children,
            }
        )

    categories.sort(
        key=lambda item: (-item["amount"], item["name"].casefold(), item["id"])
    )
    top_category = categories[0] if categories else None

    return {
        "start_date": start_date,
        "end_date": end_date,
        "total_expense": total_expense,
        "top_category": top_category,
        "categories": categories,
        "is_empty": total_expense == 0,
    }


def get_financial_health(
    *,
    as_of: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")

    kpis = get_kpis(as_of=as_of, session_factory=session_factory)
    surplus = kpis.income - kpis.expense
    if kpis.income > 0:
        surplus_rate = round(surplus * 100 / kpis.income, 2)
        surplus_status = "POSITIVE" if surplus > 0 else "NEGATIVE" if surplus < 0 else "NEUTRAL"
    else:
        surplus_rate = None
        surplus_status = "NEUTRAL"

    if kpis.net_cash_flow > 0:
        cash_flow_status = "POSITIVE"
    elif kpis.net_cash_flow < 0:
        cash_flow_status = "NEGATIVE"
    else:
        cash_flow_status = "NEUTRAL"

    # Same multi-account/FX math as the goal cards: one definition.
    from app.services.planning import list_savings_goals

    goals = []
    for goal in sorted(
        list_savings_goals(None, session_factory=session_factory),
        key=lambda row: (row["name"].lower(), row["id"]),
    ):
        current = goal["current_saved"]
        target = goal["target_amount"]
        if target > 0:
            progress = round(current * 100 / target, 2)
            progress_status = "COMPLETED" if current >= target else "IN_PROGRESS"
            width_percent = max(0.0, min(100.0, progress))
        else:
            progress = None
            progress_status = "NEUTRAL"
            width_percent = 0.0
        goals.append({
            "id": goal["id"],
            "name": goal["name"],
            "account_id": goal["account_id"],
            "account_name": goal["account_name"],
            "account_ids": goal["account_ids"],
            "linked_accounts": goal["linked_accounts"],
            "fx": goal["fx"],
            "conversion_missing": goal["conversion_missing"],
            "current": current,
            "target": target,
            "remaining": max(target - current, 0) if target > 0 else 0,
            "progress": progress,
            "width_percent": width_percent,
            "status": progress_status,
        })

    budget_summary = {
        "healthy": 0,
        "approaching_limit": 0,
        "over_budget": 0,
        "neutral": 0,
    }
    from app.services.planning import get_budget_health

    with session_factory() as db:
        period = db.scalar(
            select(BudgetPeriod)
            .where(
                BudgetPeriod.start_date <= as_of,
                BudgetPeriod.end_date >= as_of,
            )
            .order_by(BudgetPeriod.start_date.desc(), BudgetPeriod.id.desc())
            .limit(1)
        )
    if period is not None:
        health = get_budget_health(period.id, session_factory=session_factory)
        for parent in health["parents"]:
            status = parent["health_status"].lower()
            if status in budget_summary:
                budget_summary[status] += 1

    goal_summary = {
        "count": len(goals),
        "completed": sum(goal["status"] == "COMPLETED" for goal in goals),
        "in_progress": sum(goal["status"] == "IN_PROGRESS" for goal in goals),
    }

    return {
        "income": kpis.income,
        "expense": kpis.expense,
        "surplus": surplus,
        "surplus_rate": surplus_rate,
        "surplus_status": surplus_status,
        "cash_flow_status": cash_flow_status,
        "budget_summary": budget_summary,
        "goals": goals,
        "goal_summary": goal_summary,
    }


def _payday_start(year: int, month: int, anchor: int) -> date:
    import calendar
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


def get_expense_funding_analytics(
    *,
    start_date: date,
    end_date: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if start_date > end_date:
        raise KPIQueryError("Reporting start date must not be after end date")

    aggregate = {
        "cash_debit_amount": 0,
        "credit_card_amount": 0,
        "paylater_amount": 0,
        "other_debt_amount": 0,
        "unknown_amount": 0,
        "total_expense": 0,
    }
    transactions = []

    with session_factory() as db:
        expense_transactions = db.scalars(
            select(Transaction)
            .where(
                Transaction.tx_type == "EXPENSE",
                Transaction.tx_date >= start_date,
                Transaction.tx_date < end_date,
            )
            .order_by(Transaction.tx_date, Transaction.id)
        ).all()

        for transaction in expense_transactions:
            expense_total = db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .where(TransactionItem.transaction_id == transaction.id)
            ) or 0

            movements = db.execute(
                select(Account.subtype, Account.kind, AccountMovement.balance_delta)
                .join(AccountMovement, AccountMovement.account_id == Account.id)
                .where(AccountMovement.transaction_id == transaction.id)
            ).all()

            cash = 0
            credit = 0
            paylater = 0
            other_debt = 0
            unknown = 0

            classified = 0
            for subtype, kind, balance_delta in movements:
                if kind is AccountKind.ASSET and balance_delta < 0:
                    amount = abs(balance_delta)
                    cash += amount
                    classified += amount
                elif kind is AccountKind.LIABILITY and balance_delta > 0:
                    if subtype.upper() == "CREDIT_CARD":
                        amount = balance_delta
                        credit += amount
                        classified += amount
                    elif subtype.upper() == "PAYLATER":
                        amount = balance_delta
                        paylater += amount
                        classified += amount
                    else:
                        amount = balance_delta
                        other_debt += amount
                        classified += amount

            if classified < expense_total:
                unknown += expense_total - classified
            elif classified > expense_total:
                unknown += 0

            if credit > 0 and cash > 0:
                funding_class = "MIXED_FUNDING"
            elif paylater > 0 and cash > 0:
                funding_class = "MIXED_FUNDING"
            elif other_debt > 0 and cash > 0:
                funding_class = "MIXED_FUNDING"
            elif credit > 0:
                funding_class = "CREDIT_CARD_FUNDED"
            elif paylater > 0:
                funding_class = "PAYLATER_FUNDED"
            elif other_debt > 0:
                funding_class = "OTHER_DEBT_FUNDED"
            elif cash > 0 and classified == expense_total:
                funding_class = "CASH_DEBIT_FUNDED"
            elif unknown > 0:
                funding_class = "UNKNOWN"
            else:
                funding_class = "UNKNOWN"

            transactions.append({
                "transaction_id": transaction.id,
                "tx_date": transaction.tx_date,
                "expense_total": expense_total,
                "funding_class": funding_class,
                "cash_debit_amount": cash,
                "credit_card_amount": credit,
                "paylater_amount": paylater,
                "other_debt_amount": other_debt,
                "unknown_amount": unknown,
            })

            aggregate["cash_debit_amount"] += cash
            aggregate["credit_card_amount"] += credit
            aggregate["paylater_amount"] += paylater
            aggregate["other_debt_amount"] += other_debt
            aggregate["unknown_amount"] += unknown
            aggregate["total_expense"] += expense_total

    component_total = (
        aggregate["cash_debit_amount"]
        + aggregate["credit_card_amount"]
        + aggregate["paylater_amount"]
        + aggregate["other_debt_amount"]
        + aggregate["unknown_amount"]
    )
    if component_total != aggregate["total_expense"]:
        raise KPIQueryError(
            "Funding components do not reconcile to tracked Expense"
        )

    credit_funded_amount = (
        aggregate["credit_card_amount"]
        + aggregate["paylater_amount"]
        + aggregate["other_debt_amount"]
    )
    aggregate["credit_funded_amount"] = credit_funded_amount
    aggregate["credit_funded_percent"] = (
        round(credit_funded_amount * 100 / aggregate["total_expense"], 2)
        if aggregate["total_expense"] > 0
        else None
    )

    return {
        "start_date": start_date,
        "end_date": end_date,
        "transactions": transactions,
        **aggregate,
    }


def get_financial_position(
    *,
    as_of: date,
    clamp_negative_liabilities: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")

    asset_accounts = []
    liability_accounts = []
    tracked_assets = 0
    tracked_liabilities = 0
    available_balance = 0
    foreign_assets: dict[str, int] = {}
    foreign_liabilities: dict[str, int] = {}

    with session_factory() as db:
        accounts = db.scalars(
            select(Account)
            .where(Account.opening_date <= as_of)
            .order_by(Account.name, Account.id)
        ).all()

        for account in accounts:
            movements = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .where(
                    AccountMovement.account_id == account.id,
                    Transaction.tx_date <= as_of,
                )
            ) or 0
            balance = account.opening_balance + movements
            # Setup checklist signal (19 Dec 2026): an account opened
            # at 0 with zero movements ever still needs its opening
            # balance confirmed; anything else is never flagged.
            movement_count = db.scalar(
                select(func.count(AccountMovement.id))
                .join(Transaction,
                      Transaction.id == AccountMovement.transaction_id)
                .where(
                    AccountMovement.account_id == account.id,
                    Transaction.tx_date <= as_of,
                )
            ) or 0

            if account.kind is AccountKind.ASSET:
                valuation = db.scalar(
                    select(AssetValuation)
                    .where(
                        AssetValuation.account_id == account.id,
                        AssetValuation.valuation_date <= as_of,
                    )
                    .order_by(
                        AssetValuation.valuation_date.desc(),
                        AssetValuation.id.desc(),
                    )
                    .limit(1)
                )
                if valuation is not None:
                    balance = valuation.value
                if account.active and (account.currency or "IDR") != "IDR":
                    foreign_assets[account.currency] = (
                        foreign_assets.get(account.currency, 0) + balance
                    )
                elif account.active:
                    tracked_assets += balance
                    if not account.is_reserved and is_liquid_subtype(
                            account.subtype):
                        available_balance += balance
                asset_accounts.append({
                    "account_id": account.id,
                    "name": account.name,
                    "kind": account.kind.value,
                    "subtype": account.subtype,
                    "balance_as_of": balance,
                    "currency": account.currency or "IDR",
                    "description": account.description,
                    "active": account.active,
                    "reserved": account.is_reserved,
                    "opening_balance": account.opening_balance,
                    "movement_count": movement_count,
                })
            else:
                if balance < 0 and not clamp_negative_liabilities:
                    raise KPIQueryError(
                        f"Invalid negative liability balance for {account.name}"
                    )
                if account.active and (account.currency or "IDR") != "IDR":
                    foreign_liabilities[account.currency] = (
                        foreign_liabilities.get(account.currency, 0)
                        + max(0, balance)
                    )
                elif account.active:
                    tracked_liabilities += max(0, balance)
                liability_accounts.append({
                    "account_id": account.id,
                    "name": account.name,
                    "kind": account.kind.value,
                    "subtype": account.subtype,
                    "balance_as_of": balance,
                    "currency": account.currency or "IDR",
                    "description": account.description,
                    "active": account.active,
                    "reserved": account.is_reserved,
                    "opening_balance": account.opening_balance,
                    "movement_count": movement_count,
                    "credit_limit": account.credit_limit,
                    # Utilization from recorded owed balance only;
                    # None when no limit set (display stays hidden).
                    "utilization_pct": (
                        round(max(0, balance) * 100 / account.credit_limit, 1)
                        if account.credit_limit else None),
                    "available_limit": (
                        account.credit_limit - max(0, balance)
                        if account.credit_limit else None),
                })

        # Broker-reported IDR display value for foreign holdings
        # (Alex, 30 Dec 2026): reply buttons show the actual Ajaib
        # IDR figure (e.g. AMDY Rp327.023), never dollar, never an
        # FX estimate. Only when exactly one active foreign asset
        # account exists in that currency and every holding in it
        # carries a broker IDR value; otherwise MISSING (None).
        try:
            holding_rows = db.scalars(
                select(StockHoldingSnapshot)).all()
        except Exception:
            db.rollback()
            holding_rows = []
        by_currency: dict[str, list] = {}
        for h in holding_rows:
            if (h.currency or "IDR") != "IDR":
                by_currency.setdefault(h.currency, []).append(h)
        for currency, rows in by_currency.items():
            targets = [r for r in asset_accounts
                       if r["active"] and r["currency"] == currency]
            if len(targets) != 1:
                continue
            if not rows or any(
                    getattr(h, "market_value_idr", None) is None
                    for h in rows):
                continue
            dates = [h.price_date for h in rows if h.price_date]
            targets[0]["display_idr_value"] = sum(
                h.market_value_idr for h in rows)
            targets[0]["display_idr_date"] = (
                max(dates).isoformat() if dates else None)

        fx = None
        try:
            row = db.scalar(
                select(FxRate)
                .where(FxRate.pair == "USDIDR")
                .order_by(FxRate.rate_date.desc(), FxRate.fetched_at.desc())
                .limit(1)
            )
        except Exception:
            # Pre-migration database (e.g. DEV): no estimate, no crash.
            db.rollback()
            row = None
        if row is not None:
            fx = {
                "rate": row.rate,
                "rate_date": row.rate_date,
                "source": row.source,
                "fetched_at": row.fetched_at.isoformat()
                if row.fetched_at else None,
            }

    # Wife reimbursement payable (Model A): separate liability line,
    # included in tracked liabilities/net worth; liquid unchanged
    # until settlement moves money out of a source account.
    try:
        with session_factory() as _db:
            from app.services.reimbursement import (
                reimbursement_payable_as_of,
            )
            reimbursement_payable = reimbursement_payable_as_of(_db, as_of)
    except Exception:
        # Pre-migration database: no payable, no crash.
        reimbursement_payable = {"label": "Reimburse istri",
                                 "amount": 0, "claim_count": 0}
    tracked_liabilities += reimbursement_payable["amount"]
    tracked_net_worth = tracked_assets - tracked_liabilities
    return {
        "as_of": as_of,
        "available_balance": available_balance,
        "tracked_assets": tracked_assets,
        "tracked_liabilities": tracked_liabilities,
        "reimbursement_payable": reimbursement_payable,
        "tracked_net_worth": tracked_net_worth,
        "asset_accounts": asset_accounts,
        "liability_accounts": liability_accounts,
        # Minor units per currency (USD cents), excluded from the pure
        # IDR totals above. fx_estimate additionally combines them at
        # the stored rate, labelled estimate with rate/date/source.
        "foreign_assets": foreign_assets,
        "foreign_liabilities": foreign_liabilities,
        "fx_estimate": build_fx_estimate(
            foreign_assets=foreign_assets,
            foreign_liabilities=foreign_liabilities,
            tracked_assets=tracked_assets,
            tracked_liabilities=tracked_liabilities,
            fx=fx,
            as_of=as_of,
        ),
    }


def get_pay_cycle_trend(
    *,
    as_of: date,
    mode: str = "CALENDAR_MONTH",
    cycle_count: int = 6,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")
    if cycle_count not in (3, 6, 12):
        raise KPIQueryError("Cycle count must be 3, 6, or 12")

    if mode not in ("PAY_CYCLE", "CALENDAR_MONTH"):
        raise KPIQueryError("Unsupported cash-flow mode")

    with session_factory() as db:
        config = db.get(BudgetConfig, 1)

    if mode == "PAY_CYCLE":
        anchor = config.payday_anchor if config is not None else None
        if config is None or config.cycle_type is not BudgetCycleType.PAYDAY or anchor is None:
            mode = "CALENDAR_MONTH"
            anchor = None

    buckets = []
    for offset in range(-(cycle_count - 1), 1):
        if mode == "CALENDAR_MONTH":
            month_start = _shift_month(as_of, offset)
            period_start = month_start
            period_end = _shift_month(month_start, 1)
            label = period_start.strftime("%b %Y")
            month_key = period_start.strftime("%Y-%m")
        else:
            current_start = _payday_start(as_of.year, as_of.month, anchor)
            if as_of < current_start:
                previous = _shift_month(as_of, -1)
                current_start = _payday_start(previous.year, previous.month, anchor)
            absolute_end = current_start.year * 12 + current_start.month - 1
            absolute_end += -(offset)
            end_year, end_month_zero = divmod(absolute_end, 12)
            period_end = _payday_start(end_year, end_month_zero + 1, anchor)
            previous_absolute = absolute_end - 1
            start_year, start_month_zero = divmod(previous_absolute, 12)
            period_start = _payday_start(start_year, start_month_zero + 1, anchor)
            month_key = period_start.strftime("%Y-%m")
            label = f"{period_start.strftime('%d %b')} - {period_end.strftime('%d %b %Y')}"

        with session_factory() as db:
            income = db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == "INCOME",
                    Transaction.tx_date >= period_start,
                    Transaction.tx_date < period_end,
                )
            )
            expense = db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == "EXPENSE",
                    Transaction.tx_date >= period_start,
                    Transaction.tx_date < period_end,
                )
            )
            net_asset_cash_flow = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .join(Account, Account.id == AccountMovement.account_id)
                .where(
                    Account.kind == AccountKind.ASSET,
                    Account.currency == "IDR",
                    Transaction.tx_date >= period_start,
                    Transaction.tx_date < period_end,
                )
            )
            liability_change = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .join(Account, Account.id == AccountMovement.account_id)
                .where(
                    Account.kind == AccountKind.LIABILITY,
                    Account.currency == "IDR",
                    Transaction.tx_date >= period_start,
                    Transaction.tx_date < period_end,
                    Transaction.tx_type != "BALANCE_CORRECTION",
                )
            )

        surplus = income - expense
        surplus_rate = round(surplus * 100 / income, 2) if income > 0 else None
        snapshot = _position_snapshot(
            period_end_exclusive=period_end,
            as_of=as_of,
            previous_net_worth=(
                buckets[-1]["tracked_net_worth"] if buckets else None
            ),
            session_factory=session_factory,
        )
        buckets.append({
            "mode": mode,
            "period_start": period_start,
            "period_end_exclusive": period_end,
            "month_key": month_key,
            "label": label,
            "income": income,
            "expense": expense,
            "surplus": surplus,
            "surplus_rate": surplus_rate,
            "net_asset_cash_flow": net_asset_cash_flow,
            "liability_change": liability_change,
            "debt_repayment_cash_outflow": 0,
            **snapshot,
        })

    return {
        "mode": mode,
        "cycle_count": cycle_count,
        "as_of": as_of,
        "buckets": buckets,
    }


CASHFLOW_PERIODS = ("7d", "30d", "3m", "6m", "12m")


def get_cashflow_series(
    *,
    as_of: date,
    period: str,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    """Read-only income/expense/net buckets for Insights charts
    (V2.2 Phase D). Only INCOME and EXPENSE transaction items count;
    TRANSFER / BALANCE_CORRECTION / allocation-tagged movements are
    never income or expense. Daily periods bucket per calendar day
    ending today (today is_partial); monthly periods reuse the
    calendar-month trend so figures match the summary payload."""
    if period not in CASHFLOW_PERIODS:
        raise KPIQueryError(
            "Period must be one of " + ", ".join(CASHFLOW_PERIODS))
    if period.endswith("m"):
        trend = get_pay_cycle_trend(
            as_of=as_of, mode="CALENDAR_MONTH",
            cycle_count=int(period[:-1]),
            session_factory=session_factory)
        buckets = [{
            "label": b["label"],
            "period_start": b["period_start"],
            "period_end_exclusive": b["period_end_exclusive"],
            "income": int(b["income"] or 0),
            "expense": int(b["expense"] or 0),
            "net": int(b["income"] or 0) - int(b["expense"] or 0),
            "is_partial": bool(b.get("is_partial")),
        } for b in trend["buckets"]]
        return {"period": period, "as_of": as_of, "buckets": buckets}
    days = int(period[:-1])
    start = as_of - timedelta(days=days - 1)
    with session_factory() as db:
        rows = db.execute(
            select(Transaction.tx_date, Transaction.tx_type,
                   func.coalesce(func.sum(TransactionItem.amount), 0))
            .join(Transaction,
                  Transaction.id == TransactionItem.transaction_id)
            .where(
                Transaction.tx_type.in_(("INCOME", "EXPENSE")),
                Transaction.tx_date >= start,
                Transaction.tx_date <= as_of,
            )
            .group_by(Transaction.tx_date, Transaction.tx_type)
        ).all()
    totals: dict[date, dict[str, int]] = {}
    for tx_date, tx_type, amount in rows:
        kind = tx_type.value if hasattr(tx_type, "value") else str(tx_type)
        totals.setdefault(tx_date, {})[kind] = int(amount or 0)
    buckets = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        income = totals.get(day, {}).get("INCOME", 0)
        expense = totals.get(day, {}).get("EXPENSE", 0)
        buckets.append({
            "label": day.strftime("%d %b %Y"),
            "period_start": day,
            "period_end_exclusive": day + timedelta(days=1),
            "income": income,
            "expense": expense,
            "net": income - expense,
            "is_partial": day == as_of,
        })
    return {"period": period, "as_of": as_of, "buckets": buckets}


EXPENSE_CATEGORY_MODES = ("cycle", "month")


def get_expense_by_category(
    *,
    as_of: date,
    months: int = 12,
    mode: str = "month",
    cycles: int = 6,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    """EXPENSE totals stacked by parent category, by cycle or month.

    Read-only. ``mode="cycle"`` (Insights default, 29 Dec 2026)
    buckets by the transaction's assigned ``budget_period_id`` so
    bars align with the budget ceilings, over the last ``cycles``
    budget periods that have started. ``mode="month"`` buckets by
    calendar month of ``tx_date`` over the last ``months`` months.
    Only EXPENSE transaction items count in either mode; TRANSFER /
    INCOME / allocation tags never enter, and future-dated items
    (tx_date after as_of) are excluded. A subcategory item rolls up
    to its parent category. Categories are ranked by window total:
    top 5 keep their name, the rest merge into one "Other" segment.
    Every bucket carries every ranked category (0 when absent) so
    the stacked bars keep a stable colour order. The current
    cycle/month is partial. ``avg_per_active_bucket`` divides by
    buckets that actually carry expense (active), never by the
    full window, so pre-app zero buckets cannot dilute the average.
    """
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")
    if mode not in EXPENSE_CATEGORY_MODES:
        raise KPIQueryError(
            "mode must be one of " + ", ".join(EXPENSE_CATEGORY_MODES))
    if not 1 <= months <= 24:
        raise KPIQueryError("months must be between 1 and 24")
    if not 1 <= cycles <= 12:
        raise KPIQueryError("cycles must be between 1 and 12")

    # Bucket descriptors in chronological order. ``key`` is the
    # stable bucket identity the rows below aggregate into.
    descriptors: list[dict] = []
    with session_factory() as db:
        categories = {c.id: c for c in db.scalars(select(Category)).all()}
        if mode == "cycle":
            periods = db.scalars(
                select(BudgetPeriod)
                .where(BudgetPeriod.start_date <= as_of)
                .order_by(BudgetPeriod.start_date.desc(),
                          BudgetPeriod.id.desc())
                .limit(cycles)
            ).all()
            periods = list(reversed(periods))
            for period in periods:
                descriptors.append({
                    "key": f"cycle-{period.id}",
                    "budget_period_id": period.id,
                    "label": (
                        f"{period.start_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]} "
                        f"{period.start_date.year} \u2013 "
                        f"{period.end_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.end_date.month - 1]} "
                        f"{period.end_date.year}"),
                    "short_label": (
                        f"{period.start_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]}"),
                    "period_start": period.start_date,
                    "period_end": period.end_date,
                    "is_partial": period.end_date > as_of,
                })
            period_ids = [d["budget_period_id"] for d in descriptors]
            rows = []
            if period_ids:
                rows = db.execute(
                    select(Transaction.budget_period_id,
                           TransactionItem.category_id,
                           TransactionItem.amount)
                    .join(Transaction,
                          Transaction.id == TransactionItem.transaction_id)
                    .where(Transaction.tx_type == "EXPENSE",
                           Transaction.budget_period_id.in_(period_ids),
                           Transaction.tx_date <= as_of)
                ).all()
            keyed_rows = [(f"cycle-{pid}", cid, amount)
                          for pid, cid, amount in rows]
        else:
            starts = [_shift_month(as_of, offset)
                      for offset in range(-(months - 1), 1)]
            window_start = starts[0]
            window_end = _shift_month(as_of, 1)
            for start in starts:
                descriptors.append({
                    "key": start.strftime("%Y-%m"),
                    "budget_period_id": None,
                    "label": (
                        f"{CASH_FLOW_MONTH_NAMES[start.month - 1]} "
                        f"{start.year}"),
                    "short_label":
                        CASH_FLOW_MONTH_NAMES[start.month - 1],
                    "period_start": start,
                    "period_end": _shift_month(start, 1)
                    - timedelta(days=1),
                    "is_partial": start.year == as_of.year
                    and start.month == as_of.month,
                })
            rows = db.execute(
                select(Transaction.tx_date, TransactionItem.category_id,
                       TransactionItem.amount)
                .join(Transaction,
                      Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == "EXPENSE",
                       Transaction.tx_date >= window_start,
                       Transaction.tx_date < window_end,
                       Transaction.tx_date <= as_of)
            ).all()
            keyed_rows = [(tx_date.strftime("%Y-%m"), cid, amount)
                          for tx_date, cid, amount in rows]

    def parent_of(category_id: int) -> tuple[int | None, str]:
        cat = categories.get(category_id)
        if cat is None:
            return None, "Other"
        if cat.parent_category_id is not None:
            parent = categories.get(cat.parent_category_id)
            if parent is not None:
                return parent.id, parent.name
        return cat.id, cat.name

    # (bucket_key, parent_id) -> amount; parent totals rank the stack.
    per_bucket: dict[str, dict[int | None, int]] = {}
    names: dict[int | None, str] = {}
    totals: dict[int | None, int] = {}
    for key, category_id, amount in keyed_rows:
        parent_id, name = parent_of(category_id)
        names[parent_id] = name
        bucket = per_bucket.setdefault(key, {})
        bucket[parent_id] = bucket.get(parent_id, 0) + int(amount or 0)
        totals[parent_id] = totals.get(parent_id, 0) + int(amount or 0)

    ranked = sorted(totals, key=lambda pid: (-totals[pid], names[pid]))
    top, rest = ranked[:5], ranked[5:]
    # A real category literally named "Other" merges into the
    # synthetic Other segment instead of duplicating the legend.
    if any(names[pid] == "Other" for pid in top):
        top = [pid for pid in top if names[pid] != "Other"]
        rest = [pid for pid in ranked if pid not in top]
    has_other = bool(rest)
    category_rows = [
        {"category_id": pid, "name": names[pid], "total": totals[pid]}
        for pid in top
    ]
    if has_other:
        category_rows.append({
            "category_id": None, "name": "Other",
            "total": sum(totals[pid] for pid in rest),
        })

    buckets = []
    for descriptor in descriptors:
        amounts = per_bucket.get(descriptor["key"], {})
        segments = [
            {"category_id": pid, "name": names[pid],
             "amount": amounts.get(pid, 0)} for pid in top
        ]
        if has_other:
            segments.append({
                "category_id": None, "name": "Other",
                "amount": sum(amounts.get(pid, 0) for pid in rest),
            })
        buckets.append({
            **descriptor,
            # Back-compat: month mode keyed buckets by "month".
            "month": descriptor["key"],
            "total": sum(s["amount"] for s in segments),
            "segments": segments,
        })
    total = sum(b["total"] for b in buckets)
    active_buckets = sum(1 for b in buckets if b["total"] > 0)
    return {
        "as_of": as_of,
        "mode": mode,
        "months": months,
        "cycles": cycles,
        "bucket_count": len(buckets),
        "active_buckets": active_buckets,
        "avg_per_active_bucket": (
            round(total / active_buckets) if active_buckets else 0),
        "categories": category_rows,
        "buckets": buckets,
        "total": total,
    }


def _cash_outflow(db, start: date, end: date) -> dict:
    """Cash actually leaving IDR asset accounts in [start, end].

    Separate from expense/budget (Alex, 30 Dec 2026): expense paid
    from an asset counts when paid; expense put on a liability
    (e.g. credit card) counts only when that liability is repaid,
    so it is never double-counted. Debt repayment (TRANSFER with a
    negative liability leg, incl. wife-reimburse repay legs) is
    reported on its own line and never enters expense. Ordinary
    asset-to-asset transfers (saving/investing) and balance
    corrections are not outflow.
    """
    if end < start:
        return {"expense_paid": 0, "debt_repayment": 0,
                "cash_outflow": 0, "repayments": []}
    rows = db.execute(
        select(Transaction.id, Transaction.tx_type,
               Transaction.funding, Account.id, Account.name,
               Account.kind, AccountMovement.balance_delta)
        .join(AccountMovement,
              AccountMovement.transaction_id == Transaction.id)
        .join(Account, Account.id == AccountMovement.account_id)
        .where(Transaction.tx_date >= start,
               Transaction.tx_date <= end,
               Account.currency == "IDR")
    ).all()
    sources: dict[int, list[str]] = {}
    for tx_id, _t, _f, _aid, name, kind, delta in rows:
        if kind is AccountKind.ASSET and delta < 0:
            sources.setdefault(tx_id, []).append(name)
    expense_paid = 0
    repay: dict[tuple[int | None, str], dict] = {}
    for tx_id, tx_type, funding, aid, name, kind, delta in rows:
        kind_tx = tx_type.value if hasattr(tx_type, "value") else str(tx_type)
        if delta >= 0:
            continue
        if kind_tx == "EXPENSE" and kind is AccountKind.ASSET:
            expense_paid += -int(delta)
        elif kind_tx == "TRANSFER" and kind is AccountKind.LIABILITY:
            item = repay.setdefault((aid, name), {
                "account_id": aid, "name": name, "amount": 0,
                "count": 0, "sources": []})
            item["amount"] += -int(delta)
            item["count"] += 1
            for src in sources.get(tx_id, []):
                if src not in item["sources"]:
                    item["sources"].append(src)
        elif (kind_tx == "TRANSFER"
              and funding == "wife_reimburse_repay"
              and kind is AccountKind.ASSET):
            item = repay.setdefault((None, "Reimburse istri"), {
                "account_id": None, "name": "Reimburse istri",
                "amount": 0, "count": 0, "sources": []})
            item["amount"] += -int(delta)
            item["count"] += 1
            if name not in item["sources"]:
                item["sources"].append(name)
    repayments = sorted(repay.values(), key=lambda x: -x["amount"])
    debt_repayment = sum(x["amount"] for x in repayments)
    return {"expense_paid": expense_paid,
            "debt_repayment": debt_repayment,
            "cash_outflow": expense_paid + debt_repayment,
            "repayments": repayments}

def get_period_comparison(
    *,
    as_of: date,
    periods: int = 6,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    """Read-only payday-period comparison for Insight (UI v2 Fase 3).

    Periods are the budget periods that have started on or before
    ``as_of`` (payday cycle, anchor day 25 in production data), most
    recent ``periods`` of them, chronological. Income/expense per
    period count INCOME/EXPENSE transaction items by ``tx_date``
    inside the period window (current period capped at ``as_of``);
    TRANSFER / LIABILITY_REPAYMENT / BALANCE_CORRECTION never count
    as expense; debt repayment is reported separately as cash
    outflow (see _cash_outflow), never in expense/budget.

    The day-N comparison puts the current period (the one containing
    ``as_of``) against the previous period truncated to the same
    day N of its cycle: current expense from period start to
    ``as_of`` vs previous expense over its first N days. Category
    deltas roll subcategories up to their parent and rank the top 5
    by absolute change. No current or no previous period is reported
    honestly (``has_current`` / ``has_previous`` false, totals None)
    instead of inventing a comparison. No write path is touched.
    """
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")
    if not 1 <= periods <= 6:
        raise KPIQueryError("periods must be between 1 and 6")

    with session_factory() as db:
        rows = db.scalars(
            select(BudgetPeriod)
            .where(BudgetPeriod.start_date <= as_of)
            .order_by(BudgetPeriod.start_date.desc(),
                      BudgetPeriod.id.desc())
            .limit(periods)
        ).all()
        started = list(reversed(rows))
        categories = {c.id: c for c in db.scalars(select(Category)).all()}

        def items_total(tx_type: str, start: date, end: date) -> int:
            if end < start:
                return 0
            return int(db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction,
                      Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == tx_type,
                       Transaction.tx_date >= start,
                       Transaction.tx_date <= end)
            ) or 0)

        def expense_by_parent(start: date, end: date) -> dict:
            totals: dict[int | None, int] = {}
            names: dict[int | None, str] = {}
            if end < start:
                return {"totals": totals, "names": names}
            item_rows = db.execute(
                select(TransactionItem.category_id,
                       TransactionItem.amount)
                .join(Transaction,
                      Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == "EXPENSE",
                       Transaction.tx_date >= start,
                       Transaction.tx_date <= end)
            ).all()
            for category_id, amount in item_rows:
                cat = categories.get(category_id)
                if cat is None:
                    parent_id, name = None, "Other"
                elif cat.parent_category_id is not None:
                    parent = categories.get(cat.parent_category_id)
                    if parent is not None:
                        parent_id, name = parent.id, parent.name
                    else:
                        parent_id, name = cat.id, cat.name
                else:
                    parent_id, name = cat.id, cat.name
                names[parent_id] = name
                totals[parent_id] = totals.get(parent_id, 0) + int(amount or 0)
            return {"totals": totals, "names": names}

        period_rows = []
        for period in started:
            window_end = min(period.end_date, as_of)
            income = items_total("INCOME", period.start_date, window_end)
            expense = items_total("EXPENSE", period.start_date, window_end)
            outflow = _cash_outflow(db, period.start_date, window_end)
            period_rows.append({
                "budget_period_id": period.id,
                "label": (
                    f"{period.start_date.day} "
                    f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]} "
                    f"{period.start_date.year} \u2013 "
                    f"{period.end_date.day} "
                    f"{CASH_FLOW_MONTH_NAMES[period.end_date.month - 1]} "
                    f"{period.end_date.year}"),
                "short_label": (
                    f"{period.start_date.day} "
                    f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]}"),
                "period_start": period.start_date,
                "period_end": period.end_date,
                "is_current": period.start_date <= as_of <= period.end_date,
                "is_partial": period.end_date > as_of,
                "income": income,
                "expense": expense,
                "net": income - expense,
                **outflow,
            })

        current = next(
            (p for p in started
             if p.start_date <= as_of <= p.end_date), None)
        previous = None
        if current is not None:
            earlier = [p for p in started
                       if p.start_date < current.start_date]
            previous = earlier[-1] if earlier else None

        comparison = None
        if current is not None:
            day_n = (as_of - current.start_date).days + 1
            cur = expense_by_parent(current.start_date, as_of)
            cur_total = sum(cur["totals"].values())
            prev_total = None
            prev_window_end = None
            category_deltas: list[dict] = []
            if previous is not None:
                prev_window_end = min(
                    previous.end_date,
                    previous.start_date + timedelta(days=day_n - 1))
                prev = expense_by_parent(
                    previous.start_date, prev_window_end)
                prev_total = sum(prev["totals"].values())
                names = {**prev["names"], **cur["names"]}
                for parent_id in set(cur["totals"]) | set(prev["totals"]):
                    cur_amount = cur["totals"].get(parent_id, 0)
                    prev_amount = prev["totals"].get(parent_id, 0)
                    delta = cur_amount - prev_amount
                    if delta == 0:
                        continue
                    category_deltas.append({
                        "category_id": parent_id,
                        "name": names.get(parent_id, "Other"),
                        "current": cur_amount,
                        "previous": prev_amount,
                        "delta": delta,
                        "direction": "up" if delta > 0 else "down",
                    })
                category_deltas.sort(
                    key=lambda c: (-abs(c["delta"]), -c["current"],
                                   c["name"]))
                category_deltas = category_deltas[:5]
            delta_total = (
                cur_total - prev_total if prev_total is not None else None)
            comparison = {
                "day_n": day_n,
                "current_period_id": current.id,
                "current_start": current.start_date,
                "current_end": current.end_date,
                "current_expense": cur_total,
                "previous_period_id": previous.id if previous else None,
                "previous_start": previous.start_date if previous else None,
                "previous_window_end": prev_window_end,
                "previous_expense": prev_total,
                "delta": delta_total,
                "delta_pct": (
                    round(delta_total * 100 / prev_total, 1)
                    if prev_total else None),
                "categories": category_deltas,
            }

    return {
        "as_of": as_of,
        "has_current": current is not None,
        "has_previous": previous is not None,
        "periods": period_rows,
        "comparison": comparison,
    }


def get_custom_range(*, start: date, end: date,
                     session_factory: sessionmaker[Session] = SessionLocal) -> dict:
    """Read-only Insight custom date range (Alex 30 Dec 2026).

    Income/expense + parent-category segments + account outflow for
    tx_date in [start, end]; transfers/repayments/corrections never
    count. Snapshot (assets/debt/available) reconstructed at end.
    """
    if not isinstance(start, date) or not isinstance(end, date):
        raise KPIQueryError("start and end dates are required")
    if end < start:
        raise KPIQueryError("end must be on or after start")
    if (end - start).days > 366:
        raise KPIQueryError("range must be 367 days or less")
    with session_factory() as db:
        categories = {c.id: c for c in db.scalars(select(Category)).all()}
        def total(tx_type):
            return int(db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == tx_type,
                       Transaction.tx_date >= start,
                       Transaction.tx_date <= end)) or 0)
        income, expense = total("INCOME"), total("EXPENSE")
        outflow = _cash_outflow(db, start, end)
        seg_totals, seg_names = {}, {}
        for category_id, amount in db.execute(
                select(TransactionItem.category_id, TransactionItem.amount)
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == "EXPENSE",
                       Transaction.tx_date >= start,
                       Transaction.tx_date <= end)).all():
            cat = categories.get(category_id)
            if cat is None:
                pid, name = None, "Other"
            elif cat.parent_category_id is not None and categories.get(cat.parent_category_id):
                parent = categories[cat.parent_category_id]
                pid, name = parent.id, parent.name
            else:
                pid, name = cat.id, cat.name
            seg_names[pid] = name
            seg_totals[pid] = seg_totals.get(pid, 0) + int(amount or 0)
        segments = sorted(
            ({"category_id": k, "name": seg_names[k], "amount": v}
             for k, v in seg_totals.items() if v > 0),
            key=lambda x: -x["amount"])
        by = {}
        for aid, name, kind, delta in db.execute(
                select(Account.id, Account.name, Account.kind,
                       AccountMovement.balance_delta)
                .join(AccountMovement, AccountMovement.account_id == Account.id)
                .join(Transaction, Transaction.id == AccountMovement.transaction_id)
                .where(Transaction.tx_type == "EXPENSE",
                       Transaction.tx_date >= start,
                       Transaction.tx_date <= end)).all():
            amount = -delta if delta < 0 else (delta if kind is AccountKind.LIABILITY else 0)
            if amount <= 0:
                continue
            item = by.setdefault(aid, {"account_id": aid, "name": name, "amount": 0})
            item["amount"] += amount
        accounts = sorted(by.values(), key=lambda x: -x["amount"])
    trend = get_account_trend(as_of=end, range_="30d",
                              session_factory=session_factory)
    snap = trend["buckets"][-1] if trend["buckets"] else {}
    return {"start": start, "end": end, "income": income,
            "expense": expense, "net": income - expense, **outflow,
            "segments": segments, "accounts": accounts,
            "available": snap.get("available", 0),
            "total_assets": snap.get("total_assets", 0),
            "debt": snap.get("debt", 0)}


ACCOUNT_TREND_RANGES = ("30d", "cycles")


def get_account_trend(
    *,
    as_of: date,
    range_: str = "30d",
    account_id: int | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    """Read-only balance trend reconstructed from opening + movements.

    ``range_="30d"`` snapshots each of the last 30 calendar days;
    ``range_="cycles"`` snapshots at the end of each of the last 6
    budget periods that have started (the current cycle snapshots
    as of today and is partial). Every bucket carries three
    distinct IDR series matching get_financial_position semantics:
    ``available`` (active IDR assets, not reserved, liquid subtype),
    ``total_assets`` (all active IDR assets, reserved/investment
    included) and ``debt`` (active IDR liabilities clamped at zero
    plus the reimbursement payable). Non-IDR accounts are excluded
    from those totals (no FX conversion is invented) and reported
    in ``excluded_currencies``; a selected non-IDR account still
    returns its native-unit balance per bucket. Asset valuations
    override the movement balance from their date, exactly like
    get_financial_position. ``balance_corrections`` counts
    BALANCE_CORRECTION transactions dated inside each bucket so
    seeding/recorded-balance jumps are annotated, never presented
    as growth. No schema or write path is touched.
    """
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")
    if range_ not in ACCOUNT_TREND_RANGES:
        raise KPIQueryError(
            "range must be one of " + ", ".join(ACCOUNT_TREND_RANGES))

    descriptors: list[dict] = []
    if range_ == "30d":
        for offset in range(29, -1, -1):
            day = as_of - timedelta(days=offset)
            descriptors.append({
                "key": day.isoformat(),
                "label": (f"{day.day} "
                          f"{CASH_FLOW_MONTH_NAMES[day.month - 1]} "
                          f"{day.year}"),
                "short_label": (f"{day.day} "
                                f"{CASH_FLOW_MONTH_NAMES[day.month - 1]}"),
                "period_start": day,
                "period_end": day,
                "snapshot_date": day,
                "is_partial": day == as_of,
                "budget_period_id": None,
            })
    with session_factory() as db:
        if range_ == "cycles":
            periods = db.scalars(
                select(BudgetPeriod)
                .where(BudgetPeriod.start_date <= as_of)
                .order_by(BudgetPeriod.start_date.desc(),
                          BudgetPeriod.id.desc())
                .limit(6)
            ).all()
            for period in reversed(list(periods)):
                descriptors.append({
                    "key": f"cycle-{period.id}",
                    "label": (
                        f"{period.start_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]} "
                        f"{period.start_date.year} \u2013 "
                        f"{period.end_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.end_date.month - 1]} "
                        f"{period.end_date.year}"),
                    "short_label": (
                        f"{period.start_date.day} "
                        f"{CASH_FLOW_MONTH_NAMES[period.start_date.month - 1]}"),
                    "period_start": period.start_date,
                    "period_end": period.end_date,
                    "snapshot_date": min(period.end_date, as_of),
                    "is_partial": period.end_date > as_of,
                    "budget_period_id": period.id,
                })
        accounts = db.scalars(
            select(Account).order_by(Account.kind, Account.name,
                                     Account.id)
        ).all()
        selected = None
        if account_id is not None:
            selected = next((a for a in accounts if a.id == account_id),
                            None)
            if selected is None:
                raise KPIQueryError("account_id not found")
        movement_rows = db.execute(
            select(AccountMovement.account_id, Transaction.tx_date,
                   AccountMovement.balance_delta)
            .join(Transaction,
                  Transaction.id == AccountMovement.transaction_id)
            .where(Transaction.tx_date <= as_of)
            .order_by(Transaction.tx_date, AccountMovement.id)
        ).all()
        valuation_rows = db.execute(
            select(AssetValuation.account_id,
                   AssetValuation.valuation_date, AssetValuation.value,
                   AssetValuation.id)
            .where(AssetValuation.valuation_date <= as_of)
            .order_by(AssetValuation.valuation_date, AssetValuation.id)
        ).all()
        correction_dates = db.scalars(
            select(Transaction.tx_date)
            .where(Transaction.tx_type == "BALANCE_CORRECTION",
                   Transaction.tx_date <= as_of)
        ).all()

    movements_by_account: dict[int, list[tuple[date, int]]] = {}
    for acc_id, tx_date, delta in movement_rows:
        movements_by_account.setdefault(acc_id, []).append(
            (tx_date, int(delta or 0)))
    valuations_by_account: dict[int, list[tuple[date, int]]] = {}
    for acc_id, val_date, value, _vid in valuation_rows:
        valuations_by_account.setdefault(acc_id, []).append(
            (val_date, int(value or 0)))

    def balance_at(account, snapshot: date) -> int | None:
        if account.opening_date > snapshot:
            return None
        balance = account.opening_balance + sum(
            delta for tx_date, delta
            in movements_by_account.get(account.id, [])
            if tx_date <= snapshot)
        if account.kind is AccountKind.ASSET:
            for val_date, value in valuations_by_account.get(
                    account.id, []):
                if val_date <= snapshot:
                    balance = value
        return balance

    buckets = []
    for descriptor in descriptors:
        snapshot = descriptor["snapshot_date"]
        available = 0
        total_assets = 0
        debt = 0
        for account in accounts:
            if not account.active:
                continue
            if (account.currency or "IDR") != "IDR":
                continue
            balance = balance_at(account, snapshot)
            if balance is None:
                continue
            if account.kind is AccountKind.ASSET:
                total_assets += balance
                if not account.is_reserved and is_liquid_subtype(
                        account.subtype):
                    available += balance
            else:
                debt += max(0, balance)
        try:
            with session_factory() as _db:
                from app.services.reimbursement import (
                    reimbursement_payable_as_of,
                )
                debt += reimbursement_payable_as_of(
                    _db, snapshot)["amount"]
        except Exception:
            # Pre-migration database: no payable, no crash (same
            # guard as get_financial_position).
            pass
        window_end = min(descriptor["period_end"], as_of)
        corrections = sum(
            1 for tx_date in correction_dates
            if descriptor["period_start"] <= tx_date <= window_end)
        buckets.append({
            **descriptor,
            "available": available,
            "total_assets": total_assets,
            "debt": debt,
            "account_balance": (
                balance_at(selected, snapshot)
                if selected is not None else None),
            "balance_corrections": corrections,
        })

    excluded: dict[str, int] = {}
    for account in accounts:
        currency = account.currency or "IDR"
        if account.active and currency != "IDR":
            excluded[currency] = excluded.get(currency, 0) + 1
    return {
        "as_of": as_of,
        "range": range_,
        "buckets": buckets,
        "accounts": [{
            "id": a.id,
            "name": a.name,
            "kind": a.kind.value,
            "subtype": a.subtype,
            "currency": a.currency or "IDR",
            "reserved": bool(a.is_reserved),
            "included_in_idr_totals": (a.currency or "IDR") == "IDR",
        } for a in accounts if a.active],
        "selected_account": (
            {"id": selected.id, "name": selected.name,
             "kind": selected.kind.value,
             "currency": selected.currency or "IDR"}
            if selected is not None else None),
        "excluded_currencies": [
            {"currency": currency, "account_count": count}
            for currency, count in sorted(excluded.items())],
    }


def get_monthly_flow_diagram(
    *,
    as_of: date,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    """Read-only current-month cash-flow diagram figures (Phase E).

    Opening/closing are available-balance snapshots (liquid,
    unreserved IDR — same definition as the hero). Income/expense
    count INCOME/EXPENSE items only. Transfers are reported
    separately as their net effect on available-eligible accounts
    (a transfer between two available accounts nets to zero; money
    moved to a reserved/investment account is negative here) and
    are never income or expense. ``other_movements`` is the exact
    residual that reconciles opening to closing: liability
    repayments, balance corrections, opening balances, valuations,
    and income/expense that never touched an available account
    (e.g. credit-card expense). Nothing is estimated:
    closing == opening + income - expense + transfers_net + other.
    """
    if not isinstance(as_of, date):
        raise KPIQueryError("A deterministic as_of date is required")
    month_start = as_of.replace(day=1)
    opening = get_financial_position(
        as_of=month_start - timedelta(days=1),
        clamp_negative_liabilities=True,
        session_factory=session_factory)["available_balance"]
    closing = get_financial_position(
        as_of=as_of, clamp_negative_liabilities=True,
        session_factory=session_factory)["available_balance"]
    with session_factory() as db:
        def _items(tx_type: str) -> int:
            return int(db.scalar(
                select(func.coalesce(func.sum(TransactionItem.amount), 0))
                .join(Transaction,
                      Transaction.id == TransactionItem.transaction_id)
                .where(Transaction.tx_type == tx_type,
                       Transaction.tx_date >= month_start,
                       Transaction.tx_date <= as_of)) or 0)
        income = _items("INCOME")
        expense = _items("EXPENSE")
        # Net transfer effect on accounts that count as available
        # today (active, IDR, unreserved, liquid subtype).
        eligible = [
            a.id for a in db.scalars(select(Account)).all()
            if a.kind is AccountKind.ASSET and a.active
            and (a.currency or "IDR") == "IDR" and not a.is_reserved
            and is_liquid_subtype(a.subtype)
        ]
        transfers_net = transfers_in = transfers_out = 0
        if eligible:
            deltas = db.scalars(
                select(AccountMovement.balance_delta)
                .join(Transaction,
                      Transaction.id == AccountMovement.transaction_id)
                .where(Transaction.tx_type == "TRANSFER",
                       Transaction.tx_date >= month_start,
                       Transaction.tx_date <= as_of,
                       AccountMovement.account_id.in_(eligible))
            ).all()
            transfers_net = int(sum(deltas))
            transfers_in = int(sum(d for d in deltas if d > 0))
            transfers_out = int(-sum(d for d in deltas if d < 0))
    other = closing - opening - income + expense - transfers_net
    return {
        "label": month_start.strftime("%b %Y"),
        "period_start": month_start,
        "as_of": as_of,
        "is_partial": True,
        "opening_available": int(opening),
        "income": income,
        "expense": expense,
        "surplus": income - expense,
        "transfers_net": transfers_net,
        "transfers_in": transfers_in,
        "transfers_out": transfers_out,
        "other_movements": int(other),
        "closing_available": int(closing),
    }


@dataclass(frozen=True)
class KPIResult:
    net_worth: int
    cashflow: int
    spending: int
    available_money: int
    available_balance: int = 0
    income: int = 0
    expense: int = 0
    net_cash_flow: int = 0
    reimbursement_payable: int = 0


def get_account_balance(
    account_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise KPIQueryError("Account does not exist")
        movement_total = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                AccountMovement.account_id == account_id
            )
        )
        return account.opening_balance + movement_total


def get_account_balances(
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        accounts = db.scalars(
            select(Account).where(
                Account.active.is_(True),
                Account.kind == AccountKind.ASSET,
                Account.is_reserved.is_(False),
            )
        ).all()
        if accounts:
            movement_totals = dict(
                db.execute(
                    select(
                        AccountMovement.account_id,
                        func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                    ).where(
                        AccountMovement.account_id.in_([account.id for account in accounts])
                    ).group_by(AccountMovement.account_id)
                ).all()
            )
        else:
            movement_totals = {}

    balances = [
        {
            "id": account.id,
            "name": account.name,
            "kind": account.kind.value,
            "is_reserved": account.is_reserved,
            "active": account.active,
            "current_balance": account.opening_balance
            + movement_totals.get(account.id, 0),
            "currency": account.currency or "IDR",
        }
        for account in accounts
    ]
    balances.sort(key=lambda item: (-item["current_balance"], item["name"].casefold(), item["id"]))

    max_absolute_balance = max(
        (abs(item["current_balance"]) for item in balances
         if item["currency"] == "IDR"),
        default=0,
    )
    for item in balances:
        balance = item["current_balance"]
        item["width_percent"] = (
            round(abs(balance) * 100 / max_absolute_balance, 2)
            if balance != 0 and max_absolute_balance > 0
            else 0
        )
        item["balance_state"] = (
            "positive" if balance > 0
            else "negative" if balance < 0
            else "zero"
        )
    return balances


def get_kpis(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    as_of: date | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> KPIResult:
    if as_of is not None:
        start_date = date(as_of.year, as_of.month, 1)
        end_date = as_of
    if start_date is None or end_date is None:
        raise KPIQueryError("Reporting start and end dates are required")
    if start_date > end_date:
        raise KPIQueryError("Reporting start date must not be after end date")

    with session_factory() as db:
        accounts = db.scalars(select(Account)).all()
        movement_totals = dict(
            db.execute(
                select(
                    AccountMovement.account_id,
                    func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                ).group_by(AccountMovement.account_id)
            ).all()
        )

        net_worth = 0
        available_money = 0
        for account in accounts:
            if (account.currency or "IDR") != "IDR":
                continue
            balance = account.opening_balance + movement_totals.get(account.id, 0)
            if account.kind is AccountKind.ASSET:
                net_worth += balance
                if (account.active and not account.is_reserved
                        and is_liquid_subtype(account.subtype)):
                    available_money += balance
            else:
                net_worth -= balance

        spending = db.scalar(
            select(func.coalesce(func.sum(TransactionItem.amount), 0))
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .where(
                Transaction.tx_type == "EXPENSE",
                Transaction.tx_date >= start_date,
                Transaction.tx_date <= end_date,
            )
        )
        income = db.scalar(
            select(func.coalesce(func.sum(TransactionItem.amount), 0))
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .where(
                Transaction.tx_type == "INCOME",
                Transaction.tx_date >= start_date,
                Transaction.tx_date <= end_date,
            )
        )
        cashflow = db.scalar(
            select(func.coalesce(func.sum(AccountMovement.balance_delta), 0))
            .join(Transaction, Transaction.id == AccountMovement.transaction_id)
            .join(Account, Account.id == AccountMovement.account_id)
            .where(
                Account.kind == AccountKind.ASSET,
                Account.currency == "IDR",
                Transaction.tx_date >= start_date,
                Transaction.tx_date <= end_date,
            )
        )

    try:
        with session_factory() as _db:
            from app.services.reimbursement import (
                reimbursement_payable_as_of,
            )
            _payable = reimbursement_payable_as_of(
                _db, as_of or end_date)["amount"]
    except Exception:
        _payable = 0
    return KPIResult(
        net_worth=net_worth - _payable,
        reimbursement_payable=_payable,
        cashflow=cashflow,
        spending=spending,
        available_money=available_money,
        available_balance=available_money,
        income=income,
        expense=spending,
        net_cash_flow=cashflow,
    )