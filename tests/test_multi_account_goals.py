"""Multi-account saving goals + optional account description.

Alex-approved v1 full-balance (21 Dec 2026): one goal links many
asset accounts at full native balance; one account belongs to at
most one ACTIVE goal; USD converts at the latest stored USDIDR
rate (estimate) or is flagged MISSING, never invented.
"""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

import app.api.miniapp as miniapp
from app.models.domain import (
    Account,
    AccountKind,
    FxRate,
    SavingsGoal,
    SavingsGoalAccount,
    Transaction,
)
from app.services.catalog import list_accounts
from app.services.planning import (
    create_savings_goal,
    delete_savings_goal,
    get_planning_summary,
    list_savings_goals,
    update_savings_goal,
    update_savings_goal_active,
)
from app.services.settings import (
    SettingsValidationError,
    create_account,
    delete_account,
    update_account_details,
    update_account_settings,
)
from app.services.transactions import create_transfer


@pytest.fixture(autouse=True)
def _authorized(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda init_data: {"id": 42})
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)


def _acc(factory, name, *, opening=0, currency="IDR", description=None):
    return create_account(
        name=name, kind=AccountKind.ASSET, subtype="SAVINGS_FUND",
        opening_balance=opening, opening_date=date(2026, 12, 1),
        currency=currency, description=description,
        session_factory=factory)


def _goal(factory, goal_id=None):
    goals = list_savings_goals(
        None, include_inactive=True, session_factory=factory)
    if goal_id is None:
        assert len(goals) == 1
        return goals[0]
    return next(g for g in goals if g["id"] == goal_id)


def _links(factory, goal_id):
    with factory() as db:
        return db.scalars(
            select(SavingsGoalAccount.account_id)
            .where(SavingsGoalAccount.savings_goal_id == goal_id)
            .order_by(SavingsGoalAccount.account_id)).all()


def test_multi_account_sum_breakdown_and_reserved(session_factory):
    rdpu = _acc(session_factory, "Hamzah’s Saving RDPU", opening=164_943)
    idx = _acc(session_factory, "Hamzah’s Saving IDX", opening=4_104_892)
    goal_id = create_savings_goal(
        name="Education", account_ids=[rdpu, idx],
        target_amount=500_000_000, target_date=None,
        session_factory=session_factory)
    goal = _goal(session_factory, goal_id)
    assert goal["current_saved"] == 164_943 + 4_104_892
    assert goal["account_ids"] == sorted([rdpu, idx]) or \
        set(goal["account_ids"]) == {rdpu, idx}
    by_name = {row["name"]: row for row in goal["linked_accounts"]}
    assert by_name["Hamzah’s Saving RDPU"]["balance"] == 164_943
    assert by_name["Hamzah’s Saving IDX"]["balance_idr"] == 4_104_892
    assert goal["fx"] is None and goal["conversion_missing"] is False
    with session_factory() as db:
        assert db.get(Account, rdpu).is_reserved is True
        assert db.get(Account, idx).is_reserved is True


def test_usd_conversion_stale_and_missing_fx(session_factory):
    idr_acc = _acc(session_factory, "IDR Saving", opening=1_000_000)
    usd_acc = _acc(session_factory, "USD Saving", opening=4_999,
                   currency="USD")
    goal_id = create_savings_goal(
        name="Education", account_ids=[idr_acc, usd_acc],
        target_amount=500_000_000, target_date=None,
        session_factory=session_factory)
    # No FX row: USD excluded, flagged, never invented.
    goal = _goal(session_factory, goal_id)
    assert goal["current_saved"] == 1_000_000
    assert goal["conversion_missing"] is True
    assert goal["fx"] is None
    usd_row = next(r for r in goal["linked_accounts"]
                   if r["currency"] == "USD")
    assert usd_row["balance"] == 4_999
    assert usd_row["balance_idr"] is None

    with session_factory.begin() as db:
        db.add(FxRate(pair="USDIDR", rate=18_420.0,
                      source="Frankfurter (ECB)",
                      rate_date=date.today() - timedelta(days=10),
                      fetched_at=datetime.now()))
    goal = _goal(session_factory, goal_id)
    # round(49.99 * 18420) = 920816
    assert goal["current_saved"] == 1_000_000 + 920_816
    assert goal["conversion_missing"] is False
    assert goal["fx"]["rate"] == 18_420.0
    assert goal["fx"]["source"] == "Frankfurter (ECB)"
    assert goal["fx"]["stale"] is True

    with session_factory.begin() as db:
        row = db.scalar(select(FxRate))
        row.rate_date = date.today()
    goal = _goal(session_factory, goal_id)
    assert goal["fx"]["stale"] is False


