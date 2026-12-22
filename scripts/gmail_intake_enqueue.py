#!/usr/bin/env python3
"""Enqueue one normalized Gmail BCA payload from stdin.

The explicit target selects a separate TEST or Production queue.
Production is never the default.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=("test", "production"),
                        default="test")
    args = parser.parse_args()
    if args.target == "production":
        os.environ.setdefault(
            "POCKET_LEDGER_GMAIL_INTAKE_INBOX",
            "data/gmail-intake-prod-inbox")
        os.environ.setdefault(
            "POCKET_LEDGER_GMAIL_INTAKE_STATE",
            "data/gmail-intake-prod-state.json")
        os.environ["POCKET_LEDGER_BOT_ENVIRONMENT"] = "production"
        os.environ["POCKET_LEDGER_API_URL"] = "http://127.0.0.1:8002"
    else:
        os.environ.setdefault(
            "POCKET_LEDGER_GMAIL_INTAKE_INBOX", "data/gmail-intake-inbox")
        os.environ.setdefault(
            "POCKET_LEDGER_GMAIL_INTAKE_STATE",
            "data/gmail-intake-state.json")
        os.environ["POCKET_LEDGER_BOT_ENVIRONMENT"] = "test"
        os.environ["POCKET_LEDGER_API_URL"] = "http://127.0.0.1:8013"
    from features.telegram.gmail_intake import enqueue_payload

    raw = sys.stdin.read(16384)
    payload = json.loads(raw)
    path = enqueue_payload(payload)
    print(json.dumps({"queued": True, "target": args.target,
                      "file": path.name}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
