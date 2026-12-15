from datetime import date

from sqlalchemy import func, select

from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetCycleType,
    BudgetPeriod,
    Category,
    CategoryType,
)
from app.services.kpis import get_account_balance, get_kpis
from app.services.planning import (
    create_savings_goal,
    get_planning_summary,
    get_spending_plan,
    list_savings_goals,
    set_savings_goal_allocation,
    update_spending_plan,
)
from app.services.transactions import ItemInput, PaymentInput, create_expense, create_income, create_transfer


REPORT_START = date(2026, 11, 1)
REPORT_END = date(2026, 12, 31)


def test_g10_2_planning_lifecycle_reconciliation(session_factory):
    with session_factory.begin() as db:
        bank = Account(
            name="Bank",
            kind=AccountKind.ASSET,
            subtype="BANK",
            opening_balance=10_000_000,
            opening_date=date(2026, 11, 1),
        )
        cash = Account(
            name="Cash",
            kind=AccountKind.ASSET,
            subtype="CASH",
            opening_balance=500_000,
            opening_date=date(2026, 11, 1),
        )
        dana = Account(
            name="Dana Darurat",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        tabungan = Account(
            name="Tabungan Anak",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=2_000_000,
            opening_date=date(2026, 11, 1),
        )
        card = Account(
            name="Credit Card",
            kind=AccountKind.LIABILITY,
            subtype="CREDIT_CARD",
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        friend_debt = Account(
            name="Friend Debt",
            kind=AccountKind.LIABILITY,
            subtype="PERSONAL_DEBT",
            opening_balance=500_000,
            opening_date=date(2026, 11, 1),
        )
        food = Category(name="Food", tx_type=CategoryType.EXPENSE)
        household = Category(name="Household", tx_type=CategoryType.EXPENSE)
        salary = Category(name="Salary", tx_type=CategoryType.INCOME)
        config = BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25)
        db.add_all([bank, cash, dana, tabungan, card, friend_debt, food, household, salary, config])
        db.flush()
        period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=date(2026, 11, 25),
            end_date=date(2026, 12, 24),
            overall_limit=0,
        )
        db.add(period)
        db.flush()
        ids = {
            "bank": bank.id,
            "cash": cash.id,
            "dana": dana.id,
            "tabungan": tabungan.id,
            "card": card.id,
            "friend_debt": friend_debt.id,
            "food": food.id,
            "household": household.id,
            "salary": salary.id,
            "period": period.id,
        }

    update_spending_plan(
        ids["period"],
        category_amounts={ids["food"]: 800_000, ids["household"]: 700_000},
        session_factory=session_factory,
    )
    dana_goal = create_savings_goal(
        name="Dana Darurat",
        account_id=ids["dana"],
        target_amount=5_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    tabungan_goal = create_savings_goal(
        name="Tabungan Anak",
        account_id=ids["tabungan"],
        target_amount=4_000_000,
        target_date=None,
        session_factory=session_factory,
    )
    set_savings_goal_allocation(
        dana_goal, ids["period"], planned_amount=1_000_000, session_factory=session_factory
    )
    set_savings_goal_allocation(
        tabungan_goal, ids["period"], planned_amount=500_000, session_factory=session_factory
    )

    def snapshot():
        balances = {
            name: get_account_balance(account_id, session_factory=session_factory)
            for name, account_id in ids.items()
            if name in {"bank", "cash", "dana", "tabungan", "card", "friend_debt"}
        }
        kpis = get_kpis(
            start_date=REPORT_START,
            end_date=REPORT_END,
            session_factory=session_factory,
        )
        plan = get_spending_plan(ids["period"], session_factory=session_factory)
        summary = get_planning_summary(ids["period"], session_factory=session_factory)
        goals = {
            goal["name"]: goal
            for goal in list_savings_goals(
                ids["period"], session_factory=session_factory
            )
        }
        return {
            "accounts": balances,
            "net_worth": kpis.net_worth,
            "cashflow": kpis.cashflow,
            "spending": kpis.spending,
            "available_money": kpis.available_money,
            "spending_plan": {
                "planned_spending": plan["planned_spending"],
                "planned_allocation": plan["planned_allocation"],
                "actual_spending": plan["actual_spending"],
                "categories": {
                    item["name"]: {
                        "planned": item["planned"],
                        "actual_spent": item["actual_spent"],
                        "remaining": item["remaining"],
                    }
                    for item in plan["categories"]
                },
            },
            "planning_summary": summary,
            "goals": {
                name: {
                    key: goals[name][key]
                    for key in (
                        "current_saved",
                        "remaining_to_target",
                        "progress_percent",
                        "planned_this_cycle",
                        "actual_this_cycle",
                        "remaining_this_cycle",
                    )
                }
                for name in ("Dana Darurat", "Tabungan Anak")
            },
        }

    def assert_snapshot(label, expected):
        actual = snapshot()
        assert actual == expected, f"{label}: expected {expected}; got {actual}"

    initial_goals = {
        "Dana Darurat": {
            "current_saved": 0,
            "remaining_to_target": 5_000_000,
            "progress_percent": 0,
            "planned_this_cycle": 1_000_000,
            "actual_this_cycle": 0,
            "remaining_this_cycle": 1_000_000,
        },
        "Tabungan Anak": {
            "current_saved": 2_000_000,
            "remaining_to_target": 2_000_000,
            "progress_percent": 50,
            "planned_this_cycle": 500_000,
            "actual_this_cycle": 0,
            "remaining_this_cycle": 500_000,
        },
    }
    accounts = {
        "bank": 10_000_000,
        "cash": 500_000,
        "dana": 0,
        "tabungan": 2_000_000,
        "card": 0,
        "friend_debt": 500_000,
    }

    def expected_snapshot(*, net_worth, cashflow, spending, available, food_spent, household_spent, goals):
        return {
            "accounts": accounts.copy(),
            "net_worth": net_worth,
            "cashflow": cashflow,
            "spending": spending,
            "available_money": available,
            "spending_plan": {
                "planned_spending": 1_500_000,
                "planned_allocation": 0,
                "actual_spending": food_spent + household_spent,
                "categories": {
                    "Food": {
                        "planned": 800_000,
                        "actual_spent": food_spent,
                        "remaining": 800_000 - food_spent,
                    },
                    "Household": {
                        "planned": 700_000,
                        "actual_spent": household_spent,
                        "remaining": 700_000 - household_spent,
                    },
                },
            },
            "planning_summary": {
                "planned_spending": 1_500_000,
                "planned_allocation": 0,
                "planned_saving": 1_500_000,
                "total_planned": 3_000_000,
                "actual_allocation": 0,
                "actual_saving": sum(
                    goal["actual_this_cycle"] for goal in goals.values()
                ),
            },
            "goals": goals,
        }

    assert_snapshot(
        "initial",
        expected_snapshot(
            net_worth=12_000_000,
            cashflow=0,
            spending=0,
            available=10_500_000,
            food_spent=0,
            household_spent=0,
            goals=initial_goals,
        ),
    )

    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ids["bank"],
        received_amount=7_000_000,
        items=[ItemInput(ids["salary"], 7_000_000)],
        counterparty="Salary",
        session_factory=session_factory,
    )
    accounts["bank"] += 7_000_000
    assert_snapshot(
        "after salary",
        expected_snapshot(
            net_worth=19_000_000,
            cashflow=7_000_000,
            spending=0,
            available=17_500_000,
            food_spent=0,
            household_spent=0,
            goals=initial_goals,
        ),
    )

    create_expense(
        tx_date=date(2026, 11, 26),
        budget_period_id=ids["period"],
        items=[ItemInput(ids["food"], 300_000), ItemInput(ids["household"], 200_000)],
        payments=[PaymentInput(ids["bank"], 500_000)],
        session_factory=session_factory,
    )
    accounts["bank"] -= 500_000
    assert_snapshot(
        "after Expense",
        expected_snapshot(
            net_worth=18_500_000,
            cashflow=6_500_000,
            spending=500_000,
            available=17_000_000,
            food_spent=300_000,
            household_spent=200_000,
            goals=initial_goals,
        ),
    )

    create_expense(
        tx_date=date(2026, 11, 27),
        budget_period_id=ids["period"],
        items=[ItemInput(ids["food"], 200_000)],
        payments=[PaymentInput(ids["card"], 200_000)],
        session_factory=session_factory,
    )
    accounts["card"] += 200_000
    cc_expense_goals = {name: goal.copy() for name, goal in initial_goals.items()}
    assert_snapshot(
        "after Credit Card Expense",
        expected_snapshot(
            net_worth=18_300_000,
            cashflow=6_500_000,
            spending=700_000,
            available=17_000_000,
            food_spent=500_000,
            household_spent=200_000,
            goals=cc_expense_goals,
        ),
    )

    create_transfer(
        tx_date=date(2026, 11, 28),
        source_account_id=ids["bank"],
        destination_account_id=ids["dana"],
        amount=2_000_000,
        session_factory=session_factory,
    )
    accounts["bank"] -= 2_000_000
    accounts["dana"] += 2_000_000
    dana_after_transfer = {
        **initial_goals["Dana Darurat"],
        "current_saved": 2_000_000,
        "remaining_to_target": 3_000_000,
        "progress_percent": 40,
        "actual_this_cycle": 2_000_000,
        "remaining_this_cycle": -1_000_000,
    }
    after_dana_goals = {
        "Dana Darurat": dana_after_transfer,
        "Tabungan Anak": initial_goals["Tabungan Anak"],
    }
    assert_snapshot(
        "after Dana Darurat Transfer",
        expected_snapshot(
            net_worth=18_300_000,
            cashflow=6_500_000,
            spending=700_000,
            available=15_000_000,
            food_spent=500_000,
            household_spent=200_000,
            goals=after_dana_goals,
        ),
    )

    create_transfer(
        tx_date=date(2026, 11, 29),
        source_account_id=ids["bank"],
        destination_account_id=ids["tabungan"],
        amount=500_000,
        session_factory=session_factory,
    )
    accounts["bank"] -= 500_000
    accounts["tabungan"] += 500_000
    tabungan_after_transfer = {
        **initial_goals["Tabungan Anak"],
        "current_saved": 2_500_000,
        "remaining_to_target": 1_500_000,
        "progress_percent": 62.5,
        "actual_this_cycle": 500_000,
        "remaining_this_cycle": 0,
    }
    after_tabungan_goals = {
        "Dana Darurat": dana_after_transfer,
        "Tabungan Anak": tabungan_after_transfer,
    }
    assert_snapshot(
        "after Tabungan Anak Transfer",
        expected_snapshot(
            net_worth=18_300_000,
            cashflow=6_500_000,
            spending=700_000,
            available=14_500_000,
            food_spent=500_000,
            household_spent=200_000,
            goals=after_tabungan_goals,
        ),
    )

    create_income(
        tx_date=date(2026, 11, 30),
        destination_account_id=ids["tabungan"],
        received_amount=1_000_000,
        items=[ItemInput(ids["salary"], 1_000_000)],
        counterparty="Gift",
        session_factory=session_factory,
    )
    accounts["tabungan"] += 1_000_000
    tabungan_after_gift = {
        **tabungan_after_transfer,
        "current_saved": 3_500_000,
        "remaining_to_target": 500_000,
        "progress_percent": 87.5,
    }
    after_gift_goals = {
        "Dana Darurat": dana_after_transfer,
        "Tabungan Anak": tabungan_after_gift,
    }
    assert_snapshot(
        "after Gift Income to Reserved Asset",
        expected_snapshot(
            net_worth=19_300_000,
            cashflow=7_500_000,
            spending=700_000,
            available=14_500_000,
            food_spent=500_000,
            household_spent=200_000,
            goals=after_gift_goals,
        ),
    )

    create_transfer(
        tx_date=date(2026, 12, 1),
        source_account_id=ids["bank"],
        destination_account_id=ids["card"],
        amount=200_000,
        session_factory=session_factory,
    )
    accounts["bank"] -= 200_000
    accounts["card"] -= 200_000
    assert_snapshot(
        "after Credit Card repayment",
        expected_snapshot(
            net_worth=19_300_000,
            cashflow=7_300_000,
            spending=700_000,
            available=14_300_000,
            food_spent=500_000,
            household_spent=200_000,
            goals=after_gift_goals,
        ),
    )


