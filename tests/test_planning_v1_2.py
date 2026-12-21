from datetime import date

import pytest
import app.services.planning as planning_module
from sqlalchemy import func, select

from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetCategoryLimit,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    SavingsGoal,
    SavingsGoalAccount,
    SavingsGoalAllocation,
    Transaction,
    TransactionItem,
)
from app.services.budgets import BudgetValidationError
from app.services.planning import (
    create_next_budget_period,
    create_savings_goal,
    delete_budget_period,
    delete_savings_goal,
    get_spending_plan,
    get_planning_summary,
    list_savings_goals,
    set_savings_goal_allocation,
    update_savings_goal,
    update_savings_goal_active,
    update_savings_plan,
    update_spending_plan,
)
from app.services.settings import (
    SettingsValidationError,
    create_account,
    update_budget_config,
    update_category_active,
)
from app.services.transactions import ItemInput, PaymentInput, create_expense, create_income, create_transfer


def test_spending_plan_batch_update_derives_category_actuals(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 400), ItemInput(ledger["household"], 250)],
        payments=[PaymentInput(ledger["bank"], 650)],
        session_factory=session_factory,
    )
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 1_200, ledger["household"]: 300},
        session_factory=session_factory,
    )
    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    categories = {item["id"]: item for item in plan["categories"]}
    assert plan["planned_spending"] == 1_500
    assert plan["actual_spending"] == 650
    assert (categories[ledger["food"]]["planned"], categories[ledger["food"]]["actual_spent"], categories[ledger["food"]]["remaining"]) == (1_200, 400, 800)
    assert (categories[ledger["household"]]["planned"], categories[ledger["household"]]["actual_spent"], categories[ledger["household"]]["remaining"]) == (300, 250, 50)
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 800, ledger["household"]: 300},
        session_factory=session_factory,
    )
    updated = get_spending_plan(ledger["period"], session_factory=session_factory)
    assert updated["planned_spending"] == 1_100


def test_budget_period_conditional_delete(session_factory, ledger):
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
        db.add(
            SavingsGoal(
                id=1,
                name="Plan-only Goal",
                target_amount=1_000,
            )
        )
        db.flush()
        db.add(SavingsGoalAccount(
            savings_goal_id=1, account_id=ledger["reserved"]))
        db.add(
            SavingsGoalAllocation(
                savings_goal_id=1,
            budget_period_id=unused_id,
                planned_amount=0,
            )
        )
    delete_budget_period(unused_id, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(BudgetPeriod, unused_id) is None
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == unused_id
            )
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == unused_id
            )
        ) == 0
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    with pytest.raises(BudgetValidationError, match="Expense history"):
        delete_budget_period(ledger["period"], session_factory=session_factory)


