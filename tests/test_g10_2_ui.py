from datetime import date

import pytest
from sqlalchemy import func, select
from fastapi.testclient import TestClient

from app.api.dependencies import get_session_factory
from app.db import Base
import app.web as web_module
import app.services.planning as planning_module
from app.main import app
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetCategoryLimit,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
    SavingsGoal,
    SavingsGoalAccount,
    SavingsGoalAllocation,
    Transaction,
    TransactionItem,
)
from app.services.budgets import ensure_budget_period
from app.services.kpis import get_kpis
from app.services.planning import (
    create_savings_goal,
    get_planning_summary,
    get_spending_plan,
    list_savings_goals,
    set_savings_goal_allocation,
    update_spending_plan,
)
from app.services.settings import update_account_settings
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_expense,
    create_income,
    create_transfer,
)


@pytest.fixture
def planning_client(session_factory):
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.pop(get_session_factory, None)


def test_get_routes_are_read_only_and_period_creation_is_explicit(
    planning_client, session_factory
):
    with session_factory.begin() as db:
        db.add(BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25))
        reserve = Account(
            name="Read Safety Reserve",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_date=date.today(),
        )
        category = Category(name="Read Safety Food", tx_type=CategoryType.EXPENSE)
        db.add_all([reserve, category])
        db.flush()
        reserve_id = reserve.id
        category_id = category.id

    def database_snapshot():
        with session_factory() as db:
            snapshot = {}
            for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
                primary_key = list(table.primary_key.columns)
                statement = select(table)
                if primary_key:
                    statement = statement.order_by(*primary_key)
                snapshot[table.name] = [tuple(row) for row in db.execute(statement).all()]
            return snapshot

    before = database_snapshot()
    routes = (
        "/health",
        "/",
        "/settings",
        "/transactions/new",
        "/transactions/cycle-context?tx_date=2026-11-17",
        "/transactions",
        "/budgeting",
        "/budgeting?edit_period=9999",
    )
    for path in routes:
        for _ in range(10):
            response = planning_client.get(path)
            assert response.status_code == 200, path
            if path == "/budgeting":
                assert "no current budget cycle" in response.text.lower()
                assert "Create Current Cycle" in response.text
            if path == "/transactions/new":
                assert "Create Current Budget Period" in response.text
        assert database_snapshot() == before, f"GET {path} mutated the database"

    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 0

    first_create = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert first_create.status_code == 303
    with session_factory() as db:
        periods = db.scalars(select(BudgetPeriod).order_by(BudgetPeriod.id)).all()
        assert len(periods) == 1
        period_id = periods[0].id
        expected_start = periods[0].start_date
        expected_end = periods[0].end_date

    second_create = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert second_create.status_code == 303
    with session_factory() as db:
        periods = db.scalars(select(BudgetPeriod).order_by(BudgetPeriod.id)).all()
        assert [(p.id, p.start_date, p.end_date) for p in periods] == [
            (period_id, expected_start, expected_end)
        ]

    for amount in (100_000, 120_000):
        saved = planning_client.post(
            f"/budgeting/periods/{period_id}/spending-plan",
            data={"category_id": str(category_id), "category_amount": str(amount)},
            follow_redirects=False,
        )
        assert saved.status_code == 303
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == period_id,
                BudgetCategoryLimit.category_id == category_id,
            )
        ) == 1
        assert db.get(BudgetCategoryLimit, (period_id, category_id)).amount_limit == 120_000

    goal_created = planning_client.post(
        "/budgeting/goals",
        data={"name": "Read Safety Goal", "account_id": str(reserve_id), "target_amount": "500000"},
        follow_redirects=False,
    )
    assert goal_created.status_code == 303
    with session_factory() as db:
        goal_id = db.scalar(select(SavingsGoal.id).where(SavingsGoal.name == "Read Safety Goal"))
    for amount in (200_000, 250_000):
        saved = planning_client.post(
            f"/budgeting/goals/{goal_id}/allocation",
            data={"budget_period_id": str(period_id), "planned_amount": str(amount)},
            follow_redirects=False,
        )
        assert saved.status_code == 303
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.savings_goal_id == goal_id,
                SavingsGoalAllocation.budget_period_id == period_id,
            )
        ) == 1
        assert db.get(SavingsGoalAllocation, (goal_id, period_id)).planned_amount == 250_000


