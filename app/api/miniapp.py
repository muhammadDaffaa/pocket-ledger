"""Telegram Mini App API: initData-validated read summary.

The Mini App is exposed publicly through Tailscale Funnel, so every
request must carry raw Telegram initData whose HMAC signature is
verified server-side against the bot token, with auth_date freshness
and the same numeric allowlist as the bot. initDataUnsafe is never
trusted. Read-only for now; writes stay in the bot wizard.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qsl

from dotenv import dotenv_values
from fastapi import (APIRouter, Depends, File, Header,
                     HTTPException, UploadFile)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.catalog import list_transactions
from app.services.catalog import list_budget_periods
from app.services.kpis import get_financial_position, get_pay_cycle_trend
from app.services.planning import get_budget_health, list_savings_goals

router = APIRouter(prefix="/api/miniapp", tags=["MiniApp"])
MAX_AUTH_AGE_SECONDS = 3600


def _bot_config() -> tuple[list[str], set[int]]:
    """Environment-locked bot config: Production API accepts only
    Production-bot initData, TEST API only TEST-bot initData. A
    cross-environment session must never write the other ledger."""
    tokens: list[str] = []
    allowed: set[int] = set()
    env = os.getenv("POCKET_LEDGER_ENV", "").strip().lower()
    name = (".env.telegram.prod.local" if env in {"prod", "production"}
            else ".env.telegram.local")
    for name in (name,):
        values = dotenv_values(Path(name))
        token = values.get("TELEGRAM_BOT_TOKEN") or ""
        if token and "PASTE" not in token:
            tokens.append(token)
        raw_ids = values.get("TELEGRAM_ALLOWED_USER_IDS") or ""
        allowed |= {int(x) for x in raw_ids.replace(";", ",").split(",")
                    if x.strip().isdigit()}
    return tokens, allowed


def validate_init_data(init_data: str, bot_token: str) -> dict:
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", "")
    if not received_hash:
        raise HTTPException(401, "Missing initData hash")
    check_string = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", bot_token.encode(),
                      hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise HTTPException(401, "Invalid initData signature")
    auth_date = int(pairs.get("auth_date", "0") or 0)
    if abs(time.time() - auth_date) > MAX_AUTH_AGE_SECONDS:
        raise HTTPException(401, "initData expired")
    try:
        user = json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        raise HTTPException(401, "Invalid initData user")
    return user



def _environment() -> str:
    return "production" if os.getenv("POCKET_LEDGER_ENV", "").strip().lower() == "production" else "test"

def _history_items(history: list[dict]) -> list[dict]:
    """Mini App history row shape (shared by summary + paged history)."""
    return [
        {**{k: v for k, v in tx.items() if k != "edit_token"},
         "category_id": (tx["items"][0]["category_id"]
                         if tx.get("items") else None)}
        for tx in history
    ]


def _debt_health(session_factory) -> dict | None:
    # Deterministic zero-token debt-vs-income (28 Dec 2026); a
    # pre-migration DB must not break the whole summary.
    try:
        from app.services.debt_health import get_debt_health
        return get_debt_health(session_factory=session_factory)
    except Exception:
        return None


@router.get("/summary")
def miniapp_summary(
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    tokens, allowed = _bot_config()
    if not tokens:
        raise HTTPException(503, "Mini App not configured")
    user = _validate_any(x_telegram_init_data, tokens)
    if user.get("id") not in allowed:
        raise HTTPException(403, "Access denied")
    position = get_financial_position(as_of=date.today(),
                                      session_factory=session_factory)
    history = list_transactions(limit=10, offset=0,
                                session_factory=session_factory)
    from app.models.domain import Transaction as _HistoryTx
    with session_factory() as _db:
        recent_total = int(_db.scalar(
            select(func.count()).select_from(_HistoryTx)) or 0)
    today = date.today()
    periods = list_budget_periods(start_date=today, end_date=today, limit=1,
                                  session_factory=session_factory)
    budget = None
    goals: list = []
    if periods:
        budget = {"period": periods[0],
                  **get_budget_health(periods[0]["id"],
                                      session_factory=session_factory)}
        goals = list_savings_goals(periods[0]["id"],
                                   session_factory=session_factory)
        _enrich_budget_children(budget, periods[0]["id"], session_factory)
    from app.models.domain import BudgetConfig as _BC
    with session_factory() as _db:
        _cfg = _db.get(_BC, 1)
    budget_config = ({"cycle_type": _cfg.cycle_type.value,
                      "payday_anchor": _cfg.payday_anchor} if _cfg else None)
    monthly = get_pay_cycle_trend(as_of=today, mode="CALENDAR_MONTH",
                                  cycle_count=6, session_factory=session_factory)
    _m = today.year * 12 + today.month - 1 - 2
    _y, _mo = _m // 12, _m % 12 + 1
    _min = date(_y, _mo, min(today.day, monthrange(_y, _mo)[1]))
    _window = list_budget_periods(
        start_date=_min, end_date=today + timedelta(days=140), limit=12,
        session_factory=session_factory)
    _sorted = sorted(_window, key=lambda w: w["start_date"])
    _future = [w for w in _sorted if w["start_date"] > today]
    _window = [w for w in _sorted if w["start_date"] <= today] + _future[:3]
    with session_factory() as _db:
        from app.models.domain import Transaction as _Tx
        _tx_counts = dict(_db.execute(
            select(_Tx.budget_period_id, func.count(_Tx.id))
            .where(_Tx.budget_period_id.is_not(None))
            .group_by(_Tx.budget_period_id)).all()) if _window else {}
    budget_periods = [{
        "id": w["id"],
        "start_date": w["start_date"].isoformat(),
        "end_date": w["end_date"].isoformat(),
        "overall_limit": w["overall_limit"],
        "is_current": w["start_date"] <= today <= w["end_date"],
        "tx_count": int(_tx_counts.get(w["id"], 0) or 0),
    } for w in sorted(_window, key=lambda w: w["start_date"])]
    _planning = [bp for bp in budget_periods
                 if bp["is_current"] or bp["start_date"] > today.isoformat()]
    _future = [bp for bp in _planning if not bp["is_current"]][:3]
    _planning = [bp for bp in _planning if bp["is_current"]] + _future
    budgets = []
    for bp in _planning:
        entry = {"period": bp,
                 **get_budget_health(bp["id"], session_factory=session_factory)}
        _enrich_budget_children(entry, bp["id"], session_factory)
        budgets.append(entry)
    # Planning meta so the UI can offer "create next cycle" (with its
    # exact dates) even before any period is active, and can show the
    # active period that would be created from a future-only state.
    from app.models.domain import BudgetPeriod as _BP2
    from app.services.budgets import budget_period_dates as _bp_dates
    from app.services.budgets import next_budget_period_dates as _next_dates
    from app.services.planning import MAX_FUTURE_BUDGET_PERIODS as _MAX_FUTURE
    with session_factory() as _db:
        _all_periods = _db.scalars(
            select(_BP2).order_by(_BP2.start_date, _BP2.id)).all()
        _cfg_row = _db.get(_BC, 1)
    _future_count = sum(1 for w in _all_periods if w.start_date > today)
    _has_active = any(w.start_date <= today <= w.end_date
                      for w in _all_periods)
    _next_start = _next_end = _active_start = _active_end = None
    if _cfg_row is not None and _all_periods:
        _latest = max(_all_periods,
                      key=lambda w: (w.end_date, w.start_date, w.id))
        _ns, _ne = _next_dates(previous_end_date=_latest.end_date,
                               cycle_type=_cfg_row.cycle_type,
                               payday_anchor=_cfg_row.payday_anchor)
        _next_start, _next_end = _ns.isoformat(), _ne.isoformat()
    if _cfg_row is not None and not _has_active:
        _as, _ae = _bp_dates(cycle_type=_cfg_row.cycle_type,
                             payday_anchor=_cfg_row.payday_anchor,
                             reference_date=today)
        _active_start, _active_end = _as.isoformat(), _ae.isoformat()
    budget_planning = {
        "has_active": _has_active,
        "future_count": _future_count,
        "max_future": _MAX_FUTURE,
        "can_create_next": bool(_all_periods)
        and _future_count < _MAX_FUTURE,
        "next_start_date": _next_start,
        "next_end_date": _next_end,
        "active_start_date": _active_start,
        "active_end_date": _active_end,
    }
    # Recurring obligations calendar over the active period window
    # (payday 25th-24th); falls back to the configured cycle dates
    # when no period row covers today yet.
    from app.services.recurring import recurring_calendar as _recurring
    if periods:
        _win_start = periods[0]["start_date"]
        _win_end = periods[0]["end_date"]
        if isinstance(_win_start, str):
            _win_start = date.fromisoformat(_win_start)
            _win_end = date.fromisoformat(_win_end)
    elif _cfg is not None:
        _win_start, _win_end = _bp_dates(
            cycle_type=_cfg.cycle_type,
            payday_anchor=_cfg.payday_anchor, reference_date=today)
    else:
        _win_start = date(today.year, today.month, 1)
        _win_end = date(today.year, today.month,
                        monthrange(today.year, today.month)[1])
    _payday = _recurring(period_start=_win_start, period_end=_win_end,
                         today=today, session_factory=session_factory)
    # Calendar-month view (Alex UAT 15 Dec 2026: default view);
    # payday view keeps the 25th-24th period window above.
    _cal_start = date(today.year, today.month, 1)
    _cal_end = date(today.year, today.month,
                    monthrange(today.year, today.month)[1])
    _calendar = _recurring(period_start=_cal_start, period_end=_cal_end,
                           today=today, session_factory=session_factory)
    recurring = {**_payday,
                 "views": {"calendar": _calendar, "payday": _payday}}
    return {
        "recurring": recurring,
        "environment": _environment(),
        "user": {"first_name": user.get("first_name", "")},
        "position": position,
        "budget": budget,
        "budgets": budgets,
        "budget_periods": budget_periods,
        "budget_planning": budget_planning,
        "budget_config": budget_config,
        "goals": goals,
        "monthly": monthly.get("buckets", []),
        "recent": _history_items(history),
        "recent_total": recent_total,
        "reimbursement": position.get("reimbursement_payable"),
        "dividend": _dividend_summary(session_factory),
        "debt_health": _debt_health(session_factory),
    }



@router.get("/transactions/history")
def miniapp_transaction_history(
    page: int = 1,
    page_size: int = 5,
    q: str = "",
    tx_type: str = "",
    account_id: int | None = None,
    category_id: int | None = None,
    start_date: str = "",
    end_date: str = "",
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Paged transaction history, newest first (Alex 19 Dec 2026).

    UI v2 Fase 4 read-only filters: q (description/counterparty/
    category search), tx_type, account_id, category_id (parent
    matches subcategories). daily_subtotals are backend-computed
    per date on the returned page: income/expense item totals,
    transfers excluded from both. Read-only; same initData auth.
    """
    _authorize(x_telegram_init_data)
    if page < 1:
        raise HTTPException(422, "page must be at least 1")
    if not 1 <= page_size <= 20:
        raise HTTPException(422, "page_size must be between 1 and 20")
    if len(q) > 100:
        raise HTTPException(422, "q must be at most 100 characters")
    from app.models.domain import TransactionType as _TxType
    type_filter = None
    if tx_type:
        try:
            type_filter = _TxType(tx_type.strip().upper())
        except ValueError:
            raise HTTPException(
                422, "tx_type must be one of "
                + ", ".join(t.value for t in _TxType))
    if account_id is not None and account_id < 1:
        raise HTTPException(422, "account_id must be positive")
    if category_id is not None and category_id < 1:
        raise HTTPException(422, "category_id must be positive")
    from datetime import date as _date
    try:
        start_d = _date.fromisoformat(start_date) if start_date else None
        end_d = _date.fromisoformat(end_date) if end_date else None
    except ValueError:
        raise HTTPException(422, "start_date/end_date must be YYYY-MM-DD")
    if start_d and end_d and end_d < start_d:
        raise HTTPException(422, "end_date must be on or after start_date")
    from app.services.catalog import count_transactions
    total = count_transactions(
        start_date=start_d, end_date=end_d, tx_type=type_filter, search=q.strip() or None,
        account_id=account_id, category_id=category_id,
        session_factory=session_factory)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    history = list_transactions(
        limit=page_size, offset=(page - 1) * page_size,
        start_date=start_d, end_date=end_d, tx_type=type_filter, search=q.strip() or None,
        account_id=account_id, category_id=category_id,
        session_factory=session_factory)
    items = _history_items(history)
    daily: dict[str, dict] = {}
    for tx in items:
        day = tx["tx_date"]
        day_key = day.isoformat() if hasattr(day, "isoformat") else str(day)
        bucket = daily.setdefault(day_key, {
            "tx_date": day_key, "income": 0, "expense": 0, "net": 0})
        item_total = sum(int(i.get("amount") or 0)
                         for i in tx.get("items") or [])
        if tx["tx_type"] == "INCOME":
            bucket["income"] += item_total
        elif tx["tx_type"] == "EXPENSE":
            bucket["expense"] += item_total
        bucket["net"] = bucket["income"] - bucket["expense"]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "daily_subtotals": [daily[k] for k in sorted(daily, reverse=True)],
    }


