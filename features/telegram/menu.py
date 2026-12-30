from __future__ import annotations

import asyncio
import json
import time

import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from telegram import (
    InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
    ReplyKeyboardMarkup, Update,
)
from telegram.ext import ContextTypes

from features.telegram.authorization import (
    is_wife_user,
    wife_user_id,
    load_allowed_user_ids_ordered,
    reject_if_unauthorized,
)
from features.telegram.formatting import format_idr, format_money
from features.telegram.read_api import (
    get_accounts,
    get_categories,
    get_current_budget,
    get_budget_period_id_for_date,
    get_budget_periods,
    get_current_budget_period_id,
    get_financial_position,
    get_history,
    get_investment_summary,
    get_monthly_summary,
    get_reimbursement_claims,
)
from features.telegram.wizard import (
    BACK_LABEL,
    CANCEL_LABEL,
    SKIP_LABEL,
    TransactionWizard,
    WizardItem,
    WizardPayment,
    parse_positive_amount,
    validate_split,
    wizard_account_keyboard,
    wizard_allocation_keyboard,
    wizard_cancel_keyboard,
    wizard_category_keyboard,
    wizard_description_keyboard,
    wizard_purpose_keyboard,
    wizard_destination_account_keyboard,
    wizard_review_keyboard,
    wizard_type_keyboard,
)
from features.telegram.gmail_check import (
    create_request, format_summary, on_demand_enabled, read_result,
)
from features.telegram.gmail_intake import (
    gmail_intake_enabled, inbox_dir, load_persisted_drafts, load_state,
    payload_to_draft, persist_draft, remove_draft, save_state,
    validate_payload,
)
from features.telegram.intake import (
    BALANCE_CORRECTION,
    TX_TYPES,
    IntakeDraft,
    draft_body,
    draft_keyboard,
    edit_prompt_keyboard,
    format_signed_money,
    looks_like_intake,
    parse_datetime_text,
    parse_intake,
    parse_signed_amount,
    picker_keyboard,
    resolve_account,
    resolve_category,
    resolve_destination,
    type_keyboard,
)
from features.telegram.write_api import (
    TestWriteIdempotency,
    bot_environment,
    create_category,
    create_intake_balance_correction,
    create_intake_expense,
    create_intake_income,
    create_intake_repay,
    create_intake_transfer,
    full_feature_enabled,
    intake_writes_enabled,
    mode_label,
    reimbursement_writes_enabled,
    writes_enabled,
)


LOG = logging.getLogger("pocket-ledger.telegram")


def _transaction_amount_suffix(row: dict) -> str:
    items = row.get("items") if isinstance(row, dict) else None
    if not isinstance(items, list) or not items:
        return ""
    amounts = [item.get("amount") for item in items if isinstance(item, dict)]
    if not amounts or any(not isinstance(a, int) for a in amounts):
        return ""
    return f" - {format_idr(sum(amounts))}"


DIVIDER = "━━━━━━━━━━━━━━━"


def _jakarta_now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Jakarta"))


def _updated_line(now: datetime | None = None) -> str:
    """Freshness stamp: every reply-button output is read live from
    the API at tap time (0-token, no cache); the stamp proves it."""
    stamp = (now or _jakarta_now()).strftime("%d %b %Y %H:%M")
    return f"Updated: {stamp} WIB · live data"


def _fmt_date(value) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return str(value or "-")


# Mirror app.services.liquidity: Available = active, non-reserved,
# and not an investment/locked subtype. Display grouping only; the
# authoritative totals still come from the financial-position payload.
_NON_LIQUID_SUBTYPES = {
    "SAVINGS_FUND",
    "INVESTMENT",
    "BROKERAGE",
    "STOCK",
    "STOCKS",
    "MUTUAL_FUND",
    "RDPU",
    "ETF",
    "BOND",
    "DEPOSIT",
    "TIME_DEPOSIT",
    "FIXED_DEPOSIT",
}
_INVESTMENT_SUBTYPES = _NON_LIQUID_SUBTYPES


