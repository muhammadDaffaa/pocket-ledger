"""Mini App savings-goal edit/unlink (Alex 20 Dec 2026)."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.api.miniapp as miniapp
from app.models.domain import Account, AccountKind, SavingsGoal, SavingsGoalAccount
from app.services.planning import list_savings_goals


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)


def _account(session_factory, name, *, opening=0, reserved=False):
    with session_factory.begin() as db:
        acc = Account(
            name=name, kind=AccountKind.ASSET, subtype="SAVINGS",
            opening_balance=opening, opening_date=date(2026, 12, 1),
            is_reserved=reserved, active=True,
        )
        db.add(acc)
        db.flush()
        return acc.id


def test_edit_goal_unlinks_and_preserves_account(session_factory):
    hamzah_id = _account(
        session_factory, "Hamzah’s Saving", opening=164943, reserved=True)
    with session_factory.begin() as db:
        goal = SavingsGoal(
            name="Education",
            target_amount=500_000_000, active=True)
        db.add(goal)
        db.flush()
        db.add(SavingsGoalAccount(
            savings_goal_id=goal.id, account_id=hamzah_id))
        goal_id = goal.id

    result = miniapp.miniapp_edit_savings_goal(
        goal_id,
        miniapp.MiniAppSavingsGoal(
            name="Education", account_id=None,
            target_amount=500_000_000, target_date=None),
        x_telegram_init_data="x", session_factory=session_factory)

    assert result["account_id"] is None
    assert result["account_name"] is None
    assert result["previous_account_id"] == hamzah_id
    assert result["previous_account_name"] == "Hamzah’s Saving"
    assert result["unlinked"] is True
    with session_factory() as db:
        assert db.query(SavingsGoalAccount).filter_by(
            savings_goal_id=goal_id).count() == 0
        account = db.get(Account, hamzah_id)
        assert account.opening_balance == 164943
        assert account.is_reserved is True
        assert account.active is True
    listed = list_savings_goals(None, session_factory=session_factory)
    assert listed[0]["account_id"] is None
    assert listed[0]["account_name"] is None
    assert listed[0]["current_saved"] == 0
    assert listed[0]["current_amount"] == 0


def test_edit_goal_relinks_and_rejects_other_active_goal(session_factory):
    first_id = _account(session_factory, "First", reserved=True)
    second_id = _account(session_factory, "Second", opening=10)
    with session_factory.begin() as db:
        goal = SavingsGoal(
            name="Goal", target_amount=1000, active=True)
        other = SavingsGoal(
            name="Other", target_amount=1000,
            active=True)
        db.add_all([goal, other])
        db.flush()
        db.add(SavingsGoalAccount(
            savings_goal_id=other.id, account_id=second_id))
        goal_id = goal.id

    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_edit_savings_goal(
            goal_id,
            miniapp.MiniAppSavingsGoal(
                name="Goal", account_id=second_id,
                target_amount=2000, target_date=date(2027, 1, 1)),
            x_telegram_init_data="x", session_factory=session_factory)
    assert exc.value.status_code == 422

    result = miniapp.miniapp_edit_savings_goal(
        goal_id,
        miniapp.MiniAppSavingsGoal(
            name="Renamed", account_id=first_id,
            target_amount=2000, target_date=date(2027, 1, 1)),
        x_telegram_init_data="x", session_factory=session_factory)
    assert result["account_id"] == first_id
    assert result["unlinked"] is False
    with session_factory() as db:
        goal = db.get(SavingsGoal, goal_id)
        assert (goal.name, goal.target_amount, goal.target_date) == (
            "Renamed", 2000, date(2027, 1, 1))
        assert db.get(Account, first_id).is_reserved is True
        assert db.get(Account, second_id).opening_balance == 10


def test_unlinked_empty_goal_deletes_and_missing_edit_404(session_factory):
    with session_factory.begin() as db:
        goal = SavingsGoal(
            name="Empty", target_amount=1000, active=True)
        db.add(goal)
        db.flush()
        goal_id = goal.id
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result == {
        "deleted": True, "deactivated": False,
        "account_released": False,
        "account_reserved_unchanged": True,
    }
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_edit_savings_goal(
            9999,
            miniapp.MiniAppSavingsGoal(
                name="Missing", account_id=None,
                target_amount=1000, target_date=None),
            x_telegram_init_data="x", session_factory=session_factory)
    assert exc.value.status_code == 404
