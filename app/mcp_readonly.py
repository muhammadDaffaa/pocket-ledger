"""Pocket Ledger MCP read-only prototype (DEVTEST only, 28 Dec 2026).

Standalone FastAPI app exposing exactly four READ-ONLY MCP tools over
the TEST dummy database. It is deliberately NOT wired into app.main:
Production code paths, containers and the Tailscale Funnel are
untouched by this prototype.

Safety posture (fail closed):
- PL_MCP_TOKEN is required (min 32 chars); no token, no server.
  FastAPI Depends() auth does NOT apply to MCP tools, so auth is a
  FastMCP StaticTokenVerifier passed to app.mcp(auth=...).
  Static tokens are a development/testing mechanism only.
- PL_MCP_DB_PATH is required and must point at a file named
  pocket-ledger-telegram-test.db (the TEST dummy DB). Anything
  else (Production, DEV) is refused at startup.
- The SQLite connection is opened mode=ro plus PRAGMA query_only,
  so even a buggy tool cannot write.
- Bind loopback only (see docs/MCP_READONLY_PROTOTYPE.md); never
  LAN, never Funnel, never public.
- No write/draft/confirm tools exist in this prototype. Confirm
  stays a manual Telegram tap by Alex.

Requires FastAPI >= 0.169 (app.mcp) with the mcp extra; see
requirements-mcp.txt. The main requirements.lock.txt is unchanged.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from sqlalchemy import create_engine, event, func, or_, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.models.domain import BudgetPeriod, Category, Transaction
from app.services.kpis import get_financial_position
from app.services.planning import get_budget_health
from app.services.recurring import recurring_calendar

TEST_DB_FILENAME = "pocket-ledger-telegram-test.db"
JAKARTA = ZoneInfo("Asia/Jakarta")

_factory: sessionmaker | None = None
_factory_path: str | None = None


def _today() -> date:
    return datetime.now(JAKARTA).date()


def _db_path() -> Path:
    raw = os.environ.get("PL_MCP_DB_PATH", "").strip()
    if not raw:
        raise RuntimeError("PL_MCP_DB_PATH is required (TEST dummy DB)")
    path = Path(raw).expanduser()
    if path.name != TEST_DB_FILENAME:
        raise RuntimeError(
            f"Refusing non-TEST database: expected {TEST_DB_FILENAME}"
        )
    if not path.is_file():
        raise RuntimeError(f"TEST database not found: {path}")
    return path


def session_factory() -> sessionmaker:
    """Read-only session factory bound to the TEST dummy DB."""
    global _factory, _factory_path
    path = str(_db_path())
    if _factory is None or _factory_path != path:
        engine = create_engine(
            f"sqlite:///file:{path}?mode=ro&uri=true",
            connect_args={"check_same_thread": False},
            poolclass=NullPool,
        )

        @event.listens_for(engine, "connect")
        def _query_only(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA query_only=ON")
            finally:
                cursor.close()

        _factory = sessionmaker(
            bind=engine, autoflush=False, expire_on_commit=False
        )
        _factory_path = path
    return _factory


def _account_view(row: dict) -> dict:
    return {
        "name": row["name"],
        "kind": row["kind"],
        "subtype": row.get("subtype"),
        "currency": row.get("currency") or "IDR",
        "balance": row["balance_as_of"],
        "active": row["active"],
        "reserved": row["reserved"],
    }


def get_balance_summary() -> dict:
    """Current balances from the TEST dummy ledger (read-only).

    Amounts are integer rupiah (minor units for foreign currency).
    available_balance follows the app liquid rule: active IDR assets
    that are not reserved/locked and not investment subtypes.
    """
    today = _today()
    pos = get_financial_position(
        as_of=today, session_factory=session_factory()
    )
    return {
        "environment": "TEST",
        "as_of": today.isoformat(),
        "available_balance_idr": pos["available_balance"],
        "tracked_assets_idr": pos["tracked_assets"],
        "tracked_liabilities_idr": pos["tracked_liabilities"],
        "tracked_net_worth_idr": pos["tracked_net_worth"],
        "foreign_assets_minor": pos["foreign_assets"],
        "foreign_liabilities_minor": pos["foreign_liabilities"],
        "asset_accounts": [_account_view(a) for a in pos["asset_accounts"]],
        "liability_accounts": [
            _account_view(a) for a in pos["liability_accounts"]
        ],
    }


def get_budget_status() -> dict:
    """Active budget period ceilings vs actuals (TEST, read-only)."""
    today = _today()
    factory = session_factory()
    with factory() as db:
        period = db.scalar(
            select(BudgetPeriod)
            .where(
                BudgetPeriod.start_date <= today,
                BudgetPeriod.end_date >= today,
            )
            .order_by(BudgetPeriod.start_date.desc())
            .limit(1)
        )
        if period is None:
            return {
                "environment": "TEST",
                "as_of": today.isoformat(),
                "has_period": False,
            }
        period_id, start, end = period.id, period.start_date, period.end_date
        overall = period.overall_limit
    health = get_budget_health(period_id, session_factory=factory)
    parents = []
    for parent in health.get("parents", []):
        parents.append({
            "name": parent["name"],
            "ceiling": parent["ceiling"],
            "actual": parent["actual"],
            "remaining": parent["remaining"],
            "utilization_pct": parent["utilization"],
            "health_status": parent["health_status"],
            "children": [
                {
                    "name": child["name"],
                    "allocated": child["allocated"],
                    "actual": child["actual"],
                }
                for child in parent.get("children", [])
            ],
        })
    return {
        "environment": "TEST",
        "as_of": today.isoformat(),
        "has_period": True,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "overall_limit": overall,
        "income_actual": health.get("income_actual"),
        "transaction_count": health.get("transaction_count"),
        "categories": parents,
    }


def get_upcoming_obligations(days: int = 30) -> dict:
    """Recurring obligations due within the next N days (TEST).

    days is bounded to 1..90. Includes overdue occurrences inside
    the app horizon window. Read-only; nothing is marked paid.
    """
    days = max(1, min(int(days), 90))
    today = _today()
    cal = recurring_calendar(
        period_start=today,
        period_end=today + timedelta(days=days),
        today=today,
        session_factory=session_factory(),
    )
    upcoming = []
    for item in cal["remaining_items"]:
        for occ in item["occurrences"]:
            upcoming.append({
                "name": occ["name"],
                "date": occ["date"],
                "amount": occ["amount"],
                "paid_amount": occ["paid_amount"],
                "remaining_amount": occ["remaining_amount"],
                "payment_status": occ["payment_status"],
                "overdue": occ["overdue"],
                "account_name": item.get("account_name"),
                "category_name": item.get("category_name"),
            })
    upcoming.sort(key=lambda row: row["date"])
    return {
        "environment": "TEST",
        "as_of": today.isoformat(),
        "days": days,
        "total_remaining": cal["total_remaining"],
        "remaining_count": cal["remaining_count"],
        "overdue_count_in_app_horizon": len(cal["overdue"]),
        "obligations": upcoming,
    }


def search_transactions(query: str = "", limit: int = 20) -> dict:
    """Search TEST transactions by description/counterparty text.

    limit is bounded to 1..50, newest first. Read-only.
    """
    limit = max(1, min(int(limit), 50))
    needle = (query or "").strip()
    factory = session_factory()
    with factory() as db:
        stmt = select(Transaction).order_by(
            Transaction.tx_date.desc(), Transaction.id.desc()
        )
        if needle:
            like = f"%{needle}%"
            stmt = stmt.where(
                or_(
                    Transaction.description.ilike(like),
                    Transaction.counterparty.ilike(like),
                )
            )
        rows = db.scalars(stmt.limit(limit)).all()
        categories = {
            c.id: c.name for c in db.scalars(select(Category)).all()
        }
        results = []
        for tx in rows:
            items = [
                {
                    "category": categories.get(item.category_id),
                    "description": item.description,
                    "amount": item.amount,
                }
                for item in tx.items
            ]
            results.append({
                "id": tx.id,
                "date": tx.tx_date.isoformat(),
                "type": tx.tx_type.value,
                "description": tx.description,
                "counterparty": tx.counterparty,
                "items_total": sum(i["amount"] for i in items),
                "items": items,
            })
        total = db.scalar(
            select(func.count()).select_from(Transaction)
        )
    return {
        "environment": "TEST",
        "query": needle,
        "returned": len(results),
        "total_transactions": int(total or 0),
        "transactions": results,
    }


def create_app() -> FastAPI:
    token = os.environ.get("PL_MCP_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError(
            "PL_MCP_TOKEN is required (min 32 chars); refusing to "
            "start an unauthenticated MCP server"
        )
    _db_path()  # fail closed before binding any port

    from fastmcp.server.auth.providers.jwt import StaticTokenVerifier

    app = FastAPI(title="Pocket Ledger MCP (TEST read-only prototype)")

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "environment": "TEST",
            "read_only": True,
            "tools": 4,
        }

    mcp = app.mcp(
        auth=StaticTokenVerifier(
            tokens={
                token: {
                    "client_id": "pocket-ledger-mcp-prototype",
                    "scopes": ["read"],
                }
            },
            required_scopes=["read"],
        )
    )
    read_only = {"readOnlyHint": True, "destructiveHint": False}
    mcp.tool(get_balance_summary, annotations=read_only)
    mcp.tool(get_budget_status, annotations=read_only)
    mcp.tool(get_upcoming_obligations, annotations=read_only)
    mcp.tool(search_transactions, annotations=read_only)
    return app


app = None  # built lazily by the runner so imports stay side-effect free


def build() -> FastAPI:
    global app
    if app is None:
        app = create_app()
    return app
