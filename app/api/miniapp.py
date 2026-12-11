"""Telegram Mini App API: initData-validated read summary.

The Mini App is exposed publicly through Tailscale Funnel, so every
request must carry raw Telegram initData whose HMAC signature is
verified server-side against the bot token, with auth_date freshness
and the same numeric allowlist as the bot. initDataUnsafe is never
trusted. Read-only for now; writes stay in the bot wizard.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_session_factory
from app.services.catalog import list_transactions
from app.services.catalog import list_budget_periods
from app.services.kpis import get_financial_position, get_pay_cycle_trend
from app.services.planning import get_budget_health, list_savings_goals

router = APIRouter(prefix="/api/miniapp", tags=["MiniApp"])
MAX_AUTH_AGE_SECONDS = 3600


def _bot_config() -> tuple[str, set[int]]:
    values = dotenv_values(Path(".env.telegram.local"))
    token = values.get("TELEGRAM_BOT_TOKEN") or ""
    raw_ids = values.get("TELEGRAM_ALLOWED_USER_IDS") or ""
    allowed = {int(x) for x in raw_ids.replace(";", ",").split(",")
               if x.strip().isdigit()}
    return token, allowed


def validate_init_data(init_data: str, bot_token: str) -> dict:
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", "")
    if not received_hash:
        raise HTTPException(401, "Missing initData hash")
    check_string = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", bot_token.encode(),
                      hashlib.sha256).digest()
    expected = hmac.new(secret, check_string.encode(),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise HTTPException(401, "Invalid initData signature")
    auth_date = int(pairs.get("auth_date", "0") or 0)
    if abs(time.time() - auth_date) > MAX_AUTH_AGE_SECONDS:
        raise HTTPException(401, "initData expired")
    try:
        user = json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        raise HTTPException(401, "Invalid initData user")
    return user


@router.get("/summary")
def miniapp_summary(
    x_telegram_init_data: str = Header(default=""),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict:
    token, allowed = _bot_config()
    if not token:
        raise HTTPException(503, "Mini App not configured")
    user = validate_init_data(x_telegram_init_data, token)
    if user.get("id") not in allowed:
        raise HTTPException(403, "Access denied")
    position = get_financial_position(as_of=date.today(),
                                      session_factory=session_factory)
    history = list_transactions(limit=10, offset=0,
                                session_factory=session_factory)
    today = date.today()
    periods = list_budget_periods(start_date=today, end_date=today, limit=1,
                                  session_factory=session_factory)
    budget = None
    goals: list = []
    if periods:
        budget = {"period": periods[0],
                  **get_budget_health(periods[0]["id"],
                                      session_factory=session_factory)}
        goals = list_savings_goals(periods[0]["id"],
                                   session_factory=session_factory)
    monthly = get_pay_cycle_trend(as_of=today, mode="CALENDAR_MONTH",
                                  cycle_count=3, session_factory=session_factory)
    return {
        "user": {"first_name": user.get("first_name", "")},
        "position": position,
        "budget": budget,
        "goals": goals,
        "monthly": monthly.get("buckets", []),
        "recent": [{k: v for k, v in tx.items() if k != "edit_token"} for tx in history],
    }
