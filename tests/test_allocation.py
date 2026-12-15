"""ALLOCATION category type (15 Dec 2026): saving transfers and
liability principal repayments fill the allocation budget actual,
never count as expense, and leave net worth unchanged."""
from datetime import date

import pytest
from sqlalchemy import select

from app.models.domain import Account, AccountKind, Category, CategoryType
from app.services.allocation import (
    link_category_account,
    unlink_category_account,
)
from app.services.functional import get_expense_classification_summary
from app.services.kpis import get_financial_position, get_kpis
from app.services.planning import (
    get_budget_health,
    get_planning_summary,
    get_spending_plan,
    update_parent_spending_plan,
)
from app.services.settings import (
    SettingsValidationError,
    create_category,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
    create_liability_disbursement,
    create_liability_repayment,
    create_transfer,
)

TX_DATE = date(2026, 12, 10)  # inside ledger period 25 Nov-24 Dec 2026


@pytest.fixture
def alloc(session_factory, ledger):
    """Financial Allocation (linked: Test Reserve) + Transport with
    Car Installment allocation child (linked: Test Debt)."""
    fin = create_category(
        name="Financial Allocation",
        tx_type=CategoryType.ALLOCATION,
        session_factory=session_factory,
    )
    saving = create_category(
        name="Saving",
        tx_type=CategoryType.ALLOCATION,
        parent_category_id=fin,
        session_factory=session_factory,
    )
    transport = create_category(
        name="Transport",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    gasoline = create_category(
        name="Gasoline",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=transport,
        session_factory=session_factory,
    )
    car = create_category(
        name="Car Installment",
        tx_type=CategoryType.ALLOCATION,
        parent_category_id=transport,
        session_factory=session_factory,
    )
    link_category_account(fin, ledger["reserved"],
                          session_factory=session_factory)
    link_category_account(car, ledger["debt"],
                          session_factory=session_factory)
    return {
        "fin": fin, "saving": saving, "transport": transport,
        "gasoline": gasoline, "car": car,
    }


def _parent(health, category_id):
    return next(p for p in health["parents"] if p["id"] == category_id)


def test_allocation_hierarchy_rules(session_factory, ledger, alloc):
    # Income cannot have subcategories; expense child cannot sit
    # under an allocation root; allocation child under expense root
    # (Car Installment under Transport) is allowed (fixture did it).
    with pytest.raises(SettingsValidationError):
        create_category(
            name="Bonus", tx_type=CategoryType.INCOME,
            parent_category_id=ledger["salary"],
            session_factory=session_factory,
        )
    with pytest.raises(SettingsValidationError):
        create_category(
            name="Fees", tx_type=CategoryType.EXPENSE,
            parent_category_id=alloc["fin"],
            session_factory=session_factory,
        )
    # Only allocation categories link accounts.
    with pytest.raises(SettingsValidationError):
        link_category_account(ledger["food"], ledger["bank"],
                              session_factory=session_factory)


def test_saving_transfer_fills_allocation_not_expense(
    session_factory, ledger, alloc
):
    update_parent_spending_plan(
        ledger["period"], alloc["fin"],
        parent_ceiling=2_000, child_amounts={alloc["saving"]: 0},
        session_factory=session_factory,
    )
    before = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=1_500,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    fin = _parent(health, alloc["fin"])
    assert fin["tx_type"] == "ALLOCATION"
    assert fin["ceiling"] == 2_000
    assert fin["actual"] == 1_500
    assert fin["allocation_actual"] == 1_500
    assert fin["expense_actual"] == 0
    assert fin["linked_accounts"][0]["name"] == "Test Reserve"

    plan = get_spending_plan(ledger["period"],
                             session_factory=session_factory)
    assert plan["actual_spending"] == 0
    assert plan["actual_allocation"] == 1_500
    assert plan["planned_allocation"] == 2_000
    assert plan["planned_spending"] == 0
    summary = get_planning_summary(ledger["period"],
                                   session_factory=session_factory)
    assert summary["planned_allocation"] == 2_000
    assert summary["total_planned"] == 2_000

    after = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    assert after["tracked_net_worth"] == before["tracked_net_worth"]

    kpis = get_kpis(as_of=TX_DATE, session_factory=session_factory)
    assert kpis.expense == 0
    classification = get_expense_classification_summary(
        start_date=date(2026, 11, 25), end_date=date(2026, 12, 24),
        session_factory=session_factory,
    )
    assert sum(classification["totals"].values()) == 0

    # Transferring back out un-fills the allocation (net movement).
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["reserved"],
        destination_account_id=ledger["bank"], amount=500,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["actual"] == 1_000


def test_car_installment_repayment_fills_transport_allocation(
    session_factory, ledger, alloc
):
    # Ceiling auto = subcategory total incl. the allocation child.
    update_parent_spending_plan(
        ledger["period"], alloc["transport"],
        parent_ceiling=0,
        child_amounts={alloc["gasoline"]: 300, alloc["car"]: 1_000},
        session_factory=session_factory,
    )
    create_expense(
        tx_date=TX_DATE, budget_period_id=ledger["period"],
        items=[ItemInput(category_id=alloc["gasoline"], amount=200,
                         parent_category_id=alloc["transport"])],
        payments=[PaymentInput(account_id=ledger["bank"], amount=200)],
        session_factory=session_factory,
    )
    before = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    create_liability_repayment(
        tx_date=TX_DATE, asset_account_id=ledger["bank"],
        liability_account_id=ledger["debt"], amount=1_000,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    transport = _parent(health, alloc["transport"])
    assert transport["ceiling"] == 1_300
    assert transport["expense_actual"] == 200
    assert transport["allocation_actual"] == 1_000
    assert transport["actual"] == 1_200
    car_child = next(c for c in transport["children"]
                     if c["id"] == alloc["car"])
    assert car_child["tx_type"] == "ALLOCATION"
    assert car_child["actual"] == 1_000
    assert car_child["allocated"] == 1_000

    plan = get_spending_plan(ledger["period"],
                             session_factory=session_factory)
    assert plan["actual_spending"] == 200
    assert plan["actual_allocation"] == 1_000
    assert plan["planned_spending"] == 300
    assert plan["planned_allocation"] == 1_000

    # Repayment: asset down, liability down, net worth unchanged.
    after = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    assert after["tracked_net_worth"] == before["tracked_net_worth"]

    # Disbursement (new debt) never counts as allocation.
    create_liability_disbursement(
        tx_date=TX_DATE, liability_account_id=ledger["debt"],
        destination_asset_account_id=ledger["bank"], amount=400,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["transport"])["allocation_actual"] == 1_000


def test_allocation_category_cannot_be_expense_item(
    session_factory, ledger, alloc
):
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE, budget_period_id=ledger["period"],
            items=[ItemInput(category_id=alloc["fin"], amount=100)],
            payments=[PaymentInput(account_id=ledger["bank"], amount=100)],
            session_factory=session_factory,
        )


def test_unlink_stops_actual(session_factory, ledger, alloc):
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=700,
        session_factory=session_factory,
    )
    assert unlink_category_account(
        alloc["fin"], ledger["reserved"],
        session_factory=session_factory)
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["actual"] == 0
    assert not unlink_category_account(
        alloc["fin"], ledger["reserved"],
        session_factory=session_factory)