def test_first_time_budget_setup_is_read_only_idempotent_and_plannable(
    planning_client, session_factory, monkeypatch
):
    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 17)

    monkeypatch.setattr(web_module, "date", FrozenDate)
    with session_factory.begin() as db:
        food = Category(name="Food", tx_type=CategoryType.EXPENSE)
        baby_needs = Category(name="Baby Needs", tx_type=CategoryType.EXPENSE)
        tabungan = Account(
            name="Tabungan Anak",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            opening_date=date(2026, 11, 17),
        )
        emergency = Account(
            name="Dana Darurat",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            opening_date=date(2026, 11, 17),
        )
        db.add_all([food, baby_needs, tabungan, emergency])
        db.flush()
        food_id, baby_needs_id = food.id, baby_needs.id
        tabungan_id, emergency_id = tabungan.id, emergency.id

    def database_snapshot():
        with session_factory() as db:
            snapshot = {}
            for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
                snapshot[table.name] = [tuple(row) for row in db.execute(select(table)).all()]
            return snapshot

    before_gets = database_snapshot()
    for _ in range(10):
        page = planning_client.get("/budgeting")
        assert page.status_code == 200
        assert "Budget Cycle Settings" in page.text
        assert "Calendar Month" in page.text and "Payday" in page.text
        assert "Payday Anchor" in page.text
        assert "Save Configuration" in page.text
    assert database_snapshot() == before_gets

    configuration_data = {"cycle_type": "PAYDAY", "payday_anchor": "25"}
    for _ in range(2):
        saved = planning_client.post(
            "/budgeting/config", data=configuration_data, follow_redirects=False
        )
        assert saved.status_code == 303
    with session_factory() as db:
        config = db.get(BudgetConfig, 1)
        assert (config.cycle_type, config.payday_anchor) == (BudgetCycleType.PAYDAY, 25)
        assert db.scalar(select(func.count()).select_from(BudgetConfig)) == 1
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 0

    after_config = database_snapshot()
    for _ in range(10):
        page = planning_client.get("/budgeting")
        assert page.status_code == 200
        assert "Calculated Current Cycle: 25 Nov 2026 – 24 Dec 2026" in page.text
        assert "Create Current Cycle" in page.text
    assert database_snapshot() == after_config

    for _ in range(2):
        created = planning_client.post(
            "/budgeting/periods/current", follow_redirects=False
        )
        assert created.status_code == 303
    with session_factory() as db:
        periods = db.scalars(select(BudgetPeriod)).all()
        assert len(periods) == 1
        period_id = periods[0].id
        assert (periods[0].start_date, periods[0].end_date) == (
            date(2026, 11, 25),
            date(2026, 12, 24),
        )

    ready_page = planning_client.get("/budgeting")
    assert ready_page.status_code == 200
    assert 'class="goal-create-disclosure"' in ready_page.text
    assert "Add Savings Goal" in ready_page.text
    assert 'id="goal-create-form"' in ready_page.text
    assert 'name="planned_amount"' not in ready_page.text

    for name, account_id in (("Tabungan Anak", tabungan_id), ("Dana Darurat", emergency_id)):
        created_goal = planning_client.post(
            "/budgeting/goals",
            data={"name": name, "account_id": str(account_id), "target_amount": "1000000"},
            follow_redirects=False,
        )
        assert created_goal.status_code == 303
    with session_factory() as db:
        goals = {goal.name: goal.id for goal in db.scalars(select(SavingsGoal)).all()}
        assert set(goals) == {"Tabungan Anak", "Dana Darurat"}
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0

    saved_spending = planning_client.post(
        f"/budgeting/periods/{period_id}/spending-plan",
        data={
            "category_id": [str(food_id), str(baby_needs_id)],
            "category_amount": ["500000", "100000"],
        },
        follow_redirects=False,
    )
    assert saved_spending.status_code == 303
    for name, amount in (("Tabungan Anak", "500000"), ("Dana Darurat", "300000")):
        saved_goal_plan = planning_client.post(
            f"/budgeting/goals/{goals[name]}/allocation",
            data={"budget_period_id": str(period_id), "planned_amount": amount},
            follow_redirects=False,
        )
        assert saved_goal_plan.status_code == 303

    planned_page = planning_client.get("/budgeting")
    assert "Rp 600.000" in planned_page.text
    assert "Rp 800.000" in planned_page.text
    assert "Rp 1.400.000" in planned_page.text
    assert "total_planned" not in BudgetPeriod.__table__.columns


def test_transaction_cycle_context_is_date_derived_and_read_only(
    planning_client, session_factory, ledger
):
    goal_id = create_savings_goal(
        name="Cycle Context Goal",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )

    expected_labels = {
        "2026-11-17": "25 Oct – 24 Nov 2026",
        "2026-11-25": "25 Nov – 24 Dec 2026",
        "2026-12-24": "25 Nov – 24 Dec 2026",
        "2026-12-25": "25 Dec – 24 Jan 2027",
    }
    before = None
    with session_factory() as db:
        before = {
            "periods": db.scalar(select(func.count()).select_from(BudgetPeriod)),
            "transactions": db.scalar(select(func.count()).select_from(Transaction)),
            "items": db.scalar(select(func.count()).select_from(TransactionItem)),
            "movements": db.scalar(select(func.count()).select_from(AccountMovement)),
        }

    for actual_date, expected_label in expected_labels.items():
        response = planning_client.get(
            "/transactions/cycle-context",
            params={"tx_date": actual_date, "planned_period_id": str(ledger["period"])},
        )
        assert response.status_code == 200
        assert response.json()["cycle_label"] == expected_label

    outside = planning_client.get(
        "/transactions/cycle-context",
        params={
            "tx_date": "2026-11-17",
            "planned_period_id": str(ledger["period"]),
            "destination_account_id": str(ledger["reserved"]),
        },
    ).json()
    assert outside["goal_name"] == "Cycle Context Goal"
    assert outside["warning"] == (
        "This Transfer will not count toward the Savings Plan for 25 Nov – 24 Dec 2026 "
        "because its Actual Date is outside that cycle."
    )

    inside = planning_client.get(
        "/transactions/cycle-context",
        params={
            "tx_date": "2026-12-24",
            "planned_period_id": str(ledger["period"]),
            "destination_account_id": str(ledger["reserved"]),
        },
    ).json()
    assert inside["goal_name"] == "Cycle Context Goal"
    assert inside["warning"] is None
    with session_factory() as db:
        after = {
            "periods": db.scalar(select(func.count()).select_from(BudgetPeriod)),
            "transactions": db.scalar(select(func.count()).select_from(Transaction)),
            "items": db.scalar(select(func.count()).select_from(TransactionItem)),
            "movements": db.scalar(select(func.count()).select_from(AccountMovement)),
        }
        assert db.get(SavingsGoal, goal_id) is not None
    assert after == before