def _decimal_amount(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() else None


def _active_account_rows(rows) -> list[dict]:
    if not isinstance(rows, list):
        return []
    return [
        row for row in rows
        if isinstance(row, dict) and row.get("active", True)
    ]


def _account_subtype(row: dict) -> str:
    return str(row.get("subtype") or "").upper()


def _util_bar(pct) -> str:
    """Deterministic 10-cell text bar; pct None/invalid -> empty."""
    if not isinstance(pct, (int, float)):
        return ""
    filled = max(0, min(10, round(float(pct) / 10)))
    return " [" + "█" * filled + "░" * (10 - filled) + "]"


def _account_balance_line(row: dict, group: str) -> str:
    name = str(row.get("name") or "Unnamed account")
    display_idr = _decimal_amount(row.get("display_idr_value"))
    if (str(row.get("currency") or "IDR").upper() != "IDR"
            and display_idr is not None):
        # Broker-reported IDR figure (Ajaib screenshot), not dollar
        # and not an FX estimate (Alex, 30 Dec 2026).
        when = row.get("display_idr_date")
        suffix = f" · broker IDR value {_fmt_date(when)}" if when else " · broker IDR value"
        line = f"{name}: {format_idr(display_idr)}{suffix}"
    else:
        line = (
            f"{name}: "
            f"{format_money(row.get('balance_as_of'), row.get('currency'))}"
        )
    balance = _decimal_amount(row.get("balance_as_of"))
    if balance is not None and balance < 0 and group != "liabilities":
        line += "\n  ⚠️ negative balance — correction needed, not available money"
    limit = _decimal_amount(row.get("credit_limit"))
    if limit:
        util = row.get("utilization_pct")
        util_text = f"{float(util):.1f}%" if isinstance(util, (int, float)) else "-"
        line += (
            f"\n  Limit {format_idr(limit)} · used {util_text}{_util_bar(util)}"
            f" · available {format_idr(row.get('available_limit'))}"
        )
    if group == "liabilities":
        share = row.get("share_pct")
        if isinstance(share, (int, float)):
            line += f"\n  {float(share):.1f}% of whole debt{_util_bar(share)}"
        inst = row.get("installment") or {}
        if inst.get("total_count") and inst.get("remaining_count") is not None:
            line += (
                f"\n  Installment {inst.get('paid_count')}/{inst['total_count']} paid"
                f" · {inst['remaining_count']} left"
                f" × {format_idr(inst.get('amount'))}")
        remaining_pct = row.get("remaining_pct")
        if isinstance(remaining_pct, (int, float)):
            paid = max(0.0, 100.0 - float(remaining_pct))
            line += (
                f"\n  Paid off {paid:.1f}%{_util_bar(paid)}"
                f" · {float(remaining_pct):.1f}% left")
    return line


def _rows_subtotal(rows: list[dict]) -> Decimal:
    return sum(
        (
            amount
            for row in rows
            if str(row.get("currency") or "IDR").upper() == "IDR"
            and (amount := _decimal_amount(row.get("balance_as_of"))) is not None
        ),
        Decimal(0),
    )


def _balance_section(title: str, rows: list[dict], group: str, subtotal, show_subtotal: bool = True) -> list[str]:
    # Investment subtotal is omitted: it duplicates Total assets when it is
    # the only funded asset group and reads as a third account (Alex, 18 Dec).
    lines = [f"{title}: {format_idr(subtotal)}" if show_subtotal else title]
    if rows:
        ordered = sorted(
            rows,
            key=lambda row: (
                -(_decimal_amount(row.get("balance_as_of")) or Decimal(0)),
                str(row.get("name") or "").lower(),
            ),
        )
        lines.extend(_account_balance_line(row, group) for row in ordered)
    else:
        lines.append("— none —")
    return lines


def _balance_body(position) -> str:
    if not position or not isinstance(position, dict):
        return ("💰 Your Balance\n" + DIVIDER
                + f"\n{_updated_line()}"
                + "\nNo financial position returned.")

    # Older payloads without account detail keep the summary-only body.
    if "asset_accounts" not in position and "liability_accounts" not in position:
        return (
            "💰 Your Balance\n" + DIVIDER + "\n"
            f"{_updated_line()}\n"
            f"Available: {format_idr(position.get('available_balance'))}\n"
            f"Tracked net worth: {format_idr(position.get('tracked_net_worth'))}\n"
            + DIVIDER + f"\n{mode_label()}"
        )

    assets = _active_account_rows(position.get("asset_accounts"))
    liabilities = _active_account_rows(position.get("liability_accounts"))

    available_rows = [
        row for row in assets
        if not row.get("reserved")
        and _account_subtype(row) not in _NON_LIQUID_SUBTYPES
    ]
    available_ids = {id(row) for row in available_rows}
    investment_rows = [
        row for row in assets
        if id(row) not in available_ids
        and _account_subtype(row) in _INVESTMENT_SUBTYPES
    ]
    grouped_ids = available_ids | {id(row) for row in investment_rows}
    saving_rows = [row for row in assets if id(row) not in grouped_ids]

    tracked_assets = _decimal_amount(position.get("tracked_assets"))
    if tracked_assets is None:
        tracked_assets = _rows_subtotal(assets)
    tracked_liabilities = _decimal_amount(position.get("tracked_liabilities"))
    if tracked_liabilities is None:
        tracked_liabilities = _rows_subtotal(liabilities)
    available_balance = _decimal_amount(position.get("available_balance"))
    if available_balance is None:
        available_balance = _rows_subtotal(available_rows)
    tracked_net_worth = _decimal_amount(position.get("tracked_net_worth"))
    if tracked_net_worth is None:
        tracked_net_worth = tracked_assets - tracked_liabilities

    lines = ["💰 Your Balance", DIVIDER, _updated_line()]
    lines.extend(_balance_section(
        "🟢 Available (liquid)", available_rows, "available", available_balance
    ))
    if saving_rows:
        lines.append("")
        lines.extend(_balance_section(
            "🏦 Saving (reserved, not available)", saving_rows, "saving", _rows_subtotal(saving_rows)
        ))
    if investment_rows:
        lines.append("")
        lines.extend(_balance_section(
            "📈 Investment (not available)",
            investment_rows,
            "investment",
            _rows_subtotal(investment_rows),
            show_subtotal=False,
        ))
    if liabilities:
        health = position.get("debt_health") or {}
        items = {i.get("account_id"): i
                 for i in health.get("debt_items", [])
                 if isinstance(i, dict)}
        for row in liabilities:
            item = items.get(row.get("account_id"))
            if item:
                for key in ("share_pct", "remaining_pct", "installment",
                            "recorded_principal", "paid_recorded"):
                    if item.get(key) is not None:
                        row[key] = item[key]
            if row.get("share_pct") is None and tracked_liabilities:
                bal = _decimal_amount(row.get("balance_as_of"))
                if bal is not None:
                    row["share_pct"] = float(
                        bal * 100 / tracked_liabilities)
        lines.append("")
        lines.extend(_balance_section(
            "🔴 Liabilities",
            liabilities,
            "liabilities",
            _rows_subtotal(liabilities),
        ))
    if tracked_liabilities and tracked_assets is not None:
        lines.append("")
        lines.append("⚖️ Debt vs assets")
        if tracked_assets > 0:
            ratio = float(tracked_liabilities / tracked_assets)
            cover = float(tracked_assets * 100 / tracked_liabilities)
            lines.append(
                f"Debt {format_idr(tracked_liabilities)}"
                f" = {ratio:.2f}x assets {format_idr(tracked_assets)}"
                f"{_util_bar(min(100.0, ratio * 100))}")
            lines.append(
                f"Assets cover {cover:.1f}% of debt{_util_bar(cover)}")
            lines.append(
                "⚠️ debt > assets" if tracked_liabilities > tracked_assets
                else "🟢 assets > debt")
        else:
            lines.append(
                f"Debt {format_idr(tracked_liabilities)}"
                " · assets Rp0 — cover 0%")
    lines.extend([
        DIVIDER,
        f"Total assets (IDR, incl. investment recorded cost): "
        f"{format_idr(tracked_assets)}",
        f"Net worth (IDR): {format_idr(tracked_net_worth)}",
    ])
    # USD stays separate: no FX estimate in Balance (Alex,
    # 29 Dec 2026) -- conversions use the actual broker/email
    # IDR figure when they happen, never a rate estimate here.
    foreign = dict(position.get("foreign_assets") or {})
    fx = position.get("fx_estimate")
    if not foreign and isinstance(fx, dict) and fx.get("usd_cents"):
        foreign = {"USD": fx["usd_cents"]}
    shown_idr = {
        str(r.get("currency") or "").upper()
        for r in assets
        if _decimal_amount(r.get("display_idr_value")) is not None
    }
    lines.extend(
        f"{code} assets: {format_money(amount, code)} "
        "(separate, not converted, not available)"
        for code, amount in sorted(foreign.items())
        if amount and code.upper() not in shown_idr
    )
    lines.extend([DIVIDER, mode_label()])
    return "\n".join(lines)


def _fmt_qty(value) -> str:
    amount = _decimal_amount(value)
    if amount is None:
        return "MISSING"
    text = f"{amount:,.4f}".rstrip("0").rstrip(".")
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_holding_money(value, currency: str) -> str:
    """Holdings amounts are native units (rupiah / dollars), not cents."""
    amount = _decimal_amount(value)
    if amount is None:
        return "MISSING"
    if currency == "USD":
        sign = "-" if amount < 0 else ""
        return f"{sign}${abs(amount):,.2f}"
    return format_idr(amount)


def _fmt_signed_holding_money(value, currency: str) -> str:
    amount = _decimal_amount(value)
    if amount is None:
        return "MISSING"
    sign = "+" if amount > 0 else ""
    return sign + _fmt_holding_money(amount, currency)


def _investment_body(summary, position) -> str:
    """📈 Investment: live ledger accounts + holdings snapshot +
    dividends. Deterministic, 0-token. Investment/reserved money
    is never Available; IDR/USD separate, no FX estimate;
    RECEIVED and EXPECTED dividends never summed; a missing
    price/dividend stays MISSING. Wife-visible, same rule as
    the Mini App Journey (Alex, 27 Dec 2026)."""
    lines = ["📈 Investment", DIVIDER, _updated_line(),
             "Not counted in Available. US holdings show the "
             "broker-reported IDR value (no FX estimate)."]
    assets = []
    if isinstance(position, dict):
        assets = _active_account_rows(position.get("asset_accounts"))
    investment_rows = [
        row for row in assets
        if _account_subtype(row) in _INVESTMENT_SUBTYPES
    ]
    lines.append("")
    lines.append("Investment accounts (recorded ledger balance):")
    if investment_rows:
        ordered = sorted(
            investment_rows,
            key=lambda row: (str(row.get("currency") or "IDR"),
                             str(row.get("name") or "").lower()))
        lines.extend(
            _account_balance_line(row, "investment") for row in ordered)
    else:
        lines.append("— none —")
    if not isinstance(summary, dict):
        lines.extend(["", "Holdings & dividends: MISSING "
                      "(investment summary unavailable).",
                      DIVIDER, mode_label()])
        return "\n".join(lines)
    holdings = summary.get("holdings") or {}
    groups = [g for g in holdings.get("groups", [])
              if isinstance(g, dict)]
    lines.append("")
    lines.append("Holdings (snapshot, may lag recent trades):")
    if not groups:
        lines.append("— no holdings snapshot recorded (MISSING) —")
    for group in groups:
        currency = str(group.get("currency") or "IDR").upper()
        snapshot = group.get("snapshot_date")
        lines.append(
            f"{currency} · price snapshot: "
            f"{_fmt_date(snapshot) if snapshot else 'MISSING'}")
        items = [i for i in group.get("items", [])
                 if isinstance(i, dict)]
        for item in items[:12]:
            ticker = item.get("ticker") or "?"
            if item.get("market_value") is None:
                lines.append(
                    f"{ticker}: {_fmt_qty(item.get('quantity'))} sh · "
                    f"avg {_fmt_holding_money(item.get('avg_cost'), currency)}"
                    " · price MISSING · value MISSING")
                continue
            pct = item.get("growth_percent")
            pct_text = (f" ({float(pct):+.2f}%)"
                        if isinstance(pct, (int, float)) else "")
            div = item.get("dividend_received")
            total = item.get("total_return")
            if item.get("market_value_idr") is not None:
                if item.get("growth_idr") is not None and item.get("cost_basis_idr"):
                    pct_text = f" ({item['growth_idr'] * 100 / item['cost_basis_idr']:+.2f}%)"
                growth_idr = item.get("growth_idr")
                growth_text = (
                    f" · P/L {format_idr(growth_idr)}"
                    if growth_idr is not None else "")
                cost_text = (
                    f"cost {format_idr(item.get('cost_basis_idr'))} · "
                    if item.get("cost_basis_idr") is not None else "")
                lines.append(
                    f"{ticker}: {_fmt_qty(item.get('quantity'))} sh · "
                    f"{cost_text}"
                    f"value {format_idr(item.get('market_value_idr'))}"
                    f"{growth_text}{pct_text}")
            else:
                lines.append(
                    f"{ticker}: {_fmt_qty(item.get('quantity'))} sh · "
                    f"cost {_fmt_holding_money(item.get('cost_basis'), currency)}"
                    f" · value {_fmt_holding_money(item.get('market_value'), currency)}"
                    f" · P/L {_fmt_signed_holding_money(item.get('growth'), currency)}"
                    f"{pct_text}")
            lines.append(
                "  dividends received: "
                + (_fmt_holding_money(div, currency)
                   if div is not None else "MISSING")
                + " · total return: "
                + (_fmt_signed_holding_money(total, currency)
                   if total is not None else "MISSING"))
        if group.get("missing_price_count"):
            lines.append(
                f"⚠️ {group['missing_price_count']} holding(s) without "
                "a price — excluded from totals below (MISSING).")
        if group.get("market_value_idr") is not None:
            lines.append(
                f"{currency} priced total (broker IDR): "
                f"value {format_idr(group.get('market_value_idr'))}")
        else:
            lines.append(
                f"{currency} priced total: cost "
                f"{_fmt_holding_money(group.get('priced_cost_basis'), currency)}"
                f" · value "
                f"{_fmt_holding_money(group.get('priced_market_value'), currency)}"
                f" · P/L "
                f"{_fmt_signed_holding_money(group.get('growth'), currency)}")
        if group.get("total_return") is not None:
            lines.append(
                f"{currency} total return incl. received dividends: "
                f"{_fmt_signed_holding_money(group.get('total_return'), currency)}")
    journey = summary.get("journey") or {}
    lines.append("")
    lines.append("Dividends (IDR):")
    lines.append(
        f"Received {summary.get('year') or ''} YTD: "
        f"{format_idr(summary.get('received_ytd_idr'))} "
        f"({summary.get('received_count') or 0} payments)")
    lines.append(
        "Received all-time: "
        f"{format_idr(journey.get('total_received_idr'))} "
        f"({journey.get('received_count') or 0} payments)")
    nxt = summary.get("next_dividend")
    if isinstance(nxt, dict) and nxt:
        when = []
        if nxt.get("cum_date"):
            when.append(f"cum {_fmt_date(nxt['cum_date'])}")
        if nxt.get("pay_date"):
            when.append(f"pay {_fmt_date(nxt['pay_date'])}")
        overdue = " ⚠️ overdue, still not received" if nxt.get("overdue") else ""
        lines.append(
            "Next expected (separate, not received): "
            f"{nxt.get('ticker') or '?'} "
            f"{format_idr(nxt.get('amount_idr'))}"
            + (f" · {' · '.join(when)}" if when else " · dates MISSING")
            + overdue)
    else:
        lines.append("Next expected: none recorded (MISSING).")
    if summary.get("expected_total_idr"):
        lines.append(
            "Expected total (separate, never added to received): "
            f"{format_idr(summary.get('expected_total_idr'))}")
    lines.extend([DIVIDER, mode_label()])
    return "\n".join(lines)


def _monthly_body(bucket) -> str:
    bucket = bucket if isinstance(bucket, dict) else {}
    label = bucket.get("label") or "This month"
    partial = " (month to date)" if bucket.get("is_partial") else ""
    return (
        "📊 Monthly Summary\n" + DIVIDER + "\n"
        f"{_updated_line()}\n"
        f"Month: {label}{partial}\n"
        f"Income: {format_idr(bucket.get('income'))}\n"
        f"Expense: {format_idr(bucket.get('expense'))}\n"
        + DIVIDER + f"\nSurplus: {format_idr(bucket.get('surplus'))}"
    )


def _current_month_bucket(summary) -> dict:
    """Pick the bucket for the current Jakarta month, never a stale
    trailing bucket if the API window shifts."""
    buckets = []
    if isinstance(summary, dict):
        buckets = summary.get("cash_flow", {}).get("buckets", []) or []
    buckets = [b for b in buckets if isinstance(b, dict)]
    if not buckets:
        return {}
    key = _jakarta_now().strftime("%Y-%m")
    for bucket in buckets:
        if bucket.get("month_key") == key:
            return bucket
    return buckets[-1]


def _recent_body(items) -> str:
    header = "🧾 Recent Activity\n" + DIVIDER + f"\n{_updated_line()}"
    if not items:
        return header + "\nNo recent transactions."
    lines = [
        f"#{row['id']} {_fmt_date(row.get('tx_date'))} · "
        f"{(row.get('tx_type') or '').replace('_', ' ').title()} · "
        f"{row.get('description') or row.get('counterparty') or row['tx_type']}"
        f"{_transaction_amount_suffix(row)}"
        for row in items[:10]
    ]
    return header + "\n" + "\n".join(lines)


def _accounts_body(accounts) -> str:
    header = "🏦 Accounts\n" + DIVIDER + f"\n{_updated_line()}"
    rows = _active_account_rows(accounts)
    if not rows:
        return header + "\nNo active accounts found."
    lines = [
        f"{row['name']}"
        f"{' (liability)' if row.get('kind') == 'LIABILITY' else ''}: "
        f"{format_money(row.get('current_balance', row.get('opening_balance')), row.get('currency'))}"
        for row in rows
    ]
    return header + "\n" + "\n".join(lines)


def _categories_body(categories) -> str:
    lines = ["⚙️ Categories", DIVIDER, _updated_line()]
    rows_all = [c for c in (categories or []) if isinstance(c, dict)]
    for tx_type, icon in (("EXPENSE", "🔴"), ("INCOME", "🟢"), ("ALLOCATION", "🟣")):
        rows = [c for c in rows_all if c.get("tx_type") == tx_type]
        parents = [c for c in rows if not c.get("parent_category_id")]
        lines.append(f"{icon} {tx_type.title()}")
        if not parents:
            lines.append("(none)")
            continue
        for parent in sorted(parents, key=lambda c: str(c.get("name") or "").casefold()):
            lines.append(str(parent.get("name") or "-"))
            children = [c for c in rows
                        if c.get("parent_category_id") == parent.get("id")]
            lines += [f"  ↳ {c.get('name')}" for c in sorted(
                children, key=lambda c: str(c.get("name") or "").casefold())]
    return "\n".join(lines)


def _budget_body(payload) -> str:
    header = "📊 Budget\n" + DIVIDER + f"\n{_updated_line()}"
    if not payload:
        return header + "\nNo current budget period."
    period = payload.get("period", {})
    lines = [header,
             f"Period: {_fmt_date(period.get('start_date'))} → "
             f"{_fmt_date(period.get('end_date'))}"]
    try:
        end_date = date.fromisoformat(str(period.get("end_date"))[:10])
        days_left = (end_date - _jakarta_now().date()).days + 1
        if days_left > 0:
            lines.append(f"Days left in cycle: {days_left} (incl. today)")
    except (TypeError, ValueError):
        pass
    overall = period.get("overall_limit")
    if overall:
        lines.append(f"Overall limit: {format_idr(overall)}")
    parents = [p for p in payload.get("parents", []) if isinstance(p, dict)]
    with_ceiling = [p for p in parents if (p.get("ceiling") or 0) > 0]
    no_ceiling = [p for p in parents if not (p.get("ceiling") or 0)]
    with_ceiling.sort(key=lambda p: -(p.get("utilization") or 0))
    no_ceiling.sort(key=lambda p: -(p.get("actual") or 0))
    for parent in with_ceiling:
        ceiling = parent.get("ceiling") or 0
        actual = parent.get("actual") or 0
        remaining = parent.get("remaining")
        if not isinstance(remaining, (int, float)):
            remaining = ceiling - actual
        badge = " (allocation)" if parent.get("tx_type") == "ALLOCATION" else ""
        util = parent.get("utilization")
        util_text = f" · {float(util):.0f}% used" if isinstance(util, (int, float)) else ""
        state = (f"⚠️ over by {format_idr(-remaining)}" if remaining < 0
                 else f"remaining {format_idr(remaining)}")
        lines.append(
            f"{parent.get('name')}{badge}: {format_idr(actual)} / "
            f"{format_idr(ceiling)} · {state}{util_text}{_util_bar(util)}"
        )
    for parent in no_ceiling:
        if parent.get("actual"):
            lines.append(
                f"{parent.get('name')}: {format_idr(parent.get('actual'))} "
                "spent, no ceiling set")
    return "\n".join(lines)


# Reply-keyboard-only navigation. The bottom reply keyboard never
# expires, so there is no inline menu to go stale. Inline keyboards
# are not generated anymore; legacy inline callbacks from old
# messages are retired safely in callback() below.
CLAIM_LABEL = "Claim Reimbursement"
SHOW_REIMBURSE_LABEL = "Show Reimburse"
ADD_TRANSACTION_LABEL = "Add Transaction"
SETTINGS_LABEL = "Settings"
# Environment-specific reply keyboards (Alex, 20 Dec 2026):
# DEV/TEST retain full features for testing (Add Transaction,
# category creation, Claim, Show Reimburse). Production is
# read-only plus Show Reimburse; the wife additionally gets Claim
# as the sole Production write.
MENU_ITEMS = (
    (ADD_TRANSACTION_LABEL, "➕"),
    ("Check Balance", "💰"),
    ("Monthly Summary", "📊"),
    ("Recent Activity", "🧾"),
    ("Accounts", "🏦"),
    ("Budget", "📊"),
    ("Investment", "📈"),
    ("Categories", "🏷️"),
    (SETTINGS_LABEL, "⚙️"),
    (CLAIM_LABEL, "🧺"),
    (SHOW_REIMBURSE_LABEL, "🧾"),
)
MAIN_LABELS = tuple(label for label, _icon in MENU_ITEMS)
REFRESH_LABEL = "🔄 Refresh"
REVOKED_READ_LABELS = (
    "Recent Activity", "Accounts", "Categories", "Refresh",
)
GMAIL_DRAFTS_LABEL = "📨 Gmail Drafts"
GMAIL_CHECK_LABEL = "🔍 Check Gmail"

# Legacy labels from keyboards already on phones. They are still
# recognised so the handler can reject them explicitly and re-issue
# the read-only keyboard instead of falling into a write wizard.
LEGACY_WRITE_LABELS = (
    "Add Transaction",
    "Add Expense Category",
    "Add Income Category",
    "Add Allocation Category",
)
LEGACY_MENU_LABELS = LEGACY_WRITE_LABELS + ("Settings", "Main Menu")
SETTINGS_ITEMS = (
    ("Categories", "🏷️ Categories"),
    ("Budget", "📊 Budget"),
    ("Add Expense Category", "➕ Expense Category"),
    ("Add Income Category", "➕ Income Category"),
    ("Add Allocation Category", "➕ Allocation Category"),
    ("Main Menu", "🏠 Main Menu"),
    ("Settings", "⚙️ Settings"),
    ("Add Transaction", "➕ Add Transaction"),
)


def menu_label(plain_label: str) -> str:
    for label, icon in MENU_ITEMS:
        if label == plain_label:
            return f"{icon} {label}"
    if plain_label == "Refresh":
        return REFRESH_LABEL
    return plain_label


def _strip_leading_symbols(text: str) -> str:
    stripped = text.lstrip()
    while stripped and not stripped[0].isalnum():
        stripped = stripped[1:].lstrip()
    return stripped


def normalize_menu_text(text: str) -> str | None:
    """Map icon or legacy plain menu text to the plain label, else None."""
    cleaned = (text or "").strip()
    labels = MAIN_LABELS + LEGACY_MENU_LABELS + (
        "Refresh", "Gmail Drafts", "Check Gmail")
    if cleaned in labels:
        return cleaned
    if cleaned == REFRESH_LABEL:
        return "Refresh"
    if cleaned in (GMAIL_DRAFTS_LABEL, "📨 Draft Gmail", "Draft Gmail"):
        return "Gmail Drafts"
    if cleaned in (GMAIL_CHECK_LABEL, "🔍 Cek Gmail", "Cek Gmail"):
        return "Check Gmail"
    if cleaned in ("🧺 Claim Reimburse Istri", "Claim Reimburse Istri"):
        return CLAIM_LABEL
    for label, icon in MENU_ITEMS:
        if cleaned == f"{icon} {label}":
            return label
    for plain, labelled in SETTINGS_ITEMS:
        if cleaned == labelled:
            return plain
    stripped = _strip_leading_symbols(cleaned)
    return stripped if stripped in labels else None


def normalize_settings_text(text: str) -> str | None:
    cleaned = (text or "").strip()
    for plain, labelled in SETTINGS_ITEMS:
        if cleaned in (plain, labelled):
            return plain
    stripped = _strip_leading_symbols(cleaned)
    for plain, _labelled in SETTINGS_ITEMS:
        if stripped == plain:
            return plain
    return None


def _reply_keyboard(rows: list[list[str]]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[KeyboardButton(label) for label in row] for row in rows],
        resize_keyboard=True,
        one_time_keyboard=False,
        is_persistent=True,
    )