def test_g10_6_2_complete_flow_through_ui_dashboard_and_planning(session_factory, monkeypatch):
    from fastapi.testclient import TestClient
    import re

    from app.api.dependencies import get_session_factory
    from app.main import app
    from app import web as web_module
    from app.models.domain import (
        AccountMovement,
        BudgetCategoryLimit,
        SavingsGoal,
        SavingsGoalAllocation,
        Transaction,
        TransactionItem,
    )
    from app.services.planning import get_period_history_summaries

    period_start = date(2026, 11, 25)
    period_end = date(2026, 12, 24)
    report_start = period_start
    report_end = period_end
    with session_factory.begin() as db:
        bank = Account(
            name="Flow Bank",
            kind=AccountKind.ASSET,
            subtype="BANK",
            opening_balance=10_000_000,
            opening_date=date(2026, 11, 1),
        )
        cash = Account(
            name="Flow Cash",
            kind=AccountKind.ASSET,
            subtype="CASH",
            opening_balance=500_000,
            opening_date=date(2026, 11, 1),
        )
        tabungan = Account(
            name="Flow Tabungan Anak",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        dana = Account(
            name="Flow Dana Darurat",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        card = Account(
            name="Flow Credit Card",
            kind=AccountKind.LIABILITY,
            subtype="CREDIT_CARD",
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        personal_debt = Account(
            name="Flow Personal Debt",
            kind=AccountKind.LIABILITY,
            subtype="PERSONAL_DEBT",
            opening_balance=500_000,
            opening_date=date(2026, 11, 1),
        )
        baby = Category(name="Baby Needs", tx_type=CategoryType.EXPENSE)
        food = Category(name="Food", tx_type=CategoryType.EXPENSE)
        salary = Category(name="Salary", tx_type=CategoryType.INCOME)
        config = BudgetConfig(id=1, cycle_type=BudgetCycleType.PAYDAY, payday_anchor=25)
        db.add_all([bank, cash, tabungan, dana, card, personal_debt, baby, food, salary, config])
        db.flush()
        period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=period_start,
            end_date=period_end,
            overall_limit=0,
        )
        historical_period = BudgetPeriod(
            budget_config_id=config.id,
            start_date=date(2025, 1, 25),
            end_date=date(2025, 2, 24),
            overall_limit=0,
        )
        db.add_all([period, historical_period])
        db.flush()
        ids = {
            "bank": bank.id,
            "cash": cash.id,
            "tabungan": tabungan.id,
            "dana": dana.id,
            "card": card.id,
            "personal_debt": personal_debt.id,
            "baby": baby.id,
            "food": food.id,
            "salary": salary.id,
            "period": period.id,
            "historical_period": historical_period.id,
        }

    app.dependency_overrides[get_session_factory] = lambda: session_factory
    try:
        with TestClient(app) as client:
            plan_response = client.post(
                f"/budgeting/periods/{ids['period']}/spending-plan",
                data={
                    "category_id": [str(ids["baby"]), str(ids["food"])],
                    "category_amount": ["100000", "500000"],
                },
                follow_redirects=False,
            )
            assert plan_response.status_code == 303
            goal_response = client.post(
                "/budgeting/goals",
                data={
                    "name": "Tabungan Anak",
                    "account_id": str(ids["tabungan"]),
                    "target_amount": "2000000",
                    "target_date": "",
                },
                follow_redirects=False,
            )
            assert goal_response.status_code == 303
            goal_response = client.post(
                "/budgeting/goals",
                data={
                    "name": "Dana Darurat",
                    "account_id": str(ids["dana"]),
                    "target_amount": "1000000",
                    "target_date": "",
                },
                follow_redirects=False,
            )
            assert goal_response.status_code == 303
            with session_factory() as db:
                goals = {
                    goal.name: goal.id
                    for goal in db.scalars(select(SavingsGoal)).all()
                }

            for name, amount in (("Tabungan Anak", 500_000), ("Dana Darurat", 300_000)):
                response = client.post(
                    f"/budgeting/goals/{goals[name]}/allocation",
                    data={"budget_period_id": str(ids["period"]), "planned_amount": str(amount)},
                    follow_redirects=False,
                )
                assert response.status_code == 303

            def snapshot():
                balances = {
                    name: get_account_balance(account_id, session_factory=session_factory)
                    for name, account_id in ids.items()
                    if name in {"bank", "cash", "tabungan", "dana", "card", "personal_debt"}
                }
                kpis = get_kpis(
                    start_date=report_start,
                    end_date=report_end,
                    session_factory=session_factory,
                )
                spending_plan = get_spending_plan(ids["period"], session_factory=session_factory)
                summary = get_planning_summary(ids["period"], session_factory=session_factory)
                goals_by_name = {
                    goal["name"]: goal
                    for goal in list_savings_goals(ids["period"], session_factory=session_factory)
                }
                history = get_period_history_summaries(
                    [ids["period"], ids["historical_period"]],
                    session_factory=session_factory,
                )
                with session_factory() as db:
                    counts = {
                        "transactions": db.scalar(select(func.count()).select_from(Transaction)),
                        "items": db.scalar(select(func.count()).select_from(TransactionItem)),
                        "movements": db.scalar(select(func.count()).select_from(AccountMovement)),
                        "spending_allocations": db.scalar(select(func.count()).select_from(BudgetCategoryLimit)),
                        "savings_allocations": db.scalar(select(func.count()).select_from(SavingsGoalAllocation)),
                        "periods": db.scalar(select(func.count()).select_from(BudgetPeriod)),
                    }
                    ledger_rows = {
                        "transactions": [
                            tuple(row)
                            for row in db.execute(
                                select(Transaction.__table__).order_by(Transaction.id)
                            ).all()
                        ],
                        "items": [
                            tuple(row)
                            for row in db.execute(
                                select(TransactionItem.__table__).order_by(TransactionItem.id)
                            ).all()
                        ],
                        "movements": [
                            tuple(row)
                            for row in db.execute(
                                select(AccountMovement.__table__).order_by(AccountMovement.id)
                            ).all()
                        ],
                    }
                return {
                    "balances": balances,
                    "kpis": {
                        "net_worth": kpis.net_worth,
                        "cashflow": kpis.cashflow,
                        "spending": kpis.spending,
                        "available_money": kpis.available_money,
                    },
                    "spending_plan": spending_plan,
                    "planning_summary": summary,
                    "goals": goals_by_name,
                    "history": history,
                    "counts": counts,
                    "ledger_rows": ledger_rows,
                }

            def assert_stage(
                label,
                *,
                bank,
                tabungan,
                dana,
                card,
                net_worth,
                cashflow,
                spending,
                available,
                actual_spending,
                baby_actual,
                food_actual,
                tabungan_actual,
                dana_actual,
            ):
                actual = snapshot()
                assert actual["balances"] == {
                    "bank": bank,
                    "cash": 500_000,
                    "tabungan": tabungan,
                    "dana": dana,
                    "card": card,
                    "personal_debt": 500_000,
                }, label
                assert actual["kpis"] == {
                    "net_worth": net_worth,
                    "cashflow": cashflow,
                    "spending": spending,
                    "available_money": available,
                }, label
                plan = actual["spending_plan"]
                categories = {item["name"]: item for item in plan["categories"]}
                assert (plan["planned_spending"], plan["actual_spending"]) == (600_000, actual_spending), label
                assert categories["Baby Needs"]["actual_spent"] == baby_actual, label
                assert categories["Baby Needs"]["remaining"] == 100_000 - baby_actual, label
                assert categories["Food"]["actual_spent"] == food_actual, label
                assert categories["Food"]["remaining"] == 500_000 - food_actual, label
                summary = actual["planning_summary"]
                assert summary == {
                    "planned_spending": 600_000,
                    "planned_allocation": 0,
                    "planned_saving": 800_000,
                    "total_planned": 1_400_000,
                    "actual_allocation": 0,
                    "actual_saving": tabungan_actual + dana_actual,
                }, label
                tab_goal = actual["goals"]["Tabungan Anak"]
                dana_goal = actual["goals"]["Dana Darurat"]
                assert (tab_goal["current_saved"], tab_goal["planned_this_cycle"], tab_goal["actual_this_cycle"], tab_goal["remaining_this_cycle"]) == (tabungan, 500_000, tabungan_actual, 500_000 - tabungan_actual), label
                assert (dana_goal["current_saved"], dana_goal["planned_this_cycle"], dana_goal["actual_this_cycle"], dana_goal["remaining_this_cycle"]) == (dana, 300_000, dana_actual, 300_000 - dana_actual), label
                assert actual["history"][ids["period"]] == {
                    "planned_spending": 600_000,
                    "planned_allocation": 0,
                    "actual_spending": actual_spending,
                    "planned_saving": 800_000,
                    "actual_allocation": 0,
                    "actual_saving": tabungan_actual + dana_actual,
                    "total_planned": 1_400_000,
                }, label
                assert actual["history"][ids["historical_period"]] == {
                    "planned_spending": 0,
                    "planned_allocation": 0,
                    "actual_spending": 0,
                    "planned_saving": 0,
                    "actual_allocation": 0,
                    "actual_saving": 0,
                    "total_planned": 0,
                }, label
                assert actual["counts"]["periods"] == 2, label
                assert actual["counts"]["spending_allocations"] == 2, label
                assert actual["counts"]["savings_allocations"] == 2, label
                dashboard = client.get(
                    "/api/dashboard",
                    params={"start_date": report_start.isoformat(), "end_date": report_end.isoformat()},
                )
                assert dashboard.status_code == 200
                assert dashboard.json() == actual["kpis"], label
                return actual

            initial = assert_stage(
                "initial",
                bank=10_000_000,
                tabungan=0,
                dana=0,
                card=0,
                net_worth=10_000_000,
                cashflow=0,
                spending=0,
                available=10_500_000,
                actual_spending=0,
                baby_actual=0,
                food_actual=0,
                tabungan_actual=0,
                dana_actual=0,
            )

            def save_income():
                return client.post(
                    "/transactions",
                    data={
                        "tx_type": "INCOME",
                        "tx_date": "2026-11-25",
                        "destination_account_id": str(ids["bank"]),
                        "item_category_id": [str(ids["salary"])],
                        "item_amount": ["7000000"],
                    },
                    follow_redirects=False,
                )

            response = save_income()
            assert response.status_code == 303
            after_salary = assert_stage(
                "after salary",
                bank=17_000_000,
                tabungan=0,
                dana=0,
                card=0,
                net_worth=17_000_000,
                cashflow=7_000_000,
                spending=0,
                available=17_500_000,
                actual_spending=0,
                baby_actual=0,
                food_actual=0,
                tabungan_actual=0,
                dana_actual=0,
            )

            invalid_expense = client.post(
                "/transactions",
                data={
                    "tx_type": "EXPENSE",
                    "tx_date": "2026-11-26",
                    "budget_period_id": str(ids["period"]),
                    "item_category_id": [str(ids["food"]), str(ids["baby"])],
                    "item_amount": ["400000", "100000"],
                    "payment_account_id": [str(ids["bank"]), str(ids["card"])],
                    "payment_amount": ["300000", "199999"],
                },
                follow_redirects=False,
            )
            assert invalid_expense.status_code == 422
            assert snapshot() == after_salary

            expense = client.post(
                "/transactions",
                data={
                    "tx_type": "EXPENSE",
                    "tx_date": "2026-11-26",
                    "budget_period_id": str(ids["period"]),
                    "item_category_id": [str(ids["food"]), str(ids["baby"])],
                    "item_amount": ["400000", "100000"],
                    "payment_account_id": [str(ids["bank"]), str(ids["card"])],
                    "payment_amount": ["300000", "200000"],
                },
                follow_redirects=False,
            )
            assert expense.status_code == 303
            after_expense = assert_stage(
                "after split Expense",
                bank=16_700_000,
                tabungan=0,
                dana=0,
                card=200_000,
                net_worth=16_500_000,
                cashflow=6_700_000,
                spending=500_000,
                available=17_200_000,
                actual_spending=500_000,
                baby_actual=100_000,
                food_actual=400_000,
                tabungan_actual=0,
                dana_actual=0,
            )
            assert after_expense["counts"] == {
                "transactions": 2,
                "items": 3,
                "movements": 3,
                "spending_allocations": 2,
                "savings_allocations": 2,
                "periods": 2,
            }

            for destination, amount in ((ids["tabungan"], 500_000), (ids["dana"], 300_000)):
                transfer = client.post(
                    "/transactions",
                    data={
                        "tx_type": "TRANSFER",
                        "tx_date": "2026-11-27" if destination == ids["tabungan"] else "2026-11-28",
                        "source_account_id": str(ids["bank"]),
                        "destination_account_id": str(destination),
                        "transfer_amount": str(amount),
                    },
                    follow_redirects=False,
                )
                assert transfer.status_code == 303
                if destination == ids["tabungan"]:
                    after_tabungan = assert_stage(
                        "after Tabungan Anak transfer",
                        bank=16_200_000,
                        tabungan=500_000,
                        dana=0,
                        card=200_000,
                        net_worth=16_500_000,
                        cashflow=6_700_000,
                        spending=500_000,
                        available=16_700_000,
                        actual_spending=500_000,
                        baby_actual=100_000,
                        food_actual=400_000,
                        tabungan_actual=500_000,
                        dana_actual=0,
                    )
                else:
                    after_dana = assert_stage(
                        "after Dana Darurat transfer",
                        bank=15_900_000,
                        tabungan=500_000,
                        dana=300_000,
                        card=200_000,
                        net_worth=16_500_000,
                        cashflow=6_700_000,
                        spending=500_000,
                        available=16_400_000,
                        actual_spending=500_000,
                        baby_actual=100_000,
                        food_actual=400_000,
                        tabungan_actual=500_000,
                        dana_actual=300_000,
                    )

            repayment = client.post(
                "/transactions",
                data={
                    "tx_type": "TRANSFER",
                    "tx_date": "2026-11-29",
                    "source_account_id": str(ids["bank"]),
                    "destination_account_id": str(ids["card"]),
                    "transfer_amount": "200000",
                },
                follow_redirects=False,
            )
            assert repayment.status_code == 303
            final = assert_stage(
                "after Credit Card repayment",
                bank=15_700_000,
                tabungan=500_000,
                dana=300_000,
                card=0,
                net_worth=16_500_000,
                cashflow=6_500_000,
                spending=500_000,
                available=16_200_000,
                actual_spending=500_000,
                baby_actual=100_000,
                food_actual=400_000,
                tabungan_actual=500_000,
                dana_actual=300_000,
            )
            assert final["counts"]["transactions"] == 5
            assert final["counts"]["items"] == 3
            assert final["counts"]["movements"] == 9
            assert after_dana["kpis"]["net_worth"] == after_expense["kpis"]["net_worth"]
            assert after_dana["kpis"]["cashflow"] == after_expense["kpis"]["cashflow"]
            assert after_dana["kpis"]["available_money"] < after_tabungan["kpis"]["available_money"]
            assert final["kpis"]["spending"] == after_dana["kpis"]["spending"]
            class FrozenDate(date):
                @classmethod
                def today(cls):
                    return cls(2026, 11, 30)

            monkeypatch.setattr(web_module, "date", FrozenDate)
            home = client.get("/")
            assert home.status_code == 200
            displayed = re.findall(r'<p class="kpi-value">(.*?)</p>', home.text, re.S)
            assert displayed == [
                "Rp 16.200.000",
                "Rp 7.000.000",
                "Rp 500.000",
                "Rp 6.500.000",
            ]
            assert "Planning Summary" not in home.text
            history = client.get("/transactions")
            assert history.status_code == 200
            assert all(name in history.text for name in ("Salary", "Baby Needs", "Food", "Credit Card"))

            historical_before_edit = final["history"][ids["historical_period"]]
            plan_edit = client.post(
                f"/budgeting/periods/{ids['period']}/spending-plan",
                data={
                    "category_id": [str(ids["baby"]), str(ids["food"])],
                    "category_amount": ["100000", "300000"],
                },
                follow_redirects=False,
            )
            assert plan_edit.status_code == 303
            savings_edit = client.post(
                f"/budgeting/goals/{goals['Tabungan Anak']}/allocation",
                data={"budget_period_id": str(ids["period"]), "planned_amount": "400000"},
                follow_redirects=False,
            )
            assert savings_edit.status_code == 303
            edited = snapshot()
            assert edited["balances"] == final["balances"]
            assert edited["kpis"] == final["kpis"]
            assert edited["ledger_rows"] == final["ledger_rows"]
            assert edited["spending_plan"]["planned_spending"] == 400_000
            assert edited["spending_plan"]["actual_spending"] == 500_000
            edited_categories = {item["name"]: item for item in edited["spending_plan"]["categories"]}
            assert (edited_categories["Food"]["planned"], edited_categories["Food"]["actual_spent"], edited_categories["Food"]["remaining"]) == (300_000, 400_000, -100_000)
            assert edited["planning_summary"] == {
                "planned_spending": 400_000,
                "planned_allocation": 0,
                "planned_saving": 700_000,
                "total_planned": 1_100_000,
                "actual_allocation": 0,
                "actual_saving": 800_000,
            }
            assert edited["goals"]["Tabungan Anak"]["current_saved"] == 500_000
            assert edited["goals"]["Tabungan Anak"]["actual_this_cycle"] == 500_000
            assert edited["goals"]["Tabungan Anak"]["remaining_this_cycle"] == -100_000
            assert edited["history"][ids["historical_period"]] == historical_before_edit
            assert edited["counts"] == {
                "transactions": 5,
                "items": 3,
                "movements": 9,
                "spending_allocations": 2,
                "savings_allocations": 2,
                "periods": 2,
            }
            dashboard_after_edit = client.get(
                "/api/dashboard",
                params={"start_date": report_start.isoformat(), "end_date": report_end.isoformat()},
            )
            assert dashboard_after_edit.json() == final["kpis"]
    finally:
        app.dependency_overrides.pop(get_session_factory, None)