def test_migration_converts_and_links_by_name(tmp_path):
    """Run the alembic migration against a prod-shaped sqlite DB."""
    import os
    import sqlite3
    import subprocess
    import sys

    db_path = tmp_path / "mig.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, name VARCHAR(100),
            kind VARCHAR(20), subtype VARCHAR(50), is_reserved BOOLEAN,
            is_emergency_eligible BOOLEAN DEFAULT 0,
            opening_balance INTEGER, opening_date DATE, active BOOLEAN);
        CREATE TABLE categories (id INTEGER PRIMARY KEY,
            name VARCHAR(100), tx_type VARCHAR(7), active BOOLEAN,
            parent_category_id INTEGER,
            expense_classification VARCHAR(30) DEFAULT 'UNCLASSIFIED');
        INSERT INTO accounts VALUES
            (1,'BCA','ASSET','SAVINGS',0,0,0,'2026-11-01',1),
            (2,'Car Debt','LIABILITY','LOAN',0,0,0,'2026-11-01',1),
            (3,'Calm Fund','ASSET','SAVINGS',0,0,0,'2026-11-01',1),
            (4,'Hamzah’s Saving','ASSET','SAVINGS',1,0,0,'2026-11-01',1);
        INSERT INTO categories VALUES
            (17,'Transport','EXPENSE',1,NULL,'UNCLASSIFIED'),
            (18,'Gasoline','EXPENSE',1,17,'UNCLASSIFIED'),
            (34,'Financial Allocation','EXPENSE',1,NULL,'UNCLASSIFIED'),
            (35,'Saving','EXPENSE',1,34,'UNCLASSIFIED'),
            (38,'Future/Sinking Fund','EXPENSE',1,NULL,'UNCLASSIFIED'),
            (39,'Annual Tax','EXPENSE',1,38,'UNCLASSIFIED');
        """
    )
    conn.commit()
    conn.close()

    # Subprocess: alembic env.py fileConfig would otherwise reset
    # logging for later tests in this process.
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    for args in (["stamp", "e6f7a8b9c0d1"],
                 ["upgrade", "f7a8b9c0d1e2"]):
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            env=env, capture_output=True, text=True, timeout=120,
        )
        assert result.returncode == 0, result.stderr

    conn = sqlite3.connect(db_path)
    rows = dict(conn.execute("SELECT name, tx_type FROM categories"))
    assert rows["Financial Allocation"] == "ALLOCATION"
    assert rows["Saving"] == "ALLOCATION"
    assert rows["Future/Sinking Fund"] == "ALLOCATION"
    assert rows["Annual Tax"] == "ALLOCATION"
    assert rows["Transport"] == "EXPENSE"
    assert rows["Gasoline"] == "EXPENSE"
    assert rows["Car Installment"] == "ALLOCATION"
    car_parent = conn.execute(
        "SELECT parent_category_id FROM categories "
        "WHERE name='Car Installment'").fetchone()[0]
    assert car_parent == 17
    links = set(conn.execute(
        "SELECT c.name, a.name FROM category_account_links l "
        "JOIN categories c ON c.id=l.category_id "
        "JOIN accounts a ON a.id=l.account_id"))
    assert links == {
        ("Financial Allocation", "Calm Fund"),
        ("Financial Allocation", "Hamzah’s Saving"),
        ("Car Installment", "Car Debt"),
    }
    conn.close()


def test_miniapp_allocation_category_link_and_ceiling(
    session_factory, ledger, monkeypatch
):
    import app.api.miniapp as miniapp

    monkeypatch.setattr(miniapp, "_authorize", lambda _data: None)
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)

    created = miniapp.miniapp_create_category(
        miniapp.MiniAppCategory(
            name="Financial Allocation", tx_type="ALLOCATION"),
        x_telegram_init_data="",
        session_factory=session_factory,
    )
    fin = created["id"]
    linked = miniapp.miniapp_link_category_account(
        fin,
        miniapp.MiniAppCategoryLink(account_id=ledger["reserved"]),
        x_telegram_init_data="",
        session_factory=session_factory,
    )
    assert linked["category_id"] == fin

    plan = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=fin, ceiling=2_000, allocations={},
            budget_period_id=ledger["period"]),
        x_telegram_init_data="",
        session_factory=session_factory,
    )
    assert plan["ceiling"] == 2_000

    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=1_500,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    parent = _parent(health, fin)
    assert (parent["ceiling"], parent["actual"]) == (2_000, 1_500)

    unlinked = miniapp.miniapp_unlink_category_account(
        fin, ledger["reserved"],
        x_telegram_init_data="",
        session_factory=session_factory,
    )
    assert unlinked["unlinked"] is True