def _ordered_user_ids(context=None) -> list[int]:
    bot_data = getattr(context, "bot_data", {}) or {}
    ordered = (
        bot_data.get("ordered_allowed_user_ids")
        or bot_data.get("allowed_user_ids_ordered")
    )
    if ordered:
        return [int(user_id) for user_id in ordered]
    return load_allowed_user_ids_ordered()


def claim_allowed(user_id=None, ordered_user_ids=None) -> bool:
    """DEV/TEST: any allowlisted tester. Production: wife only."""
    if not reimbursement_writes_enabled():
        return False
    if full_feature_enabled():
        return True
    return is_wife_user(user_id, ordered_user_ids)


def main_reply_keyboard(user_id=None, ordered_user_ids=None) -> ReplyKeyboardMarkup:
    # DEVTEST full-feature keyboard unchanged (Alex, 28 Dec 2026).
    # Production slim: quick-insight buttons stay (Balance, Monthly,
    # Budget for Alex); Recent/Accounts/Categories/Refresh revoked.
    if full_feature_enabled():
        rows = [
            [menu_label(ADD_TRANSACTION_LABEL), menu_label("Check Balance")],
            [menu_label("Monthly Summary"), menu_label("Recent Activity")],
            [menu_label("Accounts"), menu_label("Budget")],
            [menu_label("Categories"), menu_label(SETTINGS_LABEL)],
        ]
        reimburse = [menu_label("Investment")]
        if claim_allowed(user_id, ordered_user_ids):
            reimburse.append(menu_label(CLAIM_LABEL))
        reimburse.append(menu_label(SHOW_REIMBURSE_LABEL))
        rows.append(reimburse)
        gmail_row = [GMAIL_DRAFTS_LABEL, REFRESH_LABEL]
        if on_demand_enabled():
            gmail_row.insert(0, GMAIL_CHECK_LABEL)
        rows.append(gmail_row)
        return _reply_keyboard(rows)
    if claim_allowed(user_id, ordered_user_ids):
        # Wife: Claim is the sole Production write, never revoked.
        return _reply_keyboard([
            [menu_label(CLAIM_LABEL), menu_label(SHOW_REIMBURSE_LABEL)],
            [menu_label("Check Balance"), menu_label("Monthly Summary")],
            [menu_label("Investment")],
        ])
    rows = [
        [menu_label("Check Balance"), menu_label("Monthly Summary")],
        [menu_label("Budget"), menu_label("Investment")],
        [menu_label(SHOW_REIMBURSE_LABEL)],
    ]
    gmail_row = [GMAIL_DRAFTS_LABEL]
    if on_demand_enabled():
        gmail_row.insert(0, GMAIL_CHECK_LABEL)
    rows.append(gmail_row)
    return _reply_keyboard(rows)


def settings_reply_keyboard(user_id=None, ordered_user_ids=None) -> ReplyKeyboardMarkup:
    if not full_feature_enabled():
        return main_reply_keyboard(user_id, ordered_user_ids)
    return _reply_keyboard([
        ["🏷️ Categories", "📊 Budget"],
        ["➕ Expense Category", "➕ Income Category"],
        ["➕ Allocation Category", "🏠 Main Menu"],
        [REFRESH_LABEL],
    ])


def _main_menu_body(refreshed: bool = False) -> str:
    title = "🔄 Menu refreshed" if refreshed else "🏠 Main Menu"
    return (
        f"{title}\n{DIVIDER}\n"
        "Tap a button below.\n"
        f"{mode_label()}"
    )


def _settings_body() -> str:
    return (
        "⚙️ Settings\n" + DIVIDER
        + "\nView: categories, budget\nAdd: a new category"
    )


def _reimbursement_body(payload) -> str:
    claims = payload.get("claims", []) if isinstance(payload, dict) else []
    claims = [c for c in claims if isinstance(c, dict)]
    outstanding_total = payload.get("outstanding_total") if isinstance(payload, dict) else None
    outstanding_count = payload.get("outstanding_count") if isinstance(payload, dict) else None
    if not isinstance(outstanding_total, int):
        outstanding_total = sum(
            c.get("outstanding_amount") or 0 for c in claims
            if isinstance(c.get("outstanding_amount"), int)
            and c["outstanding_amount"] > 0)
    if not isinstance(outstanding_count, int):
        outstanding_count = sum(
            1 for c in claims
            if isinstance(c.get("outstanding_amount"), int)
            and c["outstanding_amount"] > 0)
    lines = [
        "🧾 Show Reimburse", DIVIDER, _updated_line(),
        f"Outstanding: {format_idr(outstanding_total)} "
        f"({outstanding_count} claims)",
    ]
    if not claims:
        lines.append("No reimbursement claims yet.")
        return "\n".join(lines)
    # Open claims first, then most recent settled/cancelled history.
    ordered = sorted(
        claims,
        key=lambda c: (
            0 if (c.get("outstanding_amount") or 0) > 0 else 1,
            str(c.get("purchase_date") or ""),
            c.get("id") or 0,
        ),
    )
    # Keep open claims chronological; history newest first by id.
    open_claims = [c for c in ordered if (c.get("outstanding_amount") or 0) > 0]
    history = sorted(
        [c for c in ordered if (c.get("outstanding_amount") or 0) <= 0],
        key=lambda c: c.get("id") or 0, reverse=True)
    for claim in (open_claims + history)[:10]:
        status = claim.get("status_label") or claim.get("status") or "-"
        desc = claim.get("description") or "-"
        category = claim.get("category_name") or "-"
        lines.append("")
        lines.append(f"Claim: #{claim.get('id')}")
        lines.append(f"Status: {status}")
        lines.append(f"Amount: {format_idr(claim.get('amount'))}")
        lines.append(f"What for: {desc}")
        lines.append(f"Category: {category}")
        lines.append(
            f"Purchase date: {_fmt_date(claim.get('purchase_date'))}")
        if (claim.get("outstanding_amount") or 0) > 0:
            lines.append(
                "Remaining: " + format_idr(claim.get("outstanding_amount")))
    if len(claims) > 10:
        lines.append(f"\nMore: {len(claims) - 10} more claims in the Mini App")
    return "\n".join(lines)


# ---------------------------------------------------------------- wizard

_TYPE_LABELS = {
    "💸 Expense": "expense",
    "Expense": "expense",
    "💵 Income": "income",
    "Income": "income",
    "🔁 Transfer": "transfer",
    "Transfer": "transfer",
}


def _store_choices(wizard: TransactionWizard, built) -> ReplyKeyboardMarkup:
    keyboard, choices, rows = built
    wizard.choices = choices
    wizard.choice_rows = rows
    return keyboard


def _choice_reprompt_keyboard(wizard: TransactionWizard) -> ReplyKeyboardMarkup:
    if wizard.choice_rows:
        return _reply_keyboard(wizard.choice_rows)
    return wizard_cancel_keyboard()


async def _prompt_amount(message, wizard: TransactionWizard, prefix: str = "") -> None:
    wizard.state = "amount"
    wizard.choices = {}
    wizard.choice_rows = []
    await message.reply_text(
        f"{prefix}How much?\n"
        "Enter a positive whole-Rupiah amount.\n"
        "Example: 300000, 300.000, or 300rb.",
        reply_markup=wizard_cancel_keyboard(),
    )


async def _prompt_description(message, wizard: TransactionWizard) -> None:
    wizard.state = "description"
    wizard.choices = {}
    wizard.choice_rows = []
    await message.reply_text(
        "Description: type one, or tap Skip for none.",
        reply_markup=wizard_description_keyboard(),
    )


def _review_body(wizard: TransactionWizard) -> str:
    return (
        f"🧾 Review Transaction\n{DIVIDER}\n"
        f"Type: {(wizard.type or '-').title()}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"Account: {wizard.account_name or wizard.account_id or '-'}\n"
        f"Destination: {wizard.destination_name or wizard.destination_account_id or '-'}\n"
        f"Category: {wizard.category_name or wizard.category_id or '-'}\n"
        f"Allocation: {wizard.allocation_name or '— none —'}\n"
        f"Description: {wizard.description or '-'}\n"
        "Status: not recorded yet\n"
        "Tap Confirm to save. Tap Cancel to discard."
    )


async def _prompt_review(message, wizard: TransactionWizard) -> None:
    wizard.state = "review"
    wizard.choices = {}
    wizard.choice_rows = []
    await message.reply_text(
        _review_body(wizard),
        reply_markup=wizard_review_keyboard(confirm_enabled=writes_enabled()),
    )


async def _cancel_wizard(message, sessions: dict, user_id) -> None:
    sessions.pop(user_id, None)
    await message.reply_text(
        "Cancelled. Nothing was recorded.",
        reply_markup=main_reply_keyboard(user_id),
    )


async def _submit_wizard(message, context, sessions: dict, user_id,
                         wizard: TransactionWizard) -> None:
    if not writes_enabled():
        await message.reply_text(
            "Preview only: Confirm is disabled on this bot.\n"
            "Nothing was recorded.",
            reply_markup=wizard_review_keyboard(confirm_enabled=False),
        )
        return
    if wizard.confirmed:
        sessions.pop(user_id, None)
        await message.reply_text(
            "This confirmation was already processed.",
            reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
        )
        return
    incomplete = (
        wizard.amount is None
        or wizard.account_id is None
        or (wizard.type != "transfer" and wizard.category_id is None)
        or (wizard.type == "transfer" and wizard.destination_account_id is None)
        or wizard.type is None
    )
    if incomplete:
        await message.reply_text(
            "Review is incomplete. Check the fields above.",
            reply_markup=wizard_review_keyboard(confirm_enabled=True),
        )
        return
    gate = context.bot_data.setdefault("write_idempotency", TestWriteIdempotency())
    wizard.confirmed = True
    confirmation_key = wizard.confirmation_key
    try:
        if wizard.type == "expense":
            validate_split(
                [WizardItem(category_id=wizard.category_id, amount=wizard.amount)],
                [WizardPayment(account_id=wizard.account_id, amount=wizard.amount)],
            )
            result = await gate.submit_expense(
                confirmation_key,
                tx_date=date.today().isoformat(),
                budget_period_id=wizard.budget_period_id
                or await get_current_budget_period_id(),
                item_category_id=wizard.category_id,
                item_amount=wizard.amount,
                payment_account_id=wizard.account_id,
                description=wizard.description or "TGB-06 synthetic expense",
            )
        elif wizard.type == "income":
            result = await gate.submit_income(
                confirmation_key,
                tx_date=date.today().isoformat(),
                destination_account_id=wizard.account_id,
                received_amount=wizard.amount,
                item_category_id=wizard.category_id,
                description=wizard.description or "TGB-06 synthetic income",
            )
        else:
            result = await gate.submit_transfer(
                confirmation_key,
                tx_date=date.today().isoformat(),
                source_account_id=wizard.account_id,
                destination_account_id=wizard.destination_account_id,
                amount=wizard.amount,
                description=wizard.description or "TGB-07 synthetic transfer",
                allocation_category_id=wizard.allocation_category_id,
            )
    except Exception:
        wizard.confirmed = False
        await message.reply_text(
            "⚠️ Save failed. Nothing was assumed saved.\n"
            "Check Recent Activity before you retry.",
            reply_markup=wizard_review_keyboard(confirm_enabled=True),
        )
        return
    sessions.pop(user_id, None)
    await message.reply_text(
        f"✅ Transaction recorded\n{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"{'ID' if 'id' in result else 'IDs'}: "
        f"{result.get('id') or result.get('transaction_ids')}",
        reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
    )


