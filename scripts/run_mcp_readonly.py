"""Run the MCP read-only prototype on loopback only.

Usage (Pi, prototype checkout):
    PL_MCP_TOKEN=... PL_MCP_DB_PATH=/home/raspi/pocket-ledger/data/pocket-ledger-telegram-test.db \
        .venv-mcp/bin/python scripts/run_mcp_readonly.py

Port: PL_MCP_PORT (default 8014). Host is hard-coded to 127.0.0.1:
never LAN, never Tailscale Funnel, never public.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn

from app.mcp_readonly import build

if __name__ == "__main__":
    port = int(os.environ.get("PL_MCP_PORT", "8014"))
    uvicorn.run(build(), host="127.0.0.1", port=port, log_level="info")
