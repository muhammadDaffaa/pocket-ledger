"""ALLOCATION intent tags (15 Dec 2026 redesign): the tag chosen
on a transfer / liability payment fills the allocation budget
actual whatever the destination account is; untagged movements
fill nothing; account links are default suggestions only.
Allocation never counts as expense and net worth is unchanged by
the movement itself."""
from datetime import date

import pytest

from app.models.domain import AccountKind, CategoryType
from app.services.allocation import (
    link_category_account,
    unlink_category_account,
)
from app.services.catalog import list_accounts, list_transactions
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
    create_account,
    create_category,
)
from app.services.transactions import (
    BatchOperation,
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
    create_liability_disbursement,
    create_liability_repayment,
    create_transaction_batch,
    create_transfer,
    delete_transaction,
    update_liability_repayment_transaction,
    update_transfer_transaction,
)

TX_DATE = date(2026, 12, 10)  # inside ledger period 25 Nov-24 Dec 2026


@pytest.fixture
def alloc(session_factory, ledger):
    """Financial Allocation (suggestion: Test Reserve) + Transport
    with Car Installment allocation child (suggestion: Test Debt)."""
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


def _edit_token(session_factory, tx_id):
    rows = list_transactions(limit=500, session_factory=session_factory)
    return next(r["edit_token"] for r in rows if r["id"] == tx_id)


def test_allocation_hierarchy_rules(session_factory, ledger, alloc):
    with pytest.raises(SettingsValidationError):
        create_category(
            name="Bonus", tx_type=CategoryType.INCOME,
            parent_category_id=ledger["salary"],
            session_factory=session_factory,
        )
    # Expense subcategory under an Allocation root is invalid:
    # Financial Allocation is saving intent, never expense.
    with pytest.raises(SettingsValidationError):
        create_category(
            name="Fees", tx_type=CategoryType.EXPENSE,
            parent_category_id=alloc["fin"],
            session_factory=session_factory,
        )
    # Only allocation categories carry default suggestions.
    with pytest.raises(SettingsValidationError):
        link_category_account(ledger["food"], ledger["bank"],
                              session_factory=session_factory)


def test_tagged_transfer_fills_regardless_of_destination(
    session_factory, ledger, alloc
):
    update_parent_spending_plan(
        ledger["period"], alloc["fin"],
        parent_ceiling=2_000, child_amounts={alloc["saving"]: 0},
        session_factory=session_factory,
    )
    before = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    # Destination is Test Cash: NOT a suggestion account. The tag
    # alone fills Financial Allocation.
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"], amount=1_500,
        allocation_category_id=alloc["fin"],
        session_factory=session_factory,
    )
    # Untagged transfer into the suggestion account fills nothing.
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=700,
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
    assert fin["suggested_accounts"][0]["name"] == "Test Reserve"
    assert fin["linked_accounts"] == fin["suggested_accounts"]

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

    # Tagged withdrawal OUT of the suggestion account un-fills.
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["reserved"],
        destination_account_id=ledger["bank"], amount=500,
        allocation_category_id=alloc["fin"],
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["actual"] == 1_000


