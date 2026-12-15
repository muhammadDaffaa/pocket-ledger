from datetime import date, timedelta
from math import ceil

from sqlalchemy import and_, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.category_defaults import CATEGORY_GUIDANCE
from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    AccountMovement,
    BudgetCategoryLimit,
    BudgetChildAllocation,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
    MovementRole,
    SavingsGoal,
    SavingsGoalAllocation,
    Transaction,
    TransactionItem,
    TransactionType,
)
from app.services.budgets import (
    BudgetValidationError,
    budget_period_dates,
    next_budget_period_dates,
)
from app.services.allocation import allocation_actuals, suggested_accounts_by_category
from app.services.settings import SettingsValidationError

# Categories that participate in ceilings / budget-vs-actual.
# Expense actuals come from expense items; Allocation actuals come
# from transfers into linked saving accounts and repayments of
# linked liabilities (see app.services.allocation). Allocation is
# excluded from expense totals everywhere.
BUDGET_CATEGORY_TYPES = (CategoryType.EXPENSE, CategoryType.ALLOCATION)

MAX_ADVISORY_PROJECTION_CYCLES = 1200


def effective_ceiling(stored_ceiling: int, allocated_total: int) -> int:
    """Ceiling rule (Alex, 14 Dec 2026): any subcategory allocation
    > 0 makes the ceiling exactly the subcategory total (auto,
    non-editable, no unallocated buffer). A manual ceiling only
    exists while every subcategory allocation is 0."""
    return allocated_total if allocated_total > 0 else stored_ceiling