def test_fat04_cycle_context_and_explicit_budget_assignment_semantics(
    planning_client, session_factory, ledger
):
    with session_factory.begin() as db:
        cycle_a = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 10, 25),
            end_date=date(2026, 11, 24),
            overall_limit=0,
        )
        cycle_c = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=0,
        )
        db.add_all([cycle_a, cycle_c])
        db.flush()
        cycle_a_id, cycle_c_id = cycle_a.id, cycle_c.id
    cycle_b_id = ledger["period"]
    goal_id = create_savings_goal(
        name="Cycle Boundary Savings Goal",
        account_id=ledger["reserved"],
        target_amount=5_000_000,
        target_date=None,
        session_factory=session_factory,
    )

    def database_snapshot():
        with session_factory() as db:
            snapshot = {}
            for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
                primary_key = list(table.primary_key.columns)
                statement = select(table)
                if primary_key:
                    statement = statement.order_by(*primary_key)
                snapshot[table.name] = [tuple(row) for row in db.execute(statement).all()]
            return snapshot

    before_gets = database_snapshot()
    expected_contexts = {
        "2026-11-17": (cycle_a_id, "25 Oct – 24 Nov 2026"),
        "2026-11-24": (cycle_a_id, "25 Oct – 24 Nov 2026"),
        "2026-11-25": (cycle_b_id, "25 Nov – 24 Dec 2026"),
        "2026-12-24": (cycle_b_id, "25 Nov – 24 Dec 2026"),
        "2026-12-25": (cycle_c_id, "25 Dec – 24 Jan 2027"),
    }
    for actual_date, (period_id, label) in expected_contexts.items():
        context = planning_client.get(
            "/transactions/cycle-context",
            params={"tx_date": actual_date, "planned_period_id": str(cycle_b_id)},
        )
        assert context.status_code == 200
        assert context.json()["cycle_label"] == label

    outside_goal_transfer = planning_client.get(
        "/transactions/cycle-context",
        params={
            "tx_date": "2026-11-17",
            "planned_period_id": str(cycle_b_id),
            "destination_account_id": str(ledger["reserved"]),
        },
    )
    assert outside_goal_transfer.json()["goal_name"] == "Cycle Boundary Savings Goal"
    assert "will not count toward the Savings Plan" in outside_goal_transfer.json()["warning"]
    inside_goal_transfer = planning_client.get(
        "/transactions/cycle-context",
        params={
            "tx_date": "2026-11-25",
            "planned_period_id": str(cycle_b_id),
            "destination_account_id": str(ledger["reserved"]),
        },
    )
    assert inside_goal_transfer.json()["warning"] is None
    form = planning_client.get("/transactions/new")
    assert "25 Oct 2026 – 24 Nov 2026" in form.text
    assert "AUTO · context only" in form.text
    assert database_snapshot() == before_gets

    expense = planning_client.post(
        "/transactions",
        data={
            "tx_type": "EXPENSE",
            "tx_date": "2026-11-17",
            "budget_period_id": str(cycle_b_id),
            "item_category_id": str(ledger["food"]),
            "item_amount": "1000",
            "payment_account_id": str(ledger["bank"]),
            "payment_amount": "1000",
        },
        follow_redirects=False,
    )
    assert expense.status_code == 303
    income = planning_client.post(
        "/transactions",
        data={
            "tx_type": "INCOME",
            "tx_date": "2026-11-17",
            "destination_account_id": str(ledger["bank"]),
            "source": "Cycle Context Test",
            "item_category_id": str(ledger["salary"]),
            "item_amount": "2000",
        },
        follow_redirects=False,
    )
    assert income.status_code == 303
    transfer = planning_client.post(
        "/transactions",
        data={
            "tx_type": "TRANSFER",
            "tx_date": "2026-11-25",
            "source_account_id": str(ledger["bank"]),
            "destination_account_id": str(ledger["reserved"]),
            "transfer_amount": "500000",
        },
        follow_redirects=False,
    )
    assert transfer.status_code == 303

    with session_factory() as db:
        expenses = db.scalars(
            select(Transaction).where(Transaction.tx_type == "EXPENSE")
        ).all()
        income_transfers = db.scalars(
            select(Transaction).where(Transaction.tx_type.in_(("INCOME", "TRANSFER")))
        ).all()
        assert len(expenses) == 1 and expenses[0].budget_period_id == cycle_b_id
        assert len(income_transfers) == 2
        assert all(tx.budget_period_id is None for tx in income_transfers)

    goal = next(
        row
        for row in list_savings_goals(cycle_b_id, session_factory=session_factory)
        if row["id"] == goal_id
    )
    assert goal["actual_this_cycle"] == 500_000
    assert database_snapshot()["budget_periods"] == before_gets["budget_periods"]


