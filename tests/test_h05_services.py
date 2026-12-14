import pytest
from sqlalchemy import func, select
from datetime import date

from app.models.domain import (
    BudgetChildAllocation,
    Category,
    CategoryType,
    Transaction,
    TransactionItem,
)
from app.services.budgets import BudgetValidationError
from app.services.kpis import get_kpis
from app.services.planning import (
    create_next_budget_period,
    get_spending_plan,
    update_parent_spending_plan,
)
from app.services.settings import (
    SettingsValidationError,
    create_category,
    delete_category,
    update_category_active,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    TransactionValidationError,
    create_expense,
)


def test_h05_category_service_lifecycle_and_hierarchy_validation(
    session_factory, ledger
):
    child_a = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    parent_b = create_category(
        name="Baby Needs",
        tx_type=CategoryType.EXPENSE,
        session_factory=session_factory,
    )
    child_b = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=parent_b,
        session_factory=session_factory,
    )

    assert child_a != child_b

    with pytest.raises(SettingsValidationError):
        create_category(
            name="Susu",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=ledger["food"],
            session_factory=session_factory,
        )

    with pytest.raises(SettingsValidationError):
        create_category(
            name="Invalid Income Child",
            tx_type=CategoryType.INCOME,
            parent_category_id=ledger["food"],
            session_factory=session_factory,
        )

    with pytest.raises(SettingsValidationError):
        create_category(
            name="Grandchild",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=child_a,
            session_factory=session_factory,
        )

    with pytest.raises(SettingsValidationError):
        delete_category(ledger["food"], session_factory=session_factory)

    update_category_active(
        child_a,
        active=False,
        session_factory=session_factory,
    )
    with session_factory() as session:
        assert session.get(Category, child_a).active is False
        assert session.get(Category, child_a).parent_category_id == ledger["food"]


def test_parent_plan_save_is_complete_atomic_and_missing_row_is_zero(
    session_factory, ledger
):
    susu = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    pampers = create_category(
        name="Pampers",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )

    update_parent_spending_plan(
        ledger["period"],
        ledger["food"],
        parent_ceiling=1_500_000,
        child_amounts={susu: 500_000, pampers: 0},
        session_factory=session_factory,
    )
    with session_factory() as session:
        assert session.get(
            BudgetChildAllocation,
            (ledger["period"], susu),
        ).planned_amount == 500_000
        assert session.get(
            BudgetChildAllocation,
            (ledger["period"], pampers),
        ) is None

    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    food = next(item for item in plan["categories"] if item["id"] == ledger["food"])
    assert food["planned"] == 500_000
    assert food["ceiling_auto"] is True
    assert food["allocated"] == 500_000
    assert food["unallocated"] == 0
    assert {child["name"]: child["planned"] for child in food["children"]} == {
        "Pampers": 0,
        "Susu": 500_000,
    }

    # Manual ceiling below/above the total normalizes to the total.
    update_parent_spending_plan(
        ledger["period"],
        ledger["food"],
        parent_ceiling=100,
        child_amounts={susu: 80, pampers: 30},
        session_factory=session_factory,
    )
    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    food = next(item for item in plan["categories"] if item["id"] == ledger["food"])
    assert food["planned"] == 110
    update_parent_spending_plan(
        ledger["period"],
        ledger["food"],
        parent_ceiling=500_000,
        child_amounts={susu: 500_000, pampers: 0},
        session_factory=session_factory,
    )

    with pytest.raises(BudgetValidationError, match="every active Subcategory"):
        update_parent_spending_plan(
            ledger["period"],
            ledger["food"],
            parent_ceiling=100,
            child_amounts={susu: 50},
            session_factory=session_factory,
        )

    with session_factory() as session:
        assert session.get(
            BudgetChildAllocation,
            (ledger["period"], susu),
        ).planned_amount == 500_000
        assert session.scalar(
            select(func.count()).select_from(Transaction)
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(TransactionItem)
        ) == 0