def update_parent_spending_plan(
    budget_period_id: int,
    parent_category_id: int,
    *,
    parent_ceiling: int,
    child_amounts: dict[int, int],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if parent_ceiling < 0 or any(amount < 0 for amount in child_amounts.values()):
        raise BudgetValidationError("Category plan amounts cannot be negative")
    # Auto ceiling: allocations define the ceiling; a manual value
    # sent alongside them is normalized to their total so the two
    # numbers can never disagree in storage.
    parent_ceiling = effective_ceiling(
        parent_ceiling, sum(child_amounts.values()))

    with session_factory.begin() as db:
        period = (
            db.get(BudgetPeriod, budget_period_id)
            if budget_period_id is not None
            else None
        )
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        if period.end_date < date.today():
            raise BudgetValidationError("Historical Budget Periods are read-only")

        parent = db.get(Category, parent_category_id)
        if (
            parent is None
            or not parent.active
            or parent.tx_type not in BUDGET_CATEGORY_TYPES
            or parent.parent_category_id is not None
        ):
            raise BudgetValidationError(
                "Budget ceilings require an active root Expense or Allocation Category"
            )

        children = db.scalars(
            select(Category).where(
                Category.parent_category_id == parent_category_id,
                Category.active.is_(True),
                Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
            )
        ).all()
        active_child_ids = {child.id for child in children}
        if set(child_amounts) != active_child_ids:
            raise BudgetValidationError(
                "Submit an allocation for every active Subcategory"
            )

        ceiling = db.get(
            BudgetCategoryLimit,
            (budget_period_id, parent_category_id),
        )
        if parent_ceiling == 0 and ceiling is not None:
            db.delete(ceiling)
        elif parent_ceiling > 0 and ceiling is None:
            db.add(
                BudgetCategoryLimit(
                    budget_period_id=budget_period_id,
                    category_id=parent_category_id,
                    amount_limit=parent_ceiling,
                )
            )
        elif parent_ceiling > 0:
            ceiling.amount_limit = parent_ceiling

        existing_allocations = db.scalars(
            select(BudgetChildAllocation).where(
                BudgetChildAllocation.budget_period_id == budget_period_id,
                BudgetChildAllocation.child_category_id.in_(active_child_ids)
                if active_child_ids
                else False,
            )
        ).all()
        allocations_by_child = {
            allocation.child_category_id: allocation
            for allocation in existing_allocations
        }
        for child_id, amount in child_amounts.items():
            allocation = allocations_by_child.get(child_id)
            if amount == 0 and allocation is not None:
                db.delete(allocation)
            elif amount > 0 and allocation is None:
                db.add(
                    BudgetChildAllocation(
                        budget_period_id=budget_period_id,
                        child_category_id=child_id,
                        planned_amount=amount,
                    )
                )
            elif amount > 0:
                allocation.planned_amount = amount


def update_spending_plan(
    budget_period_id: int,
    *,
    category_amounts: dict[int, int],
    require_complete: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if any(amount < 0 for amount in category_amounts.values()):
        raise BudgetValidationError("Category plan amounts cannot be negative")

    with session_factory.begin() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        if period.end_date < date.today():
            raise BudgetValidationError("Historical Budget Periods are read-only")

        active_categories = db.scalars(
            select(Category).where(
                Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
                Category.active.is_(True),
            )
        ).all()
        active_ids = {category.id for category in active_categories}
        if not set(category_amounts) <= active_ids:
            raise BudgetValidationError(
                "Spending plans accept active Expense or Allocation categories only"
            )
        if require_complete and set(category_amounts) != active_ids:
            raise BudgetValidationError(
                "Submit a planned amount for every active Expense or Allocation category"
            )

        existing_limits = db.scalars(
            select(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == budget_period_id
            )
        ).all()
        limits_by_category = {limit.category_id: limit for limit in existing_limits}
        # Auto ceiling: a category with filled subcategories keeps
        # ceiling = subcategory total whatever bulk amount arrives.
        allocated_by_parent: dict[int, int] = {}
        for child, planned in db.execute(
            select(Category.parent_category_id,
                   BudgetChildAllocation.planned_amount)
            .join(Category,
                  Category.id == BudgetChildAllocation.child_category_id)
            .where(BudgetChildAllocation.budget_period_id
                   == budget_period_id)
        ).all():
            if child is not None:
                allocated_by_parent[child] = (
                    allocated_by_parent.get(child, 0) + planned)
        for category_id in active_ids:
            limit = limits_by_category.get(category_id)
            amount = effective_ceiling(
                category_amounts.get(category_id, 0),
                allocated_by_parent.get(category_id, 0))
            if amount == 0 and limit is not None:
                db.delete(limit)
            elif amount > 0 and limit is None:
                db.add(
                    BudgetCategoryLimit(
                        budget_period_id=budget_period_id,
                        category_id=category_id,
                        amount_limit=amount,
                    )
                )
            elif amount > 0:
                limit.amount_limit = amount


def get_budget_health(
    budget_period_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    with session_factory() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            return {
                "period_id": budget_period_id,
                "has_period": False,
                "parents": [],
            }

        roots = db.scalars(
            select(Category).where(
                Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
                Category.parent_category_id.is_(None),
                Category.active.is_(True),
            ).order_by(Category.name, Category.id)
        ).all()

        ceilings = dict(
            db.execute(
                select(BudgetCategoryLimit.category_id, BudgetCategoryLimit.amount_limit)
                .where(BudgetCategoryLimit.budget_period_id == budget_period_id)
            ).all()
        )
        allocations = dict(
            db.execute(
                select(BudgetChildAllocation.child_category_id, BudgetChildAllocation.planned_amount)
                .where(BudgetChildAllocation.budget_period_id == budget_period_id)
            ).all()
        )
        # Expense actuals per category (items) and Allocation actuals
        # per category (intent-tagged transfers/repayments in the
        # period window; destination account irrelevant). Kept
        # separate so expense totals never include allocation,
        # while budget progress includes both.
        expense_actuals = dict(
            db.execute(
                select(
                    TransactionItem.category_id,
                    func.coalesce(func.sum(TransactionItem.amount), 0),
                )
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == TransactionType.EXPENSE,
                    Transaction.budget_period_id == budget_period_id,
                )
                .group_by(TransactionItem.category_id)
            ).all()
        )
        alloc_actuals = allocation_actuals(
            db, start_date=period.start_date, end_date=period.end_date
        )
        links = suggested_accounts_by_category(db)

        parents = []
        for parent in roots:
            children = db.scalars(
                select(Category).where(
                    Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
                    Category.parent_category_id == parent.id,
                    Category.active.is_(True),
                ).order_by(Category.name, Category.id)
            ).all()

            expense_actual = int(expense_actuals.get(parent.id, 0) or 0) + sum(
                int(expense_actuals.get(child.id, 0) or 0)
                for child in children
                if child.tx_type is CategoryType.EXPENSE
            )
            allocation_actual = alloc_actuals.get(parent.id, 0) + sum(
                alloc_actuals.get(child.id, 0)
                for child in children
                if child.tx_type is CategoryType.ALLOCATION
            )
            actual = expense_actual + allocation_actual

            allocated = sum(
                allocations.get(child.id, 0)
                for child in children
            )
            ceiling = effective_ceiling(
                ceilings.get(parent.id, 0), allocated)
            unallocated = ceiling - allocated
            remaining = ceiling - actual

            if ceiling <= 0:
                utilization = None
                health_status = "NEUTRAL"
                width_percent = 0.0
            else:
                utilization = round(actual * 100 / ceiling, 2)
                width_percent = max(0.0, min(100.0, utilization))
                if actual < ceiling * 0.80:
                    health_status = "HEALTHY"
                elif actual <= ceiling:
                    health_status = "APPROACHING_LIMIT"
                else:
                    health_status = "OVER_BUDGET"

            if allocated < ceiling:
                allocation_status = "UNDER_ALLOCATED"
            elif allocated == ceiling:
                allocation_status = "FULLY_ALLOCATED"
            else:
                allocation_status = "OVER_ALLOCATED"

            parents.append({
                "id": parent.id,
                "name": parent.name,
                "tx_type": parent.tx_type.value,
                "ceiling": ceiling,
                "ceiling_auto": allocated > 0,
                "allocated": allocated,
                "unallocated": unallocated,
                "actual": actual,
                "expense_actual": expense_actual,
                "allocation_actual": allocation_actual,
                "suggested_accounts": links.get(parent.id, []),
                "linked_accounts": links.get(parent.id, []),
                "remaining": remaining,
                "utilization": utilization,
                "width_percent": width_percent,
                "health_status": health_status,
                "allocation_status": allocation_status,
                "children": [
                    {
                        "id": child.id,
                        "name": child.name,
                        "tx_type": child.tx_type.value,
                        "allocated": allocations.get(child.id, 0),
                        "actual": (
                            alloc_actuals.get(child.id, 0)
                            if child.tx_type is CategoryType.ALLOCATION
                            else int(expense_actuals.get(child.id, 0) or 0)
                        ),
                        "suggested_accounts": links.get(child.id, []),
                        "linked_accounts": links.get(child.id, []),
                    }
                    for child in children
                ],
            })

    return {
        "period_id": budget_period_id,
        "has_period": True,
        "parents": parents,
    }


def get_spending_plan(
    budget_period_id: int,
    *,
    include_inactive_categories: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    with session_factory() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        statement = select(Category).where(
            Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
            Category.parent_category_id.is_(None),
        )
        if not include_inactive_categories:
            statement = statement.where(Category.active.is_(True))
        categories = db.scalars(statement.order_by(Category.name)).all()
        limits = db.scalars(
            select(BudgetCategoryLimit).where(
                BudgetCategoryLimit.budget_period_id == budget_period_id
            )
        ).all()
        amounts_by_category = {
            limit.category_id: limit.amount_limit for limit in limits
        }
        actual_by_category = dict(
            db.execute(
                select(
                    TransactionItem.category_id,
                    func.coalesce(func.sum(TransactionItem.amount), 0),
                )
                .join(Transaction, Transaction.id == TransactionItem.transaction_id)
                .where(
                    Transaction.tx_type == TransactionType.EXPENSE,
                    Transaction.budget_period_id == budget_period_id,
                )
                .group_by(TransactionItem.category_id)
            ).all()
        )
        child_categories = db.scalars(
            select(Category).where(
                Category.parent_category_id.is_not(None),
                Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
            ).order_by(Category.parent_category_id, Category.name)
        ).all()
        alloc_actuals = allocation_actuals(
            db, start_date=period.start_date, end_date=period.end_date
        )
        links = suggested_accounts_by_category(db)
        child_allocations = dict(
            db.execute(
                select(
                    BudgetChildAllocation.child_category_id,
                    BudgetChildAllocation.planned_amount,
                ).where(
                    BudgetChildAllocation.budget_period_id == budget_period_id
                )
            ).all()
        )
        actual_spending = db.scalar(
            select(func.coalesce(func.sum(TransactionItem.amount), 0))
            .join(Transaction, Transaction.id == TransactionItem.transaction_id)
            .where(
                Transaction.tx_type == TransactionType.EXPENSE,
                Transaction.budget_period_id == budget_period_id,
            )
        )
        children_by_parent = {}
        for child in child_categories:
            children_by_parent.setdefault(child.parent_category_id, []).append(child)

        plan_categories = []
        for category in categories:
            children = []
            if not include_inactive_categories:
                eligible_children = [
                    child
                    for child in children_by_parent.get(category.id, [])
                    if (
                        child.active
                        or child.id in child_allocations
                        or actual_by_category.get(child.id, 0) != 0
                        or alloc_actuals.get(child.id, 0) != 0
                    )
                ]
            else:
                eligible_children = children_by_parent.get(category.id, [])
            for child in eligible_children:
                child_actual = (
                    alloc_actuals.get(child.id, 0)
                    if child.tx_type is CategoryType.ALLOCATION
                    else actual_by_category.get(child.id, 0)
                )
                child_planned = child_allocations.get(child.id, 0)
                children.append(
                    {
                        "id": child.id,
                        "name": child.name,
                        "tx_type": child.tx_type.value,
                        "active": child.active,
                        "planned": child_planned,
                        "actual_spent": child_actual,
                        "remaining": child_planned - child_actual,
                        "suggested_accounts": links.get(child.id, []),
                        "linked_accounts": links.get(child.id, []),
                    }
                )
            if category.tx_type is CategoryType.ALLOCATION:
                parent_only_actual = alloc_actuals.get(category.id, 0)
                expense_actual = 0
                allocation_actual = parent_only_actual + sum(
                    child["actual_spent"] for child in children
                    if child["tx_type"] == CategoryType.ALLOCATION.value
                )
            else:
                parent_only_actual = actual_by_category.get(category.id, 0)
                expense_actual = parent_only_actual + sum(
                    child["actual_spent"] for child in children
                    if child["tx_type"] == CategoryType.EXPENSE.value
                )
                allocation_actual = sum(
                    child["actual_spent"] for child in children
                    if child["tx_type"] == CategoryType.ALLOCATION.value
                )
            parent_actual = expense_actual + allocation_actual
            allocated_total = sum(child["planned"] for child in children)
            ceiling = effective_ceiling(
                amounts_by_category.get(category.id, 0), allocated_total)
            plan_categories.append({
                "id": category.id,
                "name": category.name,
                "tx_type": category.tx_type.value,
                "active": category.active,
                "guidance": CATEGORY_GUIDANCE.get(
                    (category.name, category.tx_type.value), ""
                ),
                "planned": ceiling,
                "ceiling_auto": allocated_total > 0,
                "allocated": allocated_total,
                "unallocated": ceiling - allocated_total,
                "parent_only_actual": parent_only_actual,
                "actual_spent": parent_actual,
                "expense_actual": expense_actual,
                "allocation_actual": allocation_actual,
                "suggested_accounts": links.get(category.id, []),
                "linked_accounts": links.get(category.id, []),
                "remaining": ceiling - parent_actual,
                "children": children,
            })
        # Planned split: Allocation root ceilings plus Allocation
        # subcategory plans under Expense roots (e.g. Car Installment
        # under Transport) are planned allocation, never spending.
        planned_allocation = sum(
            item["planned"] for item in plan_categories
            if item["tx_type"] == CategoryType.ALLOCATION.value
        ) + sum(
            child["planned"]
            for item in plan_categories
            if item["tx_type"] == CategoryType.EXPENSE.value
            for child in item["children"]
            if child["tx_type"] == CategoryType.ALLOCATION.value
        )
        planned_spending = sum(
            item["planned"] for item in plan_categories
        ) - planned_allocation
        return {
            "period_id": period.id,
            "start_date": period.start_date,
            "end_date": period.end_date,
            "planned_spending": planned_spending,
            "planned_allocation": planned_allocation,
            "actual_spending": actual_spending,
            "actual_allocation": sum(
                item["allocation_actual"] for item in plan_categories
            ),
            "categories": plan_categories,
        }


def get_planning_summary(
    budget_period_id: int,
    *,
    include_inactive_categories: bool = False,
    include_inactive_goals: bool = False,
    spending_plan: dict | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict:
    if spending_plan is None:
        spending_plan = get_spending_plan(
            budget_period_id,
            include_inactive_categories=include_inactive_categories,
            session_factory=session_factory,
        )
    active_goals = list_savings_goals(
        budget_period_id,
        include_inactive=include_inactive_goals,
        session_factory=session_factory,
    )
    planned_saving = sum(goal["planned_this_cycle"] for goal in active_goals)
    actual_saving = sum(goal["actual_this_cycle"] for goal in active_goals)
    planned_spending = spending_plan["planned_spending"]
    planned_allocation = spending_plan.get("planned_allocation", 0)
    return {
        "planned_spending": planned_spending,
        "planned_allocation": planned_allocation,
        "planned_saving": planned_saving,
        "total_planned": planned_spending + planned_allocation + planned_saving,
        "actual_allocation": spending_plan.get("actual_allocation", 0),
        "actual_saving": actual_saving,
    }


def get_period_history_summaries(
    period_ids: list[int],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict[int, dict[str, int]]:
    if not period_ids:
        return {}
    with session_factory() as db:
        # Effective ceilings: subcategory total wins when filled.
        stored_limits = db.execute(
            select(BudgetCategoryLimit.budget_period_id,
                   BudgetCategoryLimit.category_id,
                   BudgetCategoryLimit.amount_limit)
            .where(BudgetCategoryLimit.budget_period_id.in_(period_ids))
        ).all()
        allocated_rows = db.execute(
            select(BudgetChildAllocation.budget_period_id,
                   Category.parent_category_id,
                   Category.tx_type,
                   func.coalesce(
                       func.sum(BudgetChildAllocation.planned_amount), 0))
            .join(Category,
                  Category.id == BudgetChildAllocation.child_category_id)
            .where(BudgetChildAllocation.budget_period_id.in_(period_ids))
            .group_by(BudgetChildAllocation.budget_period_id,
                      Category.parent_category_id, Category.tx_type)
        ).all()
        allocated_map: dict[tuple[int, int], int] = {}
        allocated_alloc_child: dict[tuple[int, int], int] = {}
        for pid, parent, child_type, total in allocated_rows:
            if parent is None:
                continue
            allocated_map[(pid, parent)] = (
                allocated_map.get((pid, parent), 0) + total)
            if child_type is CategoryType.ALLOCATION:
                allocated_alloc_child[(pid, parent)] = (
                    allocated_alloc_child.get((pid, parent), 0) + total)
        category_types = dict(
            db.execute(select(Category.id, Category.tx_type)).all()
        )
        planned_spending: dict[int, int] = {}
        planned_allocation: dict[int, int] = {}

        def _add_planned(pid, category_id, ceiling):
            alloc_child = allocated_alloc_child.get((pid, category_id), 0)
            if category_types.get(category_id) is CategoryType.ALLOCATION:
                planned_allocation[pid] = (
                    planned_allocation.get(pid, 0) + ceiling)
            else:
                planned_allocation[pid] = (
                    planned_allocation.get(pid, 0) + alloc_child)
                planned_spending[pid] = (
                    planned_spending.get(pid, 0) + ceiling - alloc_child)

        seen_categories = set()
        for pid, category_id, amount_limit in stored_limits:
            _add_planned(pid, category_id, effective_ceiling(
                amount_limit, allocated_map.get((pid, category_id), 0)))
            seen_categories.add((pid, category_id))
        for (pid, parent), total in allocated_map.items():
            if total > 0 and (pid, parent) not in seen_categories:
                _add_planned(pid, parent, total)
        periods_by_id = {
            period.id: period
            for period in db.scalars(
                select(BudgetPeriod).where(BudgetPeriod.id.in_(period_ids))
            ).all()
        }
        actual_allocation = {
            pid: sum(allocation_actuals(
                db, start_date=period.start_date,
                end_date=period.end_date).values())
            for pid, period in periods_by_id.items()
        }
        actual_spending = dict(
            db.execute(
                select(
                    Transaction.budget_period_id,
                    func.coalesce(func.sum(TransactionItem.amount), 0),
                )
                .join(TransactionItem, TransactionItem.transaction_id == Transaction.id)
                .where(
                    Transaction.budget_period_id.in_(period_ids),
                    Transaction.tx_type == TransactionType.EXPENSE,
                )
                .group_by(Transaction.budget_period_id)
            ).all()
        )
        planned_saving = dict(
            db.execute(
                select(
                    SavingsGoalAllocation.budget_period_id,
                    func.coalesce(func.sum(SavingsGoalAllocation.planned_amount), 0),
                )
                .where(SavingsGoalAllocation.budget_period_id.in_(period_ids))
                .group_by(SavingsGoalAllocation.budget_period_id)
            ).all()
        )
        actual_saving = dict(
            db.execute(
                select(
                    BudgetPeriod.id,
                    func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                )
                .join(
                    Transaction,
                    and_(
                        Transaction.tx_date >= BudgetPeriod.start_date,
                        Transaction.tx_date <= BudgetPeriod.end_date,
                        Transaction.tx_type == TransactionType.TRANSFER,
                    ),
                )
                .join(AccountMovement, AccountMovement.transaction_id == Transaction.id)
                .join(SavingsGoal, SavingsGoal.account_id == AccountMovement.account_id)
                .where(
                    BudgetPeriod.id.in_(period_ids),
                    AccountMovement.role == MovementRole.DESTINATION,
                    AccountMovement.balance_delta > 0,
                )
                .group_by(BudgetPeriod.id)
            ).all()
        )

    summaries = {}
    for period_id in period_ids:
        spending = planned_spending.get(period_id, 0)
        allocation = planned_allocation.get(period_id, 0)
        saving = planned_saving.get(period_id, 0)
        summaries[period_id] = {
            "planned_spending": spending,
            "planned_allocation": allocation,
            "actual_spending": actual_spending.get(period_id, 0),
            "actual_allocation": actual_allocation.get(period_id, 0),
            "planned_saving": saving,
            "actual_saving": actual_saving.get(period_id, 0),
            "total_planned": spending + allocation + saving,
        }
    return summaries


def create_next_budget_period(
    previous_period_id: int,
    *,
    copy_previous_plan: bool,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    with session_factory.begin() as db:
        previous = db.get(BudgetPeriod, previous_period_id)
        if previous is None:
            raise BudgetValidationError("Previous Budget Period does not exist")
        config = db.get(BudgetConfig, previous.budget_config_id)
        if config is None or not config.active:
            raise BudgetValidationError("An active Budget Cycle is required")

        already_created = db.scalar(
            select(BudgetPeriod)
            .where(
                BudgetPeriod.budget_config_id == config.id,
                BudgetPeriod.start_date > previous.end_date,
            )
            .order_by(BudgetPeriod.start_date, BudgetPeriod.id)
            .limit(1)
        )
        if already_created is not None:
            return already_created.id

        latest_period = db.scalar(
            select(BudgetPeriod)
            .where(BudgetPeriod.budget_config_id == config.id)
            .order_by(
                BudgetPeriod.end_date.desc(),
                BudgetPeriod.start_date.desc(),
                BudgetPeriod.id.desc(),
            )
            .limit(1)
        )
        if latest_period is None:
            raise BudgetValidationError("An existing Budget Period is required")

        start_date, end_date = next_budget_period_dates(
            previous_end_date=latest_period.end_date,
            cycle_type=config.cycle_type,
            payday_anchor=config.payday_anchor,
        )
        overlapping_period = db.scalar(
            select(BudgetPeriod)
            .where(
                BudgetPeriod.budget_config_id == config.id,
                BudgetPeriod.start_date <= end_date,
                BudgetPeriod.end_date >= start_date,
            )
            .order_by(BudgetPeriod.start_date, BudgetPeriod.id)
            .limit(1)
        )
        if overlapping_period is not None:
            raise BudgetValidationError(
                "Proposed Budget Period overlaps existing period "
                f"{overlapping_period.start_date}–{overlapping_period.end_date}"
            )
        if start_date <= latest_period.end_date:
            raise BudgetValidationError(
                "Next Budget Period must start after the latest existing period ends"
            )

        period = db.scalar(
            select(BudgetPeriod).where(
                BudgetPeriod.budget_config_id == config.id,
                BudgetPeriod.start_date == start_date,
            )
        )
        if period is not None:
            return period.id

        period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=start_date,
            end_date=end_date,
            overall_limit=0,
        )
        db.add(period)
        db.flush()

        if copy_previous_plan:
            prior_limits = db.scalars(
                select(BudgetCategoryLimit)
                .join(
                    Category,
                    Category.id == BudgetCategoryLimit.category_id,
                )
                .where(
                    BudgetCategoryLimit.budget_period_id == latest_period.id,
                    BudgetCategoryLimit.amount_limit > 0,
                    Category.parent_category_id.is_(None),
                    Category.active.is_(True),
                    Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
                )
            ).all()
            prior_child_allocations = db.scalars(
                select(BudgetChildAllocation)
                .join(
                    Category,
                    Category.id == BudgetChildAllocation.child_category_id,
                )
                .where(
                    BudgetChildAllocation.budget_period_id == latest_period.id,
                    BudgetChildAllocation.planned_amount > 0,
                    Category.parent_category_id.is_not(None),
                    Category.active.is_(True),
                    Category.tx_type.in_(BUDGET_CATEGORY_TYPES),
                )
            ).all()
            valid_parent_ids = {
                allocation.category_id for allocation in prior_limits
            }
            child_categories = {
                category.id: category
                for category in db.scalars(
                    select(Category).where(
                        Category.id.in_(
                            {
                                allocation.child_category_id
                                for allocation in prior_child_allocations
                            }
                        )
                    )
                ).all()
            } if prior_child_allocations else {}
            prior_child_allocations = [
                allocation
                for allocation in prior_child_allocations
                if child_categories[allocation.child_category_id].parent_category_id
                in valid_parent_ids
            ]
            prior_savings = db.scalars(
                select(SavingsGoalAllocation).where(
                    SavingsGoalAllocation.budget_period_id == latest_period.id
                )
            ).all()
            copied_allocated: dict[int, int] = {}
            for child_alloc in prior_child_allocations:
                parent_id = child_categories[
                    child_alloc.child_category_id].parent_category_id
                copied_allocated[parent_id] = (
                    copied_allocated.get(parent_id, 0)
                    + child_alloc.planned_amount)
            db.add_all(
                [
                    BudgetCategoryLimit(
                        budget_period_id=period.id,
                        category_id=allocation.category_id,
                        amount_limit=effective_ceiling(
                            allocation.amount_limit,
                            copied_allocated.get(allocation.category_id, 0)),
                    )
                    for allocation in prior_limits
                ]
            )
            db.add_all(
                [
                    BudgetChildAllocation(
                        budget_period_id=period.id,
                        child_category_id=allocation.child_category_id,
                        planned_amount=allocation.planned_amount,
                    )
                    for allocation in prior_child_allocations
                ]
            )
            db.add_all(
                [
                    SavingsGoalAllocation(
                        budget_period_id=period.id,
                        savings_goal_id=allocation.savings_goal_id,
                        planned_amount=allocation.planned_amount,
                    )
                    for allocation in prior_savings
                ]
            )
        return period.id


MAX_FUTURE_BUDGET_PERIODS = 3


def create_next_planning_period(
    *,
    reference_date: date,
    copy_previous_plan: bool = True,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    """Create the cycle after the latest existing period.

    Works from a planning-ahead-first state (only future period(s), no
    period covering ``reference_date`` yet): the base is the latest
    period that exists, not the active one. At most
    ``MAX_FUTURE_BUDGET_PERIODS`` periods may start after
    ``reference_date``; beyond that a clear validation error is raised
    and nothing is created.
    """
    with session_factory() as db:
        periods = db.scalars(
            select(BudgetPeriod).order_by(
                BudgetPeriod.start_date, BudgetPeriod.id
            )
        ).all()
        if not periods:
            raise BudgetValidationError(
                "Create the first budget period before planning ahead."
            )
        future_count = sum(
            1 for period in periods if period.start_date > reference_date
        )
        latest_id = max(
            periods, key=lambda period: (period.end_date, period.start_date, period.id)
        ).id
    if future_count >= MAX_FUTURE_BUDGET_PERIODS:
        raise BudgetValidationError(
            f"You can plan at most {MAX_FUTURE_BUDGET_PERIODS} periods ahead."
        )
    return create_next_budget_period(
        latest_id,
        copy_previous_plan=copy_previous_plan,
        session_factory=session_factory,
    )


def _budget_periods_with_expenses(
    db: Session,
    period_ids: set[int],
) -> set[int]:
    if not period_ids:
        return set()
    referenced = set(
        db.scalars(
            select(Transaction.budget_period_id).where(
                Transaction.budget_period_id.in_(period_ids),
                Transaction.tx_type == TransactionType.EXPENSE,
            )
        ).all()
    )
    return referenced


def get_deletable_budget_period_ids(
    period_ids: list[int],
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> set[int]:
    candidate_ids = set(period_ids)
    if not candidate_ids:
        return set()
    with session_factory() as db:
        existing_ids = set(
            db.scalars(
                select(BudgetPeriod.id).where(BudgetPeriod.id.in_(candidate_ids))
            ).all()
        )
        periods_with_expenses = _budget_periods_with_expenses(db, existing_ids)
        return existing_ids - periods_with_expenses


def delete_budget_period(
    budget_period_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        periods_with_expenses = _budget_periods_with_expenses(db, {budget_period_id})
        if budget_period_id in periods_with_expenses:
            raise BudgetValidationError(
                "Budget period has Expense history and cannot be deleted"
            )
        db.execute(
            delete(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == budget_period_id
            )
        )
        db.delete(period)


def create_savings_goal(
    *,
    name: str,
    account_id: int,
    target_amount: int,
    target_date: date | None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> int:
    normalized_name = name.strip()
    if not normalized_name:
        raise SettingsValidationError("Savings goal name is required")
    if target_amount <= 0:
        raise SettingsValidationError("Target amount must be positive")
    with session_factory.begin() as db:
        account = db.get(Account, account_id)
        if (
            account is None
            or not account.active
            or account.kind is not AccountKind.ASSET
        ):
            raise SettingsValidationError(
                "Savings goals must link to an active Asset account"
            )
        account.is_reserved = True
        goal = SavingsGoal(
                    name=normalized_name,
            account_id=account_id,
            target_amount=target_amount,
            target_date=target_date,
            active=True,
        )
        db.add(goal)
        db.flush()
        goal_id = goal.id
    return goal_id


def set_savings_goal_allocation(
    savings_goal_id: int,
    budget_period_id: int,
    *,
    planned_amount: int,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if planned_amount < 0:
        raise BudgetValidationError("Planned amount cannot be negative")
    with session_factory.begin() as db:
        goal = db.get(SavingsGoal, savings_goal_id)
        if goal is None or not goal.active:
            raise SettingsValidationError("Active savings goal does not exist")
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        if period.end_date < date.today():
            raise BudgetValidationError("Historical Budget Periods are read-only")
        allocation = db.get(SavingsGoalAllocation, (savings_goal_id, budget_period_id))
        if allocation is None:
            db.add(
                SavingsGoalAllocation(
                    savings_goal_id=savings_goal_id,
                    budget_period_id=budget_period_id,
                    planned_amount=planned_amount,
                )
            )
        else:
            allocation.planned_amount = planned_amount


def update_savings_plan(
    budget_period_id: int,
    *,
    goal_amounts: dict[int, int],
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    if any(not isinstance(amount, int) or amount < 0 for amount in goal_amounts.values()):
        raise BudgetValidationError("Savings plan amounts must be nonnegative whole numbers")

    with session_factory.begin() as db:
        period = db.get(BudgetPeriod, budget_period_id)
        if period is None:
            raise BudgetValidationError("Budget period does not exist")
        if period.end_date < date.today():
            raise BudgetValidationError("Historical Budget Periods are read-only")

        active_goal_ids = set(
            db.scalars(select(SavingsGoal.id).where(SavingsGoal.active.is_(True))).all()
        )
        if set(goal_amounts) != active_goal_ids:
            raise BudgetValidationError(
                "Submit a planned amount for every active Savings Goal"
            )

        allocations = db.scalars(
            select(SavingsGoalAllocation).where(
                SavingsGoalAllocation.budget_period_id == budget_period_id,
                SavingsGoalAllocation.savings_goal_id.in_(active_goal_ids),
            )
        ).all() if active_goal_ids else []
        allocations_by_goal = {
            allocation.savings_goal_id: allocation for allocation in allocations
        }
        for goal_id, amount in goal_amounts.items():
            allocation = allocations_by_goal.get(goal_id)
            if allocation is None:
                db.add(
                    SavingsGoalAllocation(
                        savings_goal_id=goal_id,
                        budget_period_id=budget_period_id,
                        planned_amount=amount,
                    )
                )
            else:
                allocation.planned_amount = amount


def update_savings_goal_active(
    savings_goal_id: int,
    *,
    active: bool,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        goal = db.get(SavingsGoal, savings_goal_id)
        if goal is None:
            raise SettingsValidationError("Savings goal does not exist")
        goal.active = active


def get_savings_goal_lifecycle_permissions(
    savings_goal_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> dict[str, bool]:
    with session_factory() as db:
        goal = db.get(SavingsGoal, savings_goal_id)
        if goal is None:
            return {"can_delete": False, "can_reassign_account": False}
        account = db.get(Account, goal.account_id)
        has_allocations = db.scalar(
            select(SavingsGoalAllocation.savings_goal_id)
            .where(SavingsGoalAllocation.savings_goal_id == savings_goal_id)
            .limit(1)
        ) is not None
        has_account_movements = db.scalar(
            select(AccountMovement.id)
            .where(AccountMovement.account_id == goal.account_id)
            .limit(1)
        ) is not None
        has_opening_value = account is None or account.opening_balance != 0
        permitted = not (has_allocations or has_account_movements or has_opening_value)
        return {"can_delete": permitted, "can_reassign_account": permitted}


def update_savings_goal(
    savings_goal_id: int,
    *,
    name: str,
    account_id: int | None,
    target_amount: int,
    target_date: date | None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    normalized_name = name.strip()
    if not normalized_name:
        raise SettingsValidationError("Savings goal name is required")
    if target_amount <= 0:
        raise SettingsValidationError("Target amount must be positive")

    with session_factory.begin() as db:
        goal = db.get(SavingsGoal, savings_goal_id)
        if goal is None:
            raise SettingsValidationError("Savings goal does not exist")

        if account_id is not None and account_id != goal.account_id:
            current_account = db.get(Account, goal.account_id)
            has_allocations = db.scalar(
                select(SavingsGoalAllocation.savings_goal_id)
                .where(SavingsGoalAllocation.savings_goal_id == savings_goal_id)
                .limit(1)
            ) is not None
            has_account_movements = db.scalar(
                select(AccountMovement.id)
                .where(AccountMovement.account_id == goal.account_id)
                .limit(1)
            ) is not None
            if (
                current_account is None
                or current_account.opening_balance != 0
                or has_allocations
                or has_account_movements
            ):
                raise SettingsValidationError(
                    "Linked Savings Asset cannot be changed after opening value, allocation, or account history exists; deactivate the goal instead"
                )

            destination = db.get(Account, account_id)
            if (
                destination is None
                or not destination.active
                or destination.kind is not AccountKind.ASSET
            ):
                raise SettingsValidationError(
                    "Savings goals must link to an active Asset account"
                )
            destination_has_movements = db.scalar(
                select(AccountMovement.id)
                .where(AccountMovement.account_id == account_id)
                .limit(1)
            ) is not None
            if destination.opening_balance != 0 or destination_has_movements:
                raise SettingsValidationError(
                    "Savings Asset reassignment requires a zero-balance account with no movement history"
                )
            other_goal = db.scalar(
                select(SavingsGoal.id)
                .where(
                    SavingsGoal.account_id == account_id,
                    SavingsGoal.id != savings_goal_id,
                )
                .limit(1)
            )
            if other_goal is not None:
                raise SettingsValidationError(
                    "Savings Asset is already linked to another Savings Goal"
                )
            destination.is_reserved = True
            goal.account_id = account_id

        goal.name = normalized_name
        goal.target_amount = target_amount
        goal.target_date = target_date


def delete_savings_goal(
    savings_goal_id: int,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> None:
    with session_factory.begin() as db:
        goal = db.get(SavingsGoal, savings_goal_id)
        if goal is None:
            raise SettingsValidationError("Savings goal does not exist")
        has_allocations = db.scalar(
            select(SavingsGoalAllocation.budget_period_id)
            .where(SavingsGoalAllocation.savings_goal_id == savings_goal_id)
            .limit(1)
        )
        has_account_movements = db.scalar(
            select(AccountMovement.id)
            .where(AccountMovement.account_id == goal.account_id)
            .limit(1)
        )
        linked_account = db.get(Account, goal.account_id)
        has_opening_value = linked_account is None or linked_account.opening_balance != 0
        if has_allocations or has_account_movements or has_opening_value:
            raise SettingsValidationError(
                "Savings goal has allocation or linked-account history; deactivate it instead of deleting it"
            )
        db.delete(goal)


def _periods_until_target(
    *,
    start_date: date,
    end_date: date,
    target_date: date,
    cycle_type: BudgetCycleType,
    payday_anchor: int | None,
) -> tuple[int, date]:
    if target_date < start_date:
        return 0, end_date
    count = 0
    current_start = start_date
    current_end = end_date
    last_end = end_date
    while current_start <= target_date:
        count += 1
        last_end = current_end
        if count > 1200:
            break
        current_start, current_end = budget_period_dates(
            cycle_type=cycle_type,
            payday_anchor=payday_anchor,
            reference_date=current_end + timedelta(days=1),
        )
    return count, last_end


def list_savings_goals(
    budget_period_id: int | None,
    *,
    include_inactive: bool = False,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> list[dict]:
    with session_factory() as db:
        period = (
            db.get(BudgetPeriod, budget_period_id)
            if budget_period_id is not None
            else None
        )
        config = db.get(BudgetConfig, 1)
        statement = select(SavingsGoal).order_by(SavingsGoal.created_at, SavingsGoal.id)
        if not include_inactive:
            statement = statement.where(SavingsGoal.active.is_(True))
        goals = db.scalars(statement).all()
        if not goals:
            return []

        goal_ids = {goal.id for goal in goals}
        account_ids = {goal.account_id for goal in goals}
        accounts = {
            account.id: account
            for account in db.scalars(
                select(Account).where(Account.id.in_(account_ids))
            ).all()
        }
        movement_totals = dict(
            db.execute(
                select(
                    AccountMovement.account_id,
                    func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                )
                .where(AccountMovement.account_id.in_(account_ids))
                .group_by(AccountMovement.account_id)
            ).all()
        )
        actual_totals = (
            dict(
                db.execute(
                    select(
                        AccountMovement.account_id,
                        func.coalesce(func.sum(AccountMovement.balance_delta), 0),
                    )
                    .join(
                        Transaction,
                        Transaction.id == AccountMovement.transaction_id,
                    )
                    .where(
                        AccountMovement.account_id.in_(account_ids),
                        AccountMovement.role == MovementRole.DESTINATION,
                        AccountMovement.balance_delta > 0,
                        Transaction.tx_type == TransactionType.TRANSFER,
                        Transaction.tx_date >= period.start_date,
                        Transaction.tx_date <= period.end_date,
                    )
                    .group_by(AccountMovement.account_id)
                ).all()
            )
            if period is not None
            else {}
        )
        allocations = (
            db.scalars(
                select(SavingsGoalAllocation).where(
                    SavingsGoalAllocation.savings_goal_id.in_(goal_ids),
                    SavingsGoalAllocation.budget_period_id == budget_period_id,
                )
            ).all()
            if period is not None
            else []
        )
        allocations_by_goal = {
            allocation.savings_goal_id: allocation for allocation in allocations
        }
        result = []
        for goal in goals:
            account = accounts[goal.account_id]
            current_saved = account.opening_balance + movement_totals.get(
                goal.account_id, 0
            )
            actual_this_cycle = actual_totals.get(goal.account_id, 0)
            allocation = allocations_by_goal.get(goal.id)
            planned_this_cycle = allocation.planned_amount if allocation else 0
            remaining_target = max(goal.target_amount - current_saved, 0)
            progress = min(max(current_saved * 100 / goal.target_amount, 0), 100)
            remaining_cycles = None
            suggested_amount = None
            estimated_completion = None
            if goal.target_date is not None and period is not None and config is not None:
                remaining_cycles, _ = _periods_until_target(
                    start_date=period.start_date,
                    end_date=period.end_date,
                    target_date=goal.target_date,
                    cycle_type=config.cycle_type,
                    payday_anchor=config.payday_anchor,
                )
                suggested_amount = (
                    ceil(remaining_target / remaining_cycles)
                    if remaining_cycles and remaining_target
                    else 0
                )
                if remaining_target == 0:
                    estimated_completion = date.today()
                elif planned_this_cycle > 0:
                    cycles_at_plan = ceil(remaining_target / planned_this_cycle)
                    if cycles_at_plan <= MAX_ADVISORY_PROJECTION_CYCLES:
                        estimated_completion = period.end_date
                        for _ in range(cycles_at_plan - 1):
                            _, estimated_completion = budget_period_dates(
                                cycle_type=config.cycle_type,
                                payday_anchor=config.payday_anchor,
                                reference_date=estimated_completion + timedelta(days=1),
                            )
            result.append(
                {
                    "id": goal.id,
                    "name": goal.name,
                    "active": goal.active,
                    "account_id": account.id,
                    "account_name": account.name,
                    "target_amount": goal.target_amount,
                    "target_date": goal.target_date,
                    "current_saved": current_saved,
                    "remaining_to_target": remaining_target,
                    "progress_percent": progress,
                    "planned_this_cycle": planned_this_cycle,
                    "actual_this_cycle": actual_this_cycle,
                    "remaining_this_cycle": planned_this_cycle - actual_this_cycle,
                    "remaining_cycles": remaining_cycles,
                    "suggested_amount_per_cycle": suggested_amount,
                    "estimated_completion": estimated_completion,
                    "projection_advisory": True,
                }
            )
        return result