def test_section_level_plan_batches_parse_idr_atomically_and_preserve_financial_state(
    planning_client, ledger, session_factory
):
    goal_ids = []
    for name, account_id in (("Batch Tabungan", ledger["bank"]), ("Batch Dana", ledger["cash"])):
        goal_ids.append(
            create_savings_goal(
                name=name,
                account_id=account_id,
                target_amount=1_000_000,
                target_date=None,
                session_factory=session_factory,
            )
        )
    before_kpis = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 17),
        session_factory=session_factory,
    )

    spending_page = planning_client.get(
        "/budgeting", params={"edit_period": ledger["period"], "edit_section": "spending"}
    )
    assert spending_page.status_code == 200
    assert spending_page.text.count(
        f'action="/budgeting/periods/{ledger["period"]}/spending-plan"'
    ) == 1
    assert spending_page.text.count("Save Spending Plan") == 1
    spending_form_start = spending_page.text.index('<form id="spending-plan-form"')
    spending_form_end = spending_page.text.index("</form>", spending_form_start)
    spending_save_button = spending_page.text.index(">Save Spending Plan</button>")
    assert spending_form_start < spending_save_button < spending_form_end
    assert 'name="planned_amount"' not in spending_page.text
    saved_spending = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["500.000", "Rp 100.000"],
        },
        follow_redirects=False,
    )
    assert saved_spending.status_code == 303
    assert saved_spending.headers["location"] == f"/budgeting?view_period_id={ledger['period']}"

    savings_page = planning_client.get(
        "/budgeting", params={"edit_period": ledger["period"], "edit_section": "savings"}
    )
    assert savings_page.status_code == 200
    assert savings_page.text.count(
        f'action="/budgeting/periods/{ledger["period"]}/savings-plan"'
    ) == 1
    assert savings_page.text.count("Save Savings Plan") == 1
    assert 'name="category_amount"' not in savings_page.text
    assert f'href="/budgeting?view_period_id={ledger["period"]}"' in savings_page.text
    before_cancel = _planning_database_snapshot(session_factory)
    canceled = planning_client.get(
        "/budgeting", params={"view_period_id": ledger["period"]}
    )
    assert canceled.status_code == 200
    assert _planning_database_snapshot(session_factory) == before_cancel
    saved_savings = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/savings-plan",
        data={
            "goal_id": [str(goal_ids[0]), str(goal_ids[1])],
            "planned_amount": ["Rp500.000", "300000"],
        },
        follow_redirects=False,
    )
    assert saved_savings.status_code == 303
    assert saved_savings.headers["location"] == f"/budgeting?view_period_id={ledger['period']}"

    def allocation_snapshot():
        with session_factory() as db:
            limits = db.scalars(
                select(BudgetCategoryLimit).where(
                    BudgetCategoryLimit.budget_period_id == ledger["period"]
                )
            ).all()
            savings = db.scalars(
                select(SavingsGoalAllocation).where(
                    SavingsGoalAllocation.budget_period_id == ledger["period"]
                )
            ).all()
            return (
                {row.category_id: row.amount_limit for row in limits},
                {row.savings_goal_id: row.planned_amount for row in savings},
            )

    persisted_before_invalid = allocation_snapshot()
    invalid_savings = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/savings-plan",
        data={
            "goal_id": [str(goal_ids[0]), str(goal_ids[1])],
            "planned_amount": ["600000", "50.00"],
        },
    )
    assert invalid_savings.status_code == 422
    invalid_spending = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["400000", "50.00"],
        },
    )
    assert invalid_spending.status_code == 422
    assert allocation_snapshot() == persisted_before_invalid

    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    summary = get_planning_summary(
        ledger["period"], spending_plan=plan, session_factory=session_factory
    )
    assert summary["planned_spending"] == 600_000
    assert summary["planned_saving"] == 800_000
    assert summary["total_planned"] == 1_400_000
    after_kpis = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    assert after_kpis == before_kpis
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == ledger["period"]
            )
        ) == 2
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == ledger["period"]
            )
        ) == 2
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0

    before_cancel = _planning_database_snapshot(session_factory)
    view = planning_client.get("/budgeting", params={"view_period_id": ledger["period"]})
    assert view.status_code == 200
    assert 'name="category_amount"' not in view.text
    assert 'name="planned_amount"' not in view.text
    assert _planning_database_snapshot(session_factory) == before_cancel


def _planning_database_snapshot(session_factory):
    with session_factory() as db:
        snapshot = {}
        for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
            primary_key = list(table.primary_key.columns)
            statement = select(table)
            if primary_key:
                statement = statement.order_by(*primary_key)
            snapshot[table.name] = [tuple(row) for row in db.execute(statement).all()]
        return snapshot


def test_settings_creates_and_conditionally_deletes_account(planning_client, ledger, session_factory):
    settings_page = planning_client.get("/settings")
    assert settings_page.status_code == 200
    assert "Add account" in settings_page.text
    assert "Opening / Outstanding Balance" in settings_page.text
    assert "Add category" in settings_page.text
    created = planning_client.post(
        "/settings/accounts",
        data={
            "name": "Dana Darurat",
            "kind": "ASSET",
            "subtype": "SAVINGS_FUND",
            "opening_balance": "250000",
            "opening_date": "2026-11-01",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        account = db.scalar(select(Account).where(Account.name == "Dana Darurat"))
        assert account is not None
        assert (account.kind.value, account.is_reserved, account.opening_balance, account.active) == (
            "ASSET",
            False,
            250_000,
            True,
        )
        account_id = account.id

    deleted = planning_client.post(
        f"/settings/accounts/{account_id}/delete", follow_redirects=False
    )
    assert deleted.status_code == 303

    create_transfer(
        tx_date=date(2026, 11, 26),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=100,
        session_factory=session_factory,
    )
    referenced = planning_client.post(
        f"/settings/accounts/{ledger['bank']}/delete", follow_redirects=False
    )
    assert referenced.status_code == 422
    assert "cannot be deleted" in referenced.text


def test_settings_batch_routes_are_atomic(planning_client, session_factory):
    invalid_accounts = planning_client.post(
        "/settings/accounts/batch",
        data={
            "name": ["Would Be Added", "Invalid"],
            "kind": ["ASSET", "ASSET"],
            "subtype": ["BANK", "CASH"],
            "opening_balance": ["1000", "-1"],
            "opening_date": ["2026-11-17", "2026-11-17"],
        },
    )
    assert invalid_accounts.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 0

    saved_accounts = planning_client.post(
        "/settings/accounts/batch",
        data={
            "name": ["Bank", "Cash", "Credit Card", "Personal Debt", "Tabungan Anak", "Dana Darurat"],
            "kind": ["ASSET", "ASSET", "LIABILITY", "LIABILITY", "ASSET", "ASSET"],
            "subtype": ["BANK", "CASH", "CREDIT_CARD", "PERSONAL_DEBT", "SAVINGS_FUND", "SAVINGS_FUND"],
            "opening_balance": ["10000000", "500000", "0", "500000", "0", "0"],
            "opening_date": ["2026-11-17"] * 6,
        },
        follow_redirects=False,
    )
    assert saved_accounts.status_code == 303
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 6
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0

    duplicate_accounts = planning_client.post(
        "/settings/accounts/batch",
        data={
            "name": ["New Account", "Bank"],
            "kind": ["ASSET", "ASSET"],
            "subtype": ["CASH", "BANK"],
            "opening_balance": ["0", "0"],
            "opening_date": ["2026-11-17", "2026-11-17"],
        },
    )
    assert duplicate_accounts.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 6

    invalid_categories = planning_client.post(
        "/settings/categories/batch",
        data={"name": ["Would Be Added", " "], "tx_type": ["EXPENSE", "INCOME"]},
    )
    assert invalid_categories.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Category)) == 0

    saved_categories = planning_client.post(
        "/settings/categories/batch",
        data={
            "name": ["Salary", "Food", "Baby Needs"],
            "tx_type": ["INCOME", "EXPENSE", "EXPENSE"],
        },
        follow_redirects=False,
    )
    assert saved_categories.status_code == 303
    duplicate_categories = planning_client.post(
        "/settings/categories/batch",
        data={
            "name": ["Would Be Added", "Food"],
            "tx_type": ["EXPENSE", "EXPENSE"],
        },
    )
    assert duplicate_categories.status_code == 422
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Category)) == 3