def test_subcategory_tag_rolls_up_to_parent(
    session_factory, ledger, alloc
):
    update_parent_spending_plan(
        ledger["period"], alloc["fin"],
        parent_ceiling=0, child_amounts={alloc["saving"]: 2_000},
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"], amount=800,
        allocation_category_id=alloc["saving"],
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    fin = _parent(health, alloc["fin"])
    assert fin["ceiling"] == 2_000  # auto = subcategory total
    assert fin["allocation_actual"] == 800
    child = next(c for c in fin["children"] if c["id"] == alloc["saving"])
    assert child["actual"] == 800
    assert child["allocated"] == 2_000


def test_car_installment_repayment_tag_fills_transport(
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
        allocation_category_id=alloc["car"],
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
    # Financial Allocation got nothing from the car payment.
    assert _parent(health, alloc["fin"])["allocation_actual"] == 0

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

    # Disbursement (new debt) can never carry a tag and an
    # untagged disbursement fills nothing.
    with pytest.raises(TransactionValidationError):
        create_liability_disbursement(
            tx_date=TX_DATE, liability_account_id=ledger["debt"],
            destination_asset_account_id=ledger["bank"], amount=400,
            allocation_category_id=alloc["car"],
            session_factory=session_factory,
        )
    create_liability_disbursement(
        tx_date=TX_DATE, liability_account_id=ledger["debt"],
        destination_asset_account_id=ledger["bank"], amount=400,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["transport"])["allocation_actual"] == 1_000


def test_retag_clear_and_delete_update_actuals(
    session_factory, ledger, alloc
):
    tx_id = create_liability_repayment(
        tx_date=TX_DATE, asset_account_id=ledger["bank"],
        liability_account_id=ledger["debt"], amount=900,
        allocation_category_id=alloc["fin"],
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["allocation_actual"] == 900
    assert _parent(health, alloc["transport"])["allocation_actual"] == 0

    # Retag the same payment to Car Installment: fills there, and
    # no longer under Financial Allocation.
    update_liability_repayment_transaction(
        transaction_id=tx_id, tx_date=TX_DATE,
        asset_account_id=ledger["bank"],
        liability_account_id=ledger["debt"], amount=900,
        allocation_category_id=alloc["car"],
        expected_edit_token=_edit_token(session_factory, tx_id),
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["allocation_actual"] == 0
    assert _parent(health, alloc["transport"])["allocation_actual"] == 900

    # Clearing the tag on edit fills nothing.
    update_liability_repayment_transaction(
        transaction_id=tx_id, tx_date=TX_DATE,
        asset_account_id=ledger["bank"],
        liability_account_id=ledger["debt"], amount=900,
        allocation_category_id=None,
        expected_edit_token=_edit_token(session_factory, tx_id),
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["transport"])["allocation_actual"] == 0

    # Deleting a tagged transfer removes its actual.
    transfer_id = create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"], amount=600,
        allocation_category_id=alloc["saving"],
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["allocation_actual"] == 600
    assert delete_transaction(transfer_id,
                              session_factory=session_factory)
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["allocation_actual"] == 0


def test_invalid_tags_rejected(session_factory, ledger, alloc):
    # Expense/income categories cannot be allocation tags.
    with pytest.raises(TransactionValidationError):
        create_transfer(
            tx_date=TX_DATE, source_account_id=ledger["bank"],
            destination_account_id=ledger["cash"], amount=100,
            allocation_category_id=ledger["food"],
            session_factory=session_factory,
        )
    with pytest.raises(TransactionValidationError):
        create_transfer(
            tx_date=TX_DATE, source_account_id=ledger["bank"],
            destination_account_id=ledger["cash"], amount=100,
            allocation_category_id=999_999,
            session_factory=session_factory,
        )
    # Batch expense cannot carry a tag.
    with pytest.raises(TransactionValidationError):
        create_transaction_batch(
            operations=[BatchOperation(
                operation_type="EXPENSE", tx_date=TX_DATE,
                budget_period_id=ledger["period"],
                items=[ItemInput(category_id=ledger["food"], amount=100)],
                payments=[PaymentInput(account_id=ledger["bank"],
                                       amount=100)],
                allocation_category_id=alloc["fin"],
            )],
            session_factory=session_factory,
        )
    # Allocation category cannot be an expense item.
    with pytest.raises(TransactionValidationError):
        create_expense(
            tx_date=TX_DATE, budget_period_id=ledger["period"],
            items=[ItemInput(category_id=alloc["fin"], amount=100)],
            payments=[PaymentInput(account_id=ledger["bank"], amount=100)],
            session_factory=session_factory,
        )


def test_suggestion_is_default_only_not_binding(
    session_factory, ledger, alloc
):
    accounts = {a["name"]: a for a in list_accounts(
        session_factory=session_factory)}
    assert accounts["Test Reserve"][
        "suggested_allocation_category_id"] == alloc["fin"]
    assert accounts["Test Debt"][
        "suggested_allocation_category_id"] == alloc["car"]
    assert accounts["Test Cash"][
        "suggested_allocation_category_id"] is None

    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=700,
        allocation_category_id=alloc["fin"],
        session_factory=session_factory,
    )
    # Removing the suggestion afterwards does not rewrite the
    # already-tagged actual.
    assert unlink_category_account(
        alloc["fin"], ledger["reserved"],
        session_factory=session_factory)
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, alloc["fin"])["actual"] == 700
    assert not unlink_category_account(
        alloc["fin"], ledger["reserved"],
        session_factory=session_factory)


def test_sample_walkthrough_numbers(session_factory, ledger, alloc):
    """Sample only (never entered into Production): monthly spare
    Rp3.210.000 car installment + Rp1.000.000 saving."""
    bank = create_account(
        name="Sample Bank", kind=AccountKind.ASSET, subtype="BANK",
        opening_balance=20_000_000, opening_date=date(2026, 11, 1),
        session_factory=session_factory)
    calm = create_account(
        name="Sample Calm Fund", kind=AccountKind.ASSET,
        subtype="SAVINGS", opening_balance=0,
        opening_date=date(2026, 11, 1),
        session_factory=session_factory)
    car_debt = create_account(
        name="Sample Car Debt", kind=AccountKind.LIABILITY,
        subtype="LOAN", opening_balance=100_000_000,
        opening_date=date(2026, 11, 1),
        session_factory=session_factory)
    link_category_account(alloc["fin"], calm,
                          session_factory=session_factory)
    link_category_account(alloc["car"], car_debt,
                          session_factory=session_factory)

    # Ceilings: Financial Allocation manual Rp1.000.000 (Saving sub
    # left 0); Transport Car Installment sub Rp3.210.000, Gasoline
    # sub 0 in the sample, so Transport ceiling auto-follows the
    # subcategory total = Rp3.210.000.
    update_parent_spending_plan(
        ledger["period"], alloc["fin"],
        parent_ceiling=1_000_000, child_amounts={alloc["saving"]: 0},
        session_factory=session_factory)
    update_parent_spending_plan(
        ledger["period"], alloc["transport"],
        parent_ceiling=0,
        child_amounts={alloc["gasoline"]: 0, alloc["car"]: 3_210_000},
        session_factory=session_factory)

    before = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    # Add Transaction > Repay: Sample Bank -> Sample Car Debt,
    # Allocation pre-selected Car Installment (suggestion), kept.
    create_liability_repayment(
        tx_date=TX_DATE, asset_account_id=bank,
        liability_account_id=car_debt, amount=3_210_000,
        allocation_category_id=alloc["car"],
        session_factory=session_factory)
    # Add Transaction > Transfer: Sample Bank -> Sample Calm Fund,
    # Allocation pre-selected Financial Allocation, kept.
    create_transfer(
        tx_date=TX_DATE, source_account_id=bank,
        destination_account_id=calm, amount=1_000_000,
        allocation_category_id=alloc["fin"],
        session_factory=session_factory)

    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    transport = _parent(health, alloc["transport"])
    assert transport["ceiling"] == 3_210_000
    assert transport["allocation_actual"] == 3_210_000
    assert transport["expense_actual"] == 0
    assert transport["actual"] == 3_210_000
    fin = _parent(health, alloc["fin"])
    assert fin["ceiling"] == 1_000_000
    assert fin["allocation_actual"] == 1_000_000
    assert fin["expense_actual"] == 0

    plan = get_spending_plan(ledger["period"],
                             session_factory=session_factory)
    assert plan["planned_allocation"] == 4_210_000
    assert plan["actual_allocation"] == 4_210_000
    assert plan["planned_spending"] == 0
    assert plan["actual_spending"] == 0

    kpis = get_kpis(as_of=TX_DATE, session_factory=session_factory)
    assert kpis.expense == 0
    assert kpis.income == 0
    after = get_financial_position(
        as_of=TX_DATE, session_factory=session_factory)
    assert after["tracked_net_worth"] == before["tracked_net_worth"]


def test_migration_converts_and_links_by_name(tmp_path):
    """Run the alembic migrations against a prod-shaped sqlite DB,
    through the intent-tag revision: links become suggestions and
    existing movements stay untagged (no invented backfill)."""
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
        CREATE TABLE transactions (id INTEGER PRIMARY KEY,
            tx_type VARCHAR(20), tx_date DATE, counterparty VARCHAR(150),
            description VARCHAR(500), budget_period_id INTEGER);
        CREATE TABLE account_movements (id INTEGER PRIMARY KEY,
            transaction_id INTEGER NOT NULL REFERENCES transactions(id),
            account_id INTEGER, role VARCHAR(20), balance_delta INTEGER);
        CREATE TABLE savings_goals (id INTEGER PRIMARY KEY,
            name VARCHAR(100) NOT NULL, account_id INTEGER,
            target_amount INTEGER NOT NULL, target_date DATE,
            active BOOLEAN NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL);
        CREATE TABLE savings_goal_allocations (
            savings_goal_id INTEGER NOT NULL, budget_period_id INTEGER NOT NULL,
            planned_amount INTEGER NOT NULL,
            PRIMARY KEY (savings_goal_id, budget_period_id));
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
        INSERT INTO transactions VALUES
            (1,'TRANSFER','2026-12-01',NULL,'old saving transfer',NULL);
        INSERT INTO account_movements VALUES (1,1,1,'SOURCE',-1000);
        """
    )
    conn.commit()
    conn.close()

    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    for args in (["stamp", "e6f7a8b9c0d1"],
                 ["upgrade", "head"]):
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
    # Intent-tag columns exist; the pre-existing movement was NOT
    # backfilled with an invented tag.
    tag = conn.execute(
        "SELECT allocation_category_id, allocation_amount "
        "FROM transactions WHERE id=1").fetchone()
    assert tag == (None, None)
    conn.close()


def test_miniapp_allocation_suggestion_and_tagged_transfer(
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

    # Untagged transfer to the suggestion account fills nothing;
    # the same transfer tagged fills the ceiling.
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"], amount=1_500,
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, fin)["actual"] == 0
    create_transfer(
        tx_date=TX_DATE, source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"], amount=1_500,
        allocation_category_id=fin,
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
    health = get_budget_health(ledger["period"],
                               session_factory=session_factory)
    assert _parent(health, fin)["actual"] == 1_500