def test_savings_goal_requires_asset_and_has_lifecycle(session_factory, ledger):
    with pytest.raises(SettingsValidationError, match="active Asset account"):
        create_savings_goal(
            name="Invalid",
            account_id=ledger["card"],
            target_amount=1_000,
            target_date=None,
            session_factory=session_factory,
        )

    movements_before = None
    with session_factory() as db:
        movements_before = db.scalar(select(func.count()).select_from(AccountMovement))
    goal_id = create_savings_goal(
        name="Reserve",
        account_id=ledger["reserved"],
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.get(Account, ledger["reserved"]).opening_balance == 500
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == movements_before
    with pytest.raises(SettingsValidationError, match="savings goal"):
        from app.services.settings import delete_account

        delete_account(ledger["reserved"], session_factory=session_factory)

    update_savings_goal_active(goal_id, active=False, session_factory=session_factory)
    assert list_savings_goals(ledger["period"], session_factory=session_factory) == []
    with pytest.raises(SettingsValidationError, match="Active savings goal"):
        set_savings_goal_allocation(
            goal_id,
            ledger["period"],
            planned_amount=100,
            session_factory=session_factory,
        )
    update_savings_goal_active(goal_id, active=True, session_factory=session_factory)
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=500,
        session_factory=session_factory,
    )
    with session_factory.begin() as db:
        next_period = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=0,
        )
        db.add(next_period)
        db.flush()
        next_period_id = next_period.id
    set_savings_goal_allocation(
        goal_id,
        next_period_id,
        planned_amount=750,
        session_factory=session_factory,
    )
    with session_factory() as db:
        allocations = db.scalars(
            select(SavingsGoalAllocation)
            .where(SavingsGoalAllocation.savings_goal_id == goal_id)
            .order_by(SavingsGoalAllocation.budget_period_id)
        ).all()
        assert [allocation.planned_amount for allocation in allocations] == [500, 750]

    with session_factory.begin() as db:
        zero_period = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 24),
            overall_limit=0,
        )
        db.add(zero_period)
        db.flush()
        zero_period_id = zero_period.id
    zero_cycle_goal = next(
        goal
        for goal in list_savings_goals(zero_period_id, session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert zero_cycle_goal["planned_this_cycle"] == 0
    assert zero_cycle_goal["active"] is True
    with pytest.raises(SettingsValidationError, match="deactivate it"):
        delete_savings_goal(goal_id, session_factory=session_factory)
    update_savings_goal_active(goal_id, active=False, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id).active is False


def test_savings_goal_master_creation_needs_no_cycle_and_requires_active_asset(
    session_factory,
    ledger,
):
    goal_id = create_savings_goal(
        name="Long-term master",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id) is not None
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.savings_goal_id == goal_id
            )
        ) == 0

    from app.services.settings import update_account_settings

    update_account_settings(
        ledger["reserved"], active=False, session_factory=session_factory
    )
    with pytest.raises(SettingsValidationError, match="active Asset account"):
        create_savings_goal(
            name="Inactive destination",
            account_id=ledger["reserved"],
            target_amount=1_000,
            target_date=None,
            session_factory=session_factory,
        )


