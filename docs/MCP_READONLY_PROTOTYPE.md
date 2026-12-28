# MCP read-only prototype (DEVTEST, 28 Dec 2026)

Prototype only. Not wired into `app.main`, not in Production, not
behind Tailscale Funnel. Promotion to Production is Alex's decision
after UAT; nothing here auto-promotes.

## What it is

Standalone FastAPI app (`app/mcp_readonly.py`) using FastAPI >= 0.169
`app.mcp()` (FastMCP) exposing exactly four READ-ONLY tools over the
TEST dummy database, reusing the existing service layer
(`kpis.get_financial_position`, `planning.get_budget_health`,
`recurring.recurring_calendar`):

- `get_balance_summary` — available (liquid rule), assets,
  liabilities, net worth, per-account balances.
- `get_budget_status` — active period ceilings vs actuals.
- `get_upcoming_obligations(days=30)` — recurring obligations due
  in the next 1..90 days, paid/partial/unpaid, overdue horizon count.
- `search_transactions(query="", limit=20)` — newest first,
  limit bounded 1..50.

No write/draft/confirm tools. Confirm stays a manual Telegram tap.

## Security posture

- Auth: FastMCP `StaticTokenVerifier` via `app.mcp(auth=...)`,
  scope `read`. FastAPI `Depends()` does NOT protect MCP tools, so
  route auth is never relied on. Static tokens are dev/test only;
  a Production version would need real token verification (JWT /
  introspection) plus a fresh security review.
- Fail closed: `PL_MCP_TOKEN` required (min 32 chars) and
  `PL_MCP_DB_PATH` must name `pocket-ledger-telegram-test.db`;
  Production/DEV databases are refused at startup.
- SQLite opened `mode=ro` + `PRAGMA query_only=ON`.
- Loopback bind only (`127.0.0.1`, default port 8014). Never LAN,
  never Funnel, never public.

## Run (Pi, prototype checkout)

```bash
cd ~/pocket-ledger-mcp-prototype
python3 -m venv .venv-mcp
.venv-mcp/bin/pip install -r requirements.lock.txt
.venv-mcp/bin/pip install -r requirements-mcp.txt
# .env.mcp.local (mode 600, never committed):
#   PL_MCP_TOKEN=<random 32+ chars>
#   PL_MCP_DB_PATH=/home/raspi/pocket-ledger/data/pocket-ledger-telegram-test.db
#   PL_MCP_PORT=8014
set -a; . ./.env.mcp.local; set +a
.venv-mcp/bin/python scripts/run_mcp_readonly.py
```

`requirements.lock.txt` (Production) is unchanged; FastAPI 0.169.1
lives only in the prototype venv via `requirements-mcp.txt`.

## UAT (on the Pi, loopback)

```bash
cd ~/pocket-ledger-mcp-prototype
set -a; . ./.env.mcp.local; set +a
curl -s http://127.0.0.1:8014/health
# unauthenticated MCP must be 401:
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8014/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
# authenticated tool list + calls via the FastMCP client:
.venv-mcp/bin/python - <<'PY'
import asyncio, os
from fastmcp import Client
async def main():
    async with Client("http://127.0.0.1:8014/mcp",
                      auth=os.environ["PL_MCP_TOKEN"]) as c:
        print([t.name for t in await c.list_tools()])
        print((await c.call_tool("get_balance_summary", {})).data)
asyncio.run(main())
PY
```

Stop: kill the `run_mcp_readonly.py` process listening on 8014.
