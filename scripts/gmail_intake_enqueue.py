#!/usr/bin/env python3
"""Enqueue one normalized Gmail BCA payload from stdin (TEST queue)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from features.telegram.gmail_intake import enqueue_payload


def main() -> int:
    raw = sys.stdin.read(16384)
    payload = json.loads(raw)
    path = enqueue_payload(payload)
    print(json.dumps({"queued": True, "file": path.name}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