def test_current_saved_includes_income_but_actual_cycle_only_counts_transfer(session_factory, ledger):
    tabungan_id = create_account(
        name="Tabungan Anak",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=2_000_000,
        opening_date=date(2026, 11, 1),
        is_reserved=True,
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Tabungan Anak",
        account_id=tabungan_id,
        target_amount=4_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=500_000,
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 26),
        source_account_id=ledger["bank"],
        destination_account_id=tabungan_id,
        amount=500_000,
        session_factory=session_factory,
    )
    create_income(
        tx_date=date(2026, 11, 27),
        destination_account_id=tabungan_id,
        received_amount=1_000_000,
        items=[ItemInput(ledger["salary"], 1_000_000)],
        counterparty="Gift",
        session_factory=session_factory,
    )

    goal = next(
        goal
        for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert goal["current_saved"] == 3_500_000
    assert goal["actual_this_cycle"] == 500_000
    assert goal["planned_this_cycle"] == 500_000
    assert goal["remaining_this_cycle"] == 0
    assert goal["remaining_to_target"] == 500_000
    assert goal["progress_percent"] == 87.5


def test_target_date_projection_is_advisory(session_factory, ledger):
    goal_id = create_savings_goal(
        name="Projected",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=date(2027, 1, 24),
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=100, session_factory=session_factory
    )
    goal = next(
        goal
        for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert goal["remaining_cycles"] == 2
    assert goal["suggested_amount_per_cycle"] == 250
    assert goal["estimated_completion"] == date(2027, 4, 24)
    assert goal["projection_advisory"] is True


def test_extreme_goal_projection_is_bounded_and_not_estimable(session_factory, ledger):
    goal_id = create_savings_goal(
        name="Long horizon",
        account_id=ledger["reserved"],
        target_amount=2_000,
        target_date=date(2027, 1, 24),
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=1, session_factory=session_factory
    )
    goal = next(
        goal
        for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert goal["remaining_cycles"] == 2
    assert goal["suggested_amount_per_cycle"] == 750
    assert goal["estimated_completion"] is None


def test_period_history_retains_spending_and_savings_after_deactivation(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 500},
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="History goal",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=400, session_factory=session_factory
    )
    create_transfer(
        tx_date=date(2026, 11, 27),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=250,
        session_factory=session_factory,
    )
    update_category_active(ledger["food"], active=False, session_factory=session_factory)
    update_savings_goal_active(goal_id, active=False, session_factory=session_factory)

    historic_spending = get_spending_plan(
        ledger["period"],
        include_inactive_categories=True,
        session_factory=session_factory,
    )
    history = get_planning_summary(
        ledger["period"],
        include_inactive_categories=True,
        include_inactive_goals=True,
        session_factory=session_factory,
    )
    current = get_planning_summary(ledger["period"], session_factory=session_factory)
    category = next(item for item in historic_spending["categories"] if item["id"] == ledger["food"])
    assert (category["planned"], category["actual_spent"], category["remaining"]) == (500, 100, 400)
    assert history == {
        "planned_spending": 500,
        "planned_allocation": 0,
        "planned_saving": 400,
        "total_planned": 900,
        "actual_allocation": 0,
        "actual_saving": 250,
    }
    assert (current["planned_spending"], current["planned_saving"], current["total_planned"]) == (0, 0, 0)


def test_unused_goal_can_be_deleted(session_factory, ledger):
    unused_account_id = create_account(
        name="Unused Goal Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Unused",
        account_id=unused_account_id,
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    delete_savings_goal(goal_id, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id) is None


def test_savings_goal_master_edit_and_safe_account_reassignment_preserve_ledger(
    session_factory,
):
    from app.services.settings import create_account

    original_account_id = create_account(
        name="Original Goal Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    replacement_account_id = create_account(
        name="Replacement Goal Asset",
        kind=AccountKind.ASSET,
        subtype="BANK",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Starting Name",
        account_id=original_account_id,
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )

    update_savings_goal(
        goal_id,
        name="Updated Name",
        account_id=original_account_id,
        target_amount=2_500,
        target_date=date(2027, 11, 17),
        session_factory=session_factory,
    )
    update_savings_goal(
        goal_id,
        name="Updated Name",
        account_id=replacement_account_id,
        target_amount=3_000,
        target_date=date(2028, 11, 17),
        session_factory=session_factory,
    )

    with session_factory() as db:
        goal = db.get(SavingsGoal, goal_id)
        original_account = db.get(Account, original_account_id)
        replacement_account = db.get(Account, replacement_account_id)
        assert (goal.name, goal.target_amount, goal.target_date) == (
            "Updated Name",
            3_000,
            date(2028, 11, 17),
        )
        assert db.scalars(select(SavingsGoalAccount.account_id).where(
            SavingsGoalAccount.savings_goal_id == goal_id)).all() == [
            replacement_account_id]
        assert original_account.is_reserved is True
        assert replacement_account.is_reserved is True
        assert original_account.opening_balance == replacement_account.opening_balance == 0
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_savings_goal_reassignment_rejects_liability_but_allows_history(
    session_factory, ledger,
):
    from app.services.settings import create_account

    source_id = create_account(
        name="Reassignment Source",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    destination_id = create_account(
        name="Reassignment Destination",
        kind=AccountKind.ASSET,
        subtype="BANK",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    nonzero_destination_id = create_account(
        name="Nonzero Reassignment Destination",
        kind=AccountKind.ASSET,
        subtype="BANK",
        opening_balance=500,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Protected Goal",
        account_id=source_id,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )

    with pytest.raises(SettingsValidationError, match="active Asset account"):
        update_savings_goal(
            goal_id,
            name="Protected Goal",
            account_id=ledger["inactive_account"],
            target_amount=5_000,
            target_date=None,
            session_factory=session_factory,
        )
    with pytest.raises(SettingsValidationError, match="active Asset account"):
        update_savings_goal(
            goal_id,
            name="Protected Goal",
            account_id=ledger["card"],
            target_amount=5_000,
            target_date=None,
            session_factory=session_factory,
        )
    # Nonzero destination and allocation history no longer lock the
    # master-data link; relinking moves no money and keeps allocations.
    update_savings_goal(
        goal_id,
        name="Protected Goal",
        account_id=nonzero_destination_id,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=0, session_factory=session_factory
    )
    update_savings_goal(
        goal_id,
        name="Protected Goal",
        account_id=destination_id,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.scalars(select(SavingsGoalAccount.account_id).where(
            SavingsGoalAccount.savings_goal_id == goal_id)).all() == [
            destination_id]
        assert db.get(Account, source_id).is_reserved is True
        assert db.get(Account, nonzero_destination_id).is_reserved is True
        assert db.get(Account, destination_id).is_reserved is True
        assert db.get(Account, nonzero_destination_id).opening_balance == 500
        assert db.scalar(select(func.count()).select_from(SavingsGoalAllocation)) == 1
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_savings_goal_unlink_and_reassign_preserve_movement_history(
    session_factory, ledger,
):
    from app.services.settings import create_account

    source_id = create_account(
        name="Movement History Goal Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    destination_id = create_account(
        name="Movement Replacement Asset",
        kind=AccountKind.ASSET,
        subtype="BANK",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Movement Goal",
        account_id=source_id,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 17),
        source_account_id=ledger["bank"],
        destination_account_id=source_id,
        amount=100,
        session_factory=session_factory,
    )
    with session_factory() as db:
        transaction_count = db.scalar(select(func.count()).select_from(Transaction))
        item_count = db.scalar(select(func.count()).select_from(TransactionItem))
        movement_count = db.scalar(select(func.count()).select_from(AccountMovement))
        source_balance = db.get(Account, source_id).opening_balance
        destination_balance = db.get(Account, destination_id).opening_balance

    update_savings_goal(
        goal_id,
        name="Movement Goal",
        account_id=None,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.scalars(select(SavingsGoalAccount.account_id).where(
            SavingsGoalAccount.savings_goal_id == goal_id)).all() == []
        assert db.get(Account, source_id).is_reserved is True
    update_savings_goal(
        goal_id,
        name="Movement Goal",
        account_id=destination_id,
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )

    with session_factory() as db:
        assert db.scalars(select(SavingsGoalAccount.account_id).where(
            SavingsGoalAccount.savings_goal_id == goal_id)).all() == [
            destination_id]
        assert db.get(Account, source_id).opening_balance == source_balance
        assert db.get(Account, destination_id).opening_balance == destination_balance
        assert db.scalar(select(func.count()).select_from(Transaction)) == transaction_count
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == item_count
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == movement_count


def test_savings_goal_deletion_and_deactivation_preserve_history(session_factory, ledger):
    from app.services.settings import create_account

    unused_account_id = create_account(
        name="Goal Deletion Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    unused_goal_id = create_savings_goal(
        name="Truly Unused Goal",
        account_id=unused_account_id,
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    delete_savings_goal(unused_goal_id, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(SavingsGoal, unused_goal_id) is None

    protected_account_id = create_account(
        name="Goal History Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    protected_goal_id = create_savings_goal(
        name="Goal With Zero Allocation History",
        account_id=protected_account_id,
        target_amount=2_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        protected_goal_id,
        ledger["period"],
        planned_amount=0,
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="deactivate it instead"):
        delete_savings_goal(protected_goal_id, session_factory=session_factory)

    update_savings_goal_active(
        protected_goal_id, active=False, session_factory=session_factory
    )
    with session_factory() as db:
        assert db.get(SavingsGoal, protected_goal_id).active is False
        assert db.get(Account, protected_account_id).is_reserved is True
        assert db.scalar(select(func.count()).select_from(SavingsGoalAllocation)) == 1
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0


def test_savings_plan_batch_saves_all_goals_atomically_and_derives_totals(
    session_factory, ledger
):
    tabungan_goal_id = create_savings_goal(
        name="Batch Tabungan",
        account_id=ledger["bank"],
        target_amount=5_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    emergency_goal_id = create_savings_goal(
        name="Batch Emergency",
        account_id=ledger["cash"],
        target_amount=3_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 500_000, ledger["household"]: 100_000},
        require_complete=True,
        session_factory=session_factory,
    )

    update_savings_plan(
        ledger["period"],
        goal_amounts={tabungan_goal_id: 500_000, emergency_goal_id: 300_000},
        session_factory=session_factory,
    )
    with session_factory() as db:
        allocations = db.scalars(
            select(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == ledger["period"]
            )
        ).all()
        assert {row.savings_goal_id: row.planned_amount for row in allocations} == {
            tabungan_goal_id: 500_000,
            emergency_goal_id: 300_000,
        }
        assert db.scalar(select(func.count()).select_from(Transaction)) == 0
        assert db.scalar(select(func.count()).select_from(TransactionItem)) == 0
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 0

    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    summary = get_planning_summary(
        ledger["period"], spending_plan=plan, session_factory=session_factory
    )
    assert (summary["planned_spending"], summary["planned_saving"], summary["total_planned"]) == (
        600_000,
        800_000,
        1_400_000,
    )

    with pytest.raises(BudgetValidationError, match="nonnegative"):
        update_savings_plan(
            ledger["period"],
            goal_amounts={tabungan_goal_id: 999_000, emergency_goal_id: -1},
            session_factory=session_factory,
        )
    with pytest.raises(BudgetValidationError, match="negative"):
        update_spending_plan(
            ledger["period"],
            category_amounts={ledger["food"]: 1, ledger["household"]: -1},
            require_complete=True,
            session_factory=session_factory,
        )
    with session_factory() as db:
        allocations = db.scalars(
            select(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == ledger["period"]
            )
        ).all()
        assert {row.savings_goal_id: row.planned_amount for row in allocations} == {
            tabungan_goal_id: 500_000,
            emergency_goal_id: 300_000,
        }
        limits = db.scalars(
            select(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == ledger["period"]
            )
        ).all()
        assert {row.category_id: row.amount_limit for row in limits} == {
            ledger["food"]: 500_000,
            ledger["household"]: 100_000,
        }


def test_goal_with_direct_income_history_cannot_be_deleted(session_factory, ledger):
    goal_id = create_savings_goal(
        name="Gift savings",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    create_income(
        tx_date=date(2026, 11, 26),
        destination_account_id=ledger["reserved"],
        received_amount=50,
        items=[ItemInput(ledger["salary"], 50)],
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="linked-account history"):
        delete_savings_goal(goal_id, session_factory=session_factory)


def test_savings_transfer_history_blocks_goal_delete_without_cascading(session_factory, ledger):
    from app.services.settings import create_account

    account_id = create_account(
        name="Savings Transfer History Asset",
        kind=AccountKind.ASSET,
        subtype="SAVINGS_FUND",
        opening_balance=0,
        opening_date=date(2026, 11, 17),
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Transfer History Goal",
        account_id=account_id,
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 17),
        source_account_id=ledger["bank"],
        destination_account_id=account_id,
        amount=250,
        session_factory=session_factory,
    )
    with pytest.raises(SettingsValidationError, match="linked-account history"):
        delete_savings_goal(goal_id, session_factory=session_factory)
    with session_factory() as db:
        assert db.get(SavingsGoal, goal_id) is not None
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
        assert db.scalar(select(func.count()).select_from(AccountMovement)) == 2
        assert db.get(Account, account_id).is_reserved is True


def test_planning_edits_do_not_mutate_actuals_or_historical_periods(
    session_factory, ledger, monkeypatch
):
    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 17)

    monkeypatch.setattr(planning_module, "date", FrozenDate)
    with session_factory.begin() as db:
        prior_period = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 10, 25),
            end_date=date(2026, 11, 24),
            overall_limit=0,
        )
        db.add(prior_period)
        db.flush()
        prior_period_id = prior_period.id

    update_spending_plan(
        prior_period_id,
        category_amounts={ledger["food"]: 80},
        session_factory=session_factory,
    )
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 1_000},
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Edit isolation",
        account_id=ledger["reserved"],
        target_amount=5_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id,
        prior_period_id,
        planned_amount=50,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=500,
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 1_200)],
        payments=[PaymentInput(ledger["bank"], 1_200)],
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 27),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=700,
        session_factory=session_factory,
    )

    def actual_snapshot():
        with session_factory() as db:
            transaction_count = db.scalar(select(func.count()).select_from(Transaction))
            item_count = db.scalar(select(func.count()).select_from(TransactionItem))
            movement_count = db.scalar(select(func.count()).select_from(AccountMovement))
            transactions = db.execute(
                select(
                    Transaction.id,
                    Transaction.tx_type,
                    Transaction.tx_date,
                    Transaction.counterparty,
                    Transaction.description,
                    Transaction.budget_period_id,
                ).order_by(Transaction.id)
            ).all()
            items = db.execute(
                select(
                    TransactionItem.id,
                    TransactionItem.transaction_id,
                    TransactionItem.category_id,
                    TransactionItem.description,
                    TransactionItem.amount,
                ).order_by(TransactionItem.id)
            ).all()
            movements = db.execute(
                select(
                    AccountMovement.id,
                    AccountMovement.transaction_id,
                    AccountMovement.account_id,
                    AccountMovement.role,
                    AccountMovement.balance_delta,
                ).order_by(AccountMovement.id)
            ).all()
            bank = db.get(Account, ledger["bank"])
            reserve = db.get(Account, ledger["reserved"])
            bank_delta = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                    AccountMovement.account_id == ledger["bank"]
                )
            )
            reserve_delta = db.scalar(
                select(func.coalesce(func.sum(AccountMovement.balance_delta), 0)).where(
                    AccountMovement.account_id == ledger["reserved"]
                )
            )
        plan = get_spending_plan(ledger["period"], session_factory=session_factory)
        goal = next(
            goal
            for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
            if goal["id"] == goal_id
        )
        return {
            "transaction_count": transaction_count,
            "item_count": item_count,
            "movement_count": movement_count,
            "transactions": transactions,
            "items": items,
            "movements": movements,
            "bank_balance": bank.opening_balance + bank_delta,
            "reserve_balance": reserve.opening_balance + reserve_delta,
            "actual_spending": plan["actual_spending"],
            "actual_saving": goal["actual_this_cycle"],
        }

    before = actual_snapshot()
    summary_before = get_planning_summary(
        ledger["period"], session_factory=session_factory
    )
    assert {
        key: summary_before[key]
        for key in ("planned_spending", "planned_saving", "total_planned")
    } == {
        "planned_spending": 1_000,
        "planned_saving": 500,
        "total_planned": 1_500,
    }
    history_before = get_planning_summary(
        prior_period_id, session_factory=session_factory
    )
    period_count_before = None
    with session_factory() as db:
        period_count_before = db.scalar(select(func.count()).select_from(BudgetPeriod))

    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 300},
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id,
        ledger["period"],
        planned_amount=100,
        session_factory=session_factory,
    )

    after = actual_snapshot()
    assert after == before
    summary_after = get_planning_summary(
        ledger["period"], session_factory=session_factory
    )
    assert {
        key: summary_after[key]
        for key in ("planned_spending", "planned_saving", "total_planned")
    } == {
        "planned_spending": 300,
        "planned_saving": 100,
        "total_planned": 400,
    }
    updated_plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    food = next(item for item in updated_plan["categories"] if item["id"] == ledger["food"])
    assert food["remaining"] == -900
    updated_goal = next(
        goal
        for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert updated_goal["remaining_this_cycle"] == -600
    assert get_planning_summary(prior_period_id, session_factory=session_factory) == history_before
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == period_count_before
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.savings_goal_id == goal_id,
                SavingsGoalAllocation.budget_period_id == ledger["period"],
            )
        ) == 1