# ------------------------------------------------- wife claim quick flow

def _jakarta_today() -> date:
    return datetime.now(ZoneInfo("Asia/Jakarta")).date()


async def _prompt_claim_amount(message, wizard: TransactionWizard) -> None:
    wizard.state = "claim_amount"
    wizard.choices = {}
    wizard.choice_rows = []
    await message.reply_text(
        "🧺 Claim Reimbursement\n"
        f"{DIVIDER}\n"
        "Step 1 of 5: Amount\n"
        "How much did you pay?\n"
        "Example: 300000, 300.000, or 300rb.\n"
        "Nothing is recorded until you tap Confirm at the end.\n"
        "Tap Cancel anytime to stop.",
        reply_markup=wizard_cancel_keyboard(),
    )


async def _prompt_claim_purpose(message, wizard: TransactionWizard) -> None:
    wizard.state = "claim_purpose"
    wizard.choices = {}
    wizard.choice_rows = []
    await message.reply_text(
        "🧺 Claim Reimbursement\n"
        f"{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        "Step 2 of 5: What for\n"
        "What was it for? Keep it short, e.g. groceries.",
        reply_markup=wizard_purpose_keyboard(),
    )


def _claim_category_rows(categories: list[dict]) -> list[tuple[str, dict]]:
    by_id = {row.get("id"): row for row in categories}
    labelled = []
    for row in categories:
        parent = by_id.get(row.get("parent_category_id"))
        label = (
            f"{parent['name']} › {row['name']}" if parent else str(row["name"])
        )
        labelled.append((label, row))
    return sorted(labelled, key=lambda item: item[0].casefold())


CLAIM_DATE_TODAY_LABEL = "📅 Today"
CLAIM_DATE_YESTERDAY_LABEL = "📅 Yesterday"


def _claim_date_keyboard():
    return _reply_keyboard([
        [CLAIM_DATE_TODAY_LABEL, CLAIM_DATE_YESTERDAY_LABEL],
        [BACK_LABEL, CANCEL_LABEL],
    ])


def parse_claim_date(text: str) -> date:
    """Parse a wife-claim transaction date. Accepts the quick
    buttons plus typed DD-MM-YYYY / DD/MM/YYYY / YYYY-MM-DD.
    Future dates and backdating beyond 2 months are rejected
    (mirrors the backend _check_reimbursement_date rule)."""
    today = _jakarta_today()
    value = " ".join(text.split())
    if value in (CLAIM_DATE_TODAY_LABEL, "📅 Hari ini"):
        return today
    if value in (CLAIM_DATE_YESTERDAY_LABEL, "📅 Kemarin"):
        return today - timedelta(days=1)
    parsed = None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, fmt).date()
            break
        except ValueError:
            continue
    if parsed is None:
        raise ValueError(
            "Date not readable. Tap Today/Yesterday, or "
            "type DD-MM-YYYY, e.g. 18-12-2026.")
    if parsed > today:
        raise ValueError(
            "Purchase date cannot be in the future. "
            f"Today is {today.strftime('%d-%m-%Y')}.")
    month_index = today.year * 12 + today.month - 1 - 2
    year, month = month_index // 12, month_index % 12 + 1
    from calendar import monthrange
    min_date = date(year, month,
                    min(today.day, monthrange(year, month)[1]))
    if parsed < min_date:
        raise ValueError(
            "Backdating is limited to 2 months — earliest "
            f"{min_date.strftime('%d-%m-%Y')}.")
    return parsed


async def _prompt_claim_date(message, wizard: TransactionWizard) -> None:
    wizard.state = "claim_date"
    wizard.choices = {}
    wizard.choice_rows = []
    today = _jakarta_today()
    await message.reply_text(
        "🧺 Claim Reimbursement\n"
        f"{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"What for: {wizard.description}\n"
        "Step 3 of 5: Purchase date\n"
        "When was the purchase?\n"
        f"Default: today ({today.strftime('%d-%m-%Y')})\n"
        "Tap Today or Yesterday, or type DD-MM-YYYY.",
        reply_markup=_claim_date_keyboard(),
    )


async def _prompt_claim_category(message, wizard: TransactionWizard) -> bool:
    try:
        categories = await get_categories("EXPENSE")
    except Exception:
        await message.reply_text(
            "Pocket Ledger API is unavailable. Please try again.",
            reply_markup=wizard_purpose_keyboard(),
        )
        return False
    if not categories:
        await message.reply_text(
            "No expense categories available yet.",
            reply_markup=main_reply_keyboard(),
        )
        return False
    wizard.state = "claim_category"
    # Reuse the choice keyboard machinery, with parent-aware labels.
    from features.telegram.wizard import _choice_keyboard
    built = _choice_keyboard(
        _claim_category_rows(categories), extra_rows=[[BACK_LABEL]])
    await message.reply_text(
        "🧺 Claim Reimbursement\n"
        f"{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"What for: {wizard.description}\n"
        f"Purchase date: {wizard.purchase_date or '-'}\n"
        "Step 4 of 5: Category\n"
        "Choose a category:",
        reply_markup=_store_choices(wizard, built),
    )
    return True


async def _claim_duplicate_warning(wizard: TransactionWizard) -> str | None:
    try:
        payload = await get_reimbursement_claims(outstanding_only=True)
    except Exception:
        return ("⚠️ Duplicate check is unavailable right now.\n"
                "Check the amount and what it was for before Confirm.")
    claim_date = wizard.purchase_date or _jakarta_today().isoformat()
    purpose = (wizard.description or "").casefold()
    matches = []
    for claim in payload.get("claims", []):
        if not isinstance(claim, dict):
            continue
        other = str(claim.get("description") or "").casefold()
        if (
            claim.get("amount") == wizard.amount
            and claim.get("purchase_date") == claim_date
            and purpose and other
            and (purpose in other or other in purpose)
        ):
            matches.append(claim.get("id"))
    if matches:
        return (
            "⚠️ A similar claim already exists on that date "
            f"(ID {', '.join(str(x) for x in matches)}).\n"
            "Tap Confirm only if this is a different purchase."
        )
    return None


def _claim_review_body(wizard: TransactionWizard) -> str:
    lines = [
        "🧺 Review Reimbursement Claim",
        DIVIDER,
        "Step 5 of 5: Check and Confirm",
        f"Amount: {format_idr(wizard.amount)}",
        f"What for: {wizard.description or '-'}",
        f"Category: {wizard.category_name or '-'}",
        "Purchase date: "
        f"{wizard.purchase_date or _jakarta_today().isoformat()}",
        "Paid with: your own money",
        "After Confirm: recorded as owed back to you",
        "Note: your balance is not tracked.",
        "Status: not recorded yet",
        "Tap Confirm to save. Tap Back or Edit to fix. "
        "Tap Cancel to discard.",
    ]
    if wizard.duplicate_warning:
        lines.append(wizard.duplicate_warning)
    return "\n".join(lines)


async def _prompt_claim_review(message, wizard: TransactionWizard) -> None:
    wizard.state = "claim_review"
    wizard.choices = {}
    wizard.choice_rows = []
    wizard.duplicate_warning = await _claim_duplicate_warning(wizard)
    await message.reply_text(
        _claim_review_body(wizard),
        reply_markup=wizard_review_keyboard(
            confirm_enabled=reimbursement_writes_enabled(),
            include_back=True),
    )


async def _notify_claim(context, actor_id, text: str) -> list[int]:
    """Notify the other allowlisted household member(s). Failure never
    rolls back a recorded claim; caller reports it in the popup."""
    bot = getattr(context, "bot", None)
    send = getattr(bot, "send_message", None)
    if send is None:
        return []
    allowed = context.bot_data.get("allowed_user_ids", set())
    message_ids = []
    for recipient_id in sorted(allowed):
        if recipient_id == actor_id:
            continue
        sent = await send(chat_id=recipient_id, text=text)
        message_id = getattr(sent, "message_id", None)
        if isinstance(message_id, int):
            message_ids.append(message_id)
    return message_ids


async def _submit_claim(message, context, sessions: dict, user_id,
                        wizard: TransactionWizard) -> None:
    if not reimbursement_writes_enabled():
        await message.reply_text(
            "Claim Reimbursement is not enabled on this bot.\n"
            "Nothing was recorded.",
            reply_markup=wizard_review_keyboard(
                confirm_enabled=False, include_back=True),
        )
        return
    if wizard.confirmed:
        sessions.pop(user_id, None)
        await message.reply_text(
            "This confirmation was already processed.",
            reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
        )
        return
    if wizard.amount is None or wizard.category_id is None \
            or not wizard.description:
        await message.reply_text(
            "Claim is incomplete. Check amount, what for, and category.",
            reply_markup=wizard_review_keyboard(
                confirm_enabled=True, include_back=True),
        )
        return
    gate = context.bot_data.setdefault(
        "write_idempotency", TestWriteIdempotency())
    wizard.confirmed = True
    try:
        result = await gate.submit_reimbursement_claim(
            wizard.confirmation_key,
            amount=wizard.amount,
            purchase_date=(wizard.purchase_date
                           or _jakarta_today().isoformat()),
            category_id=wizard.category_id,
            description=wizard.description,
            actor_telegram_id=user_id,
        )
    except Exception:
        wizard.confirmed = False
        await message.reply_text(
            "⚠️ Claim failed to save. Nothing was recorded.\n"
            "Your input is kept. Tap Confirm again, or Cancel.",
            reply_markup=wizard_review_keyboard(
                confirm_enabled=True, include_back=True),
        )
        return
    sessions.pop(user_id, None)
    outstanding_total = result.get("outstanding_total")
    outstanding_count = result.get("outstanding_count")
    total_line = (
        f"Total outstanding: {format_idr(outstanding_total)} "
        f"({outstanding_count} claims)\n"
        if isinstance(outstanding_total, int)
        and isinstance(outstanding_count, int) else ""
    )
    duplicate = result.get("duplicate_warning")
    duplicate_line = (
        "⚠️ A similar open claim already exists.\n"
        if duplicate else ""
    )
    notify_text = (
        "🧺 New reimbursement claim\n"
        f"{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"What for: {wizard.description}\n"
        f"Category: {wizard.category_name}\n"
        "Purchase date: "
        f"{wizard.purchase_date or _jakarta_today().isoformat()}\n"
        f"{total_line}".rstrip()
    )
    notification_line = ""
    try:
        message_ids = await _notify_claim(context, user_id, notify_text)
        if message_ids:
            notification_line = "Notification sent.\n"
    except Exception:
        notification_line = (
            "⚠️ Claim recorded, but the notification failed.\n")
    await message.reply_text(
        "✅ Reimbursement claim recorded\n"
        f"{DIVIDER}\n"
        f"Amount: {format_idr(wizard.amount)}\n"
        f"What for: {wizard.description}\n"
        f"Category: {wizard.category_name}\n"
        "Purchase date: "
        f"{wizard.purchase_date or _jakarta_today().isoformat()}\n"
        f"{total_line}{duplicate_line}{notification_line}"
        f"Claim ID: {result.get('id')}",
        reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
    )


