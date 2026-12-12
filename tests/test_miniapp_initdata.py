"""initData validation: expired sessions must surface as expired.

With two bot tokens configured (dev + prod), an expired initData signed
by the first bot used to be masked by the second bot's signature
failure, so the Mini App showed raw "Invalid initData signature"
instead of the friendly session-expired message. Auth age limit itself
is unchanged.
"""
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi import HTTPException

from app.api.miniapp import MAX_AUTH_AGE_SECONDS, _validate_any

TOKEN_A = "111111:dev-bot-token-for-tests"
TOKEN_B = "222222:prod-bot-token-for-tests"


def make_init_data(token: str, auth_date: int) -> str:
    pairs = {
        "auth_date": str(auth_date),
        "query_id": "test-query",
        "user": json.dumps({"id": 42, "first_name": "Alex"}),
    }
    check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def test_fresh_init_data_passes_for_either_bot() -> None:
    now = int(time.time())
    assert _validate_any(make_init_data(TOKEN_A, now), [TOKEN_A, TOKEN_B])["id"] == 42
    assert _validate_any(make_init_data(TOKEN_B, now), [TOKEN_A, TOKEN_B])["id"] == 42


def test_expired_first_bot_not_masked_by_second_bot() -> None:
    old = int(time.time()) - MAX_AUTH_AGE_SECONDS - 60
    with pytest.raises(HTTPException) as exc:
        _validate_any(make_init_data(TOKEN_A, old), [TOKEN_A, TOKEN_B])
    assert exc.value.status_code == 401
    assert exc.value.detail == "initData expired"


def test_expired_second_bot_surfaces_expired() -> None:
    old = int(time.time()) - MAX_AUTH_AGE_SECONDS - 60
    with pytest.raises(HTTPException) as exc:
        _validate_any(make_init_data(TOKEN_B, old), [TOKEN_A, TOKEN_B])
    assert exc.value.detail == "initData expired"


def test_unknown_bot_still_invalid_signature() -> None:
    now = int(time.time())
    with pytest.raises(HTTPException) as exc:
        _validate_any(make_init_data("999999:other", now), [TOKEN_A, TOKEN_B])
    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid initData signature"