def test_child_classification_counts_once_and_validates_parent_relationship(
    session_factory, ledger
):
    susu = create_category(
        name="Susu",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    transaction_id = create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[
            ItemInput(
                category_id=susu,
                parent_category_id=ledger["food"],
                amount=120_000,
            )
        ],
        payments=[PaymentInput(ledger["bank"], 120_000)],
        session_factory=session_factory,
    )

    plan = get_spending_plan(ledger["period"], session_factory=session_factory)
    food = next(item for item in plan["categories"] if item["id"] == ledger["food"])
    susu_plan = next(child for child in food["children"] if child["id"] == susu)
    assert susu_plan["actual_spent"] == 120_000
    assert food["parent_only_actual"] == 0
    assert food["actual_spent"] == 120_000
    assert get_kpis(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        session_factory=session_factory,
    ).spending == 120_000

    with session_factory() as session:
        item = session.scalar(
            select(TransactionItem).where(
                TransactionItem.transaction_id == transaction_id
            )
        )
        assert item.category_id == susu

    with pytest.raises(
        TransactionValidationError,
        match="requires a parent|does not belong",
    ):
        create_expense(
            tx_date=date(2026, 11, 26),
            budget_period_id=ledger["period"],
            items=[ItemInput(category_id=susu, amount=1)],
            payments=[PaymentInput(ledger["bank"], 1)],
            session_factory=session_factory,
        )

    with pytest.raises(TransactionValidationError, match="does not belong"):
        create_expense(
            tx_date=date(2026, 11, 26),
            budget_period_id=ledger["period"],
            items=[
                ItemInput(
                    category_id=susu,
                    parent_category_id=ledger["household"],
                    amount=1,
                )
            ],
            payments=[PaymentInput(ledger["bank"], 1)],
            session_factory=session_factory,
        )


def test_copy_previous_copies_only_valid_planned_hierarchy(
    session_factory, ledger
):
    active_child = create_category(
        name="Active Child",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    inactive_child = create_category(
        name="Inactive Child",
        tx_type=CategoryType.EXPENSE,
        parent_category_id=ledger["food"],
        session_factory=session_factory,
    )
    update_parent_spending_plan(
        ledger["period"],
        ledger["food"],
        parent_ceiling=1_000,
        child_amounts={active_child: 600, inactive_child: 200},
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ledger["period"],
        items=[
            ItemInput(
                category_id=active_child,
                parent_category_id=ledger["food"],
                amount=300,
            )
        ],
        payments=[PaymentInput(ledger["bank"], 300)],
        session_factory=session_factory,
    )
    update_category_active(
        inactive_child,
        active=False,
        session_factory=session_factory,
    )

    next_period = create_next_budget_period(
        ledger["period"],
        copy_previous_plan=True,
        session_factory=session_factory,
    )
    assert create_next_budget_period(
        ledger["period"],
        copy_previous_plan=True,
        session_factory=session_factory,
    ) == next_period

    with session_factory() as session:
        assert session.get(
            BudgetChildAllocation,
            (next_period, active_child),
        ).planned_amount == 600
        assert session.get(
            BudgetChildAllocation,
            (next_period, inactive_child),
        ) is None
    source = get_spending_plan(
        ledger["period"],
        include_inactive_categories=True,
        session_factory=session_factory,
    )
    copied = get_spending_plan(next_period, session_factory=session_factory)
    source_food = next(
        item for item in source["categories"] if item["id"] == ledger["food"]
    )
    copied_food = next(
        item for item in copied["categories"] if item["id"] == ledger["food"]
    )
    # Auto ceiling: source total 800 (600 active + 200 inactive
    # allocation), copied plan keeps only the active 600.
    assert source_food["planned"] == 800
    assert copied_food["planned"] == 600
    assert source_food["actual_spent"] == 300
    assert copied_food["actual_spent"] == 0
    assert copied_food["allocated"] == 600