async def _handle_claim_text(update, context, sessions: dict, user_id,
                             wizard: TransactionWizard, text: str) -> None:
    message = update.message
    if text in (CANCEL_LABEL, "Cancel"):
        await _cancel_wizard(message, sessions, user_id)
        return
    if wizard.state == "claim_amount":
        try:
            wizard.amount = parse_positive_amount(text)
        except ValueError as cause:
            await message.reply_text(
                str(cause), reply_markup=wizard_cancel_keyboard())
            return
        await _prompt_claim_purpose(message, wizard)
        return
    if wizard.state == "claim_purpose":
        if text in (BACK_LABEL, "Back"):
            await _prompt_claim_amount(message, wizard)
            return
        purpose = " ".join(text.split())
        if not purpose or len(purpose) > 200:
            await message.reply_text(
                "What was it for? Type it in 200 characters or less.",
                reply_markup=wizard_purpose_keyboard(),
            )
            return
        wizard.description = purpose
        await _prompt_claim_date(message, wizard)
        return
    if wizard.state == "claim_date":
        if text in (BACK_LABEL, "Back"):
            await _prompt_claim_purpose(message, wizard)
            return
        try:
            wizard.purchase_date = parse_claim_date(text).isoformat()
        except ValueError as cause:
            await message.reply_text(
                str(cause), reply_markup=_claim_date_keyboard())
            return
        if not await _prompt_claim_category(message, wizard):
            wizard.state = "claim_date"
        return
    if wizard.state == "claim_category":
        if text in (BACK_LABEL, "Back"):
            await _prompt_claim_date(message, wizard)
            return
        if text not in wizard.choices:
            await message.reply_text(
                "Choose a category with the buttons below.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        row = wizard.choices[text]
        wizard.category_id = int(row["id"])
        wizard.category_name = text
        await _prompt_claim_review(message, wizard)
        return
    if wizard.state == "claim_review":
        if text in (BACK_LABEL, "Back"):
            if not await _prompt_claim_category(message, wizard):
                wizard.state = "claim_review"
            return
        if text in ("✏️ Edit", "Edit"):
            await _prompt_claim_amount(message, wizard)
            return
        if text in ("✅ Confirm", "🔒 Confirm (disabled)", "Confirm"):
            await _submit_claim(message, context, sessions, user_id, wizard)
            return
        await message.reply_text(
            "Tap Edit, Back, Confirm, or Cancel below.\n"
            "Nothing is recorded until you tap Confirm.",
            reply_markup=wizard_review_keyboard(
                confirm_enabled=reimbursement_writes_enabled(),
                include_back=True),
        )
        return
    sessions.pop(user_id, None)
    await message.reply_text(
        "Claim timed out. Nothing was recorded.\n"
        "Tap Claim Reimbursement to start again.",
        reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
    )


async def _handle_wizard_text(update, context, sessions: dict, user_id,
                              wizard: TransactionWizard, text: str) -> None:
    message = update.message
    if text in (CANCEL_LABEL, "Cancel"):
        await _cancel_wizard(message, sessions, user_id)
        return

    if wizard.state == "type":
        tx_type = _TYPE_LABELS.get(text)
        if tx_type is None:
            await message.reply_text(
                "Choose a type with the buttons below.",
                reply_markup=wizard_type_keyboard(),
            )
            return
        wizard.type = tx_type
        await _prompt_amount(message, wizard, f"{tx_type.title()} selected. ")
        return

    if wizard.state == "amount":
        try:
            wizard.amount = parse_positive_amount(text)
        except ValueError as cause:
            await message.reply_text(
                str(cause), reply_markup=wizard_cancel_keyboard())
            return
        try:
            accounts = await get_accounts()
        except Exception:
            await message.reply_text(
                "Pocket Ledger API is unavailable. Please try again.",
                reply_markup=wizard_cancel_keyboard(),
            )
            return
        if not accounts:
            sessions.pop(user_id, None)
            await message.reply_text(
                "No accounts are available.",
                reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
            )
            return
        wizard.state = "account"
        prompt = (
            f"Amount: {format_idr(wizard.amount)}\n"
            + ("Choose a source account." if wizard.type == "transfer"
               else "Choose an account.")
        )
        await message.reply_text(
            prompt,
            reply_markup=_store_choices(
                wizard, wizard_account_keyboard(accounts)),
        )
        return

    if wizard.state == "account":
        if text not in wizard.choices:
            await message.reply_text(
                "Choose an account with the buttons below.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        row = wizard.choices[text]
        wizard.account_id = int(row["id"])
        wizard.account_name = str(row["name"])
        if wizard.type == "transfer":
            try:
                accounts = await get_accounts()
            except Exception:
                await message.reply_text(
                    "Pocket Ledger API is unavailable. Please try again.",
                    reply_markup=_choice_reprompt_keyboard(wizard),
                )
                return
            built = wizard_destination_account_keyboard(
                accounts, wizard.account_id)
            if not built[1]:
                sessions.pop(user_id, None)
                await message.reply_text(
                    "No destination account is available.",
                    reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
                )
                return
            wizard.state = "destination"
            await message.reply_text(
                "Choose a destination account.",
                reply_markup=_store_choices(wizard, built),
            )
            return
        try:
            categories = await get_categories(
                "EXPENSE" if wizard.type == "expense" else "INCOME")
        except Exception:
            await message.reply_text(
                "Pocket Ledger API is unavailable. Please try again.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        if not categories:
            sessions.pop(user_id, None)
            await message.reply_text(
                "No categories are available.",
                reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
            )
            return
        wizard.state = "category"
        await message.reply_text(
            "Choose a category.",
            reply_markup=_store_choices(
                wizard, wizard_category_keyboard(categories)),
        )
        return

    if wizard.state == "destination":
        if text not in wizard.choices:
            await message.reply_text(
                "Choose a destination account with the buttons below.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        row = wizard.choices[text]
        if int(row["id"]) == wizard.account_id:
            await message.reply_text(
                "Source and destination must be different.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        wizard.destination_account_id = int(row["id"])
        wizard.destination_name = str(row["name"])
        try:
            categories = await get_categories("ALLOCATION")
        except Exception:
            await message.reply_text(
                "Pocket Ledger API is unavailable. Please try again.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        if not categories:
            await _prompt_description(message, wizard)
            return
        wizard.state = "allocation"
        await message.reply_text(
            "🟣 Allocation (optional)\n"
            "Intent tag only: fills that allocation budget, "
            "not spending.\n"
            "⭐ = default suggestion for this destination.",
            reply_markup=_store_choices(wizard, wizard_allocation_keyboard(
                categories, wizard.destination_account_id)),
        )
        return

    if wizard.state == "allocation":
        if text not in wizard.choices:
            await message.reply_text(
                "Choose an allocation with the buttons below.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        row = wizard.choices[text]
        if row is None:
            wizard.allocation_category_id = None
            wizard.allocation_name = None
        else:
            wizard.allocation_category_id = int(row["id"])
            wizard.allocation_name = str(row["name"])
        await _prompt_description(message, wizard)
        return

    if wizard.state == "category":
        if text in (BACK_LABEL, "Back"):
            wizard.category_id = None
            wizard.category_name = None
            await _prompt_amount(message, wizard)
            return
        if text not in wizard.choices:
            await message.reply_text(
                "Choose a category with the buttons below.",
                reply_markup=_choice_reprompt_keyboard(wizard),
            )
            return
        row = wizard.choices[text]
        wizard.category_id = int(row["id"])
        wizard.category_name = str(row["name"])
        await _prompt_description(message, wizard)
        return

    if wizard.state == "description":
        wizard.description = (
            None if text in (SKIP_LABEL, "Skip") or text.lower() in ("-", "none")
            else text
        )
        await _prompt_review(message, wizard)
        return

    if wizard.state == "review":
        if text in ("✏️ Edit", "Edit"):
            await _prompt_amount(message, wizard)
            return
        if text in ("✅ Confirm", "🔒 Confirm (disabled)", "Confirm"):
            await _submit_wizard(message, context, sessions, user_id, wizard)
            return
        await message.reply_text(
            "Tap Edit, Confirm, or Cancel below.\nNothing is recorded until you tap Confirm.",
            reply_markup=wizard_review_keyboard(
                confirm_enabled=writes_enabled()),
        )
        return

    sessions.pop(user_id, None)
    await message.reply_text(
        "Session timed out. Nothing was recorded.",
        reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
    )



# --------------------------------------- iOS Shortcut intake (non-token)
# Shortcut OCRs on-device and shares text into this chat. Telegram auth
# + allowlist replace any device token. Draft is editable (amount,
# account, category, subcategory, datetime, description); a write
# happens only on Confirm, behind its own intake gate.

async def _intake_categories(draft: IntakeDraft) -> list[dict]:
    tx_type = {"income": "INCOME", "transfer": "ALLOCATION",
               "repay": "ALLOCATION"}.get(draft.direction, "EXPENSE")
    return await get_categories(tx_type)


async def _resolve_intake_draft(draft: IntakeDraft) -> None:
    accounts = await get_accounts()
    resolve_account(draft, accounts)
    resolve_destination(draft, accounts)
    if draft.direction in ("expense", "income"):
        resolve_category(draft, await _intake_categories(draft))


async def _intake_duplicate_check(draft: IntakeDraft) -> None:
    if not draft.amount or draft.direction == BALANCE_CORRECTION:
        # Corrections dedupe by queue fingerprint/message hash;
        # history item amounts are unsigned and would false-match.
        return
    try:
        history = await get_history(page_size=50)
    except Exception:
        return
    want_date = draft.tx_datetime.date().isoformat()
    needle = (draft.merchant or draft.description or "").lower()
    for row in history.get("items", []):
        if not isinstance(row, dict):
            continue
        amounts = [i.get("amount") for i in row.get("items", [])
                   if isinstance(i, dict)]
        if draft.amount not in amounts:
            continue
        if str(row.get("tx_date") or "")[:10] != want_date:
            continue
        desc = str(row.get("description") or "").lower()
        if needle and needle not in desc and desc not in needle:
            continue
        draft.duplicate_warning = (
            f"Similar to recorded transaction #{row.get('id')} "
            f"({format_idr(draft.amount)}, {want_date}).")
        return


async def _intake_message(message, text, markup, edit=False) -> None:
    """Edit the bot draft message in place when possible.

    Stacking a new message per tap plus a ReplyKeyboardMarkup is
    what made the bottom keyboard keep rising over the draft
    (Alex, 22 Dec 2026). Intake steps are inline-only; the main
    reply keyboard is restored only on Confirm/Cancel.
    """
    edit_text = getattr(message, "edit_text", None)
    if edit and edit_text is not None:
        try:
            await edit_text(text, reply_markup=markup)
            return
        except Exception as exc:
            # Repeated tap with identical text/markup: Telegram
            # rejects the edit as not modified. That is success —
            # resending stacks a duplicate draft (Alex, 22 Dec 2026).
            if "message is not modified" in str(exc).lower():
                return
            LOG.warning("intake edit failed, resending once: %s", exc)
    await message.reply_text(text, reply_markup=markup)


async def _show_intake_draft(message, draft: IntakeDraft,
                             edit=False) -> None:
    draft.state = "review"
    draft.touch()
    persist_draft(draft)
    await _intake_message(
        message, draft_body(draft, mode_label(), format_idr),
        draft_keyboard(draft), edit=edit)


async def _start_intake(update, context, user_id, raw_text: str) -> None:
    draft = parse_intake(raw_text)
    try:
        await _resolve_intake_draft(draft)
    except Exception:
        pass
    await _intake_duplicate_check(draft)
    context.bot_data.setdefault("intake_sessions", {})[user_id] = draft
    await _show_intake_draft(update.message, draft)




def _gmail_drafts_all(context, user_id) -> list[IntakeDraft]:
    """Active + pending + persisted unconfirmed Gmail drafts.

    Deduped by gmail_draft_id, oldest received first. Persisted
    records are the source of truth after expiry/restart, so an
    in-memory copy never hides a stored one.
    """
    by_id: dict[str, IntakeDraft] = {}
    for draft in load_persisted_drafts():
        by_id[draft.gmail_draft_id] = draft
    for draft in context.bot_data.get("gmail_pending_drafts", []):
        if draft.gmail_draft_id:
            by_id.setdefault(draft.gmail_draft_id, draft)
    active = context.bot_data.get("intake_sessions", {}).get(user_id)
    if active is not None and active.gmail_draft_id:
        by_id[active.gmail_draft_id] = active
    return sorted(
        by_id.values(),
        key=lambda d: d.draft_received_at.isoformat()
        if d.draft_received_at else "")


def _gmail_draft_line(draft: IntakeDraft) -> str:
    when = (draft.draft_received_at.strftime("%d %b %Y %H:%M")
            if draft.draft_received_at else "—")
    amount = (format_signed_money(draft.amount, draft.currency)
              if draft.amount else "—")
    label = draft.description or draft.merchant or draft.direction
    return f"📨 {when} WIB · {amount} · {label}"[:120]


def _gmail_resend_keyboard(drafts: list[IntakeDraft]):
    rows = []
    for draft in drafts[:10]:
        when = (draft.draft_received_at.strftime("%d %b %H:%M")
                if draft.draft_received_at else "—")
        amount = (format_signed_money(draft.amount, draft.currency)
                  if draft.amount else "—")
        # Telegram callback_data max 64 bytes; gmail_draft_id is a
        # 64-char sha256, so the full id overflowed and every
        # Draft Gmail tap died with Button_data_invalid (24 Dec
        # 2026). Carry a 32-char prefix; resend matches by prefix.
        rows.append([InlineKeyboardButton(
            f"📨 Resend {when} · {amount}"[:60],
            callback_data=(
                f"intake:resend:{(draft.gmail_draft_id or '')[:32]}"))])
    return InlineKeyboardMarkup(rows) if rows else None


async def _run_gmail_check(message, context, user_id, keyboard) -> None:
    """On-demand Gmail check (Alex-only; gated by env flag).

    Option C (Alex, 27 Dec 2026): with POCKET_LEDGER_GMAIL_LOCAL=1
    the bot runs both pollers locally on the Pi against the Gmail
    API (readonly token on Pi) -- instant, no cron. Without it, the
    request/result file bridge to the VM runner is used. Double-tap
    never double-runs. Draft-only/Confirm-only unchanged; this
    never writes a transaction.
    """
    import os as _os
    if _os.getenv("POCKET_LEDGER_GMAIL_LOCAL") == "1":
        if context.bot_data.get("gmail_check_running"):
            await message.reply_text(
                "🔍 Check Gmail: already running. Please wait.",
                reply_markup=keyboard)
            return
        context.bot_data["gmail_check_running"] = True
        try:
            await message.reply_text(
                "🔍 Checking Gmail…\n"
                "Sources: BCA, Jago/GoPay\n"
                "New drafts appear right here.",
                reply_markup=keyboard)
            from features.telegram.gmail_poller import run_all
            result = await asyncio.to_thread(run_all)
            await message.reply_text(
                format_summary(result), reply_markup=keyboard)
        finally:
            context.bot_data["gmail_check_running"] = False
        return
    if context.bot_data.get("gmail_check_running"):
        await message.reply_text(
            "🔍 Check Gmail: already running. Please wait.",
            reply_markup=keyboard)
        return
    request = create_request(user_id)
    if request is None:
        await message.reply_text(
            "🔍 Check Gmail: already running. Please wait.",
            reply_markup=keyboard)
        return
    context.bot_data["gmail_check_running"] = True
    try:
        await message.reply_text(
            "🔍 Checking Gmail…\n"
            "Sources: BCA, Jago/GoPay\n"
            "New drafts appear right here.",
            reply_markup=keyboard)
        result = None
        for _ in range(60):  # up to ~2 minutes
            await asyncio.sleep(2)
            result = read_result(request["request_id"])
            if result is not None:
                break
        if result is None:
            await message.reply_text(
                "⏰ Check Gmail: no result within 2 minutes\n"
                "Request: saved, will still be processed\n"
                "Drafts found appear in Gmail Drafts.\n"
                "Tap Check Gmail again later.",
                reply_markup=keyboard)
            return
        await message.reply_text(
            format_summary(result), reply_markup=keyboard)
    finally:
        context.bot_data["gmail_check_running"] = False


async def _show_gmail_drafts(message, context, user_id) -> None:
    drafts = _gmail_drafts_all(context, user_id)
    if not drafts:
        await message.reply_text(
            "📨 Gmail Drafts\n" + DIVIDER
            + f"\n{_updated_line()}"
            + "\nNo Gmail drafts waiting for Confirm.",
            reply_markup=main_reply_keyboard(
                user_id, _ordered_user_ids(context)))
        return
    lines = [f"📨 Gmail Drafts: {len(drafts)} waiting", DIVIDER,
             _updated_line()]
    lines += [_gmail_draft_line(d) for d in drafts[:10]]
    lines.append("Status: not recorded yet")
    lines.append("Tap Resend to reopen a draft, then Confirm to save.")
    await message.reply_text(
        "\n".join(lines),
        reply_markup=_gmail_resend_keyboard(drafts))


def _is_draft_owner(context, user_id) -> bool:
    """First allowlist entry is the owner (Alex).

    Queued drafts (Gmail or manual balance correction) are
    owner-only: the wife must never resend, edit, cancel or
    Confirm one, even if a button reaches her chat.
    """
    ordered = _ordered_user_ids(context)
    return bool(ordered) and user_id == ordered[0]


async def _resend_gmail_draft(message, context, user_id,
                              gmail_draft_id: str) -> bool:
    """Reactivate a persisted Gmail draft with a fresh TTL."""
    if not _is_draft_owner(context, user_id):
        return False
    drafts = _gmail_drafts_all(context, user_id)
    # gmail_draft_id here may be the 32-char callback prefix.
    draft = next((d for d in drafts
                  if d.gmail_draft_id
                  and (d.gmail_draft_id == gmail_draft_id
                       or (len(gmail_draft_id) >= 16
                           and d.gmail_draft_id.startswith(
                               gmail_draft_id)))),
                 None)
    if draft is None:
        return False
    draft.touch()
    draft.state = "review"
    try:
        await _resolve_intake_draft(draft)
    except Exception:
        pass
    await _intake_duplicate_check(draft)
    persist_draft(draft)
    context.bot_data.setdefault("intake_sessions", {})[user_id] = draft
    pending = context.bot_data.setdefault("gmail_pending_drafts", [])
    context.bot_data["gmail_pending_drafts"] = [
        d for d in pending if d.gmail_draft_id != gmail_draft_id]
    await message.reply_text(
        draft_body(draft, mode_label(), format_idr),
        reply_markup=draft_keyboard(draft))
    return True


async def _activate_next_gmail_draft(context, user_id) -> bool:
    pending = context.bot_data.setdefault("gmail_pending_drafts", [])
    sessions = context.bot_data.setdefault("intake_sessions", {})
    active = sessions.get(user_id)
    if active is not None and active.expired():
        # Expired draft must not block the Gmail queue forever
        # (Alex, 23 Dec 2026: Pocket not updating).
        sessions.pop(user_id, None)
        active = None
    if not pending or active is not None:
        return False
    draft = pending.pop(0)
    # TTL starts when the draft becomes active, not while it waits
    # behind earlier drafts in the pending queue.
    draft.touch()
    persist_draft(draft)
    try:
        await _resolve_intake_draft(draft)
    except Exception:
        pass
    await _intake_duplicate_check(draft)
    # Persist the resolved copy too: the pre-resolve record left
    # account/category null in the store (24 Dec 2026 Grab draft).
    persist_draft(draft)
    sessions[user_id] = draft
    await context.bot.send_message(
        chat_id=user_id,
        text=draft_body(draft, mode_label(), format_idr),
        reply_markup=draft_keyboard(draft),
    )
    return True



def _restore_persisted_gmail_drafts(context, user_id) -> None:
    known = {d.gmail_draft_id for d in
             context.bot_data.get("gmail_pending_drafts", [])}
    active = context.bot_data.get("intake_sessions", {}).get(user_id)
    if active is not None and active.gmail_draft_id:
        known.add(active.gmail_draft_id)
    for draft in load_persisted_drafts():
        if draft.gmail_draft_id not in known:
            context.bot_data.setdefault(
                "gmail_pending_drafts", []).append(draft)


async def process_gmail_intake_queue(context) -> int:
    """Gmail queue -> one editable draft at a time for Alex."""
    if not gmail_intake_enabled():
        return 0
    ordered = _ordered_user_ids(context)
    if not ordered:
        return 0
    user_id = ordered[0]
    # Restart recovery (once per bot start): persisted
    # unconfirmed drafts rejoin the pending queue, deduped by
    # gmail_draft_id. Not every loop tick — an expired draft
    # waits for Alex's Resend tap instead of nagging every TTL.
    if context.bot_data.get("gmail_drafts_restored"):
        pass
    else:
        context.bot_data["gmail_drafts_restored"] = True
        _restore_persisted_gmail_drafts(context, user_id)
    directory = inbox_dir()
    if not directory.is_dir():
        await _activate_next_gmail_draft(context, user_id)
        return 0
    # SEC-GMAIL-06 (27 Dec 2026): .invalid payloads are kept for
    # forensics but pruned after 30 days so they cannot pile up.
    cutoff = time.time() - 30 * 86400
    for stale in directory.glob("*.invalid"):
        try:
            if stale.stat().st_mtime < cutoff:
                stale.unlink(missing_ok=True)
        except OSError:
            continue
    state = load_state()
    seen_hashes = set(state["message_hashes"])
    seen_fps = set(state["fingerprints"])
    queued = 0
    for path in sorted(directory.glob("*.json")):
        try:
            payload = validate_payload(json.loads(path.read_text()))
        except Exception:
            target = path.with_suffix(".invalid")
            if target.exists():
                target = path.with_name(
                    f"{path.stem}-{int(time.time())}.invalid")
            path.rename(target)
            continue
        if payload["message_hash"] in seen_hashes:
            # Replay of the same email: never double-record.
            path.unlink(missing_ok=True)
            continue
        # SEC-GMAIL-01 (27 Dec 2026): a fingerprint match alone is a
        # legitimate repeat transaction (e.g. two Grab Rp9.000 same
        # day), not a replay. Keep the draft and warn visibly; the
        # existing two-tap Confirm override decides.
        repeat_fingerprint = payload["fingerprint"] in seen_fps
        seen_hashes.add(payload["message_hash"])
        seen_fps.add(payload["fingerprint"])
        state["message_hashes"].append(payload["message_hash"])
        state["fingerprints"].append(payload["fingerprint"])
        save_state(state)
        new_draft = payload_to_draft(payload)
        if repeat_fingerprint:
            new_draft.duplicate_warning = (
                "Possible repeat: amount, date, merchant, and account "
                "match an earlier draft or transaction. "
                "Check before you tap Confirm.")
        persist_draft(new_draft)
        context.bot_data.setdefault("gmail_pending_drafts", []).append(
            new_draft)
        path.unlink(missing_ok=True)
        queued += 1
    await _activate_next_gmail_draft(context, user_id)
    return queued


async def _handle_intake_edit_text(update, context, user_id,
                                   draft: IntakeDraft, raw_text: str) -> bool:
    """Consume typed edits. Returns True when handled."""
    draft.touch()
    if raw_text in (BACK_LABEL, "Back"):
        # Back out of one field (or a stale reply keyboard) without
        # cancelling the whole draft.
        await _show_intake_draft(update.message, draft)
        return True
    if draft.state == "review" and raw_text not in (CANCEL_LABEL, "Cancel"):
        return False
    if raw_text in (CANCEL_LABEL, "Cancel"):
        context.bot_data.get("intake_sessions", {}).pop(user_id, None)
        remove_draft(draft.gmail_draft_id)
        await update.message.reply_text(
            "Draft cancelled. Nothing was recorded.",
            reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)))
        return True
    try:
        if draft.state == "edit_amount":
            draft.amount = (
                parse_signed_amount(raw_text)
                if draft.direction == BALANCE_CORRECTION
                else parse_positive_amount(raw_text))
        elif draft.state == "edit_datetime":
            parsed = parse_datetime_text(raw_text)
            if parsed is None:
                raise ValueError(
                    "Use format: 21-12-2026 17:30, or 21-12-2026.")
            draft.tx_datetime = parsed
            draft.datetime_defaulted = False
        elif draft.state == "edit_description":
            draft.description = raw_text.strip()[:200] or None
            if draft.direction == BALANCE_CORRECTION:
                draft.correction_reason = draft.description
        else:
            return False
    except ValueError as exc:
        await update.message.reply_text(
            f"⚠️ {exc}\nTap Back to return to the draft. "
            "Back does not cancel it.",
            reply_markup=edit_prompt_keyboard())
        return True
    draft.duplicate_override = False
    await _intake_duplicate_check(draft)
    await _show_intake_draft(update.message, draft)
    return True


async def _notify_wife_intake_approved(context, user_id,
                                       draft: IntakeDraft,
                                       balance_line: str) -> bool | None:
    """Notify wife after Alex approves an intake draft.

    Production only: wife is Production-only, DEV/TEST is Alex
    only (Alex, 22 Dec 2026), so a TEST approval never messages
    her. No reply markup, so her keyboard is not raised. Returns
    True sent, False failed, None not applicable.
    """
    if bot_environment() != "production":
        return None
    wife_id = wife_user_id(_ordered_user_ids(context))
    allowed = context.bot_data.get("allowed_user_ids", set())
    if wife_id is None or wife_id == user_id or wife_id not in allowed:
        return None
    send = getattr(getattr(context, "bot", None), "send_message", None)
    if send is None:
        return False
    kind = ("⚖️ Balance correction"
            if draft.direction == BALANCE_CORRECTION
            else TX_TYPES.get(draft.direction, draft.direction))
    detail = (
        f"Classification: {draft.correction_classification or '-'}"
        if draft.direction == BALANCE_CORRECTION else
        f"To: {draft.destination_account_name or '-'}"
        + (f"\nAllocation: {draft.allocation_category_name}"
           if draft.allocation_category_name else "")
        if draft.direction in ("transfer", "repay") else
        f"Category: {draft.category_name or '-'}"
        + (f" › {draft.subcategory_name}" if draft.subcategory_name else ""))
    lines = [
        "✅ Transaction recorded (approved by Alex)",
        DIVIDER,
        f"Type: {kind}",
        f"Amount: {format_signed_money(draft.amount, draft.currency)}",
        detail,
        f"Account: {draft.account_name or '-'}",
        f"Date & time: {draft.tx_datetime.strftime('%d %b %Y %H:%M')} WIB",
    ]
    if draft.description:
        lines.append(f"Description: {draft.description}")
    if balance_line.strip():
        lines.append(balance_line.strip())
    lines.append(mode_label())
    try:
        await send(chat_id=wife_id, text="\n".join(lines))
        return True
    except Exception:
        LOG.exception("wife intake-approved notify failed")
        return False


async def _revalidate_intake_accounts(draft: IntakeDraft) -> bool:
    """Confirm-time account validation against live accounts.

    A pick that was deactivated, is non-IDR, or has the wrong kind
    for the draft type is cleared so Confirm locks again instead of
    writing to the wrong account. API failure keeps the draft as-is
    (submit path still surfaces its own error, never assumes success).
    Returns True when the draft may proceed to submit.
    """
    try:
        accounts = await get_accounts()
    except Exception:
        return True
    by_id = {a.get("id"): a for a in accounts if isinstance(a, dict)}
    ok = True
    row = by_id.get(draft.account_id)
    if draft.direction == BALANCE_CORRECTION:
        if draft.account_id is not None and (
                row is None or not row.get("active", True)
                or str(row.get("currency") or "IDR").upper()
                != draft.currency):
            draft.account_id = draft.account_name = None
            draft.account_kind = draft.account_currency = None
            ok = False
        elif row is not None:
            draft.account_currency = str(
                row.get("currency") or "IDR").upper()
            draft.account_kind = row.get("kind")
        return ok and not draft.missing()
    if draft.account_id is not None and (
            row is None or not row.get("active", True)
            or str(row.get("currency") or "IDR").upper() != "IDR"
            or (draft.direction != "expense"
                and row.get("kind") not in ("ASSET", None))):
        draft.account_id = draft.account_name = draft.account_kind = None
        draft.account_currency = None
        ok = False
    if draft.destination_account_id is not None:
        want = "LIABILITY" if draft.direction == "repay" else "ASSET"
        dest = by_id.get(draft.destination_account_id)
        if (dest is None or not dest.get("active", True)
                or str(dest.get("currency") or "IDR").upper() != "IDR"
                or dest.get("kind") not in (want, None)
                or draft.destination_account_id == draft.account_id):
            draft.destination_account_id = None
            draft.destination_account_name = None
            draft.destination_kind = None
            ok = False
    return ok and not draft.missing()


async def _submit_intake(message, context, user_id, draft: IntakeDraft) -> None:
    sessions = context.bot_data.setdefault("intake_sessions", {})
    if draft.direction == BALANCE_CORRECTION and not _is_draft_owner(
            context, user_id):
        await _intake_message(
            message,
            "🔒 Balance correction drafts are Alex-only.\n"
            "Status: draft not recorded",
            draft_keyboard(draft), edit=True)
        return
    if draft.missing():
        # Body already carries the "Still needed" line; prepending
        # it again duplicated the line on every Confirm tap.
        await _intake_message(
            message, draft_body(draft, mode_label(), format_idr),
            draft_keyboard(draft), edit=True)
        return
    if draft.duplicate_warning and not draft.duplicate_override:
        draft.duplicate_override = True
        await _intake_message(
            message,
            "⚠️ " + draft.duplicate_warning
            + "\nStatus: not recorded yet"
            + "\nTap Confirm again only if this is a new transaction.",
            draft_keyboard(draft), edit=True)
        return
    if not intake_writes_enabled():
        await _intake_message(
            message,
            "🔒 Intake saving is not enabled on this bot.\n"
            "Status: draft not recorded",
            draft_keyboard(draft), edit=True)
        return
    if draft.confirmed:
        sessions.pop(user_id, None)
        await message.reply_text(
            "This draft was already processed.",
            reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)))
        return
    draft.confirmed = True
    category_id = draft.subcategory_id or draft.category_id
    # Explicit inline cycle choice wins, even before payday;
    # otherwise Auto = cycle covering the transaction date.
    cycle_id = draft.budget_period_id or await get_budget_period_id_for_date(
        draft.tx_datetime.date())
    description = draft.description or draft.merchant or "Shortcut intake"
    try:
        if draft.direction == BALANCE_CORRECTION:
            result = await create_intake_balance_correction(
                idempotency_key=draft.confirmation_key,
                tx_date=draft.tx_datetime.date().isoformat(),
                budget_period_id=cycle_id,
                account_id=draft.account_id,
                amount=draft.amount,
                reason=draft.correction_reason,
                classification=draft.correction_classification,
                evidence=draft.correction_evidence,
                currency=draft.currency,
            )
        elif draft.direction == "income":
            result = await create_intake_income(
                idempotency_key=draft.confirmation_key,
                tx_date=draft.tx_datetime.date().isoformat(),
                budget_period_id=cycle_id,
                destination_account_id=draft.account_id,
                received_amount=draft.amount,
                item_category_id=category_id,
                description=description,
            )
        elif draft.direction == "transfer":
            result = await create_intake_transfer(
                idempotency_key=draft.confirmation_key,
                tx_date=draft.tx_datetime.date().isoformat(),
                budget_period_id=cycle_id,
                source_account_id=draft.account_id,
                destination_account_id=draft.destination_account_id,
                amount=draft.amount,
                description=description,
                allocation_category_id=draft.allocation_category_id,
            )
        elif draft.direction == "repay":
            result = await create_intake_repay(
                idempotency_key=draft.confirmation_key,
                tx_date=draft.tx_datetime.date().isoformat(),
                budget_period_id=cycle_id,
                asset_account_id=draft.account_id,
                liability_account_id=draft.destination_account_id,
                amount=draft.amount,
                description=description,
                allocation_category_id=draft.allocation_category_id,
            )
        else:
            result = await create_intake_expense(
                idempotency_key=draft.confirmation_key,
                tx_date=draft.tx_datetime.date().isoformat(),
                budget_period_id=cycle_id,
                item_category_id=category_id,
                item_amount=draft.amount,
                payment_account_id=draft.account_id,
                description=description,
            )
    except Exception:
        draft.confirmed = False
        await _intake_message(
            message,
            "⚠️ Save failed. Nothing was assumed saved.\n"
            "Check Recent Activity before you retry.",
            draft_keyboard(draft), edit=True)
        return
    sessions.pop(user_id, None)
    remove_draft(draft.gmail_draft_id)
    balance_line = ""
    try:
        accounts = await get_accounts()
        row = next((a for a in accounts if a.get("id") == draft.account_id),
                   None)
        if row is not None:
            balance_line = (
                f"\n{draft.account_name} remaining: "
                f"{format_money(row.get('current_balance'), row.get('currency'))}")
        dest = next((a for a in accounts
                     if a.get("id") == draft.destination_account_id), None)
        if dest is not None:
            balance_line += (
                f"\n{draft.destination_account_name} remaining: "
                f"{format_money(dest.get('current_balance'), dest.get('currency'))}")
        position = await get_financial_position()
        liquid = position.get("available_balance")
        if liquid is not None:
            balance_line += f"\nTotal liquid: {format_idr(liquid)}"
    except Exception:
        pass
    wife_notified = await _notify_wife_intake_approved(
        context, user_id, draft, balance_line)
    notify_line = (
        "\nNotification: sent to your wife" if wife_notified is True else
        "\n⚠️ Notification to your wife failed. "
        "The transaction is still recorded."
        if wife_notified is False else "")
    await message.reply_text(
        ("✅ Balance correction recorded\n"
         if draft.direction == BALANCE_CORRECTION
         else "✅ Recorded from Shortcut\n") + DIVIDER + "\n"
        f"Type: {'⚖️ Balance correction' if draft.direction == BALANCE_CORRECTION else TX_TYPES.get(draft.direction, draft.direction)}\n"
        f"Amount: {format_signed_money(draft.amount, draft.currency)}\n"
        + (f"Account: {draft.account_name}\n"
           f"Classification: {draft.correction_classification}"
           if draft.direction == BALANCE_CORRECTION else
           f"To: {draft.destination_account_name}"
           + (f"\nAllocation: {draft.allocation_category_name}"
              if draft.allocation_category_name else "")
           if draft.direction in ("transfer", "repay") else
           f"Category: {draft.category_name}"
           + (f" › {draft.subcategory_name}" if draft.subcategory_name else ""))
        + f"\nCycle: {draft.budget_period_label or 'Auto (by date)'}"
        + f"\nDate & time: {draft.tx_datetime.strftime('%d %b %Y %H:%M')} WIB"
        + balance_line
        + f"\nID: {result.get('id') or result.get('transaction_ids')}"
        + notify_line,
        reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
    )
    await _activate_next_gmail_draft(context, user_id)


async def _intake_picker_rows(draft: IntakeDraft, kind: str):
    """(title, rows) for a paged picker, filtered by draft type."""
    if kind == "cycle":
        rows = [{"id": 0, "name": (
            "✓ " if draft.budget_period_id is None else "")
            + "Auto (by date)"}]
        for period in await get_budget_periods():
            label = period.get("label") or (
                f"{period.get('start_date')}–{period.get('end_date')}")
            mark = "✓ " if period.get("id") == draft.budget_period_id else ""
            current = " · current" if period.get("is_current") else ""
            rows.append({"id": period.get("id"),
                         "name": f"{mark}{label}{current}",
                         "label": label})
        return "🔄 Choose payday cycle", rows
    if kind in ("account", "destination"):
        if draft.direction == BALANCE_CORRECTION:
            if kind == "destination":
                return "🎯 Choose destination account", []
            # Only accounts in the draft currency: USD cents can
            # never be picked onto an IDR account (or vice versa).
            rows = [
                {**a, "name": f"{a.get('name')} ({draft.currency})"}
                for a in await get_accounts()
                if a.get("active", True)
                and str(a.get("currency") or "IDR").upper()
                == draft.currency]
            return f"🏦 Choose {draft.currency} account", rows
        accounts = [a for a in await get_accounts()
                    if a.get("active", True)
                    and str(a.get("currency") or "IDR").upper() == "IDR"]
        if kind == "account":
            if draft.direction != "expense":
                accounts = [a for a in accounts if a.get("kind") == "ASSET"]
            return "🏦 Choose account", accounts
        want = "LIABILITY" if draft.direction == "repay" else "ASSET"
        rows = [a for a in accounts if a.get("kind") == want
                and a.get("id") != draft.account_id]
        title = ("💳 Choose liability (credit card / instalment)"
                 if draft.direction == "repay"
                 else "🎯 Choose destination account")
        return title, rows
    categories = await _intake_categories(draft)
    if kind == "category":
        return "🏷️ Choose category", [
            c for c in categories if not c.get("parent_category_id")]
    if kind == "subcategory":
        # Optional (Alex, 23 Dec 2026): "No subcategory" leaves it
        # empty; the detail is clarified in Description instead.
        if draft.category_id is None:
            return "↳ Subcategory (optional)", []
        rows = [{"id": 0, "name": "— No subcategory —"}]
        rows += [c for c in categories
                 if c.get("parent_category_id") == draft.category_id]
        return "↳ Subcategory (optional)", rows
    if kind == "allocation":
        # Optional intent tag; parent + subcategory both valid tags,
        # shown flat with parent prefix so paging stays compact.
        by_id = {c.get("id"): c for c in categories}
        rows = [{"id": 0, "name": "— No allocation —"}]
        for c in categories:
            parent = by_id.get(c.get("parent_category_id"))
            name = (f"{parent.get('name')} › {c.get('name')}"
                    if parent else c.get("name"))
            rows.append({"id": c.get("id"), "name": name})
        return "🟣 Allocation (optional)", rows
    return "", []


async def _intake_callback(update, context, user_id, data: str) -> None:
    query = update.callback_query
    sessions = context.bot_data.setdefault("intake_sessions", {})
    draft = sessions.get(user_id)
    message = getattr(query, "message", None)
    action = data.split(":", 1)[1] if ":" in data else ""
    if action.startswith("resend:"):
        await query.answer()
        if message is not None and await _resend_gmail_draft(
                message, context, user_id, action.split(":", 1)[1]):
            return
        await query.answer("Gmail draft not found.",
                           show_alert=True)
        return
    if draft is None or draft.expired():
        sessions.pop(user_id, None)
        if draft is not None and draft.gmail_draft_id:
            # Gmail draft is persisted: never strand Alex with a
            # dead button — offer Resend with its timestamp.
            persist_draft(draft)
            await query.answer(
                "Gmail draft expired, but saved. "
                "Tap Resend to reopen it.", show_alert=True)
            if message is not None:
                await message.reply_text(
                    "⏰ Gmail draft expired (not confirmed), "
                    "but saved.\n" + _gmail_draft_line(draft),
                    reply_markup=_gmail_resend_keyboard([draft]))
            return
        await query.answer("Draft expired. Send it again from Shortcut.",
                           show_alert=True)
        return
    if draft.gmail_draft_id and not _is_draft_owner(context, user_id):
        await query.answer(
            "🔒 Queued drafts are Alex-only.", show_alert=True)
        return
    draft.touch()
    persist_draft(draft)
    if action == "confirm" and draft.missing():
        await query.answer(
            "🔒 Still needed: " + ", ".join(draft.missing())
            + ". Tap a field below to choose.",
            show_alert=True)
        return
    await query.answer()
    if message is None:
        return
    if action == "cancel":
        sessions.pop(user_id, None)
        remove_draft(draft.gmail_draft_id)
        await message.reply_text(
            "Draft cancelled. Nothing was recorded.",
            reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)))
        await _activate_next_gmail_draft(context, user_id)
        return
    if action == "confirm":
        if not await _revalidate_intake_accounts(draft):
            await _show_intake_draft(message, draft, edit=True)
            return
        await _submit_intake(message, context, user_id, draft)
        return
    if action == "back":
        await _show_intake_draft(message, draft, edit=True)
        return
    if action in ("edit_amount", "edit_datetime", "edit_description"):
        draft.state = action
        prompts = {
            "edit_amount": (
                "💰 New signed amount in cents? "
                "Example: -1250 = -$12.50, +1250 = +$12.50."
                if draft.direction == BALANCE_CORRECTION
                and draft.currency == "USD" else
                "💰 New signed amount? Example: +123456, -50000."
                if draft.direction == BALANCE_CORRECTION else
                "💰 New amount? Example: 67000, 67.000, 67rb."),
            "edit_datetime": "🗓️ New date & time? Example: 21-12-2026 17:30.",
            "edit_description": (
                "📝 New reason for this balance correction?"
                if draft.direction == BALANCE_CORRECTION else
                "📝 New description? No subcategory picked, "
                "so put the detail here."
                if (draft.direction in ("expense", "income")
                    and draft.has_subcategories
                    and draft.subcategory_id is None)
                else "📝 New description?"),
        }
        await _intake_message(
            message,
            prompts[action]
            + "\nTap Back to return to the draft. "
            "Back does not cancel it.",
            edit_prompt_keyboard(), edit=True)
        return
    if action == "noop":
        return
    if action == "edit_type":
        if draft.direction == BALANCE_CORRECTION:
            await _show_intake_draft(message, draft, edit=True)
            return
        await _intake_message(
            message, "🔀 Choose type\n"
            "Allocation is an optional tag on Transfer/Repay, "
            "not its own transaction.",
            type_keyboard(draft.direction), edit=True)
        return
    if action.startswith("type:"):
        new_type = action.split(":", 1)[1]
        if new_type in TX_TYPES:
            draft.set_type(new_type)
            draft.hold_reason = None
            try:
                await _resolve_intake_draft(draft)
            except Exception:
                pass
            draft.duplicate_override = False
            await _intake_duplicate_check(draft)
        await _show_intake_draft(message, draft, edit=True)
        return
    if action.startswith("page:"):
        _, kind, raw_page = action.split(":", 2)
        try:
            title, rows = await _intake_picker_rows(draft, kind)
            page = int(raw_page)
        except Exception:
            await message.reply_text("Pocket Ledger API unavailable.")
            return
        await _intake_message(
            message, title, picker_keyboard(kind, rows, page), edit=True)
        return
    if action in ("edit_account", "edit_destination", "edit_category",
                  "edit_subcategory", "edit_allocation", "edit_cycle"):
        kind = action.removeprefix("edit_")
        try:
            title, rows = await _intake_picker_rows(draft, kind)
        except Exception:
            await message.reply_text("Pocket Ledger API unavailable.")
            return
        if not rows:
            await _intake_message(
                message,
                "No choices here. Choose a category first "
                "for subcategory."
                "\nTap Back to return to the draft. "
                "Back does not cancel it.",
                edit_prompt_keyboard(), edit=True)
            return
        await _intake_message(
            message, title, picker_keyboard(kind, rows), edit=True)
        return
    if ":" in action:
        kind, _, raw_id = action.partition(":")
        try:
            row_id = int(raw_id)
        except ValueError:
            return
        try:
            if kind == "cycle":
                if row_id == 0:
                    draft.budget_period_id = None
                    draft.budget_period_label = None
                else:
                    _, rows = await _intake_picker_rows(draft, "cycle")
                    row = next(r for r in rows if r.get("id") == row_id)
                    draft.budget_period_id = row_id
                    draft.budget_period_label = row.get("label")
            elif kind in ("account", "destination"):
                row = next(a for a in await get_accounts()
                           if a.get("id") == row_id)
                row_currency = str(
                    row.get("currency") or "IDR").upper()
                want_currency = (
                    draft.currency
                    if draft.direction == BALANCE_CORRECTION else "IDR")
                if kind == "account" and row_currency != want_currency:
                    raise ValueError("account currency mismatch")
                if kind == "account":
                    draft.account_id = row_id
                    draft.account_name = row.get("name")
                    draft.account_kind = row.get("kind")
                    draft.account_currency = row_currency
                    if draft.destination_account_id == row_id:
                        draft.destination_account_id = None
                        draft.destination_account_name = None
                        draft.destination_kind = None
                else:
                    draft.destination_account_id = row_id
                    draft.destination_account_name = row.get("name")
                    draft.destination_kind = row.get("kind")
            elif kind == "allocation":
                if row_id == 0:
                    draft.allocation_category_id = None
                    draft.allocation_category_name = None
                else:
                    categories = await get_categories("ALLOCATION")
                    row = next(c for c in categories if c.get("id") == row_id)
                    draft.allocation_category_id = row_id
                    draft.allocation_category_name = row.get("name")
            elif kind == "subcategory" and row_id == 0:
                draft.subcategory_id = None
                draft.subcategory_name = None
            else:
                categories = await _intake_categories(draft)
                row = next(c for c in categories if c.get("id") == row_id)
                if kind == "category":
                    draft.category_id = row_id
                    draft.category_name = row.get("name")
                    draft.subcategory_id = None
                    draft.subcategory_name = None
                    draft.has_subcategories = any(
                        c.get("parent_category_id") == row_id
                        for c in categories)
                elif kind == "subcategory":
                    draft.subcategory_id = row_id
                    draft.subcategory_name = row.get("name")
        except Exception:
            await message.reply_text(
                "That choice was not found. Please try again.")
            return
        draft.duplicate_override = False
        await _show_intake_draft(message, draft, edit=True)
        return


# ------------------------------------------------------------------- menu

async def menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return

    user_id = getattr(getattr(update, "effective_user", None), "id", 0)
    ordered = _ordered_user_ids(context)
    keyboard = main_reply_keyboard(user_id, ordered)
    sessions = context.bot_data.setdefault("wizard_sessions", {})
    pending = context.bot_data.setdefault("settings_pending", {})
    raw_text = (update.message.text or "").strip()
    text = normalize_menu_text(raw_text)

    async def reject_write() -> None:
        await update.message.reply_text(
            "⌨️ This bot keyboard is read-only.\n"
            "Add transactions and categories in the Mini App.\n"
            "Confirmation, ceilings, and audit are complete there.",
            reply_markup=keyboard,
        )

    if user_id in pending:
        tx_type = pending.pop(user_id, None)
        if text == "Main Menu" or raw_text in (CANCEL_LABEL, "Cancel"):
            await update.message.reply_text(
                _main_menu_body(), reply_markup=keyboard)
            return
        if not full_feature_enabled():
            await reject_write()
            return
        name = " ".join(raw_text.split())
        if not name or len(name) > 100:
            pending[user_id] = tx_type
            await update.message.reply_text(
                "⚠️ Category name is not valid yet.\n"
                "Type a category name (100 characters max), or Cancel.",
                reply_markup=_reply_keyboard([[CANCEL_LABEL]]),
            )
            return
        try:
            result = await create_category(name=name, tx_type=tx_type)
        except Exception:
            await update.message.reply_text(
                f"⚠️ Category {name} could not be created.\n"
                "Check for a duplicate name, then try again in Settings.",
                reply_markup=settings_reply_keyboard(user_id, ordered),
            )
            return
        await update.message.reply_text(
            "✅ Category created\n" + DIVIDER + "\n"
            f"{tx_type.title()}: {result.get('name') or name}\n"
            f"Category ID: {result.get('id')}",
            reply_markup=settings_reply_keyboard(user_id, ordered),
        )
        return

    intake_draft = context.bot_data.setdefault(
        "intake_sessions", {}).get(user_id)
    if intake_draft is not None:
        if intake_draft.expired():
            context.bot_data["intake_sessions"].pop(user_id, None)
            if intake_draft.gmail_draft_id and text is None:
                # Typed edit after TTL (Alex, 23 Dec 2026): say so
                # plainly + Resend, never "Unknown menu action".
                persist_draft(intake_draft)
                await update.message.reply_text(
                    "⏰ Gmail draft expired, not confirmed, but saved.\n"
                    "Your typed text was not entered.\n"
                    + _gmail_draft_line(intake_draft)
                    + "\nTap Resend, then edit again.",
                    reply_markup=_gmail_resend_keyboard(
                        [intake_draft]))
                return
        elif await _handle_intake_edit_text(
                update, context, user_id, intake_draft, raw_text):
            return

    wizard = sessions.get(user_id)
    if wizard is not None:
        if wizard.expired():
            sessions.pop(user_id, None)
            await update.message.reply_text(
                "Session timed out. Nothing was recorded.",
                reply_markup=keyboard,
            )
            return
        if wizard.type == "reimbursement_claim":
            # Production: wife only. DEV/TEST: any allowlisted tester.
            if not full_feature_enabled() and not is_wife_user(user_id, ordered):
                sessions.pop(user_id, None)
                await update.message.reply_text(
                    "🧺 Claim Reimbursement\n" + DIVIDER + "\n"
                    "This button is for Alex's wife. "
                    "Use the Mini App for everything else.",
                    reply_markup=keyboard,
                )
                return
            if not reimbursement_writes_enabled():
                sessions.pop(user_id, None)
                await update.message.reply_text(
                    "🧺 Claim Reimbursement\n" + DIVIDER + "\n"
                    "This feature is not enabled on this bot.",
                    reply_markup=keyboard,
                )
                return
            await _handle_claim_text(
                update, context, sessions, user_id, wizard, raw_text)
            return
        if not full_feature_enabled():
            sessions.pop(user_id, None)
            await reject_write()
            return
        await _handle_wizard_text(
            update, context, sessions, user_id, wizard, raw_text)
        return

    if text is None:
        if looks_like_intake(raw_text):
            await _start_intake(update, context, user_id, raw_text)
            return
        probe = parse_intake(raw_text)
        if probe.amount:
            # Amount-bearing paste in an unrecognised format must not
            # dead-end as "Unknown menu action" (Jago paste,
            # 24 Dec 2026): tell Alex how to force a draft.
            await update.message.reply_text(
                f"🧾 Amount read: {format_idr(probe.amount)}\n"
                "Format: not recognised by the bot yet\n"
                "Paste again starting with PLINTAKE: to make an "
                "editable draft, or add the transaction words "
                "(e.g. payment / transfer in).",
                reply_markup=keyboard,
            )
            return
        await update.message.reply_text(
            "Unknown menu action. Use the buttons below.",
            reply_markup=keyboard,
        )
        return
    if text in LEGACY_WRITE_LABELS and not full_feature_enabled():
        await reject_write()
        return
    if text == "Gmail Drafts":
        if not full_feature_enabled() and is_wife_user(user_id, ordered):
            await update.message.reply_text(
                "📨 Gmail Drafts is Alex-only.",
                reply_markup=keyboard)
            return
        await _show_gmail_drafts(update.message, context, user_id)
        return
    if text.startswith("/gmailauth"):
        # OAuth consent code exchange, Alex-only, on-demand gated.
        # Code is single-use and useless without the client secret
        # on the Pi; delete the message either way.
        try:
            await update.message.delete()
        except Exception:
            pass
        if not on_demand_enabled() or is_wife_user(user_id, ordered):
            return
        raw = text[len("/gmailauth"):].strip()
        if not raw:
            await update.message.reply_text(
                "Send: /gmailauth <redirect url or code>",
                reply_markup=keyboard)
            return
        try:
            from scripts.gmail_oauth_setup import exchange_code
            await asyncio.to_thread(exchange_code, raw)
            await update.message.reply_text(
                "✅ Gmail read-only token saved on the Pi (0600).\n"
                "Tap Check Gmail to test.",
                reply_markup=keyboard)
        except Exception as exc:
            await update.message.reply_text(
                f"❌ Gmail consent failed: {str(exc)[:200]}",
                reply_markup=keyboard)
        return
    if text == "Check Gmail":
        if not on_demand_enabled():
            await update.message.reply_text(
                "🔍 Check Gmail is not enabled on this bot.",
                reply_markup=keyboard)
            return
        if is_wife_user(user_id, ordered):
            await update.message.reply_text(
                "🔍 Check Gmail is Alex-only.",
                reply_markup=keyboard)
            return
        await _run_gmail_check(
            update.message, context, user_id, keyboard)
        return
    if text == "Refresh":
        await update.message.reply_text(
            _main_menu_body(refreshed=True), reply_markup=keyboard)
        return
    if text == "Settings" and full_feature_enabled():
        await update.message.reply_text(
            _settings_body(),
            reply_markup=settings_reply_keyboard(user_id, ordered))
        return
    if text in ("Settings", "Main Menu"):
        await update.message.reply_text(
            _main_menu_body(), reply_markup=keyboard)
        return
    if text == ADD_TRANSACTION_LABEL:
        wizard = TransactionWizard()
        sessions[user_id] = wizard
        wizard.state = "type"
        await update.message.reply_text(
            "➕ Add Transaction\n" + DIVIDER +
            "\nStep 1: Choose a type.\n"
            "Nothing is recorded until you tap Confirm at the end.",
            reply_markup=wizard_type_keyboard(),
        )
        return
    if text in ("Add Expense Category", "Add Income Category",
                "Add Allocation Category"):
        tx_type = text.split()[1].upper()
        pending[user_id] = tx_type
        await update.message.reply_text(
            f"➕ {tx_type.title()} Category\n" + DIVIDER +
            "\nType the new category name.",
            reply_markup=_reply_keyboard([[CANCEL_LABEL]]),
        )
        return
    if text == CLAIM_LABEL:
        if not full_feature_enabled() and not is_wife_user(user_id, ordered):
            await update.message.reply_text(
                "🧺 Claim Reimbursement\n" + DIVIDER + "\n"
                "This button is for Alex's wife. "
                "Use the Mini App for everything else.",
                reply_markup=keyboard,
            )
            return
        if not reimbursement_writes_enabled():
            await update.message.reply_text(
                "🧺 Claim Reimbursement\n" + DIVIDER + "\n"
                "This feature is not enabled on this bot.",
                reply_markup=keyboard,
            )
            return
        wizard = TransactionWizard(type="reimbursement_claim")
        sessions[user_id] = wizard
        await _prompt_claim_amount(update.message, wizard)
        return
    if text in REVOKED_READ_LABELS and not full_feature_enabled():
        await update.message.reply_text(
            f"ℹ️ {text}: moved to the Mini App\n"
            "Open Pocket Ledger from the menu button below.",
            reply_markup=keyboard)
        return
    try:
        if text == "Accounts":
            body = _accounts_body(await get_accounts())
        elif text == "Check Balance":
            body = _balance_body(await get_financial_position())
        elif text == "Recent Activity":
            history = await get_history()
            body = _recent_body(history.get("items", []))
        elif text == "Monthly Summary":
            summary = await get_monthly_summary()
            body = _monthly_body(_current_month_bucket(summary))
        elif text == "Categories":
            cats = (await get_categories("EXPENSE")
                    + await get_categories("INCOME")
                    + await get_categories("ALLOCATION"))
            body = _categories_body(cats)
        elif text == "Budget":
            body = _budget_body(await get_current_budget())
        elif text == "Investment":
            body = _investment_body(
                await get_investment_summary(),
                await get_financial_position())
        elif text == SHOW_REIMBURSE_LABEL:
            body = _reimbursement_body(
                await get_reimbursement_claims(outstanding_only=False))
        else:
            body = "Unknown menu action. Use the buttons below."
    except Exception:
        body = "Pocket Ledger API is unavailable. Please try again."
    await update.message.reply_text(body, reply_markup=keyboard)


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Legacy inline callbacks only.

    Inline keyboards are retired: nothing here executes a financial,
    wizard, or settings action. Every old inline tap gets the fresh
    reply keyboard instead, so no message can strand the user.
    """
    allowed = context.bot_data.get("allowed_user_ids", set())
    query = update.callback_query
    if await reject_if_unauthorized(update, allowed):
        if query is not None:
            LOG.info("callback outcome=unauthorized")
            await query.answer("🚫 Access denied.", show_alert=True)
        return
    if query is None:
        return
    user_id = getattr(getattr(update, "effective_user", None), "id", 0)
    data = query.data or ""
    if data.startswith("intake:"):
        await _intake_callback(update, context, user_id, data)
        return
    LOG.info("callback outcome=legacy-inline data_prefix=%s",
             data.split(":", 1)[0])
    await query.answer(
        "ℹ️ Inline menu retired. Use the buttons below.", show_alert=True)
    message = getattr(query, "message", None)
    reply_text = getattr(message, "reply_text", None)
    sent = False
    if reply_text is not None:
        try:
            await reply_text(
                "🏠 Main Menu\n" + DIVIDER + "\n"
                "Inline buttons are retired — use the reply keyboard below.",
                reply_markup=main_reply_keyboard(user_id, _ordered_user_ids(context)),
            )
            sent = True
        except Exception:
            sent = False
    try:
        await query.edit_message_text(
            "ℹ️ Inline menu retired — use the buttons below."
            if sent else
            "ℹ️ Inline menu retired. Tap 🔄 Refresh below, or send /start.",
            reply_markup=None,
        )
    except Exception:
        pass