def test_settings_current_balance_is_derived_and_opening_fields_lock_after_movement(
    planning_client, ledger, session_factory
):
    page = planning_client.get("/settings")
    assert page.status_code == 200
    assert "Current Balance" in page.text
    assert "Rp 10.000" in page.text
    assert f'action="/settings/accounts/{ledger["bank"]}/opening"' in page.text

    updated = planning_client.post(
        f"/settings/accounts/{ledger['bank']}/opening",
        data={"opening_balance": "12000", "opening_date": "2026-11-02"},
        follow_redirects=False,
    )
    assert updated.status_code == 303
    blank_balance = planning_client.post(
        f"/settings/accounts/{ledger['bank']}/opening",
        data={"opening_balance": "", "opening_date": "2026-11-02"},
    )
    assert blank_balance.status_code == 422
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert (bank.opening_balance, bank.opening_date) == (12_000, date(2026, 11, 2))

    create_transfer(
        tx_date=date(2026, 11, 17),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=100,
        session_factory=session_factory,
    )
    locked_page = planning_client.get("/settings")
    assert "Opening Balance and Date are locked" in locked_page.text
    assert f'action="/settings/accounts/{ledger["bank"]}/opening"' not in locked_page.text
    rejected = planning_client.post(
        f"/settings/accounts/{ledger['bank']}/opening",
        data={"opening_balance": "13000", "opening_date": "2026-11-03"},
    )
    assert rejected.status_code == 422
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert (bank.opening_balance, bank.opening_date) == (12_000, date(2026, 11, 2))


def test_settings_auto_save_and_goal_link_preserve_savings_classification(
    planning_client, ledger, session_factory
):
    settings = planning_client.get("/settings")
    assert settings.status_code == 200
    assert 'name="is_reserved"' not in settings.text
    assert 'data-auto-submit' in settings.text
    assert "Save Test Bank settings" not in settings.text
    assert 'aria-label="Delete Test Bank"' in settings.text
    assert "Reserved assets remain" not in settings.text

    current_period = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert current_period.status_code == 303
    before = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    with session_factory() as db:
        movements_before = db.scalar(select(func.count()).select_from(AccountMovement))
        transactions_before = db.scalar(select(func.count()).select_from(Transaction))

    created_goal = planning_client.post(
        "/budgeting/goals",
        data={
            "name": "Bank Savings Goal",
            "account_id": str(ledger["bank"]),
            "target_amount": "50000",
            "target_date": "",
        },
        follow_redirects=False,
    )
    assert created_goal.status_code == 303
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert bank.is_reserved is True
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == movements_before
        assert db.scalar(select(func.count()).select_from(Transaction)) == transactions_before
        goal_id = db.scalar(select(SavingsGoal.id).where(SavingsGoal.name == "Bank Savings Goal"))

    after_link = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    assert after_link.net_worth == before.net_worth
    assert after_link.available_money == before.available_money - 10_000

    deactivated = planning_client.post(
        f"/budgeting/goals/{goal_id}/active",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert deactivated.status_code == 303
    with session_factory() as db:
        assert db.get(Account, ledger["bank"]).is_reserved is True
    after_deactivate = get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    )
    assert after_deactivate.net_worth == after_link.net_worth
    assert after_deactivate.available_money == after_link.available_money

    linked_delete = planning_client.post(
        f"/settings/accounts/{ledger['bank']}/delete", follow_redirects=False
    )
    assert linked_delete.status_code == 422
    assert "cannot be deleted" in linked_delete.text

    toggled = planning_client.post(
        f"/settings/accounts/{ledger['bank']}",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert toggled.status_code == 303
    with session_factory() as db:
        bank = db.get(Account, ledger["bank"])
        assert bank.active is False
        assert bank.is_reserved is True


def test_settings_category_conditional_delete(planning_client, ledger, session_factory):
    unused = planning_client.post(
        "/settings/categories",
        data={"name": "Temporary", "tx_type": "EXPENSE"},
        follow_redirects=False,
    )
    assert unused.status_code == 303
    with session_factory() as db:
        category_id = db.scalar(select(Category.id).where(Category.name == "Temporary"))
    assert planning_client.post(
        f"/settings/categories/{category_id}/delete", follow_redirects=False
    ).status_code == 303

    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    rejected = planning_client.post(
        f"/settings/categories/{ledger['food']}/delete", follow_redirects=False
    )
    assert rejected.status_code == 422
    assert "deactivate it instead" in rejected.text


def test_spending_plan_batch_form_derives_planned_spending(planning_client, ledger, session_factory):
    saved = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["1200", "300"],
        },
        follow_redirects=False,
    )
    assert saved.status_code == 303
    page = planning_client.get("/budgeting")
    assert page.status_code == 200
    assert "Planned Spending" in page.text
    assert "Rp 1.500" in page.text
    assert "name=\"overall_budget\"" not in page.text
    assert "Planned Saving" in page.text and "Total Planned" in page.text
    edit_page = planning_client.get(
        "/budgeting", params={"edit_period": ledger["period"]}
    )
    assert 'id="category-amount-' in edit_page.text
    assert 'data-idr-visible type="text"' in edit_page.text
    assert 'name="category_amount" data-idr-value' in edit_page.text
    assert 'value="1200"' in edit_page.text