def test_duplicate_active_account_rejected_create_and_update(
        session_factory):
    a = _acc(session_factory, "A", opening=10)
    b = _acc(session_factory, "B", opening=20)
    first = create_savings_goal(
        name="First", account_ids=[a], target_amount=1000,
        target_date=None, session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="already linked"):
        create_savings_goal(
            name="Second", account_ids=[b, a], target_amount=1000,
            target_date=None, session_factory=session_factory)
    second = create_savings_goal(
        name="Second", account_ids=[b], target_amount=1000,
        target_date=None, session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="already linked"):
        update_savings_goal(
            second, name="Second", account_ids=[b, a],
            target_amount=1000, target_date=None,
            session_factory=session_factory)
    # Failed update left links untouched.
    assert _links(session_factory, second) == [b]
    assert _links(session_factory, first) == [a]


def test_inactive_goal_reuse_and_reactivation_conflict(session_factory):
    a = _acc(session_factory, "A", opening=10)
    first = create_savings_goal(
        name="First", account_ids=[a], target_amount=1000,
        target_date=None, session_factory=session_factory)
    update_savings_goal_active(
        first, active=False, session_factory=session_factory)
    second = create_savings_goal(
        name="Second", account_ids=[a], target_amount=1000,
        target_date=None, session_factory=session_factory)
    assert _links(session_factory, second) == [a]
    with pytest.raises(SettingsValidationError, match="already linked"):
        update_savings_goal_active(
            first, active=True, session_factory=session_factory)
    update_savings_goal(
        second, name="Second", account_ids=[], target_amount=1000,
        target_date=None, session_factory=session_factory)
    update_savings_goal_active(
        first, active=True, session_factory=session_factory)


def test_unlink_one_of_many_preserves_money_and_reserved(session_factory):
    a = _acc(session_factory, "A", opening=100)
    b = _acc(session_factory, "B", opening=200)
    goal_id = create_savings_goal(
        name="Goal", account_ids=[a, b], target_amount=1000,
        target_date=None, session_factory=session_factory)
    result = miniapp.miniapp_edit_savings_goal(
        goal_id,
        miniapp.MiniAppSavingsGoal(
            name="Goal", account_ids=[b], target_amount=1000),
        x_telegram_init_data="x", session_factory=session_factory)
    assert result["account_ids"] == [b]
    assert result["removed_account_ids"] == [a]
    assert result["unlinked"] is False
    goal = _goal(session_factory, goal_id)
    assert goal["current_saved"] == 200
    with session_factory() as db:
        assert db.get(Account, a).opening_balance == 100
        assert db.get(Account, a).is_reserved is True
        assert db.get(Account, b).is_reserved is True


def test_internal_linked_transfer_not_new_saving(
        session_factory, ledger):
    a = _acc(session_factory, "Goal A", opening=0)
    b = _acc(session_factory, "Goal B", opening=0)
    goal_id = create_savings_goal(
        name="Goal", account_ids=[a, b], target_amount=100_000,
        target_date=None, session_factory=session_factory)
    create_transfer(
        tx_date=date(2026, 12, 1), source_account_id=ledger["bank"],
        destination_account_id=a, amount=700,
        session_factory=session_factory)
    create_transfer(
        tx_date=date(2026, 12, 2), source_account_id=a,
        destination_account_id=b, amount=300,
        session_factory=session_factory)
    goals = list_savings_goals(
        ledger["period"], session_factory=session_factory)
    goal = next(g for g in goals if g["id"] == goal_id)
    assert goal["actual_this_cycle"] == 700
    assert goal["current_saved"] == 700
    summary = get_planning_summary(
        ledger["period"], session_factory=session_factory)
    assert summary["actual_saving"] == 700


