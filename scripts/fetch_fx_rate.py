#!/usr/bin/env python3
"""Fetch USD/IDR once and store it in Pocket Ledger (Pi timer, daily).

Runs on the Pi only via systemd timer — no Muse cron/agent, zero
recurring tokens. Primary source Frankfurter (ECB reference rates,
no key); fallback ExchangeRate-API open endpoint (no key). Bank
Indonesia's JISDOR web service was unreachable from the Pi when this
was built (19 Dec 2026), so it is not used. On failure the last
stored rate is kept untouched and the exit code is non-zero; displays
flag rates older than 3 days as stale.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.services.fx import parse_er_api, parse_frankfurter  # noqa: E402

DEFAULT_DB = Path(os.getenv("POCKET_LEDGER_DB_PATH", str(REPO_ROOT / "production-data" / "pocket_ledger.db")))
SOURCES = (
    ("https://api.frankfurter.dev/v1/latest?base=USD&symbols=IDR",
     parse_frankfurter),
    ("https://open.er-api.com/v6/latest/USD", parse_er_api),
)
MAX_ATTEMPTS = 3
RETRY_SLEEP_SECONDS = (5, 15)


def fetch_rate(today: date | None = None, opener=urllib.request.urlopen,
               sleep=time.sleep) -> dict:
    today = today or date.today()
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        for url, parser in SOURCES:
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "pocket-ledger-fx/1.0"})
                with opener(request, timeout=15) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                return parser(payload, today)
            except Exception as exc:  # provider/network/parse: try next
                last_error = exc
        if attempt < MAX_ATTEMPTS - 1:
            sleep(RETRY_SLEEP_SECONDS[attempt])
    raise RuntimeError(f"all FX sources failed: {last_error}")


def store_rate(db_path: Path, fx: dict, fetched_at: datetime) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO fx_rates (pair, rate, source, rate_date, fetched_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(pair, rate_date) DO UPDATE SET "
            "rate = excluded.rate, source = excluded.source, "
            "fetched_at = excluded.fetched_at",
            (fx["pair"], fx["rate"], fx["source"],
             fx["rate_date"].isoformat(),
             fetched_at.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(DEFAULT_DB),
                        help="SQLite database path")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and print, store nothing")
    args = parser.parse_args(argv)
    try:
        fx = fetch_rate()
    except RuntimeError as exc:
        print(f"fx fetch failed, keeping last stored rate: {exc}",
              file=sys.stderr)
        return 1
    fetched_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if not args.dry_run:
        db_path = Path(args.db)
        if not db_path.exists():
            print(f"fx store failed: database not found: {db_path}",
                  file=sys.stderr)
            return 1
        try:
            store_rate(db_path, fx, fetched_at)
        except sqlite3.Error as exc:
            print(f"fx store failed: {exc}", file=sys.stderr)
            return 1
    print(
        f"fx {fx['pair']}={fx['rate']:,.2f} date={fx['rate_date']} "
        f"source={fx['source']} fetched_at={fetched_at.isoformat()}Z"
        + (" dry-run" if args.dry_run else f" db={args.db}")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
