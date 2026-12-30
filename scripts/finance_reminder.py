#!/usr/bin/env python3
"""Daily Pocket Ledger finance reminder (read-only).

Reads the Production SQLite database with ``mode=ro`` and, when no
transaction has been recorded for today (Asia/Jakarta), sends a short
snapshot through the Production Telegram bot.  The bot token and the
allowed user ids are read from the same env file used by
``pocket-ledger-telegram-prod.service``; they are never printed.

Modes:
  (default)      send the daily reminder, unless a transaction was
                 already recorded today (then skip silently, exit 0)
  --dry-run      print the message (or the skip reason), send nothing
  --force        send even if a transaction was recorded today
  --send-text    read text from stdin and send it as-is (used by the
                 weekly Muse insight cron); add --html for HTML

This script never writes to the database.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = Path(os.getenv("POCKET_LEDGER_DB_PATH", str(REPO_ROOT / "production-data" / "pocket_ledger.db")))
DEFAULT_ENV_FILE = ".env.telegram.prod.local"
JAKARTA = ZoneInfo("Asia/Jakarta")
# Mirror app.services.liquidity: liquid unless reserved (locked) or an
# investment/locked subtype (stocks/funds/deposits). Kept in sync by
# tests/test_ewallet_liquid.py.
NON_LIQUID_SUBTYPES = {
    "SAVINGS_FUND", "INVESTMENT", "BROKERAGE", "STOCK", "STOCKS",
    "MUTUAL_FUND", "RDPU", "ETF", "BOND", "DEPOSIT", "TIME_DEPOSIT",
    "FIXED_DEPOSIT",
}
MAX_MESSAGE_LENGTH = 4095  # Telegram hard limit is 4096 characters.

_WEEKDAYS_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_MONTHS_ID = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)


class ReminderError(RuntimeError):
    """Sanitized failure: messages must never contain token/chat id."""


def format_rupiah(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}Rp{abs(int(amount)):,}".replace(",", ".")


def format_date_id(value: date) -> str:
    return f"{value.day} {_MONTHS_ID[value.month - 1]} {value.year}"


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ReminderError(f"cannot read bot env file: {exc.strerror or exc}") from exc
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, raw = line.partition("=")
        raw = raw.strip()
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
            raw = raw[1:-1]
        values[key.strip()] = raw
    return values


def load_telegram_config(env_file: Path) -> tuple[str, list[str]]:
    """Return (bot token, all allowed user ids) without printing them."""
    values = parse_env_file(env_file)
    token = (values.get("TELEGRAM_BOT_TOKEN") or "").strip()
    raw_ids = values.get("TELEGRAM_ALLOWED_USER_IDS") or ""
    allowed = [item for item in re.split(r"[,\s;]+", raw_ids.strip()) if item.isdigit()]
    if not token:
        raise ReminderError("TELEGRAM_BOT_TOKEN missing in bot env file")
    if not allowed:
        raise ReminderError("TELEGRAM_ALLOWED_USER_IDS missing/invalid in bot env file")
    return token, list(dict.fromkeys(allowed))


def _scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0] or 0) if row else 0


def payday_reimbursement_line(today: date, outstanding: int,
                              claim_count: int) -> str | None:
    """Pure: payday-25 wife-reimbursement reminder (Alex, 20 Dec 2026).
    Only on the 25th and only when a claim is still outstanding."""
    if today.day != 25 or outstanding <= 0:
        return None
    return (f"🧾 <b>Reimburse istri</b> belum dibayar "
            f"<b>{format_rupiah(outstanding)}</b> · {claim_count} klaim "
            f"— payday, sekalian dibayar ya bro")


def collect_snapshot(conn: sqlite3.Connection, today: date) -> dict:
    """Collect the reminder snapshot using hero (kpis.py) definitions.

    Available balance mirrors ``get_financial_position`` exactly: active
    asset accounts opened on/before today, balance = opening balance +
    movements with tx_date <= today, latest asset valuation on/before
    today overrides that balance; every asset counts as available
    except reserved (locked) accounts and investment/locked subtypes.
    Tracked assets/liabilities are active accounts only; a negative
    liability balance is an error, same as the hero.
    """
    today_iso = today.isoformat()
    available = 0
    total_assets = 0
    total_liabilities = 0
    foreign_assets: dict[str, int] = {}
    has_currency = conn.execute(
        "SELECT 1 FROM pragma_table_info('accounts') WHERE name='currency'"
    ).fetchone()
    currency_expr = "currency" if has_currency else "'IDR'"
    accounts = conn.execute(
        f"SELECT id, kind, subtype, is_reserved, opening_balance, active, {currency_expr} "
        "FROM accounts WHERE opening_date <= ? ORDER BY name, id",
        (today_iso,),
    ).fetchall()
    for account_id, kind, subtype, is_reserved, opening_balance, active, currency in accounts:
        movements = _scalar(
            conn,
            "SELECT COALESCE(SUM(m.balance_delta), 0) FROM account_movements m "
            "JOIN transactions t ON t.id = m.transaction_id "
            "WHERE m.account_id = ? AND t.tx_date <= ?",
            (account_id, today_iso),
        )
        balance = int(opening_balance or 0) + movements
        if str(kind).upper() == "ASSET":
            row = conn.execute(
                "SELECT value FROM asset_valuations "
                "WHERE account_id = ? AND valuation_date <= ? "
                "ORDER BY valuation_date DESC, id DESC LIMIT 1",
                (account_id, today_iso),
            ).fetchone()
            if row is not None:
                balance = int(row[0] or 0)
            if active and str(currency or "IDR").upper() != "IDR":
                code = str(currency).upper()
                foreign_assets[code] = foreign_assets.get(code, 0) + balance
            elif active:
                total_assets += balance
                if (not is_reserved and str(subtype or "").upper()
                        not in NON_LIQUID_SUBTYPES):
                    available += balance
        else:
            if balance < 0:
                raise ReminderError("invalid negative liability balance in database")
            if active:
                total_liabilities += max(0, balance)

    # BALANCE_CORRECTION rows are opening-position bookkeeping, not a
    # daily transaction by the household, so they must not suppress
    # the reminder (17 Dec 2026: IDX opening positions hid it).
    tx_today = _scalar(
        conn,
        "SELECT COUNT(*) FROM transactions WHERE tx_date = ? "
        "AND tx_type != 'BALANCE_CORRECTION'",
        (today_iso,),
    )
    tx_total = _scalar(conn, "SELECT COUNT(*) FROM transactions")
    last_row = conn.execute("SELECT MAX(tx_date) FROM transactions").fetchone()
    last_tx_date = date.fromisoformat(last_row[0]) if last_row and last_row[0] else None

    def cash_flow(start: date, end: date) -> tuple[int, int]:
        income = _scalar(
            conn,
            "SELECT COALESCE(SUM(i.amount), 0) FROM transaction_items i "
            "JOIN transactions t ON t.id = i.transaction_id "
            "WHERE t.tx_type = 'INCOME' AND t.tx_date BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        )
        expense = _scalar(
            conn,
            "SELECT COALESCE(SUM(i.amount), 0) FROM transaction_items i "
            "JOIN transactions t ON t.id = i.transaction_id "
            "WHERE t.tx_type = 'EXPENSE' AND t.tx_date BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat()),
        )
        return income, expense

    income_today, expense_today = cash_flow(today, today)

    period_row = conn.execute(
        "SELECT id, start_date, end_date, overall_limit FROM budget_periods "
        "WHERE start_date <= ? AND end_date >= ? "
        "ORDER BY start_date DESC, id DESC LIMIT 1",
        (today_iso, today_iso),
    ).fetchone()
    period = None
    if period_row is not None:
        period_id, start_raw, end_raw, overall_limit = period_row
        start = date.fromisoformat(start_raw)
        end = date.fromisoformat(end_raw)
        income_period, expense_period = cash_flow(start, end)
        # Effective ceiling per category: subcategory total wins
        # when filled (auto ceiling), else the manual limit. Older
        # DBs without the allocations table fall back to manual.
        has_allocations = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='budget_child_allocations'").fetchone()
        ceiling_total = _scalar(
            conn,
            "SELECT COALESCE(SUM(CASE WHEN alloc.total > 0 "
            "THEN alloc.total ELSE lim.amount_limit END), 0) "
            "FROM budget_category_limits lim "
            "LEFT JOIN ("
            "  SELECT c.parent_category_id AS pid, "
            "         SUM(a.planned_amount) AS total "
            "  FROM budget_child_allocations a "
            "  JOIN categories c ON c.id = a.child_category_id "
            "  WHERE a.budget_period_id = ? "
            "  GROUP BY c.parent_category_id"
            ") alloc ON alloc.pid = lim.category_id "
            "WHERE lim.budget_period_id = ?",
            (period_id, period_id),
        ) if has_allocations else _scalar(
            conn,
            "SELECT COALESCE(SUM(amount_limit), 0) "
            "FROM budget_category_limits WHERE budget_period_id = ?",
            (period_id,),
        )
        # Budget actual follows the Mini App definition: expense items on
        # transactions assigned to this budget period.
        actual = _scalar(
            conn,
            "SELECT COALESCE(SUM(i.amount), 0) FROM transaction_items i "
            "JOIN transactions t ON t.id = i.transaction_id "
            "WHERE t.tx_type = 'EXPENSE' AND t.budget_period_id = ?",
            (period_id,),
        )
        period = {
            "id": period_id,
            "start": start,
            "end": end,
            "overall_limit": int(overall_limit or 0),
            "ceiling_total": ceiling_total,
            "actual": actual,
            "income": income_period,
            "expense": expense_period,
        }

    payday_anchor: int | None = 25
    try:
        config_row = conn.execute(
            "SELECT cycle_type, payday_anchor FROM budget_configs "
            "WHERE active = 1 ORDER BY id LIMIT 1"
        ).fetchone()
    except sqlite3.Error:
        config_row = None
    if config_row is not None:
        cycle_type, anchor = config_row
        payday_anchor = int(anchor) if str(cycle_type).upper() == "PAYDAY" and anchor else None

    # Wife reimbursement payable: separate liability line in the
    # snapshot totals (matches kpis hero); absent table = old DB.
    reimbursement_outstanding = 0
    reimbursement_claim_count = 0
    has_reimb = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='reimbursement_claims'").fetchone()
    if has_reimb:
        rows = conn.execute(
            "SELECT c.amount - c.waived_amount - c.cancelled_amount "
            "- COALESCE((SELECT SUM(s.repay_amount) "
            "  FROM reimbursement_settlements s "
            "  WHERE s.claim_id = c.id AND s.paid_date <= ?), 0) "
            "FROM reimbursement_claims c WHERE c.purchase_date <= ?",
            (today_iso, today_iso)).fetchall()
        for (outstanding,) in rows:
            if outstanding and int(outstanding) > 0:
                reimbursement_outstanding += int(outstanding)
                reimbursement_claim_count += 1
        total_liabilities += reimbursement_outstanding

    fx_estimate = None
    usd_cents = int(foreign_assets.get("USD") or 0)
    if usd_cents:
        has_fx = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='fx_rates'").fetchone()
        if has_fx:
            fx_row = conn.execute(
                "SELECT rate, source, rate_date FROM fx_rates "
                "WHERE pair = 'USDIDR' "
                "ORDER BY rate_date DESC, fetched_at DESC LIMIT 1"
            ).fetchone()
            if fx_row is not None:
                rate, source, rate_date_raw = fx_row
                rate_date = date.fromisoformat(rate_date_raw)
                est_usd_idr = int(round(usd_cents / 100 * float(rate)))
                est_total = total_assets + est_usd_idr
                fx_estimate = {
                    "rate": float(rate),
                    "source": source,
                    "rate_date": rate_date,
                    "stale": (today - rate_date).days > 3,
                    "usd_cents": usd_cents,
                    "estimated_usd_idr": est_usd_idr,
                    "estimated_total_assets": est_total,
                    "estimated_net_worth": est_total - total_liabilities,
                }

    return {
        "today": today,
        "available_balance": available,
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "net_worth": total_assets - total_liabilities,
        "foreign_assets": foreign_assets,
        "fx_estimate": fx_estimate,
        "tx_today": tx_today,
        "tx_total": tx_total,
        "last_tx_date": last_tx_date,
        "income_today": income_today,
        "expense_today": expense_today,
        "period": period,
        "payday_anchor": payday_anchor,
        "reimbursement_outstanding": reimbursement_outstanding,
        "reimbursement_claim_count": reimbursement_claim_count,
    }


def build_message(snapshot: dict, prefix: str = "") -> str:
    """Styling v2 (Alex, 13 Dec 2026): eye-candy, compact, satu baris satu fakta."""
    today: date = snapshot["today"]
    period = snapshot["period"]
    lines: list[str] = []
    if prefix:
        lines.append(prefix)
    lines.append("🔔 <b>Pocket Ledger</b> · reminder harian")
    if snapshot["tx_today"]:
        lines.append(f"✅ Hari ini sudah <b>{snapshot['tx_today']} transaksi</b> tercatat")
        lines.append("Masih ada yang belum dicatat, bro?")
    else:
        lines.append("📝 Ada transaksi hari ini yang belum dicatat?")
    last = snapshot["last_tx_date"]
    last_text = format_date_id(last) if last else "belum pernah"
    lines.append(f"📅 {_WEEKDAYS_ID[today.weekday()]}, {format_date_id(today)}")
    lines.append(f"🧾 Transaksi terakhir: {last_text}")
    lines.append("")
    lines.append("💰 <b>Snapshot</b>")
    lines.append(f"💵 Available <b>{format_rupiah(snapshot['available_balance'])}</b>")
    lines.append(f"🏦 Aset <b>{format_rupiah(snapshot['total_assets'])}</b>")
    lines.append(f"💳 Liabilitas <b>{format_rupiah(snapshot['total_liabilities'])}</b>")
    if snapshot.get("reimbursement_outstanding"):
        lines.append(
            f"🧾 Reimburse istri <b>{format_rupiah(snapshot['reimbursement_outstanding'])}</b>"
            f" · {snapshot.get('reimbursement_claim_count', 0)} klaim")
    nw_icon = "📈" if snapshot["net_worth"] >= 0 else "📉"
    lines.append(f"{nw_icon} Net worth <b>{format_rupiah(snapshot['net_worth'])}</b>")
    fx = snapshot.get("fx_estimate")
    if fx:
        cents = fx["usd_cents"]
        sign = "-" if cents < 0 else ""
        lines.append(
            f"🇺🇸 Aset US <b>{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}</b>"
            f" ≈ <b>{format_rupiah(fx['estimated_usd_idr'])}</b> (estimasi)"
        )
        lines.append(
            f"📊 Total aset estimasi <b>{format_rupiah(fx['estimated_total_assets'])}</b>"
            f" (IDR {format_rupiah(snapshot['total_assets'])} + US estimasi)"
        )
        lines.append(
            f"📊 Net worth estimasi <b>{format_rupiah(fx['estimated_net_worth'])}</b>"
        )
        rate_text = f"{fx['rate']:,.0f}".replace(",", ".")
        lines.append(
            f"💱 Kurs USD/IDR {rate_text} · {format_date_id(fx['rate_date'])}"
            f" · {fx['source']}" + (" · ⚠️ stale" if fx["stale"] else "")
        )
    else:
        for code, cents in sorted((snapshot.get("foreign_assets") or {}).items()):
            if cents:
                sign = "-" if cents < 0 else ""
                lines.append(
                    f"🇺🇸 Aset US <b>{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}</b>"
                    " (terpisah, tidak dikonversi)"
                )
    lines.append("")
    lines.append("🔄 <b>Cash flow</b>")
    lines.append(
        f"Hari ini · masuk <b>{format_rupiah(snapshot['income_today'])}</b>"
        f" · keluar <b>{format_rupiah(snapshot['expense_today'])}</b>"
    )
    if period is not None:
        lines.append(
            f"Period {format_date_id(period['start'])}–{format_date_id(period['end'])}"
        )
        lines.append(
            f"masuk <b>{format_rupiah(period['income'])}</b>"
            f" · keluar <b>{format_rupiah(period['expense'])}</b>"
        )
        lines.append("")
        lines.append("🎯 <b>Budget period aktif</b>")
        if period["ceiling_total"] > 0:
            remaining = period["ceiling_total"] - period["actual"]
            pct = round(period["actual"] / period["ceiling_total"] * 100)
            lines.append(
                f"Terpakai <b>{format_rupiah(period['actual'])}</b>"
                f" / {format_rupiah(period['ceiling_total'])} ({pct}%)"
            )
            lines.append(f"Sisa ceiling <b>{format_rupiah(remaining)}</b>")
        else:
            lines.append(f"Terpakai <b>{format_rupiah(period['actual'])}</b> · ceiling belum diisi")
        if period["overall_limit"] > 0:
            remaining_overall = period["overall_limit"] - period["actual"]
            lines.append(
                f"Overall {format_rupiah(period['overall_limit'])}"
                f" · sisa <b>{format_rupiah(remaining_overall)}</b>"
            )
        else:
            lines.append("Overall limit belum diisi")
    else:
        lines.append("🎯 Period budget aktif: tidak ada")
    if snapshot["total_assets"] == 0 and snapshot["tx_total"] == 0:
        lines.append("")
        lines.append("<blockquote>⚠️ Setup belum lengkap — isi saldo awal akun aset + transaksi pertama biar angkanya bermakna.</blockquote>")
    anchor = snapshot["payday_anchor"]
    if anchor is not None and today.day == anchor:
        lines.append("")
        lines.append("🎉 <b>Hari payday</b> — cek overall + ceiling period baru")
    reimb_line = payday_reimbursement_line(
        today, int(snapshot.get("reimbursement_outstanding") or 0),
        int(snapshot.get("reimbursement_claim_count") or 0))
    if reimb_line:
        if not (anchor is not None and today.day == anchor):
            lines.append("")
        lines.append(reimb_line)
    lines.append("")
    lines.append("👉 Buka Mini App buat catat sekarang ya bro")
    message = "\n".join(lines)
    if len(message) > MAX_MESSAGE_LENGTH:
        raise ReminderError("reminder message exceeds Telegram length limit")
    return message

def send_telegram(
    text: str,
    *,
    token: str,
    chat_id: str,
    html: bool,
    opener=urllib.request.urlopen,
) -> dict:
    if not text.strip():
        raise ReminderError("refusing to send an empty message")
    if len(text) > MAX_MESSAGE_LENGTH:
        raise ReminderError(
            f"message too long for Telegram ({len(text)} > {MAX_MESSAGE_LENGTH} chars)"
        )
    payload: dict[str, object] = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if html:
        payload["parse_mode"] = "HTML"
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener(request, timeout=20) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            parsed = json.loads(exc.read().decode("utf-8", errors="replace"))
            detail = str(parsed.get("description") or "")
        except Exception:
            detail = ""
        raise ReminderError(
            _sanitize(f"Telegram send failed: HTTP {exc.code} {detail}".strip(), token, chat_id)
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ReminderError(
            _sanitize(f"Telegram send failed: {exc}", token, chat_id)
        ) from exc
    try:
        result = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ReminderError("Telegram send failed: invalid API response") from exc
    if not result.get("ok"):
        detail = str(result.get("description") or "unknown error")
        raise ReminderError(
            _sanitize(f"Telegram send failed: {detail}", token, chat_id)
        )
    return result


def send_telegram_to_all(text: str, *, token: str, chat_ids: list[str], html: bool) -> list[int]:
    """Send to every allowlisted recipient; return Telegram message_ids.

    Fail only after trying all recipients. Message ids are delivery
    evidence for crons (weekly insight / total-assets); chat ids and
    the bot token are never printed.
    """
    failures: list[str] = []
    message_ids: list[int] = []
    for chat_id in chat_ids:
        try:
            result = send_telegram(text, token=token, chat_id=chat_id, html=html)
            message_id = (result.get("result") or {}).get("message_id")
            if not isinstance(message_id, int):
                raise ReminderError("Telegram send returned no message_id")
            message_ids.append(message_id)
        except ReminderError as exc:
            failures.append(str(exc))
    if failures:
        raise ReminderError(
            f"sent to {len(message_ids)}/{len(chat_ids)} recipients "
            f"message_ids={message_ids}; failures: " + "; ".join(failures)
        )
    return message_ids


def _sanitize(text: str, token: str, chat_id: str) -> str:
    if token:
        text = text.replace(token, "<redacted>")
    if chat_id:
        text = text.replace(chat_id, "<redacted>")
    return text


def _resolve_env_file(raw: str | None) -> Path:
    candidate = Path(raw or os.getenv("POCKET_LEDGER_BOT_ENV_FILE") or DEFAULT_ENV_FILE)
    return candidate if candidate.is_absolute() else REPO_ROOT / candidate


def main(argv: list[str] | None = None, stdin_text: str | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="print the message/skip reason, send nothing")
    parser.add_argument("--force", action="store_true",
                        help="send even if a transaction was recorded today")
    parser.add_argument("--send-text", action="store_true",
                        help="read text from stdin and send it as-is")
    parser.add_argument("--html", action="store_true",
                        help="with --send-text: use HTML parse mode")
    parser.add_argument("--prefix", default="",
                        help="optional first line, e.g. '[TEST reminder]'")
    parser.add_argument("--db", default=str(DEFAULT_DB),
                        help="SQLite database path (opened read-only)")
    parser.add_argument("--env-file", default=None,
                        help="bot env file (default: POCKET_LEDGER_BOT_ENV_FILE "
                             f"or {DEFAULT_ENV_FILE})")
    parser.add_argument("--today", default=None,
                        help="override today (YYYY-MM-DD), for testing")
    args = parser.parse_args(argv)

    try:
        if args.send_text:
            text = stdin_text if stdin_text is not None else sys.stdin.read()
            text = text.strip("\n")
            if not text.strip():
                raise ReminderError("--send-text received empty stdin")
            if len(text) > MAX_MESSAGE_LENGTH:
                raise ReminderError(
                    f"message too long for Telegram ({len(text)} > {MAX_MESSAGE_LENGTH} chars)"
                )
            if args.dry_run:
                print(text)
                print(f"[dry-run] would send {len(text)} chars, nothing sent")
                return 0
            token, chat_ids = load_telegram_config(_resolve_env_file(args.env_file))
            message_ids = send_telegram_to_all(text, token=token, chat_ids=chat_ids, html=args.html)
            print(f"sent: ok ({len(message_ids)} recipients) message_ids={message_ids}")
            return 0

        today = (
            date.fromisoformat(args.today)
            if args.today
            else datetime.now(JAKARTA).date()
        )
        db_path = Path(args.db)
        if not db_path.exists():
            raise ReminderError(f"database not found: {db_path}")
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            snapshot = collect_snapshot(conn, today)
        finally:
            conn.close()

        if snapshot["tx_today"] and not args.force:
            print("skip: tx recorded today")
            return 0
        message = build_message(snapshot, prefix=args.prefix)
        if args.dry_run:
            print(message)
            print(f"[dry-run] would send {len(message)} chars, nothing sent")
            return 0
        token, chat_ids = load_telegram_config(_resolve_env_file(args.env_file))
        message_ids = send_telegram_to_all(message, token=token, chat_ids=chat_ids, html=True)
        print(f"sent: ok ({len(message_ids)} recipients) message_ids={message_ids}")
        return 0
    except ReminderError as exc:
        print(f"finance_reminder error: {exc}", file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(f"finance_reminder error: database read failed: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"finance_reminder error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