@router.get("/insights/cashflow")
def miniapp_insights_cashflow(
    period: str = "6m",
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only Insights cash-flow buckets (V2.2 Phase D).

    Additive endpoint: period=7d|30d daily buckets, 3m|6m|12m
    calendar-month buckets. Income/expense count INCOME/EXPENSE
    items only — transfers are neither. No schema or write change;
    Production needs a backend deploy before non-6m periods work
    there (the UI seeds 6m from the summary payload). Same
    initData auth as summary."""
    _authorize(x_telegram_init_data)
    from app.services.kpis import CASHFLOW_PERIODS, get_cashflow_series
    if period not in CASHFLOW_PERIODS:
        raise HTTPException(
            422, "period must be one of " + ", ".join(CASHFLOW_PERIODS))
    result = get_cashflow_series(as_of=date.today(), period=period,
                                 session_factory=session_factory)
    return {
        "period": result["period"],
        "as_of": result["as_of"].isoformat(),
        "buckets": [{
            **b,
            "period_start": b["period_start"].isoformat(),
            "period_end_exclusive": b["period_end_exclusive"].isoformat(),
        } for b in result["buckets"]],
    }


@router.get("/insights/expense-by-category")
def miniapp_insights_expense_by_category(
    months: int = 12,
    mode: str = "month",
    cycles: int = 6,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only expense stacked by parent category.

    Additive endpoint (chart upgrade, 28 Dec 2026; Cycle/Month
    toggle 29 Dec 2026): mode=cycle buckets by assigned
    budget_period_id over the last `cycles` budget periods (the
    Insights default, aligned with budget ceilings); mode=month
    buckets by calendar month of tx_date over the last `months`
    months. EXPENSE items only, subcategory amounts roll up to the
    parent category, top 5 categories by window total plus one
    "Other" segment. Transfers/income never count.
    avg_per_active_bucket divides by buckets carrying expense.
    No schema or write change. Same initData auth as summary."""
    _authorize(x_telegram_init_data)
    if not 1 <= months <= 24:
        raise HTTPException(422, "months must be between 1 and 24")
    if not 1 <= cycles <= 12:
        raise HTTPException(422, "cycles must be between 1 and 12")
    if mode not in ("cycle", "month"):
        raise HTTPException(422, "mode must be cycle or month")
    from app.services.kpis import get_expense_by_category
    result = get_expense_by_category(as_of=date.today(), months=months,
                                     mode=mode, cycles=cycles,
                                     session_factory=session_factory)
    return {
        "as_of": result["as_of"].isoformat(),
        "mode": result["mode"],
        "months": result["months"],
        "cycles": result["cycles"],
        "bucket_count": result["bucket_count"],
        "active_buckets": result["active_buckets"],
        "avg_per_active_bucket": result["avg_per_active_bucket"],
        "total": result["total"],
        "categories": result["categories"],
        "buckets": [{
            **b,
            "period_start": b["period_start"].isoformat(),
            "period_end": b["period_end"].isoformat(),
        } for b in result["buckets"]],
    }


@router.get("/insights/account-trend")
def miniapp_insights_account_trend(
    range: str = "30d",
    account_id: int | None = None,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only balance trend (29 Dec 2026).

    range=30d snapshots the last 30 days; range=cycles snapshots
    at the end of the last 6 budget periods. Each bucket carries
    available / total_assets / debt IDR series reconstructed from
    opening balances + movements (non-IDR accounts excluded from
    the IDR totals, never FX-converted), the selected account's
    native balance when account_id is given, and the count of
    balance corrections dated inside the bucket so seeding jumps
    are labelled recorded balance, not growth. No schema or write
    change. Same initData auth as summary."""
    _authorize(x_telegram_init_data)
    if range not in ("30d", "cycles"):
        raise HTTPException(422, "range must be 30d or cycles")
    from app.services.kpis import KPIQueryError, get_account_trend
    try:
        result = get_account_trend(as_of=date.today(), range_=range,
                                   account_id=account_id,
                                   session_factory=session_factory)
    except KPIQueryError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "as_of": result["as_of"].isoformat(),
        "range": result["range"],
        "accounts": result["accounts"],
        "selected_account": result["selected_account"],
        "excluded_currencies": result["excluded_currencies"],
        "buckets": [{
            **b,
            "period_start": b["period_start"].isoformat(),
            "period_end": b["period_end"].isoformat(),
            "snapshot_date": b["snapshot_date"].isoformat(),
        } for b in result["buckets"]],
    }


@router.get("/insights/monthly-flow")
def miniapp_insights_monthly_flow(
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only current-month flow diagram figures (V2.2 Phase E).

    Additive endpoint, same initData auth as summary, no schema or
    write change. Transfers are a separate net figure, never
    income/expense; an exact residual reconciles opening to
    closing available. Production needs a backend deploy before
    this works there — the UI falls back to summary figures with
    the transfer node marked MISSING until then."""
    _authorize(x_telegram_init_data)
    from app.services.kpis import get_monthly_flow_diagram
    result = get_monthly_flow_diagram(as_of=date.today(),
                                      session_factory=session_factory)
    return {
        **result,
        "period_start": result["period_start"].isoformat(),
        "as_of": result["as_of"].isoformat(),
    }


@router.get("/insights/period-comparison")
def miniapp_insights_period_comparison(
    periods: int = 6,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only payday-period comparison (UI v2 Fase 3).

    Additive endpoint, same initData auth as summary, no schema or
    write change. Last up to 6 started budget periods with
    income/expense (transfers never count), plus the current period
    vs the previous period at the same day N: total expense delta
    and top-5 parent-category deltas, all computed server-side.
    Older backends 404 — the UI shows an honest unavailable state.
    """
    _authorize(x_telegram_init_data)
    if not 1 <= periods <= 6:
        raise HTTPException(422, "periods must be between 1 and 6")
    from app.services.kpis import get_period_comparison
    result = get_period_comparison(as_of=date.today(), periods=periods,
                                   session_factory=session_factory)
    comp = result["comparison"]
    return {
        "as_of": result["as_of"].isoformat(),
        "has_current": result["has_current"],
        "has_previous": result["has_previous"],
        "periods": [{
            **p,
            "period_start": p["period_start"].isoformat(),
            "period_end": p["period_end"].isoformat(),
        } for p in result["periods"]],
        "comparison": None if comp is None else {
            **comp,
            "current_start": comp["current_start"].isoformat(),
            "current_end": comp["current_end"].isoformat(),
            "previous_start": (comp["previous_start"].isoformat()
                               if comp["previous_start"] else None),
            "previous_window_end": (
                comp["previous_window_end"].isoformat()
                if comp["previous_window_end"] else None),
        },
    }


@router.get("/insights/account-breakdown")
def miniapp_insights_account_breakdown(
    budget_period_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Expense outflow by funding account for one budget period.

    Read-only. Asset outflow is negative movement; liability
    (credit card) outflow is positive debt movement. Transfers
    and repayments never count (EXPENSE only)."""
    _authorize(x_telegram_init_data)
    from app.models.domain import (Account, AccountKind,
                                   AccountMovement, BudgetPeriod,
                                   Transaction, TransactionType)
    with session_factory() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise HTTPException(404, "budget period not found")
        rows = db.execute(
            select(Account.id, Account.name, Account.kind,
                   AccountMovement.balance_delta)
            .join(AccountMovement,
                  AccountMovement.account_id == Account.id)
            .join(Transaction,
                  Transaction.id == AccountMovement.transaction_id)
            .where(Transaction.budget_period_id == budget_period_id,
                   Transaction.tx_type == TransactionType.EXPENSE)
        ).all()
    by: dict[int, dict] = {}
    for aid, name, kind, delta in rows:
        amount = -delta if delta < 0 else (
            delta if str(kind).endswith("LIABILITY") else 0)
        if amount <= 0:
            continue
        item = by.setdefault(aid, {"account_id": aid, "name": name,
                                   "amount": 0})
        item["amount"] += amount
    items = sorted(by.values(), key=lambda x: -x["amount"])
    return {"budget_period_id": budget_period_id,
            "period_start": period.start_date.isoformat(),
            "period_end": period.end_date.isoformat(),
            "total": sum(x["amount"] for x in items), "items": items}


@router.get("/insights/custom-range")
def miniapp_insights_custom_range(
    start: str,
    end: str,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Read-only custom date range for Insight (30 Dec 2026)."""
    _authorize(x_telegram_init_data)
    from datetime import date as _date
    from app.services.kpis import KPIQueryError, get_custom_range
    try:
        result = get_custom_range(
            start=_date.fromisoformat(start), end=_date.fromisoformat(end),
            session_factory=session_factory)
    except (ValueError, KPIQueryError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**result, "start": result["start"].isoformat(),
            "end": result["end"].isoformat()}

@router.get("/recurring-calendar")
def miniapp_recurring_calendar(
    view: str = "calendar",
    month: str = "",
    offset: int = 0,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """One recurring-obligations calendar window (Alex 15 Dec 2026:
    selectable calendar months). Read-only; same initData auth as
    summary. view=calendar&month=YYYY-MM picks a calendar month;
    view=payday&offset=N shifts the payday period by N cycles."""
    _authorize(x_telegram_init_data)
    if view not in ("calendar", "payday"):
        raise HTTPException(422, "view must be calendar or payday")
    if not -24 <= offset <= 24:
        raise HTTPException(422, "offset must be between -24 and 24")
    today = date.today()
    from app.services.recurring import recurring_calendar as _recurring
    if view == "calendar":
        if month:
            parts = month.split("-")
            if (len(parts) != 2 or len(parts[0]) != 4
                    or len(parts[1]) != 2
                    or not parts[0].isdigit() or not parts[1].isdigit()
                    or not 2000 <= int(parts[0]) <= 2100
                    or not 1 <= int(parts[1]) <= 12):
                raise HTTPException(422, "month must be YYYY-MM")
            base = int(parts[0]) * 12 + int(parts[1]) - 1
        else:
            base = today.year * 12 + today.month - 1
        absolute = base + offset
        year, mon = absolute // 12, absolute % 12 + 1
        start = date(year, mon, 1)
        end = date(year, mon, monthrange(year, mon)[1])
        selected = f"{year:04d}-{mon:02d}"
    else:
        if month:
            raise HTTPException(422, "month only applies to calendar view")
        from app.models.domain import BudgetConfig as _BC
        from app.services.budgets import budget_period_dates as _bp_dates
        from app.models.domain import BudgetCycleType as _BCT
        with session_factory() as _db:
            _cfg = _db.get(_BC, 1)
        anchor = (_cfg.payday_anchor if _cfg is not None
                  and _cfg.cycle_type is _BCT.PAYDAY
                  and _cfg.payday_anchor else 25)
        absolute = today.year * 12 + today.month - 1 + offset
        year, mon = absolute // 12, absolute % 12 + 1
        reference = date(year, mon,
                         min(today.day, monthrange(year, mon)[1]))
        start, end = _bp_dates(cycle_type=_BCT.PAYDAY,
                               payday_anchor=anchor,
                               reference_date=reference)
        selected = f"{start.year:04d}-{start.month:02d}"
    payload = _recurring(period_start=start, period_end=end, today=today,
                         session_factory=session_factory)
    return {**payload, "view": view, "month": selected,
            "offset": offset,
            "is_current": start <= today <= end}


def _enrich_budget_children(budget: dict, period_id: int, session_factory) -> None:
    """Children now come from get_budget_health (Expense + Allocation
    subcategories with split actuals and linked accounts); kept as a
    no-op so summary call sites stay unchanged."""
    return
import os
from typing import Literal

from pydantic import BaseModel, Field

from app.models.domain import Category
from app.services.catalog import list_categories
from app.services.transactions import (
    IdempotencyConflictError,
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
    create_income,
    create_liability_repayment,
    create_transfer,
)


class MiniAppTransaction(BaseModel):
    tx_type: Literal["EXPENSE", "INCOME", "TRANSFER", "LIABILITY_REPAYMENT"]
    amount: int = Field(gt=0)
    account_id: int
    to_account_id: int | None = None
    category_id: int | None = None
    # Allocation intent tag: TRANSFER / LIABILITY_REPAYMENT only.
    allocation_category_id: int | None = None
    description: str | None = None
    tx_date: date | None = None
    budget_period_id: int | None = None
    recurring_obligation_id: int | None = None
    recurring_due_date: date | None = None
    recurring_settles: bool = False
    idempotency_key: str = Field(min_length=16, max_length=128)


def _validate_any(init_data: str, tokens: list[str]) -> dict:
    last: HTTPException | None = None
    for token in tokens:
        try:
            return validate_init_data(init_data, token)
        except HTTPException as exc:
            # An expired-but-validly-signed initData (right bot, session
            # older than MAX_AUTH_AGE_SECONDS) must not be masked by the
            # other bot token's signature failure: the client maps the
            # expired detail to a friendly "reopen the Mini App" message.
            # Auth itself is unchanged — still rejected either way.
            if exc.detail == "initData expired":
                raise
            last = exc
    raise last or HTTPException(401, "Invalid initData")


def _authorize(init_data: str) -> dict:
    tokens, allowed = _bot_config()
    if not tokens:
        raise HTTPException(503, "Mini App not configured")
    user = _validate_any(init_data, tokens)
    if user.get("id") not in allowed:
        raise HTTPException(403, "Access denied")
    return user


@router.get("/form-data")
def miniapp_form_data(
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    today = date.today()
    periods = list_budget_periods(start_date=today, end_date=today, limit=1,
                                  session_factory=session_factory)
    _m = today.year * 12 + today.month - 1 - 2
    _y, _mo = _m // 12, _m % 12 + 1
    min_date = date(_y, _mo, min(today.day, monthrange(_y, _mo)[1]))
    window = list_budget_periods(
        start_date=min_date, end_date=today + timedelta(days=62), limit=12,
        session_factory=session_factory)
    budget_periods = [{
        "id": w["id"],
        "start_date": w["start_date"].isoformat(),
        "end_date": w["end_date"].isoformat(),
        "overall_limit": w["overall_limit"],
        "is_current": w["start_date"] <= today <= w["end_date"],
    } for w in sorted(window, key=lambda w: w["start_date"])]
    from app.services.reimbursement import get_wife_gift_setting
    return {
        "environment": _environment(),
        "categories": list_categories(session_factory=session_factory),
        "wife_gift": get_wife_gift_setting(
            session_factory=session_factory),
        "budget_period_id": periods[0]["id"] if periods else None,
        "budget_periods": budget_periods,
        "writes_enabled": os.getenv(
            "POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "0") == "1",
    }


@router.post("/transactions", status_code=201)
def miniapp_create_transaction(
    payload: MiniAppTransaction,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    if os.getenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "0") != "1":
        raise HTTPException(403, "Mini App writes are disabled")
    tx_date = payload.tx_date or date.today()
    today = date.today()
    if tx_date > today:
        raise HTTPException(422, "Transaction date cannot be in the future")
    _m = today.year * 12 + today.month - 1 - 2
    _y, _mo = _m // 12, _m % 12 + 1
    min_date = date(_y, _mo, min(today.day, monthrange(_y, _mo)[1]))
    if tx_date < min_date:
        raise HTTPException(
            422, f"Backdating is limited to 2 months — earliest {min_date.isoformat()}")
    desc = (payload.description or "").strip() or None
    # Explicit cycle assignment (Alex, 23 Dec 2026): a chosen
    # cycle wins even before payday / outside tx_date window.
    # Unchosen defaults to the cycle covering tx_date.
    if payload.budget_period_id is not None:
        chosen = [w for w in list_budget_periods(
            start_date=min_date, end_date=today + timedelta(days=62),
            limit=12, session_factory=session_factory)
            if w["id"] == payload.budget_period_id]
        if not chosen:
            raise HTTPException(
                422, "That budget period was not found / is outside the 2-month window")
        assigned_period_id = chosen[0]["id"]
    else:
        covering = list_budget_periods(
            start_date=tx_date, end_date=tx_date, limit=1,
            session_factory=session_factory)
        assigned_period_id = covering[0]["id"] if covering else None
    if payload.recurring_settles \
            and payload.recurring_obligation_id is None:
        raise HTTPException(
            422, "Marking a bill paid in full needs a recurring "
                 "obligation link")
    if payload.recurring_obligation_id is not None and payload.tx_type not in (
        "EXPENSE", "LIABILITY_REPAYMENT"
    ):
        raise HTTPException(
            422, "Only expense and liability repayments can "
                 "settle a recurring obligation")
    if payload.allocation_category_id is not None and payload.tx_type not in (
        "TRANSFER", "LIABILITY_REPAYMENT"
    ):
        raise HTTPException(
            422, "Only transfers and liability repayments can "
                 "carry an allocation tag")
    try:
        if payload.tx_type == "LIABILITY_REPAYMENT":
            if not payload.to_account_id or payload.to_account_id == payload.account_id:
                raise HTTPException(422, "Choose the liability account to repay")
            tx_id = create_liability_repayment(
                idempotency_key=payload.idempotency_key, tx_date=tx_date,
                budget_period_id=assigned_period_id,
                asset_account_id=payload.account_id,
                liability_account_id=payload.to_account_id,
                amount=payload.amount, description=desc,
                allocation_category_id=payload.allocation_category_id,
                recurring_obligation_id=payload.recurring_obligation_id,
                recurring_due_date=payload.recurring_due_date,
                recurring_settles=payload.recurring_settles,
                session_factory=session_factory)
        elif payload.tx_type == "TRANSFER":
            if not payload.to_account_id or payload.to_account_id == payload.account_id:
                raise HTTPException(422, "Choose a different destination account")
            tx_id = create_transfer(
                idempotency_key=payload.idempotency_key, tx_date=tx_date,
                budget_period_id=assigned_period_id,
                source_account_id=payload.account_id,
                destination_account_id=payload.to_account_id,
                amount=payload.amount, description=desc,
                allocation_category_id=payload.allocation_category_id,
                session_factory=session_factory)
        elif payload.tx_type == "INCOME":
            if not payload.category_id:
                raise HTTPException(422, "Choose a category")
            tx_id = create_income(
                idempotency_key=payload.idempotency_key, tx_date=tx_date,
                budget_period_id=assigned_period_id,
                destination_account_id=payload.account_id,
                received_amount=payload.amount,
                items=[ItemInput(category_id=payload.category_id,
                                 amount=payload.amount, description=desc)],
                description=desc, session_factory=session_factory)
        else:
            if not payload.category_id:
                raise HTTPException(422, "Choose a category")
            if payload.budget_period_id is not None:
                chosen = [w for w in list_budget_periods(
                    start_date=min_date, end_date=today + timedelta(days=62),
                    limit=12, session_factory=session_factory)
                    if w["id"] == payload.budget_period_id]
                if not chosen:
                    raise HTTPException(
                        422, "That budget period was not found / is outside the 2-month window")
                # Explicit assignment may precede payday.
                periods = [chosen[0]]
            else:
                periods = list_budget_periods(
                    start_date=tx_date, end_date=tx_date, limit=1,
                    session_factory=session_factory)
            if not periods:
                from app.services.budgets import (BudgetValidationError as _BVE,
                                                  ensure_budget_period)
                try:
                    ensure_budget_period(reference_date=tx_date,
                                         session_factory=session_factory)
                except _BVE as exc:
                    raise HTTPException(
                        422, "No budget period for that date yet — "
                             "create the period first in the Budget tab") from exc
                periods = list_budget_periods(
                    start_date=tx_date, end_date=tx_date, limit=1,
                    session_factory=session_factory)
            if not periods:
                raise HTTPException(
                    422, "No budget period for that date yet — "
                         "create the period first in the Budget tab")
            with session_factory() as db:
                category = db.get(Category, payload.category_id)
                parent_id = category.parent_category_id if category else None
            tx_id = create_expense(
                idempotency_key=payload.idempotency_key, tx_date=tx_date,
                budget_period_id=periods[0]["id"],
                items=[ItemInput(category_id=payload.category_id,
                                 amount=payload.amount, description=desc,
                                 parent_category_id=parent_id)],
                payments=[PaymentInput(account_id=payload.account_id,
                                       amount=payload.amount)],
                description=desc,
                recurring_obligation_id=payload.recurring_obligation_id,
                recurring_due_date=payload.recurring_due_date,
                recurring_settles=payload.recurring_settles,
                session_factory=session_factory)
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except TransactionValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": tx_id}


from app.services.transactions import delete_transaction


@router.delete("/transactions/{transaction_id}")
def miniapp_delete_transaction(
    transaction_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    if os.getenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "0") != "1":
        raise HTTPException(403, "Mini App writes are disabled")
    try:
        deleted = delete_transaction(transaction_id,
                                     session_factory=session_factory)
    except TransactionValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, "Transaction does not exist")
    return {"deleted": transaction_id}


from app.models.domain import AccountKind, CategoryType
from app.services.settings import (
    SettingsValidationError,
    create_account,
    create_category,
    delete_account,
    delete_category,
    update_category,
)


class MiniAppCategory(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tx_type: Literal["EXPENSE", "INCOME", "ALLOCATION"]
    parent_category_id: int | None = None


ASSET_SUBTYPES = {"CASH", "CHECKING", "SAVINGS", "EWALLET", "BANK",
                  "SAVINGS_FUND"}
LIABILITY_SUBTYPES = {"CREDIT_CARD", "PERSONAL_DEBT", "PAYLATER", "LOAN"}


class MiniAppAccount(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["ASSET", "LIABILITY"] = "ASSET"
    subtype: str = "CASH"
    opening_balance: int = Field(default=0, ge=0)
    # Optional note; blank is stored as null.
    description: str | None = Field(default=None, max_length=500)
    # Optional CC limit; blank/null = not set, no utilization shown.
    credit_limit: int | None = Field(default=None, gt=0)


def _require_writes() -> None:
    if os.getenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "0") != "1":
        raise HTTPException(403, "Mini App writes are disabled")


@router.post("/categories", status_code=201)
def miniapp_create_category(
    payload: MiniAppCategory,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        cid = create_category(name=payload.name.strip(),
                              tx_type=CategoryType(payload.tx_type),
                              parent_category_id=payload.parent_category_id,
                              session_factory=session_factory)
    except SettingsValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": cid}


class MiniAppWifeGiftParent(BaseModel):
    parent_category_id: int | None = None
    new_parent_name: str | None = Field(default=None, max_length=80)


@router.post("/settings/wife-gift-parent")
def miniapp_set_wife_gift_parent(
    payload: MiniAppWifeGiftParent,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.reimbursement import (
        ReimbursementValidationError, set_wife_gift_parent)
    try:
        if not payload.parent_category_id and not (
                payload.new_parent_name or "").strip():
            raise HTTPException(
                422, "Pick a parent category or type a new parent name")
        return set_wife_gift_parent(
            payload.parent_category_id,
            new_parent_name=payload.new_parent_name,
            actor=user.get("id"),
            session_factory=session_factory)
    except ReimbursementValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/categories/{category_id}")
def miniapp_update_category(
    category_id: int,
    payload: MiniAppCategory,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Edit name/type/parent; service safeguards history/hierarchy."""
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        update_category(
            category_id, name=payload.name.strip(),
            tx_type=CategoryType(payload.tx_type),
            parent_category_id=payload.parent_category_id,
            session_factory=session_factory)
    except SettingsValidationError as exc:
        code = 404 if "does not exist" in str(exc) else 422
        raise HTTPException(code, str(exc)) from exc
    return {"id": category_id, "name": payload.name.strip(),
            "tx_type": payload.tx_type,
            "parent_category_id": payload.parent_category_id}


@router.delete("/categories/{category_id}")
def miniapp_delete_category(
    category_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Hard-delete when unreferenced; otherwise deactivate (hide) it.

    Deactivating a parent also deactivates its subcategories so they
    do not linger as orphans in form-data.
    """
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        delete_category(category_id, session_factory=session_factory)
        return {"deleted": True, "deactivated": False}
    except SettingsValidationError as exc:
        if "does not exist" in str(exc):
            raise HTTPException(404, "Category not found") from exc
    with session_factory.begin() as db:
        category = db.get(Category, category_id)
        if category is None:
            raise HTTPException(404, "Category not found")
        category.active = False
        for child in db.scalars(select(Category).where(
                Category.parent_category_id == category_id)).all():
            child.active = False
    return {"deleted": False, "deactivated": True}


class MiniAppCategoryLink(BaseModel):
    account_id: int


@router.post("/categories/{category_id}/account-links", status_code=201)
def miniapp_link_category_account(
    category_id: int,
    payload: MiniAppCategoryLink,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Set a default suggestion: transfers/repayments whose
    destination is this account pre-select this Allocation
    category. Not binding; the tag on the transaction decides."""
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.allocation import link_category_account

    try:
        link_id = link_category_account(
            category_id, payload.account_id,
            session_factory=session_factory)
    except SettingsValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": link_id, "category_id": category_id,
            "account_id": payload.account_id}


@router.delete("/categories/{category_id}/account-links/{account_id}")
def miniapp_unlink_category_account(
    category_id: int,
    account_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.allocation import unlink_category_account

    removed = unlink_category_account(
        category_id, account_id, session_factory=session_factory)
    if not removed:
        raise HTTPException(
            404, "That account has no default suggestion for this category")
    return {"unlinked": True, "category_id": category_id,
            "account_id": account_id}


@router.post("/accounts", status_code=201)
def miniapp_create_account(
    payload: MiniAppAccount,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    allowed = (ASSET_SUBTYPES if payload.kind == "ASSET"
               else LIABILITY_SUBTYPES)
    if payload.subtype not in allowed:
        raise HTTPException(
            422, f"Subtype {payload.subtype} does not fit {payload.kind}")
    try:
        aid = create_account(name=payload.name.strip(),
                             kind=AccountKind(payload.kind),
                             subtype=payload.subtype,
                             opening_balance=payload.opening_balance,
                             opening_date=date.today(),
                             description=payload.description,
                             credit_limit=payload.credit_limit,
                             session_factory=session_factory)
    except SettingsValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    from app.models.domain import Account as _Account
    with session_factory() as db:
        created = db.get(_Account, aid)
        return {"id": aid,
                "description": created.description if created else None,
                "credit_limit": created.credit_limit if created else None}


from sqlalchemy import select

from app.models.domain import BudgetChildAllocation
from app.services.budgets import BudgetValidationError
from app.services.planning import (
    create_savings_goal, delete_savings_goal,
    update_parent_spending_plan, update_savings_goal,
    update_savings_goal_active)


def _resolve_budget_period_id(requested: int | None, session_factory) -> int:
    """Explicit period must exist; omitted = active period (legacy)."""
    if requested is not None:
        from app.models.domain import BudgetPeriod as _BP
        with session_factory() as db:
            if db.get(_BP, requested) is None:
                raise HTTPException(422, "That budget period does not exist.")
        return requested
    today = date.today()
    periods = list_budget_periods(start_date=today, end_date=today, limit=1,
                                  session_factory=session_factory)
    if not periods:
        raise HTTPException(
            422, "No active budget period yet — create the cycle first.")
    return periods[0]["id"]


class MiniAppBudgetCeiling(BaseModel):
    category_id: int
    ceiling: int = Field(ge=0)
    budget_period_id: int | None = None


class MiniAppSavingsGoal(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    # Multi-account links (full balance each). Empty = no linked
    # account; on edit that is an explicit unlink of all. Unlinking
    # never moves money or changes reserved flags. Legacy single
    # account_id is still accepted and merged in.
    account_ids: list[int] = Field(default_factory=list)
    account_id: int | None = None
    target_amount: int = Field(gt=0)
    target_date: date | None = None


@router.post("/budget-ceiling")
def miniapp_set_budget_ceiling(
    payload: MiniAppBudgetCeiling,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    period_id = _resolve_budget_period_id(payload.budget_period_id,
                                          session_factory)
    # Preserve existing subcategory allocations: the service requires an
    # amount for every active child, so pass current values through.
    with session_factory() as db:
        child_ids = db.scalars(
            select(Category.id).where(
                Category.parent_category_id == payload.category_id,
                Category.active.is_(True),
                Category.tx_type.in_((CategoryType.EXPENSE, CategoryType.ALLOCATION)),
            )
        ).all()
        existing = dict(db.execute(
            select(BudgetChildAllocation.child_category_id,
                   BudgetChildAllocation.planned_amount)
            .where(BudgetChildAllocation.budget_period_id == period_id)
        ).all()) if child_ids else {}
    child_amounts = {cid: existing.get(cid, 0) for cid in child_ids}
    allocated = sum(child_amounts.values())
    if allocated > 0 and payload.ceiling != allocated:
        raise HTTPException(
            422,
            f"Ceiling is auto (Rp{allocated:,}, the subcategory total) "
            "while subcategories are filled. Set every subcategory to 0 "
            "first to type a manual ceiling. Nothing was saved."
            .replace(",", "."))
    try:
        update_parent_spending_plan(
            period_id, payload.category_id,
            parent_ceiling=payload.ceiling, child_amounts=child_amounts,
            session_factory=session_factory)
    except BudgetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"category_id": payload.category_id, "ceiling": payload.ceiling,
            "budget_period_id": period_id}


class MiniAppBudgetAllocations(BaseModel):
    category_id: int
    allocations: dict[str, int]
    budget_period_id: int | None = None


@router.post("/budget-allocations")
def miniapp_set_budget_allocations(
    payload: MiniAppBudgetAllocations,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    period_id = _resolve_budget_period_id(payload.budget_period_id,
                                          session_factory)
    from app.models.domain import BudgetCategoryLimit
    with session_factory() as db:
        parent = db.get(Category, payload.category_id)
        if (parent is None or not parent.active
                or parent.parent_category_id is not None
                or parent.tx_type not in (CategoryType.EXPENSE, CategoryType.ALLOCATION)):
            raise HTTPException(422, "That budget parent category is not valid.")
        child_ids = db.scalars(
            select(Category.id).where(
                Category.parent_category_id == payload.category_id,
                Category.active.is_(True),
                Category.tx_type.in_((CategoryType.EXPENSE, CategoryType.ALLOCATION)),
            )
        ).all()
        existing = dict(db.execute(
            select(BudgetChildAllocation.child_category_id,
                   BudgetChildAllocation.planned_amount)
            .where(BudgetChildAllocation.budget_period_id == period_id)
        ).all()) if child_ids else {}
        ceiling_row = db.scalar(
            select(BudgetCategoryLimit.amount_limit).where(
                BudgetCategoryLimit.budget_period_id == period_id,
                BudgetCategoryLimit.category_id == payload.category_id,
            )
        )
    ceiling = ceiling_row or 0
    try:
        requested = {int(k): int(v) for k, v in payload.allocations.items()}
    except (TypeError, ValueError):
        raise HTTPException(422, "Allocations must be numbers.")
    unknown = set(requested) - set(child_ids)
    if unknown:
        raise HTTPException(422, "A subcategory does not belong to this category.")
    if any(v < 0 for v in requested.values()):
        raise HTTPException(422, "Allocations cannot be negative.")
    # Service requires every active child; fill gaps with current values.
    child_amounts = {cid: requested.get(cid, existing.get(cid, 0))
                     for cid in child_ids}
    total = sum(child_amounts.values())
    # Auto ceiling (Alex, 14 Dec 2026): filled subcategories define
    # the ceiling exactly; clearing them all keeps the stored value
    # as the now-editable manual ceiling.
    ceiling_auto = total > 0
    effective_ceiling = total if ceiling_auto else ceiling
    try:
        update_parent_spending_plan(
            period_id, payload.category_id,
            parent_ceiling=effective_ceiling, child_amounts=child_amounts,
            session_factory=session_factory)
    except BudgetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"category_id": payload.category_id, "ceiling": effective_ceiling,
            "ceiling_auto": ceiling_auto,
            "allocated": total, "unallocated": effective_ceiling - total,
            "budget_period_id": period_id}


class MiniAppBudgetPlan(BaseModel):
    category_id: int
    ceiling: int = Field(ge=0)
    allocations: dict[str, int] = {}
    budget_period_id: int | None = None


@router.post("/budget-plan")
def miniapp_set_budget_plan(
    payload: MiniAppBudgetPlan,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Save a parent ceiling + subcategory allocations in ONE atomic call.

    Replaces the old two-save journey (ceiling first, allocations second
    against the stale ceiling). Either everything is saved or nothing
    is; validation errors name the amounts so the UI toast can tell the
    user exactly what to fix. The legacy /budget-ceiling and
    /budget-allocations endpoints stay for backward compatibility.
    Auto ceiling (Alex, 14 Dec 2026): allocations > 0 make the
    ceiling exactly their total (ceiling_auto in the response, no
    unallocated buffer); a manual ceiling only applies while every
    subcategory allocation is 0.
    """
    _authorize(x_telegram_init_data)
    _require_writes()
    period_id = _resolve_budget_period_id(payload.budget_period_id,
                                          session_factory)
    from app.models.domain import Category as _Category
    from app.models.domain import CategoryType as _CategoryType
    with session_factory() as db:
        parent = db.get(_Category, payload.category_id)
        if (parent is None or not parent.active
                or parent.parent_category_id is not None
                or parent.tx_type not in (_CategoryType.EXPENSE, _CategoryType.ALLOCATION)):
            raise HTTPException(422, "That budget parent category is not valid.")
        child_ids = db.scalars(
            select(_Category.id).where(
                _Category.parent_category_id == payload.category_id,
                _Category.active.is_(True),
                _Category.tx_type.in_((_CategoryType.EXPENSE, _CategoryType.ALLOCATION)),
            )
        ).all()
        existing = dict(db.execute(
            select(BudgetChildAllocation.child_category_id,
                   BudgetChildAllocation.planned_amount)
            .where(BudgetChildAllocation.budget_period_id == period_id)
        ).all()) if child_ids else {}
    try:
        requested = {int(k): int(v) for k, v in payload.allocations.items()}
    except (TypeError, ValueError):
        raise HTTPException(422, "Allocations must be numbers.")
    unknown = set(requested) - set(child_ids)
    if unknown:
        raise HTTPException(422, "A subcategory does not belong to this category.")
    if any(v < 0 for v in requested.values()):
        raise HTTPException(422, "Allocations cannot be negative.")
    # Service requires every active child; fill gaps with current values.
    child_amounts = {cid: requested.get(cid, existing.get(cid, 0))
                     for cid in child_ids}
    total = sum(child_amounts.values())
    # Auto ceiling: filled subcategories define the ceiling exactly,
    # saved atomically with them; any manual ceiling sent alongside
    # is normalized to the total. Manual ceiling only when total 0.
    ceiling_auto = total > 0
    effective_ceiling = total if ceiling_auto else payload.ceiling
    try:
        update_parent_spending_plan(
            period_id, payload.category_id,
            parent_ceiling=effective_ceiling, child_amounts=child_amounts,
            session_factory=session_factory)
    except BudgetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"category_id": payload.category_id, "ceiling": effective_ceiling,
            "ceiling_auto": ceiling_auto,
            "allocated": total, "unallocated": effective_ceiling - total,
            "budget_period_id": period_id}


@router.post("/savings-goals", status_code=201)
def miniapp_create_savings_goal(
    payload: MiniAppSavingsGoal,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    if payload.target_date is not None and payload.target_date < date.today():
        raise HTTPException(422, "Target date is in the past — pick a future date.")
    try:
        goal_id = create_savings_goal(
            name=payload.name.strip(), account_id=payload.account_id,
            account_ids=payload.account_ids,
            target_amount=payload.target_amount,
            target_date=payload.target_date,
            session_factory=session_factory)
    except SettingsValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    from app.services.planning import list_savings_goals
    created = next(
        (g for g in list_savings_goals(
            None, session_factory=session_factory)
         if g["id"] == goal_id), None)
    return {"id": goal_id,
            "account_ids": created["account_ids"] if created else [],
            "linked_accounts": (
                created["linked_accounts"] if created else [])}


@router.patch("/savings-goals/{goal_id}")
def miniapp_edit_savings_goal(
    goal_id: int,
    payload: MiniAppSavingsGoal,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Edit name/target/date/linked accounts, including unlink all.

    Unlink/relink changes only goal master data. Balances, reserved
    flags, transactions and allocations stay exactly as they were;
    linking a destination marks it reserved like goal creation.
    """
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.models.domain import SavingsGoal
    from app.services.planning import list_savings_goals

    def _goal_row():
        return next(
            (g for g in list_savings_goals(
                None, include_inactive=True,
                session_factory=session_factory)
             if g["id"] == goal_id), None)

    with session_factory() as db:
        if db.get(SavingsGoal, goal_id) is None:
            raise HTTPException(404, "Savings goal not found")
    previous = _goal_row()
    previous_ids = previous["account_ids"] if previous else []
    previous_names = (
        [row["name"] for row in previous["linked_accounts"]]
        if previous else [])
    try:
        update_savings_goal(
            goal_id, name=payload.name.strip(),
            account_id=payload.account_id,
            account_ids=payload.account_ids,
            target_amount=payload.target_amount,
            target_date=payload.target_date,
            session_factory=session_factory)
    except SettingsValidationError as exc:
        status = 404 if "does not exist" in str(exc) else 422
        raise HTTPException(status, str(exc)) from exc
    current = _goal_row()
    current_ids = current["account_ids"] if current else []
    current_names = (
        [row["name"] for row in current["linked_accounts"]]
        if current else [])
    return {
        "id": goal_id,
        "name": current["name"] if current else payload.name.strip(),
        "account_id": current_ids[0] if current_ids else None,
        "account_name": ", ".join(current_names) if current_names else None,
        "account_ids": current_ids,
        "account_names": current_names,
        "linked_accounts": current["linked_accounts"] if current else [],
        "previous_account_id": previous_ids[0] if previous_ids else None,
        "previous_account_name": (
            ", ".join(previous_names) if previous_names else None),
        "previous_account_ids": previous_ids,
        "previous_account_names": previous_names,
        "removed_account_ids": [
            aid for aid in previous_ids if aid not in current_ids],
        "unlinked": bool(previous_ids) and not current_ids,
        "target_amount": payload.target_amount,
        "target_date": payload.target_date.isoformat() if payload.target_date else None,
    }


@router.delete("/savings-goals/{goal_id}")
def miniapp_delete_savings_goal(
    goal_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Hard-delete an empty goal; otherwise deactivate (hide) it.

    Empty means no allocations and either no linked account or a
    linked account with no opening value/movement history. The
    account, balance, reserved flag and transactions are always
    preserved; reserved is account-owned and can be changed in
    account edit after unlink/deactivate.
    """
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.models.domain import SavingsGoal
    with session_factory() as db:
        if db.get(SavingsGoal, goal_id) is None:
            raise HTTPException(404, "Savings goal not found")
    deleted = True
    try:
        delete_savings_goal(goal_id, session_factory=session_factory)
    except SettingsValidationError as exc:
        if "does not exist" in str(exc):
            raise HTTPException(404, "Savings goal not found") from exc
        update_savings_goal_active(
            goal_id, active=False, session_factory=session_factory)
        deleted = False
    return {"deleted": deleted, "deactivated": not deleted,
            "account_released": False,
            "account_reserved_unchanged": True}


from app.models.domain import BudgetCycleType, BudgetPeriod
from app.services.budgets import ensure_active_budget_period
from app.services.planning import create_next_planning_period
from app.services.settings import update_budget_config


class MiniAppBudgetConfig(BaseModel):
    cycle_type: str
    payday_anchor: int | None = Field(default=None, ge=1, le=28)


class MiniAppOverallLimit(BaseModel):
    overall_limit: int = Field(ge=0)
    budget_period_id: int | None = None


class MiniAppBudgetPeriod(BaseModel):
    action: str


@router.post("/budget-config")
def miniapp_set_budget_config(
    payload: MiniAppBudgetConfig,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        cycle = BudgetCycleType(payload.cycle_type)
    except ValueError:
        raise HTTPException(422, "Cycle type must be CALENDAR_MONTH or PAYDAY.")
    anchor = payload.payday_anchor if cycle is BudgetCycleType.PAYDAY else None
    if cycle is BudgetCycleType.PAYDAY and anchor is None:
        raise HTTPException(422, "Payday cycle needs an anchor date of 1-28.")
    try:
        update_budget_config(cycle_type=cycle, payday_anchor=anchor,
                             session_factory=session_factory)
    except BudgetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"cycle_type": cycle.value, "payday_anchor": anchor}


@router.post("/budget-overall-limit")
def miniapp_set_overall_limit(
    payload: MiniAppOverallLimit,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    period_id = _resolve_budget_period_id(payload.budget_period_id,
                                          session_factory)
    with session_factory.begin() as db:
        period = db.get(BudgetPeriod, period_id)
        period.overall_limit = payload.overall_limit
    return {"budget_period_id": period_id,
            "overall_limit": payload.overall_limit}


@router.post("/budget-period", status_code=201)
def miniapp_create_budget_period(
    payload: MiniAppBudgetPeriod,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        if payload.action == "current":
            # Creates the period covering today even when a future
            # planning period already exists (future-only go-live);
            # existing periods/overall limits are untouched.
            period_id = ensure_active_budget_period(
                reference_date=date.today(), session_factory=session_factory)
        elif payload.action == "next":
            # Base is the latest existing period, so planning ahead
            # also works before the first period becomes active.
            # Cap: at most 3 periods starting after today.
            period_id = create_next_planning_period(
                reference_date=date.today(), copy_previous_plan=True,
                session_factory=session_factory)
        else:
            raise HTTPException(422, "Action must be current or next.")
    except BudgetValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": period_id, "action": payload.action}


@router.delete("/accounts/{account_id}")
def miniapp_delete_account(
    account_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Hard-delete when unreferenced; otherwise deactivate (hide) it."""
    _authorize(x_telegram_init_data)
    _require_writes()
    try:
        delete_account(account_id, session_factory=session_factory)
        return {"deleted": True, "deactivated": False}
    except SettingsValidationError as exc:
        if "does not exist" in str(exc):
            raise HTTPException(404, "Account not found") from exc
    from app.models.domain import Account, SavingsGoalAccount
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if account is None:
            raise HTTPException(404, "Account not found")
        account.active = False
        # Reserved stays while a goal still links this account;
        # otherwise deactivation releases it as before.
        still_linked = db.scalar(
            select(SavingsGoalAccount.savings_goal_id)
            .where(SavingsGoalAccount.account_id == account_id)
            .limit(1)
        )
        if still_linked is None:
            account.is_reserved = False
    return {"deleted": False, "deactivated": True}


class MiniAppAccountEdit(BaseModel):
    name: str | None = None
    subtype: str | None = None
    is_reserved: bool | None = None
    active: bool | None = None
    # Optional note; send ""/null explicitly to clear it.
    description: str | None = Field(default=None, max_length=500)
    # Optional CC limit; send null explicitly to clear it.
    credit_limit: int | None = Field(default=None, gt=0)


@router.patch("/accounts/{account_id}")
def miniapp_edit_account(
    account_id: int,
    payload: MiniAppAccountEdit,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Edit name/subtype/reserved/active/description; history and
    balance untouched."""
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.settings import update_account_details
    try:
        update_account_details(
            account_id, name=payload.name, subtype=payload.subtype,
            is_reserved=payload.is_reserved, active=payload.active,
            description=payload.description,
            update_description="description" in payload.model_fields_set,
            credit_limit=payload.credit_limit,
            update_credit_limit="credit_limit" in payload.model_fields_set,
            session_factory=session_factory)
    except SettingsValidationError as exc:
        status = 404 if "does not exist" in str(exc) else 422
        raise HTTPException(status, str(exc)) from exc
    from app.models.domain import Account
    with session_factory() as db:
        account = db.get(Account, account_id)
        return {"id": account.id, "name": account.name,
                "subtype": account.subtype,
                "is_reserved": account.is_reserved,
                "active": account.active,
                "description": account.description,
                "credit_limit": account.credit_limit,
                "currency": account.currency or "IDR"}


@router.delete("/budget-period/{period_id}")
def miniapp_delete_budget_period(
    period_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    """Delete a non-current budget period with no transactions on it.

    Category limits / child allocations / goal allocations for the
    period are removed with it; transaction history is never touched.
    """
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.models.domain import (
        BudgetCategoryLimit, BudgetChildAllocation, SavingsGoalAllocation,
        Transaction,
    )
    today = date.today()
    with session_factory.begin() as db:
        period = db.get(BudgetPeriod, period_id)
        if period is None:
            raise HTTPException(404, "Budget period not found")
        if period.start_date <= today <= period.end_date:
            raise HTTPException(
                422, "The active period cannot be deleted — "
                     "it is the budget currently running.")
        tx_count = db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.budget_period_id == period_id)) or 0
        if tx_count:
            raise HTTPException(
                422, f"This period still has {tx_count} transactions — "
                     "move/delete its transactions first; history must not "
                     "be lost.")
        for model in (BudgetCategoryLimit, BudgetChildAllocation,
                      SavingsGoalAllocation):
            for row in db.scalars(select(model).where(
                    model.budget_period_id == period_id)).all():
                db.delete(row)
        db.delete(period)
    return {"deleted": True, "budget_period_id": period_id}


class MiniAppRecurringObligation(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    amount: int = Field(gt=0)
    due_day: int = Field(ge=1, le=31)
    category_id: int | None = None
    account_id: int | None = None
    # Optional occurrence bounds; start=end=due date is a one-time
    # mark that never projects to other months.
    start_date: date | None = None
    end_date: date | None = None


@router.post("/recurring-obligations", status_code=201)
def miniapp_create_recurring_obligation(
    payload: MiniAppRecurringObligation,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.recurring import (
        RecurringValidationError,
        create_recurring_obligation,
    )
    try:
        oid = create_recurring_obligation(
            name=payload.name, amount=payload.amount,
            due_day=payload.due_day, category_id=payload.category_id,
            account_id=payload.account_id,
            start_date=payload.start_date, end_date=payload.end_date,
            session_factory=session_factory)
    except RecurringValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": oid}


@router.patch("/recurring-obligations/{obligation_id}")
def miniapp_update_recurring_obligation(
    obligation_id: int,
    payload: MiniAppRecurringObligation,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.recurring import (
        RecurringValidationError,
        update_recurring_obligation,
    )
    try:
        oid = update_recurring_obligation(
            obligation_id,
            name=payload.name, amount=payload.amount,
            due_day=payload.due_day, category_id=payload.category_id,
            account_id=payload.account_id,
            start_date=payload.start_date, end_date=payload.end_date,
            session_factory=session_factory)
    except RecurringValidationError as exc:
        status = 404 if "not found" in str(exc) else 422
        raise HTTPException(status, str(exc)) from exc
    return {"id": oid}


@router.delete("/recurring-obligations/{obligation_id}")
def miniapp_delete_recurring_obligation(
    obligation_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_writes()
    from app.services.recurring import (
        RecurringValidationError,
        delete_recurring_obligation,
    )
    try:
        delete_recurring_obligation(
            obligation_id, session_factory=session_factory)
    except RecurringValidationError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"deleted": True}


# --- Wife reimbursement (Model A accrual, 20 Dec 2026) ---------------
# Wife is never an account; actor = Telegram user id from validated
# initData. Backend derives repay/gift split server-side.

from app.services import reimbursement as _reimb


class MiniAppReimbursementClaim(BaseModel):
    amount: int = Field(gt=0)
    purchase_date: date
    category_id: int
    description: str | None = None
    idempotency_key: str | None = Field(default=None, min_length=16,
                                        max_length=128)


class MiniAppReimbursementSettlement(BaseModel):
    amount_paid: int = Field(gt=0)
    source_account_id: int
    paid_date: date
    method: Literal["transfer", "cash"] = "transfer"
    note: str | None = None
    excess_as: Literal["gift"] = "gift"
    idempotency_key: str | None = Field(default=None, min_length=16,
                                        max_length=128)


class MiniAppReimbursementSettlementPatch(BaseModel):
    amount_paid: int | None = Field(default=None, gt=0)
    source_account_id: int | None = None
    paid_date: date | None = None
    method: Literal["transfer", "cash"] | None = None
    note: str | None = None


class MiniAppReimbursementClose(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


def _reimb_error(exc):
    if isinstance(exc, _reimb.ReimbursementNotFoundError):
        return HTTPException(404, str(exc))
    if isinstance(exc, _reimb.ReimbursementConflictError):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def _check_tx_date(value: date) -> None:
    today = date.today()
    if value > today:
        raise HTTPException(422, "Date cannot be in the future")
    _m = today.year * 12 + today.month - 1 - 2
    _y, _mo = _m // 12, _m % 12 + 1
    min_date = date(_y, _mo, min(today.day, monthrange(_y, _mo)[1]))
    if value < min_date:
        raise HTTPException(
            422, f"Backdating is limited to 2 months — earliest "
                 f"{min_date.isoformat()}")


@router.post("/reimbursement/claims", status_code=201)
def miniapp_create_reimbursement_claim(
    payload: MiniAppReimbursementClaim,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    _check_tx_date(payload.purchase_date)
    try:
        return _reimb.create_claim(
            amount=payload.amount, purchase_date=payload.purchase_date,
            category_id=payload.category_id,
            description=payload.description, actor=user.get("id"),
            idempotency_key=payload.idempotency_key,
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.get("/reimbursement/claims")
def miniapp_list_reimbursement_claims(
    status: str | None = None,
    outstanding_only: bool = False,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    return _reimb.list_claims(status=status,
                              outstanding_only=outstanding_only,
                              session_factory=session_factory)


@router.get("/reimbursement/claims/{claim_id}")
def miniapp_get_reimbursement_claim(
    claim_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    try:
        return _reimb.get_claim(claim_id, session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.post("/reimbursement/claims/{claim_id}/settlements",
             status_code=201)
def miniapp_settle_reimbursement_claim(
    claim_id: int,
    payload: MiniAppReimbursementSettlement,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    _check_tx_date(payload.paid_date)
    try:
        return _reimb.settle_claim(
            claim_id, amount_paid=payload.amount_paid,
            source_account_id=payload.source_account_id,
            paid_date=payload.paid_date, method=payload.method,
            note=payload.note, excess_as=payload.excess_as,
            actor=user.get("id"),
            idempotency_key=payload.idempotency_key,
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.patch("/reimbursement/settlements/{settlement_id}")
def miniapp_update_reimbursement_settlement(
    settlement_id: int,
    payload: MiniAppReimbursementSettlementPatch,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    if payload.paid_date is not None:
        _check_tx_date(payload.paid_date)
    try:
        return _reimb.update_settlement(
            settlement_id, amount_paid=payload.amount_paid,
            source_account_id=payload.source_account_id,
            paid_date=payload.paid_date, method=payload.method,
            note=payload.note, actor=user.get("id"),
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.delete("/reimbursement/settlements/{settlement_id}")
def miniapp_delete_reimbursement_settlement(
    settlement_id: int,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    try:
        return _reimb.delete_settlement(
            settlement_id, actor=user.get("id"),
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.post("/reimbursement/claims/{claim_id}/cancel")
def miniapp_cancel_reimbursement_claim(
    claim_id: int,
    payload: MiniAppReimbursementClose,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    try:
        return _reimb.cancel_claim(
            claim_id, reason=payload.reason, actor=user.get("id"),
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


@router.post("/reimbursement/claims/{claim_id}/waive")
def miniapp_waive_reimbursement_claim(
    claim_id: int,
    payload: MiniAppReimbursementClose,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_writes()
    try:
        return _reimb.waive_claim(
            claim_id, reason=payload.reason, actor=user.get("id"),
            session_factory=session_factory)
    except _reimb.ReimbursementValidationError as exc:
        raise _reimb_error(exc) from exc


# --- Dividend card Variant A (catatan tabungan saham, 22 Dec 2026) ---
# DEVTEST first; Alex go Production 24 Dec 2026: compose sets
# POCKET_LEDGER_DIVIDEND_ENABLED=1 (Perjalanan switch live).
# Without the flag Production stays dark (dividend=null, 404).

def _dividend_enabled() -> bool:
    return (_environment() != "production"
            or os.getenv("POCKET_LEDGER_DIVIDEND_ENABLED", "0") == "1")


def _dividend_summary(session_factory) -> dict | None:
    if not _dividend_enabled():
        return None
    try:
        from app.services.dividends import get_dividend_summary
        return get_dividend_summary(today=date.today(),
                                    session_factory=session_factory)
    except Exception:
        # Table not migrated in this environment yet: hide card,
        # never break the whole summary.
        return None


def _require_dividend() -> None:
    if not _dividend_enabled():
        raise HTTPException(404, "Dividend card not enabled")
    _require_writes()


class MiniAppDividend(BaseModel):
    ticker: str = Field(max_length=30)
    amount_idr: int
    status: str
    cum_date: date | None = None
    pay_date: date | None = None
    received_date: date | None = None
    note: str | None = Field(default=None, max_length=500)


class MiniAppDividendReceive(BaseModel):
    received_date: date | None = None


class MiniAppDividendTarget(BaseModel):
    target_idr: int | None = None


@router.post("/dividends", status_code=201)
def miniapp_create_dividend(
    payload: MiniAppDividend,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    user = _authorize(x_telegram_init_data)
    _require_dividend()
    from app.services.dividends import (
        DividendValidationError, create_dividend)
    try:
        return create_dividend(
            ticker=payload.ticker, amount_idr=payload.amount_idr,
            status=payload.status, cum_date=payload.cum_date,
            pay_date=payload.pay_date,
            received_date=payload.received_date, note=payload.note,
            actor=str(user.get("id") or "UNKNOWN"),
            session_factory=session_factory)
    except DividendValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/dividends/{record_id}/receive")
def miniapp_receive_dividend(
    record_id: int,
    payload: MiniAppDividendReceive,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_dividend()
    from app.services.dividends import (
        DividendValidationError, mark_dividend_received)
    try:
        return mark_dividend_received(
            record_id=record_id,
            received_date=payload.received_date or date.today(),
            session_factory=session_factory)
    except DividendValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/dividends/target")
def miniapp_set_dividend_target(
    payload: MiniAppDividendTarget,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_dividend()
    from app.services.dividends import (
        DividendValidationError, set_dividend_target)
    try:
        return set_dividend_target(target_idr=payload.target_idr,
                                   session_factory=session_factory)
    except DividendValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Stockbit PDF import (DEVTEST only, 29 Dec 2026) -------------
# Confirm-only draft: upload parses and writes nothing; confirm
# is a separate explicit call. Production always 404s here --
# enabling it there needs Alex's go after DEVTEST UAT with a real
# sample file. 0-token deterministic parsing, no LLM.

def _require_stockbit_import() -> None:
    if _environment() == "production" or not _dividend_enabled():
        raise HTTPException(404, "Stockbit import not enabled")


@router.post("/dividends/stockbit-import/draft")
async def miniapp_stockbit_import_draft(
    file: UploadFile = File(...),
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_stockbit_import()
    from app.services.stockbit_import import (
        MAX_PDF_BYTES, StockbitImportError, build_draft)
    data = await file.read(MAX_PDF_BYTES + 1)
    try:
        return build_draft(data=data, session_factory=session_factory)
    except StockbitImportError as exc:
        raise HTTPException(422, str(exc)) from exc


class MiniAppStockbitConfirm(BaseModel):
    rows: list[dict]
    confirm: bool = False


@router.post("/dividends/stockbit-import/confirm")
def miniapp_stockbit_import_confirm(
    payload: MiniAppStockbitConfirm,
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    _authorize(x_telegram_init_data)
    _require_stockbit_import()
    _require_writes()
    if not payload.confirm:
        raise HTTPException(
            422, "Explicit confirm=true is required; nothing written.")
    from app.services.stockbit_import import (
        StockbitImportError, confirm_import)
    try:
        return confirm_import(rows=payload.rows, today=date.today(),
                              session_factory=session_factory)
    except StockbitImportError as exc:
        raise HTTPException(422, str(exc)) from exc