def test_delete_goal_with_links_and_history(session_factory, ledger):
    a = _acc(session_factory, "A", opening=0)
    b = _acc(session_factory, "B", opening=50)
    goal_id = create_savings_goal(
        name="Goal", account_ids=[a, b], target_amount=1000,
        target_date=None, session_factory=session_factory)
    create_transfer(
        tx_date=date(2026, 12, 1), source_account_id=ledger["bank"],
        destination_account_id=a, amount=10,
        session_factory=session_factory)
    result = miniapp.miniapp_delete_savings_goal(
        goal_id, x_telegram_init_data="x",
        session_factory=session_factory)
    assert result["deleted"] is False
    assert result["deactivated"] is True
    with session_factory() as db:
        goal = db.get(SavingsGoal, goal_id)
        assert goal is not None and goal.active is False
        assert db.get(Account, a).is_reserved is True
        assert db.get(Account, b).opening_balance == 50
        assert db.scalar(select(Transaction.id)) is not None
    # Empty multi-link goal with no history/value deletes cleanly.
    c = _acc(session_factory, "C", opening=0)
    d = _acc(session_factory, "D", opening=0)
    empty = create_savings_goal(
        name="Empty", account_ids=[c, d], target_amount=1000,
        target_date=None, session_factory=session_factory)
    delete_savings_goal(empty, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(SavingsGoal, empty) is None
        assert db.get(Account, c) is not None
        assert db.get(Account, d) is not None
    assert _links(session_factory, empty) == []


def test_unreserve_guard_and_delete_account_with_link(session_factory):
    a = _acc(session_factory, "A", opening=0)
    create_savings_goal(
        name="Goal", account_ids=[a], target_amount=1000,
        target_date=None, session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="linked to a savings goal"):
        update_account_details(
            a, is_reserved=False, session_factory=session_factory)
    with pytest.raises(SettingsValidationError, match="linked to a savings goal"):
        update_account_settings(
            a, is_reserved=False, session_factory=session_factory)
    with pytest.raises(SettingsValidationError):
        delete_account(a, session_factory=session_factory)


def test_account_description_optional_lifecycle(session_factory):
    plain = _acc(session_factory, "Plain")
    noted = _acc(session_factory, "Noted", description="  dana pendidikan  ")
    blank = _acc(session_factory, "Blank", description="   ")
    rows = {r["id"]: r for r in list_accounts(
        session_factory=session_factory)}
    assert rows[plain]["description"] is None
    assert rows[noted]["description"] == "dana pendidikan"
    assert rows[blank]["description"] is None

    update_account_details(
        plain, description="baru", update_description=True,
        session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, plain).description == "baru"
    # Omitted description leaves it unchanged.
    update_account_details(
        plain, name="Plain Renamed", session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, plain).description == "baru"
    # Explicit blank clears.
    update_account_details(
        plain, description="  ", update_description=True,
        session_factory=session_factory)
    with session_factory() as db:
        assert db.get(Account, plain).description is None
    with pytest.raises(SettingsValidationError, match="500"):
        _acc(session_factory, "Too Long", description="x" * 501)
    with pytest.raises(SettingsValidationError, match="500"):
        update_account_details(
            noted, description="y" * 501, update_description=True,
            session_factory=session_factory)


def test_miniapp_create_goal_and_account_description(session_factory):
    a = _acc(session_factory, "A", opening=100)
    b = _acc(session_factory, "B", opening=200)
    created = miniapp.miniapp_create_savings_goal(
        miniapp.MiniAppSavingsGoal(
            name="Goal", account_ids=[a, b], target_amount=1000),
        x_telegram_init_data="x", session_factory=session_factory)
    assert set(created["account_ids"]) == {a, b}
    assert len(created["linked_accounts"]) == 2

    account = miniapp.miniapp_create_account(
        miniapp.MiniAppAccount(
            name="With Note", description="  catatan  "),
        x_telegram_init_data="x", session_factory=session_factory)
    assert account["description"] == "catatan"
    edited = miniapp.miniapp_edit_account(
        account["id"],
        miniapp.MiniAppAccountEdit(description=""),
        x_telegram_init_data="x", session_factory=session_factory)
    assert edited["description"] is None
    # Omitting description in a later edit does not clear a set note.
    miniapp.miniapp_edit_account(
        account["id"],
        miniapp.MiniAppAccountEdit(description="tetap"),
        x_telegram_init_data="x", session_factory=session_factory)
    edited = miniapp.miniapp_edit_account(
        account["id"],
        miniapp.MiniAppAccountEdit(name="With Note 2"),
        x_telegram_init_data="x", session_factory=session_factory)
    assert edited["description"] == "tetap"


def test_migration_backfill_and_downgrade_refuses_multi_link(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    database_path = tmp_path / "multi-goal-migration.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "b3c4d5e6f7a8")
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        for name in ("RDPU", "IDX"):
            connection.execute(text(
                "INSERT INTO accounts (name, kind, subtype, is_reserved,"
                " opening_balance, opening_date, active, currency)"
                " VALUES (:name, 'ASSET', 'SAVINGS_FUND', 1, 100,"
                " '2026-12-01', 1, 'IDR')"), {"name": name})
        connection.execute(text(
            "INSERT INTO savings_goals (name, account_id,"
            " target_amount, active)"
            " VALUES ('Education', 1, 500000000, 1)"))
        connection.execute(text(
            "INSERT INTO budget_configs (id, cycle_type, payday_anchor,"
            " active) VALUES (1, 'PAYDAY', 25, 1)"))
        connection.execute(text(
            "INSERT INTO budget_periods (id, budget_config_id,"
            " start_date, end_date, overall_limit)"
            " VALUES (1, 1, '2026-12-25', '2027-01-24', 1000)"))
        connection.execute(text(
            "INSERT INTO savings_goal_allocations"
            " (savings_goal_id, budget_period_id, planned_amount)"
            " VALUES (1, 1, 12345)"))
    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert "savings_goal_accounts" in inspector.get_table_names()
    assert "description" in {
        c["name"] for c in inspector.get_columns("accounts")}
    assert "account_id" not in {
        c["name"] for c in inspector.get_columns("savings_goals")}
    with engine.connect() as connection:
        assert connection.execute(text(
            "SELECT savings_goal_id, account_id"
            " FROM savings_goal_accounts")).all() == [(1, 1)]
        assert connection.scalar(text(
            "SELECT description FROM accounts WHERE id = 1")) is None
        assert connection.scalar(text(
            "SELECT planned_amount FROM savings_goal_allocations"
            " WHERE savings_goal_id = 1")) == 12345
    # Downgrade must refuse to silently drop the second link.
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO savings_goal_accounts"
            " (savings_goal_id, account_id) VALUES (1, 2)"))
    with pytest.raises(RuntimeError, match="multiple linked accounts"):
        command.downgrade(config, "b3c4d5e6f7a8")
    with engine.begin() as connection:
        connection.execute(text(
            "DELETE FROM savings_goal_accounts WHERE account_id = 2"))
        connection.execute(text(
            "UPDATE accounts SET description = 'note' WHERE id = 1"))
    with pytest.raises(RuntimeError, match="description"):
        command.downgrade(config, "b3c4d5e6f7a8")
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE accounts SET description = NULL WHERE id = 1"))
    command.downgrade(config, "b3c4d5e6f7a8")
    inspector = inspect(engine)
    assert "savings_goal_accounts" not in inspector.get_table_names()
    with engine.connect() as connection:
        assert connection.scalar(text(
            "SELECT account_id FROM savings_goals WHERE id = 1")) == 1
    engine.dispose()