def test_over_plan_amounts_are_explicit_in_spending_and_savings_ui(
    planning_client, ledger, session_factory, monkeypatch
):
    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 17)

    monkeypatch.setattr(web_module, "date", FrozenDate)
    monkeypatch.setattr(planning_module, "date", FrozenDate)
    current_period_id = ensure_budget_period(
        reference_date=date(2026, 11, 17), session_factory=session_factory
    )
    create_expense(
        tx_date=date(2026, 11, 15),
        budget_period_id=current_period_id,
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    saved_plan = planning_client.post(
        f"/budgeting/periods/{current_period_id}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["50", "0"],
        },
        follow_redirects=False,
    )
    assert saved_plan.status_code == 303
    goal = planning_client.post(
        "/budgeting/goals",
        data={
            "name": "Over-plan goal",
            "account_id": str(ledger["reserved"]),
            "target_amount": "1000",
            "target_date": "",
        },
        follow_redirects=False,
    )
    assert goal.status_code == 303
    with session_factory() as db:
        goal_id = db.scalar(select(SavingsGoal.id).where(SavingsGoal.name == "Over-plan goal"))
    set_plan = planning_client.post(
        f"/budgeting/goals/{goal_id}/allocation",
        data={"budget_period_id": str(current_period_id), "planned_amount": "100"},
        follow_redirects=False,
    )
    assert set_plan.status_code == 303
    create_transfer(
        tx_date=date(2026, 11, 16),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=150,
        session_factory=session_factory,
    )

    page = planning_client.get("/budgeting")
    assert page.status_code == 200
    normalized = " ".join(page.text.split())
    assert normalized.count("Over plan by Rp 50") >= 2


def test_budget_period_edit_mode_updates_plans_and_keeps_history_read_only(
    planning_client, ledger, session_factory
):
    current_period_id = ensure_budget_period(
        reference_date=date.today(), session_factory=session_factory
    )
    goal = planning_client.post(
        "/budgeting/goals",
        data={
            "name": "Edit flow goal",
            "account_id": str(ledger["reserved"]),
            "target_amount": "5000",
            "target_date": "",
        },
        follow_redirects=False,
    )
    assert goal.status_code == 303
    with session_factory() as db:
        goal_id = db.scalar(select(SavingsGoal.id).where(SavingsGoal.name == "Edit flow goal"))

    read_only = planning_client.get("/budgeting")
    assert f'href="/budgeting?edit_period={current_period_id}&edit_section=spending"' in read_only.text
    assert 'name="category_amount"' not in read_only.text
    assert 'name="planned_amount"' not in read_only.text
    assert "Save Spending Plan" not in read_only.text
    assert 'name="goal_id"' not in read_only.text

    edit_page = planning_client.get(
        "/budgeting", params={"edit_period": current_period_id, "edit_section": "spending"}
    )
    assert edit_page.status_code == 200
    assert 'name="category_amount"' in edit_page.text
    assert 'name="planned_amount"' not in edit_page.text
    assert edit_page.text.count("Save Spending Plan") == 1

    expense_edit = planning_client.post(
        f"/budgeting/periods/{current_period_id}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["600", "200"],
        },
        follow_redirects=False,
    )
    assert expense_edit.status_code == 303
    assert expense_edit.headers["location"] == f"/budgeting?view_period_id={current_period_id}"
    assert 'name="category_amount"' not in planning_client.get(
        "/budgeting", params={"view_period_id": current_period_id}
    ).text

    savings_page = planning_client.get(
        "/budgeting", params={"edit_period": current_period_id, "edit_section": "savings"}
    )
    assert savings_page.status_code == 200
    assert 'name="goal_id"' in savings_page.text
    assert 'name="planned_amount"' in savings_page.text
    assert savings_page.text.count("Save Savings Plan") == 1
    assert 'name="category_amount"' not in savings_page.text

    savings_edit = planning_client.post(
        f"/budgeting/periods/{current_period_id}/savings-plan",
        data={"goal_id": str(goal_id), "planned_amount": "400"},
        follow_redirects=False,
    )
    assert savings_edit.status_code == 303
    assert savings_edit.headers["location"] == f"/budgeting?view_period_id={current_period_id}"
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.savings_goal_id == goal_id,
                SavingsGoalAllocation.budget_period_id == current_period_id,
            )
        ) == 1
        assert db.get(SavingsGoalAllocation, (goal_id, current_period_id)).planned_amount == 400
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_add_next_cycle_copy_previous_and_start_empty(planning_client, ledger, session_factory):
    previous_id = ledger["period"]
    update_spending_plan(
        previous_id,
        category_amounts={ledger["food"]: 500, ledger["household"]: 100},
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Cycle copy goal",
        account_id=ledger["reserved"],
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(goal_id, previous_id, planned_amount=500, session_factory=session_factory)
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=previous_id,
        items=[ItemInput(ledger["food"], 400)],
        payments=[PaymentInput(ledger["bank"], 400)],
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 27),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=300,
        session_factory=session_factory,
    )
    with session_factory() as db:
        transactions_before = db.scalar(select(func.count()).select_from(Transaction))
        items_before = db.scalar(select(func.count()).select_from(TransactionItem))
        movements_before = db.scalar(select(func.count()).select_from(AccountMovement))

    page = planning_client.get("/budgeting")
    assert page.status_code == 200
    assert "Add Next Cycle" in page.text
    assert "Copy previous plan" in page.text and "Start empty" in page.text
    assert f'action="/budgeting/periods/{previous_id}/next"' in page.text

    created = planning_client.post(
        f"/budgeting/periods/{previous_id}/next",
        data={"copy_previous_plan": "true"},
        follow_redirects=False,
    )
    assert created.status_code == 303
    cycle_b_id = int(created.headers["location"].split("edit_period=")[1])
    repeated = planning_client.post(
        f"/budgeting/periods/{previous_id}/next",
        data={"copy_previous_plan": "true"},
        follow_redirects=False,
    )
    assert repeated.status_code == 303
    assert repeated.headers["location"] == created.headers["location"]
    with session_factory() as db:
        cycle_a = db.get(BudgetPeriod, previous_id)
        cycle_b = db.get(BudgetPeriod, cycle_b_id)
        assert (cycle_a.start_date, cycle_a.end_date) == (
            date(2026, 11, 25), date(2026, 12, 24)
        )
        assert (cycle_b.start_date, cycle_b.end_date) == (
            date(2026, 12, 25), date(2027, 1, 24)
        )
        copied_limits = {
            row.category_id: row.amount_limit
            for row in db.scalars(
                select(BudgetCategoryLimit).where(
                    BudgetCategoryLimit.budget_period_id == cycle_b_id
                )
            )
        }
        assert copied_limits == {ledger["food"]: 500, ledger["household"]: 100}
        assert db.get(SavingsGoalAllocation, (goal_id, cycle_b_id)).planned_amount == 500
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 2
        assert db.scalar(select(func.count()).select_from(Transaction)) == transactions_before
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == items_before
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == movements_before
    assert get_spending_plan(cycle_b_id, session_factory=session_factory)["actual_spending"] == 0
    copied_goal = next(
        item for item in list_savings_goals(cycle_b_id, session_factory=session_factory)
        if item["id"] == goal_id
    )
    assert copied_goal["actual_this_cycle"] == 0

    plan_edit = planning_client.post(
        f"/budgeting/periods/{cycle_b_id}/spending-plan",
        data={
            "category_id": [str(ledger["food"]), str(ledger["household"])],
            "category_amount": ["600", "150"],
        },
        follow_redirects=False,
    )
    assert plan_edit.status_code == 303
    allocation_edit = planning_client.post(
        f"/budgeting/goals/{goal_id}/allocation",
        data={"budget_period_id": str(cycle_b_id), "planned_amount": "750"},
        follow_redirects=False,
    )
    assert allocation_edit.status_code == 303
    with session_factory() as db:
        assert db.get(BudgetCategoryLimit, (previous_id, ledger["food"])).amount_limit == 500
        assert db.get(BudgetCategoryLimit, (previous_id, ledger["household"])).amount_limit == 100
        assert db.get(SavingsGoalAllocation, (goal_id, previous_id)).planned_amount == 500

    empty_cycle = planning_client.post(
        f"/budgeting/periods/{cycle_b_id}/next",
        data={"copy_previous_plan": "false"},
        follow_redirects=False,
    )
    assert empty_cycle.status_code == 303
    cycle_c_id = int(empty_cycle.headers["location"].split("edit_period=")[1])
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 3
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == cycle_c_id
            )
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == cycle_c_id
            )
        ) == 0

    with session_factory.begin() as db:
        historical = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
            overall_limit=0,
        )
        db.add(historical)
        db.flush()
        historical_id = historical.id
    history_page = planning_client.get("/budgeting")
    assert "Read-only" in history_page.text
    assert f'href="/budgeting?edit_period={historical_id}"' not in history_page.text


