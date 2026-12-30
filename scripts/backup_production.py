#!/usr/bin/env python3
"""Consistent SQLite backup of Pocket Ledger Production DB.

Uses the SQLite online backup API (safe while the app is running),
verifies integrity, and prunes to the newest 14 backups.
Never prints database contents.
"""
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

SRC = Path(os.getenv("POCKET_LEDGER_DB_PATH", "/home/raspi/pocket-ledger/production-data/pocket_ledger.db"))
DEST_DIR = Path(os.getenv("POCKET_LEDGER_BACKUP_DIR", str(Path.home() / "pocket-ledger-backups")))
KEEP = 14


def main() -> int:
    if not SRC.exists():
        print(f"backup source missing: {SRC}", file=sys.stderr)
        return 1
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    DEST_DIR.chmod(0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = DEST_DIR / f"pocket_ledger-prod-{stamp}.db"
    src = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if result != "ok":
        dest.unlink(missing_ok=True)
        print(f"integrity check failed: {result}", file=sys.stderr)
        return 1
    dest.chmod(0o600)
    backups = sorted(DEST_DIR.glob("pocket_ledger-prod-*.db"))
    for old in backups[:-KEEP]:
        old.unlink()
    print(f"backup ok: {dest.name} ({dest.stat().st_size} bytes, integrity ok)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