def test_next_cycle_copy_is_idempotent_planning_only_and_unbounded(session_factory, ledger):
    update_spending_plan(
        ledger["period"],
        category_amounts={ledger["food"]: 500_000, ledger["household"]: 100_000},
        session_factory=session_factory,
    )
    goal_id = create_savings_goal(
        name="Copy Forward",
        account_id=ledger["reserved"],
        target_amount=5_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, ledger["period"], planned_amount=500_000, session_factory=session_factory
    )
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 400_000), ItemInput(ledger["household"], 100_000)],
        payments=[PaymentInput(ledger["bank"], 500_000)],
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 11, 27),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=300_000,
        session_factory=session_factory,
    )

    with session_factory() as db:
        source_limits = {
            row.category_id: row.amount_limit
            for row in db.scalars(
                select(BudgetCategoryLimit).where(
                    BudgetCategoryLimit.budget_period_id == ledger["period"]
                )
            )
        }
        source_transactions = db.execute(select(Transaction.__table__).order_by(Transaction.id)).all()
        source_items = db.execute(select(TransactionItem.__table__).order_by(TransactionItem.id)).all()
        source_movements = db.execute(select(AccountMovement.__table__).order_by(AccountMovement.id)).all()

    cycle_b = create_next_budget_period(
        ledger["period"], copy_previous_plan=True, session_factory=session_factory
    )
    assert create_next_budget_period(
        ledger["period"], copy_previous_plan=True, session_factory=session_factory
    ) == cycle_b
    with session_factory() as db:
        copied_period = db.get(BudgetPeriod, cycle_b)
        copied_limits = {
            row.category_id: row.amount_limit
            for row in db.scalars(
                select(BudgetCategoryLimit).where(
                    BudgetCategoryLimit.budget_period_id == cycle_b
                )
            )
        }
        copied_savings = db.scalars(
            select(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == cycle_b
            )
        ).all()
        assert (copied_period.start_date, copied_period.end_date) == (
            date(2026, 12, 25),
            date(2027, 1, 24),
        )
        assert copied_limits == source_limits
        assert [(row.savings_goal_id, row.planned_amount) for row in copied_savings] == [
            (goal_id, 500_000)
        ]
        assert db.execute(select(Transaction.__table__).order_by(Transaction.id)).all() == source_transactions
        assert db.execute(select(TransactionItem.__table__).order_by(TransactionItem.id)).all() == source_items
        assert db.execute(select(AccountMovement.__table__).order_by(AccountMovement.id)).all() == source_movements
    copied_spending = get_spending_plan(cycle_b, session_factory=session_factory)
    copied_goal = next(
        goal for goal in list_savings_goals(cycle_b, session_factory=session_factory)
        if goal["id"] == goal_id
    )
    assert copied_spending["actual_spending"] == 0
    assert copied_goal["actual_this_cycle"] == 0

    update_spending_plan(
        cycle_b,
        category_amounts={ledger["food"]: 600_000, ledger["household"]: 150_000},
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        goal_id, cycle_b, planned_amount=750_000, session_factory=session_factory
    )
    previous_spending = get_spending_plan(ledger["period"], session_factory=session_factory)
    previous_goal = next(
        goal for goal in list_savings_goals(ledger["period"], session_factory=session_factory)
        if goal["id"] == goal_id
    )
    previous_categories = {item["id"]: item["planned"] for item in previous_spending["categories"]}
    assert previous_categories == source_limits
    assert previous_goal["planned_this_cycle"] == 500_000

    cycle_c = create_next_budget_period(
        cycle_b, copy_previous_plan=False, session_factory=session_factory
    )
    cycle_d = create_next_budget_period(
        cycle_c, copy_previous_plan=False, session_factory=session_factory
    )
    assert len({ledger["period"], cycle_b, cycle_c, cycle_d}) == 4
    assert create_next_budget_period(
        cycle_c, copy_previous_plan=False, session_factory=session_factory
    ) == cycle_d
    with session_factory() as db:
        assert db.scalar(
            select(func.count()).select_from(BudgetPeriod).where(
                BudgetPeriod.id.in_([ledger["period"], cycle_b, cycle_c, cycle_d])
            )
        ) == 4
        assert db.scalar(
            select(func.count()).select_from(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == cycle_c
            )
        ) == 0
        assert db.scalar(
            select(func.count()).select_from(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == cycle_c
            )
        ) == 0


