"""Tests for scripts/finance_reminder.py (daily Telegram reminder).

Uses a temporary SQLite DB with the minimal schema the script reads.
The script itself must stay stdlib-only and read-only.
"""

from __future__ import annotations

import importlib.util
import io
import sqlite3
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "finance_reminder.py"
_spec = importlib.util.spec_from_file_location("finance_reminder", SCRIPT)
reminder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reminder)

TODAY = date(2026, 12, 12)  # Saturday


def make_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE accounts (
            id INTEGER PRIMARY KEY, name TEXT, kind TEXT, subtype TEXT,
            is_reserved BOOLEAN, opening_balance INTEGER,
            opening_date DATE, active BOOLEAN
        );
        CREATE TABLE transactions (
            id INTEGER PRIMARY KEY, tx_type TEXT, tx_date DATE,
            budget_period_id INTEGER
        );
        CREATE TABLE transaction_items (
            id INTEGER PRIMARY KEY, transaction_id INTEGER,
            category_id INTEGER, amount INTEGER
        );
        CREATE TABLE account_movements (
            id INTEGER PRIMARY KEY, transaction_id INTEGER,
            account_id INTEGER, balance_delta INTEGER
        );
        CREATE TABLE asset_valuations (
            id INTEGER PRIMARY KEY, account_id INTEGER, value INTEGER,
            valuation_date DATE
        );
        CREATE TABLE budget_periods (
            id INTEGER PRIMARY KEY, start_date DATE, end_date DATE,
            overall_limit INTEGER
        );
        CREATE TABLE budget_category_limits (
            budget_period_id INTEGER, category_id INTEGER,
            amount_limit INTEGER
        );
        CREATE TABLE budget_configs (
            id INTEGER PRIMARY KEY, cycle_type TEXT,
            payday_anchor INTEGER, active BOOLEAN
        );
        INSERT INTO budget_configs VALUES (1, 'PAYDAY', 25, 1);
        INSERT INTO budget_periods VALUES (1, '2026-11-25', '2026-12-24', 6500000);
        INSERT INTO budget_category_limits VALUES (1, 10, 1000000);
        INSERT INTO budget_category_limits VALUES (1, 11, 3500000);
        """
    )
    conn.commit()
    return conn


def seed_accounts(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            # Liquid, non-reserved: counts toward Available.
            (1, "BCA", "ASSET", "BANK", 0, 2000000, "2026-12-01", 1),
            # Reserved savings: asset, but not Available.
            (2, "Calm Fund", "ASSET", "SAVINGS", 1, 5000000, "2026-12-01", 1),
            # Plain SAVINGS, non-reserved: liquid since 23 Dec 2026 fix.
            (3, "Hamzah Saving", "ASSET", "SAVINGS", 0, 300000, "2026-12-01", 1),
            (4, "Car Debt", "LIABILITY", "LOAN", 0, 115560000, "2026-12-01", 1),
            # Inactive: excluded from every total.
            (5, "Old Wallet", "ASSET", "CASH", 0, 999000, "2026-12-01", 0),
        ],
    )
    conn.commit()


def add_tx(conn, tx_id, tx_type, tx_date, amount, period_id=1,
           account_id=None, delta=None):
    conn.execute(
        "INSERT INTO transactions VALUES (?, ?, ?, ?)",
        (tx_id, tx_type, tx_date, period_id),
    )
    if amount is not None:
        conn.execute(
            "INSERT INTO transaction_items VALUES (?, ?, ?, ?)",
            (tx_id, tx_id, 10, amount),
        )
    if account_id is not None:
        conn.execute(
            "INSERT INTO account_movements VALUES (?, ?, ?, ?)",
            (tx_id, tx_id, account_id, delta),
        )
    conn.commit()


def snapshot_for(path: Path, today: date = TODAY) -> dict:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return reminder.collect_snapshot(conn, today)
    finally:
        conn.close()


def test_skip_when_tx_recorded_today(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    add_tx(conn, 1, "EXPENSE", TODAY.isoformat(), 50000)
    conn.close()

    out = io.StringIO()
    with redirect_stdout(out):
        code = reminder.main(["--db", str(db), "--today", TODAY.isoformat()])
    assert code == 0
    assert out.getvalue().strip() == "skip: tx recorded today"


def test_balance_correction_today_does_not_skip(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    add_tx(conn, 1, "BALANCE_CORRECTION", TODAY.isoformat(), None,
           account_id=1, delta=100000)
    conn.close()
    assert snapshot_for(db)["tx_today"] == 0


def test_message_numbers_and_hero_available_definition(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    # Yesterday: expense from BCA, income into BCA.
    add_tx(conn, 1, "EXPENSE", "2026-12-11", 125000, account_id=1, delta=-125000)
    add_tx(conn, 2, "INCOME", "2026-12-11", 1000000, account_id=1, delta=1000000)
    conn.close()

    snap = snapshot_for(db)
    # Available = BCA + non-reserved SAVINGS: 2.875.000 + 300.000.
    assert snap["available_balance"] == 3175000
    assert snap["total_assets"] == 2875000 + 5000000 + 300000
    assert snap["total_liabilities"] == 115560000
    assert snap["net_worth"] == snap["total_assets"] - 115560000
    assert snap["tx_today"] == 0
    assert snap["last_tx_date"] == date(2026, 12, 11)
    assert snap["period"]["ceiling_total"] == 4500000
    assert snap["period"]["actual"] == 125000

    message = reminder.build_message(snap)
    assert "Ada transaksi hari ini yang belum dicatat?" in message
    assert "Available <b>Rp3.175.000</b>" in message
    assert "Aset <b>Rp8.175.000</b>" in message
    assert "Liabilitas <b>Rp115.560.000</b>" in message
    assert "Net worth <b>-Rp107.385.000</b>" in message
    assert "Hari ini · masuk <b>Rp0</b> · keluar <b>Rp0</b>" in message
    assert "masuk <b>Rp1.000.000</b> · keluar <b>Rp125.000</b>" in message
    assert "Terpakai <b>Rp125.000</b> / Rp4.500.000" in message
    assert "Sisa ceiling <b>Rp4.375.000</b>" in message
    assert "Overall Rp6.500.000 · sisa <b>Rp6.375.000</b>" in message
    assert "Transaksi terakhir: 11 Des 2026" in message
    assert "belum lengkap" not in message
    assert "payday" not in message.lower()
    assert len(message) < 4096


def test_setup_incomplete_and_no_period_lines(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    conn.execute("DELETE FROM budget_periods")
    conn.execute(
        "INSERT INTO accounts VALUES (1, 'BCA', 'ASSET', 'SAVINGS', 0, 0, '2026-12-01', 1)"
    )
    conn.execute(
        "INSERT INTO accounts VALUES (2, 'Car Debt', 'LIABILITY', 'LOAN', 0, 115560000, '2026-12-01', 1)"
    )
    conn.commit()
    conn.close()

    message = reminder.build_message(snapshot_for(db))
    assert "Setup belum lengkap" in message
    assert "isi saldo awal akun aset + transaksi pertama" in message
    assert "Transaksi terakhir: belum pernah" in message
    assert "Period budget aktif: tidak ada" in message


def test_payday_line_on_anchor_day(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    conn.close()

    payday = date(2026, 12, 25)
    message = reminder.build_message(snapshot_for(db, payday))
    assert "Hari payday</b> — cek overall + ceiling period baru" in message


def test_asset_valuation_overrides_balance(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    conn.execute(
        "INSERT INTO asset_valuations VALUES (1, 2, 6000000, '2026-12-10')"
    )
    conn.commit()
    conn.close()

    snap = snapshot_for(db)
    assert snap["total_assets"] == 2000000 + 6000000 + 300000
    assert snap["available_balance"] == 2300000  # reserved stays out


def test_dry_run_prints_message_and_sends_nothing(tmp_path):
    db = tmp_path / "ledger.db"
    conn = make_db(db)
    seed_accounts(conn)
    conn.close()

    out = io.StringIO()
    with redirect_stdout(out):
        code = reminder.main(
            ["--db", str(db), "--today", TODAY.isoformat(), "--dry-run"]
        )
    assert code == 0
    assert "Pocket Ledger</b> · reminder harian" in out.getvalue()
    assert "[dry-run]" in out.getvalue()


def test_send_text_rejects_overlong_and_empty(tmp_path):
    with pytest.raises(reminder.ReminderError):
        reminder.send_telegram(
            "x" * 4096, token="t", chat_id="1", html=False,
            opener=lambda *a, **k: None,
        )
    code = reminder.main(["--send-text"], stdin_text="   \n")
    assert code == 1
    code = reminder.main(["--send-text"], stdin_text="x" * 4096)
    assert code == 1


def test_send_text_dry_run(tmp_path):
    out = io.StringIO()
    with redirect_stdout(out):
        code = reminder.main(
            ["--send-text", "--html", "--dry-run"],
            stdin_text="<b>Insight mingguan</b>",
        )
    assert code == 0
    assert "<b>Insight mingguan</b>" in out.getvalue()


def test_env_config_parsing(tmp_path):
    env_file = tmp_path / "bot.env"
    env_file.write_text(
        'TELEGRAM_BOT_TOKEN="secret-token"\n'
        'TELEGRAM_ALLOWED_USER_IDS="111,222"\n'
    )
    token, chat_ids = reminder.load_telegram_config(env_file)
    assert token == "secret-token"
    assert chat_ids == ["111", "222"]  # every allowlisted id gets the reminder


def test_missing_db_is_nonzero(tmp_path):
    code = reminder.main(["--db", str(tmp_path / "nope.db")])
    assert code == 1


def test_send_to_all_returns_message_ids(monkeypatch):
    calls = []
    def fake_send(text, *, token, chat_id, html):
        calls.append(chat_id)
        return {"ok": True, "result": {"message_id": 100 + len(calls)}}
    monkeypatch.setattr(reminder, "send_telegram", fake_send)
    ids = reminder.send_telegram_to_all("hi", token="t", chat_ids=["111", "222"], html=True)
    assert ids == [101, 102]
    assert calls == ["111", "222"]  # existing recipients unchanged (Alex + wife)


def test_send_to_all_missing_message_id_fails(monkeypatch):
    monkeypatch.setattr(reminder, "send_telegram", lambda *a, **k: {"ok": True, "result": {}})
    with pytest.raises(reminder.ReminderError, match="no message_id|sent to 0/1"):
        reminder.send_telegram_to_all("hi", token="t", chat_ids=["111"], html=False)
