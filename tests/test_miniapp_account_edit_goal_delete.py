"""Per-account edit + savings-goal delete (Alex 20 Dec 2026)."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import Account, AccountKind, SavingsGoal, SavingsGoalAccount


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)


def _account(session_factory, name="RDPU", kind=AccountKind.ASSET,
             subtype="SAVINGS_FUND", opening=164943, active=True):
    with session_factory.begin() as db:
        acc = Account(name=name, kind=kind, subtype=subtype,
                      opening_balance=opening,
                      opening_date=date(2026, 12, 1), active=active)
        db.add(acc)
        db.flush()
        return acc.id


def test_edit_account_name_subtype_reserved_active(session_factory):
    acc_id = _account(session_factory, active=False)
    result = miniapp.miniapp_edit_account(
        acc_id,
        miniapp.MiniAppAccountEdit(name="Anak Saving", subtype="SAVINGS",
                                   is_reserved=True, active=True),
        x_telegram_init_data="x", session_factory=session_factory)
    assert result == {"id": acc_id, "name": "Anak Saving",
                      "subtype": "SAVINGS", "is_reserved": True,
                      "active": True, "description": None,
                      "credit_limit": None, "currency": "IDR"}
    with session_factory() as db:
        acc = db.get(Account, acc_id)
        assert acc.opening_balance == 164943  # balance untouched


def test_edit_account_rejects_duplicate_name_and_bad_subtype(session_factory):
    a = _account(session_factory, name="A")
    _account(session_factory, name="B")
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_edit_account(
            a, miniapp.MiniAppAccountEdit(name="B"),
            x_telegram_init_data="x", session_factory=session_factory)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_edit_account(
            a, miniapp.MiniAppAccountEdit(subtype="CREDIT_CARD"),
            x_telegram_init_data="x", session_factory=session_factory)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_edit_account(
            9999, miniapp.MiniAppAccountEdit(name="X"),
            x_telegram_init_data="x", session_factory=session_factory)
    assert exc.value.status_code == 404


def test_delete_goal_without_history_preserves_reserved(session_factory):
    acc_id = _account(session_factory, opening=0)
    with session_factory.begin() as db:
        db.get(Account, acc_id).is_reserved = True
        goal = SavingsGoal(name="Education",
                           target_amount=500000000, active=True)
        db.add(goal)
        db.flush()
        db.add(SavingsGoalAccount(
            savings_goal_id=goal.id, account_id=acc_id))
        goal_id = goal.id
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {"deleted": True, "deactivated": False, "account_released": False,
            "account_reserved_unchanged": True}
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id) is None
        assert db.get(Account, acc_id).is_reserved is True


def test_delete_goal_with_opening_value_deactivates(session_factory):
    acc_id = _account(session_factory, opening=164943)
    with session_factory.begin() as db:
        db.get(Account, acc_id).is_reserved = True
        goal = SavingsGoal(name="Education",
                           target_amount=500000000, active=True)
        db.add(goal)
        db.flush()
        db.add(SavingsGoalAccount(
            savings_goal_id=goal.id, account_id=acc_id))
        goal_id = goal.id
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {"deleted": False, "deactivated": True, "account_released": False,
            "account_reserved_unchanged": True}
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id).active is False
        acc = db.get(Account, acc_id)
        assert acc.is_reserved is True
        assert acc.opening_balance == 164943
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_delete_savings_goal(
            9999, x_telegram_init_data="x",
            session_factory=session_factory)
    assert exc.value.status_code == 404