def test_next_cycle_after_anchor_change_uses_latest_existing_end(session_factory, ledger):
    with session_factory.begin() as db:
        period_two = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=0,
        )
        period_three = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 24),
            overall_limit=0,
        )
        db.add_all([period_two, period_three])
        db.flush()
        period_three_id = period_three.id
        original_boundaries = db.execute(
            select(BudgetPeriod.id, BudgetPeriod.start_date, BudgetPeriod.end_date)
            .where(BudgetPeriod.budget_config_id == 1)
            .order_by(BudgetPeriod.id)
        ).all()

    update_budget_config(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=28,
        session_factory=session_factory,
    )
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 3

    new_period_id = create_next_budget_period(
        period_three_id,
        copy_previous_plan=True,
        session_factory=session_factory,
    )
    with session_factory() as db:
        created = db.get(BudgetPeriod, new_period_id)
        assert (created.start_date, created.end_date) == (
            date(2027, 2, 28),
            date(2027, 3, 27),
        )
        assert db.execute(
            select(BudgetPeriod.id, BudgetPeriod.start_date, BudgetPeriod.end_date)
            .where(BudgetPeriod.id.in_([row.id for row in original_boundaries]))
            .order_by(BudgetPeriod.id)
        ).all() == original_boundaries
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 4

    assert create_next_budget_period(
        period_three_id,
        copy_previous_plan=True,
        session_factory=session_factory,
    ) == new_period_id
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 4


