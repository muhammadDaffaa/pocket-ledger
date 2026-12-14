"""Journey tests for the planning-ahead-first budget setup (12 Dec 2026).

Alex's Production state was future-only: payday 25, one period
2026-12-25..2027-01-24 with an overall limit, no period covering
2026-12-12, no ceilings. Creating the next cycle was impossible and
"create active period" returned the future period again. These tests
pin the whole journey, not the pieces.
"""
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

import app.api.miniapp as miniapp
from app.models.domain import (
    BudgetCategoryLimit,
    BudgetChildAllocation,
    BudgetPeriod,
    Category,
    CategoryType,
)
from app.services.budgets import BudgetValidationError, ensure_active_budget_period
from app.services.planning import (
    create_next_planning_period,
    get_budget_health,
)
from app.services.transactions import ItemInput, PaymentInput, create_expense

TODAY = date(2026, 12, 12)


def _future_only(session_factory, overall=6_000_000):
    """Replace the fixture period with Alex's future-only state."""
    with session_factory.begin() as db:
        for period in db.scalars(select(BudgetPeriod)).all():
            db.delete(period)
        db.flush()
        future = BudgetPeriod(
            budget_config_id=1,
            start_date=date(2026, 12, 25),
            end_date=date(2027, 1, 24),
            overall_limit=overall,
        )
        db.add(future)
        db.flush()
        return future.id


def _periods(session_factory):
    with session_factory() as db:
        return [
            (p.start_date, p.end_date, p.overall_limit)
            for p in db.scalars(
                select(BudgetPeriod).order_by(BudgetPeriod.start_date)
            ).all()
        ]


def test_future_only_can_plan_next_cycles_until_cap(session_factory, ledger):
    _future_only(session_factory)
    create_next_planning_period(reference_date=TODAY, session_factory=session_factory)
    create_next_planning_period(reference_date=TODAY, session_factory=session_factory)
    assert _periods(session_factory) == [
        (date(2026, 12, 25), date(2027, 1, 24), 6_000_000),
        (date(2027, 1, 25), date(2027, 2, 24), 0),
        (date(2027, 2, 25), date(2027, 3, 24), 0),
    ]
    with pytest.raises(BudgetValidationError, match="at most 3 periods ahead"):
        create_next_planning_period(
            reference_date=TODAY, session_factory=session_factory
        )
    assert len(_periods(session_factory)) == 3


def test_create_active_with_future_period_present(session_factory, ledger):
    future_id = _future_only(session_factory)
    active_id = ensure_active_budget_period(
        reference_date=TODAY, session_factory=session_factory
    )
    assert active_id != future_id
    assert _periods(session_factory) == [
        (date(2026, 11, 25), date(2026, 12, 24), 0),
        (date(2026, 12, 25), date(2027, 1, 24), 6_000_000),
    ]
    assert ensure_active_budget_period(
        reference_date=TODAY, session_factory=session_factory
    ) == active_id
    create_next_planning_period(reference_date=TODAY, session_factory=session_factory)
    create_next_planning_period(reference_date=TODAY, session_factory=session_factory)
    assert [p[0] for p in _periods(session_factory)] == [
        date(2026, 11, 25),
        date(2026, 12, 25),
        date(2027, 1, 25),
        date(2027, 2, 25),
    ]
    with pytest.raises(BudgetValidationError, match="at most 3 periods ahead"):
        create_next_planning_period(
            reference_date=TODAY, session_factory=session_factory
        )


def _food_with_child(session_factory, ledger):
    with session_factory.begin() as db:
        child = Category(
            name="Groceries",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=ledger["food"],
        )
        db.add(child)
        db.flush()
        return child.id


@pytest.fixture
def _miniapp_writes(monkeypatch):
    monkeypatch.setattr(miniapp, "_authorize", lambda _data: None)
    monkeypatch.setattr(miniapp, "_require_writes", lambda: None)