def test_budgeting_empty_reserved_account_state_is_stable(
    planning_client, ledger, session_factory
):
    created_period = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created_period.status_code == 303
    for account_id in (ledger["bank"], ledger["cash"], ledger["reserved"]):
        update_account_settings(account_id, active=False, session_factory=session_factory)
    response = planning_client.get("/budgeting")
    assert response.status_code == 200
    assert "Create an active Asset account" in response.text


def test_savings_goal_ui_creation_allocation_and_lifecycle(planning_client, ledger, session_factory):
    created_period = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created_period.status_code == 303
    form_page = planning_client.get("/budgeting")
    goal_form_start = form_page.text.index('action="/budgeting/goals"')
    goal_form_end = form_page.text.index("</form>", goal_form_start)
    goal_form = form_page.text[goal_form_start:goal_form_end]
    assert 'name="planned_amount"' not in goal_form
    assert 'name="budget_period_id"' not in goal_form
    assert "data-idr-visible" in goal_form and 'type="text"' in goal_form
    assert 'name="target_amount" data-idr-value' in goal_form

    created = planning_client.post(
        "/budgeting/goals",
        data={
            "name": "Tabungan Anak",
            "account_id": str(ledger["reserved"]),
            "target_amount": "5000",
            "target_date": "2027-01-24",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with session_factory() as db:
        goal = db.scalar(select(SavingsGoal).where(SavingsGoal.name == "Tabungan Anak"))
        assert goal is not None and goal.active is True
        goal_id = goal.id
        assert not goal.allocations
        current_period_id = db.scalar(
            select(BudgetPeriod.id).where(
                BudgetPeriod.start_date == date(2026, 11, 25),
                BudgetPeriod.end_date == date(2026, 12, 24),
            )
        )

    page = planning_client.get("/budgeting")
    assert page.status_code == 200
    assert "Current Saved" in page.text
    assert "Actual This Cycle" in page.text
    assert "Advisory ·" in page.text and "Completion not estimable at the" in page.text
    assert f'aria-label="Edit long-term goal Tabungan Anak"' in page.text
    assert "Delete unavailable · Deactivate instead" in page.text

    allocation = planning_client.post(
        f"/budgeting/goals/{goal_id}/allocation",
        data={"budget_period_id": str(current_period_id), "planned_amount": "700"},
        follow_redirects=False,
    )
    assert allocation.status_code == 303
    allocated_page = planning_client.get("/budgeting")
    assert 'aria-label="Delete unused Savings Goal Tabungan Anak"' not in allocated_page.text
    inactive = planning_client.post(
        f"/budgeting/goals/{goal_id}/active",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert inactive.status_code == 303
    inactive_page = planning_client.get("/budgeting")
    inactive_card_start = inactive_page.text.index(
        f'aria-label="Savings goal Tabungan Anak"'
    )
    inactive_card_end = inactive_page.text.index("</section>", inactive_card_start)
    inactive_card = inactive_page.text[inactive_card_start:inactive_card_end]
    assert 'class="goal-active-toggle"' in inactive_card
    assert 'name="active" value="false"' in inactive_card
    reactivated = planning_client.post(
        f"/budgeting/goals/{goal_id}/active",
        data={"active": "true"},
        follow_redirects=False,
    )
    assert reactivated.status_code == 303
    rejected_delete = planning_client.post(
        f"/budgeting/goals/{goal_id}/delete", follow_redirects=False
    )
    assert rejected_delete.status_code == 422
    assert "deactivate it instead" in rejected_delete.text


def test_savings_goal_edit_route_updates_master_data_only(
    planning_client, ledger, session_factory
):
    created = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created.status_code == 303
    goal_created = planning_client.post(
        "/budgeting/goals",
        data={
            "name": "Editable Goal",
            "account_id": str(ledger["reserved"]),
            "target_amount": "1000000",
            "target_date": "2027-01-01",
        },
        follow_redirects=False,
    )
    assert goal_created.status_code == 303
    with session_factory() as db:
        goal_id = db.scalar(select(SavingsGoal.id).where(SavingsGoal.name == "Editable Goal"))
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=125,
        session_factory=session_factory,
    )
    with session_factory() as db:
        before_counts = {
            Transaction: db.scalar(select(func.count()).select_from(Transaction)),
            TransactionItem: db.scalar(select(func.count()).select_from(TransactionItem)),
            AccountMovement: db.scalar(select(func.count()).select_from(AccountMovement)),
        }
        before_bank_balance = db.get(Account, ledger["reserved"]).opening_balance

    page = planning_client.get("/budgeting")
    assert f'aria-label="Edit long-term goal Editable Goal"' in page.text
    edit_form_start = page.text.index(f'action="/budgeting/goals/{goal_id}/edit"')
    edit_form_end = page.text.index("</form>", edit_form_start)
    edit_form = page.text[edit_form_start:edit_form_end]
    assert 'name="name"' in edit_form
    assert 'name="target_amount"' in edit_form
    assert 'name="target_date"' in edit_form
    assert 'name="planned_amount"' not in edit_form
    assert 'name="account_ids"' in edit_form
    assert "Uncheck all to unlink" in edit_form

    updated = planning_client.post(
        f"/budgeting/goals/{goal_id}/edit",
        data={
            "name": "Renamed Goal",
            "account_ids": [],
            "target_amount": "400",
            "target_date": "2028-02-03",
        },
        follow_redirects=False,
    )
    assert updated.status_code == 303
    with session_factory() as db:
        goal = db.get(SavingsGoal, goal_id)
        assert (goal.name, goal.target_amount, goal.target_date) == (
            "Renamed Goal",
            400,
            date(2028, 2, 3),
        )
        assert db.query(SavingsGoalAccount).filter_by(
            savings_goal_id=goal_id).count() == 0
        assert db.get(Account, ledger["reserved"]).opening_balance == before_bank_balance
        allocation = db.get(SavingsGoalAllocation, (goal_id, ledger["period"]))
        assert allocation is not None and allocation.planned_amount == 125
        assert {
            Transaction: db.scalar(select(func.count()).select_from(Transaction)),
            TransactionItem: db.scalar(select(func.count()).select_from(TransactionItem)),
            AccountMovement: db.scalar(select(func.count()).select_from(AccountMovement)),
        } == before_counts
    updated_page = planning_client.get("/budgeting")
    assert "No linked account" in updated_page.text


def test_get_settings_and_budgeting_do_not_mutate_goal_history(
    planning_client, ledger, session_factory
):
    goal_id = create_savings_goal(
        name="GET Safety Goal",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=125,
        session_factory=session_factory,
    )

    def database_snapshot():
        with session_factory() as db:
            snapshot = {}
            for table in sorted(Base.metadata.sorted_tables, key=lambda item: item.name):
                primary_key = list(table.primary_key.columns)
                statement = select(table)
                if primary_key:
                    statement = statement.order_by(*primary_key)
                snapshot[table.name] = [tuple(row) for row in db.execute(statement).all()]
            return snapshot

    before = database_snapshot()
    for path in ("/budgeting", "/settings"):
        for _ in range(10):
            response = planning_client.get(path)
            assert response.status_code == 200
        assert database_snapshot() == before, f"GET {path} mutated Goal or ledger history"


def test_budgeting_exposes_payday_tooltip_and_derived_planning_summary(planning_client, ledger):
    created_period = planning_client.post(
        "/budgeting/periods/current", follow_redirects=False
    )
    assert created_period.status_code == 303
    response = planning_client.get("/budgeting")
    assert response.status_code == 200
    assert "Budget cycle starts on the selected payday" in response.text
    assert "Spending Plan" in response.text
    assert "Planning Summary" in response.text
    assert "Planned Spending" in response.text
    assert "Planned Saving" in response.text
    assert "Total Planned" in response.text
    assert "Overall Budget" not in response.text
    assert "Add Goal" in response.text


def test_budget_period_delete_route_preserves_referenced_history(planning_client, ledger, session_factory):
    with session_factory.begin() as db:
        unused = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 24),
            overall_limit=0,
        )
        db.add(unused)
        db.flush()
        unused_id = unused.id
        db.add(
            BudgetCategoryLimit(
                budget_period_id=unused_id,
                category_id=ledger["food"],
                amount_limit=500,
            )
        )
    unused_page = planning_client.get("/budgeting")
    assert f'action="/budgeting/periods/{unused_id}/delete"' in unused_page.text
    assert f'aria-label="Delete period and plans 25 Jan 2027"' in unused_page.text
    deleted = planning_client.post(
        f"/budgeting/periods/{unused_id}/delete", follow_redirects=False
    )
    assert deleted.status_code == 303
    with session_factory() as db:
        assert db.get(BudgetPeriod, unused_id) is None
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == unused_id
            )
        ) == 0
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    referenced_page = planning_client.get("/budgeting")
    assert f'action="/budgeting/periods/{ledger["period"]}/delete"' not in referenced_page.text
    assert 'aria-label="Delete unavailable: Expense history for period 25 Nov 2026"' in referenced_page.text
    assert "Cannot delete: period has Expense history" in referenced_page.text
    rejected = planning_client.post(
        f"/budgeting/periods/{ledger['period']}/delete", follow_redirects=False
    )
    assert rejected.status_code == 422
    assert "cannot be deleted" in rejected.text