def test_next_cycle_rejects_overlapping_proposed_period(
    session_factory, ledger, monkeypatch
):
    from app.services import planning as planning_service

    with session_factory.begin() as db:
        period_two = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=0,
        )
        period_three = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2027, 1, 25),
            end_date=date(2027, 2, 24),
            overall_limit=0,
        )
        db.add_all([period_two, period_three])
        db.flush()
        period_three_id = period_three.id

    update_budget_config(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=28,
        session_factory=session_factory,
    )
    monkeypatch.setattr(
        planning_service,
        "next_budget_period_dates",
        lambda **_: (date(2027, 2, 20), date(2027, 3, 20)),
    )
    with pytest.raises(BudgetValidationError, match="overlaps existing period"):
        create_next_budget_period(
            period_three_id,
            copy_previous_plan=False,
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(BudgetPeriod)) == 3


def test_payday_change_preserves_existing_period_and_applies_to_next_cycle(session_factory, ledger):
    from app.services.settings import update_budget_config

    original = None
    with session_factory() as db:
        period = db.get(BudgetPeriod, ledger["period"])
        original = (period.start_date, period.end_date)
    update_budget_config(
        cycle_type=BudgetCycleType.PAYDAY,
        payday_anchor=28,
        session_factory=session_factory,
    )
    with session_factory() as db:
        period = db.get(BudgetPeriod, ledger["period"])
        assert (period.start_date, period.end_date) == original
    next_id = create_next_budget_period(
        ledger["period"], copy_previous_plan=False, session_factory=session_factory
    )
    with session_factory() as db:
        next_period = db.get(BudgetPeriod, next_id)
        assert (next_period.start_date, next_period.end_date) == (
            date(2026, 12, 28),
            date(2027, 1, 27),
        )


def test_historical_period_planning_is_read_only(session_factory, ledger):
    with session_factory.begin() as db:
        historical_period = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
            overall_limit=0,
        )
        db.add(historical_period)
        db.flush()
        historical_period_id = historical_period.id
    goal_id = create_savings_goal(
        name="Historical edit guard",
        account_id=ledger["reserved"],
        target_amount=1_000,
        target_date=None,
        session_factory=session_factory,
    )
    with pytest.raises(BudgetValidationError, match="Historical Budget Periods are read-only"):
        update_spending_plan(
            historical_period_id,
            category_amounts={ledger["food"]: 100},
            session_factory=session_factory,
        )
    with pytest.raises(BudgetValidationError, match="Historical Budget Periods are read-only"):
        set_savings_goal_allocation(
            goal_id,
            historical_period_id,
            planned_amount=100,
            session_factory=session_factory,
        )
    with session_factory() as db:
        assert db.get(BudgetPeriod, historical_period_id).overall_limit == 0
        assert db.get(SavingsGoalAllocation, (goal_id, historical_period_id)) is None