def test_budget_plan_one_atomic_save(session_factory, ledger, _miniapp_writes):
    child_id = _food_with_child(session_factory, ledger)
    result = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"],
            ceiling=500_000,
            allocations={str(child_id): 200_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    # Auto ceiling: filled subcategory locks ceiling to its total,
    # the manual 500_000 buffer is normalized away.
    assert result["ceiling"] == 200_000
    assert result["ceiling_auto"] is True
    assert result["allocated"] == 200_000
    assert result["unallocated"] == 0
    with session_factory() as db:
        limit = db.get(BudgetCategoryLimit, (ledger["period"], ledger["food"]))
        alloc = db.get(BudgetChildAllocation, (ledger["period"], child_id))
        assert limit.amount_limit == 200_000
        assert alloc.planned_amount == 200_000


def test_budget_plan_manual_ceiling_normalized_to_subcategory_total(
    session_factory, ledger, _miniapp_writes
):
    """Auto ceiling: a manual ceiling sent with filled subcategories
    (smaller or larger) never disagrees with their total in storage."""
    child_id = _food_with_child(session_factory, ledger)
    result = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"],
            ceiling=100_000,
            allocations={str(child_id): 200_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert result["ceiling"] == 200_000
    assert result["ceiling_auto"] is True
    assert result["unallocated"] == 0
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (ledger["period"], ledger["food"])
        ).amount_limit == 200_000
        assert db.get(
            BudgetChildAllocation, (ledger["period"], child_id)
        ).planned_amount == 200_000
    # Legacy ceiling endpoint refuses a manual ceiling while filled.
    with pytest.raises(HTTPException) as exc:
        miniapp.miniapp_set_budget_ceiling(
            miniapp.MiniAppBudgetCeiling(
                category_id=ledger["food"], ceiling=500_000,
                budget_period_id=ledger["period"],
            ),
            session_factory=session_factory,
        )
    assert exc.value.status_code == 422
    assert "auto" in exc.value.detail
    # Clearing every subcategory unlocks a manual ceiling again.
    miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"], ceiling=0,
            allocations={str(child_id): 0},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    manual = miniapp.miniapp_set_budget_ceiling(
        miniapp.MiniAppBudgetCeiling(
            category_id=ledger["food"], ceiling=500_000,
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert manual["ceiling"] == 500_000


def test_budget_plan_blank_ceiling_becomes_subcategory_total(
    session_factory, ledger, _miniapp_writes
):
    """Bottom-up (Alex, 12 Dec 2026): subcategories only, no ceiling
    typed, must save with ceiling = allocation total, atomically."""
    child_id = _food_with_child(session_factory, ledger)
    result = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"],
            ceiling=0,
            allocations={str(child_id): 50_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert result["ceiling"] == 50_000
    assert result["ceiling_auto"] is True
    assert result["allocated"] == 50_000
    assert result["unallocated"] == 0
    with session_factory() as db:
        limit = db.get(BudgetCategoryLimit, (ledger["period"], ledger["food"]))
        alloc = db.get(BudgetChildAllocation, (ledger["period"], child_id))
        assert limit.amount_limit == 50_000
        assert alloc.planned_amount == 50_000
    # Health treats the auto ceiling as a filled ceiling.
    health = get_budget_health(ledger["period"], session_factory=session_factory)
    food = next(p for p in health["parents"] if p["id"] == ledger["food"])
    assert food["ceiling"] == 50_000
    assert food["allocated"] == 50_000
    assert food["unallocated"] == 0


def test_budget_plan_blank_ceiling_bottom_up_in_planning_period(
    session_factory, ledger, _miniapp_writes
):
    child_id = _food_with_child(session_factory, ledger)
    future_id = _future_only(session_factory)
    result = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"],
            ceiling=0,
            allocations={str(child_id): 400_000},
            budget_period_id=future_id,
        ),
        session_factory=session_factory,
    )
    assert result["ceiling"] == 400_000
    assert result["ceiling_auto"] is True
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (future_id, ledger["food"])
        ).amount_limit == 400_000


def test_budget_plan_zero_ceiling_zero_allocations_removes_ceiling(
    session_factory, ledger, _miniapp_writes
):
    child_id = _food_with_child(session_factory, ledger)
    miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"], ceiling=0,
            allocations={str(child_id): 50_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    result = miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"], ceiling=0,
            allocations={str(child_id): 0},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert result["ceiling"] == 0
    assert result["ceiling_auto"] is False
    with session_factory() as db:
        assert db.get(BudgetCategoryLimit, (ledger["period"], ledger["food"])) is None
        assert db.get(BudgetChildAllocation, (ledger["period"], child_id)) is None


def test_budget_allocations_legacy_endpoint_bottom_up(
    session_factory, ledger, _miniapp_writes
):
    child_id = _food_with_child(session_factory, ledger)
    result = miniapp.miniapp_set_budget_allocations(
        miniapp.MiniAppBudgetAllocations(
            category_id=ledger["food"],
            allocations={str(child_id): 75_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert result["ceiling"] == 75_000
    assert result["ceiling_auto"] is True
    assert result["unallocated"] == 0
    # Raising allocations moves the auto ceiling with them.
    raised = miniapp.miniapp_set_budget_allocations(
        miniapp.MiniAppBudgetAllocations(
            category_id=ledger["food"],
            allocations={str(child_id): 90_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    assert raised["ceiling"] == 90_000
    assert raised["ceiling_auto"] is True
    assert raised["unallocated"] == 0
    with session_factory() as db:
        assert db.get(
            BudgetCategoryLimit, (ledger["period"], ledger["food"])
        ).amount_limit == 90_000


def test_budget_vs_actual_after_expense_in_active_period(
    session_factory, ledger, _miniapp_writes
):
    child_id = _food_with_child(session_factory, ledger)
    miniapp.miniapp_set_budget_plan(
        miniapp.MiniAppBudgetPlan(
            category_id=ledger["food"],
            ceiling=500_000,
            allocations={str(child_id): 200_000},
            budget_period_id=ledger["period"],
        ),
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 12, 12),
        budget_period_id=ledger["period"],
        items=[ItemInput(category_id=child_id, amount=125_000, parent_category_id=ledger["food"])],
        payments=[PaymentInput(account_id=ledger["bank"], amount=125_000)],
        session_factory=session_factory,
    )
    health = get_budget_health(ledger["period"], session_factory=session_factory)
    food = next(p for p in health["parents"] if p["id"] == ledger["food"])
    assert food["ceiling"] == 200_000
    assert food["actual"] == 125_000
    assert food["remaining"] == 75_000
    assert food["utilization"] == 62.5
