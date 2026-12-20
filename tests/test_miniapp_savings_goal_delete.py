"""Mini App savings-goal delete (Alex 20 Dec 2026).

No history -> hard delete. Allocation/account history -> deactivate
(hide) instead. Linked account and transactions always preserved;
reserved flag is account-owned and preserved.
"""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import Account, AccountKind, SavingsGoal
from app.services.planning import create_savings_goal


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})
    monkeypatch.setenv("POCKET_LEDGER_MINIAPP_WRITES_ENABLED", "1")


def _account(session_factory, *, opening=0):
    with session_factory.begin() as db:
        acc = Account(name="Goal Acc", kind=AccountKind.ASSET,
                      subtype="SAVINGS", opening_balance=opening,
                      opening_date=date(2026, 12, 1))
        db.add(acc)
        db.flush()
        return acc.id


def test_delete_unused_goal_preserves_reserved(session_factory):
    acc_id = _account(session_factory)
    goal_id = create_savings_goal(
        name="Dummy", account_id=acc_id, target_amount=1_000_000,
        target_date=None, session_factory=session_factory)
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {"deleted": True, "deactivated": False,
                      "account_released": False,
                      "account_reserved_unchanged": True}
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id) is None
        acc = db.get(Account, acc_id)
        assert acc is not None and acc.is_reserved is True


def test_delete_goal_with_history_deactivates_and_preserves_reserved(
        session_factory):
    acc_id = _account(session_factory, opening=500_000)
    goal_id = create_savings_goal(
        name="Dummy", account_id=acc_id, target_amount=1_000_000,
        target_date=None, session_factory=session_factory)
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {"deleted": False, "deactivated": True,
                      "account_released": False,
                      "account_reserved_unchanged": True}
    with session_factory() as db:
        goal = db.get(SavingsGoal, goal_id)
        assert goal is not None and goal.active is False
        acc = db.get(Account, acc_id)
        assert acc is not None and acc.opening_balance == 500_000
        assert acc.is_reserved is True


def test_delete_missing_goal_404(session_factory):
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_delete_savings_goal(
            999, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 404
