from datetime import date

import pytest

from app.models.domain import (
    Account,
    BudgetCategoryLimit,
    BudgetChildAllocation,
    Category,
    CategoryType,
    SavingsGoal,
    SavingsGoalAccount,
)
from app.services.kpis import (
    KPIQueryError,
    get_account_balance,
    get_account_balances,
    get_cash_flow_months,
    get_kpis,
    get_spending_insights,
    get_financial_health,
    get_pay_cycle_trend,
    get_expense_funding_analytics,
    get_financial_position,
)
from app.services.transactions import (
    ItemInput,
    PaymentInput,
    create_balance_correction,
    create_expense,
    create_income,
    create_transfer,
)
from app.services.planning import get_budget_health


REPORT_START = date(2026, 11, 1)
REPORT_END = date(2026, 11, 30)


def test_worked_kpi_scenario(session_factory, ledger):
    initial = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert initial.net_worth == 6_500
    assert initial.cashflow == 0
    assert initial.spending == 0
    assert initial.available_money == 12_000

    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ledger["bank"],
        received_amount=3_000,
        items=[ItemInput(ledger["salary"], 3_000)],
        session_factory=session_factory,
    )
    after_salary = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert after_salary.net_worth == 9_500
    assert after_salary.cashflow == 3_000
    assert after_salary.spending == 0
    assert after_salary.available_money == 15_000

    create_expense(
        tx_date=date(2026, 11, 23),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 700), ItemInput(ledger["household"], 300)],
        payments=[PaymentInput(ledger["bank"], 600), PaymentInput(ledger["card"], 400)],
        session_factory=session_factory,
    )
    after_split_expense = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert after_split_expense.net_worth == 8_500
    assert after_split_expense.cashflow == 2_400
    assert after_split_expense.spending == 1_000
    assert after_split_expense.available_money == 14_400

    create_transfer(
        tx_date=date(2026, 11, 24),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=800,
        session_factory=session_factory,
    )
    after_reserved_transfer = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert after_reserved_transfer.net_worth == 8_500
    assert after_reserved_transfer.cashflow == 2_400
    assert after_reserved_transfer.spending == 1_000
    assert after_reserved_transfer.available_money == 13_600

    create_transfer(
        tx_date=date(2026, 11, 25),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=500,
        session_factory=session_factory,
    )
    final = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert final.net_worth == 8_500
    assert final.cashflow == 1_900
    assert final.spending == 1_000
    assert final.available_money == 13_100
    assert get_account_balance(ledger["bank"], session_factory=session_factory) == 11_100
    assert get_account_balance(ledger["card"], session_factory=session_factory) == 900
    assert get_account_balance(ledger["reserved"], session_factory=session_factory) == 1_300


def test_credit_card_purchase_has_spending_but_no_cash_outflow(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 11, 10),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 450)],
        payments=[PaymentInput(ledger["card"], 450)],
        session_factory=session_factory,
    )
    result = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    assert result.cashflow == 0
    assert result.spending == 450
    assert result.available_money == 12_000


def test_spending_and_cashflow_use_actual_date_not_budget_cycle(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 200)],
        payments=[PaymentInput(ledger["bank"], 200)],
        session_factory=session_factory,
    )
    november = get_kpis(
        start_date=REPORT_START,
        end_date=REPORT_END,
        session_factory=session_factory,
    )
    december = get_kpis(
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        session_factory=session_factory,
    )
    assert (november.spending, november.cashflow) == (0, 0)
    assert (december.spending, december.cashflow) == (200, -200)


def test_invalid_reporting_range_and_unknown_account_are_rejected(session_factory, ledger):
    with pytest.raises(KPIQueryError):
        get_kpis(
            start_date=REPORT_END,
            end_date=REPORT_START,
            session_factory=session_factory,
        )
    with pytest.raises(KPIQueryError):
        get_account_balance(999_999, session_factory=session_factory)


def test_account_balance_view_model_excludes_reserved_and_inactive(
    session_factory, ledger
):
    with session_factory.begin() as db:
        reserved = db.get(Account, ledger["reserved"])
        inactive = db.get(Account, ledger["cash"])
        inactive.active = False

    balances = get_account_balances(session_factory=session_factory)
    assert [item["id"] for item in balances] == [ledger["bank"]]
    assert balances[0]["current_balance"] == 10_000
    assert balances[0]["width_percent"] == 100
    assert sum(item["current_balance"] for item in balances) == 10_000
    assert all(not item["is_reserved"] for item in balances)
    assert all(item["active"] for item in balances)


def test_account_balance_view_model_reconciles_opening_and_movements(
    session_factory, ledger
):
    create_income(
        tx_date=date(2026, 12, 1),
        destination_account_id=ledger["bank"],
        received_amount=3_000,
        items=[ItemInput(ledger["salary"], 3_000)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 500)],
        payments=[PaymentInput(ledger["cash"], 500)],
        session_factory=session_factory,
    )

    balances = get_account_balances(session_factory=session_factory)
    by_id = {item["id"]: item["current_balance"] for item in balances}
    assert by_id[ledger["bank"]] == 13_000
    assert by_id[ledger["cash"]] == 1_500
    assert sum(by_id.values()) == get_kpis(
        as_of=date(2026, 12, 31),
        session_factory=session_factory,
    ).available_balance


def test_account_balance_view_model_zero_negative_and_deterministic_sort(
    session_factory, ledger
):
    create_expense(
        tx_date=date(2026, 12, 3),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 12_000)],
        payments=[PaymentInput(ledger["bank"], 12_000)],
        session_factory=session_factory,
    )

    balances = get_account_balances(session_factory=session_factory)
    by_id = {item["id"]: item for item in balances}
    assert by_id[ledger["bank"]]["current_balance"] == -2_000
    assert by_id[ledger["bank"]]["width_percent"] == 100
    assert by_id[ledger["bank"]]["balance_state"] == "negative"
    assert by_id[ledger["cash"]]["current_balance"] == 2_000
    assert by_id[ledger["cash"]]["width_percent"] == 100
    assert by_id[ledger["cash"]]["balance_state"] == "positive"
    assert [item["id"] for item in balances] == [ledger["cash"], ledger["bank"]]


def test_account_balance_view_model_empty_and_zero_states(
    session_factory, ledger
):
    with session_factory.begin() as db:
        bank = db.get(Account, ledger["bank"])
        cash = db.get(Account, ledger["cash"])
        bank.opening_balance = 0
        cash.opening_balance = 0

    balances = get_account_balances(session_factory=session_factory)
    assert len(balances) == 2
    assert all(item["current_balance"] == 0 for item in balances)
    assert all(item["width_percent"] == 0 for item in balances)
    assert all(item["balance_state"] == "zero" for item in balances)


def test_empty_month_is_zero_and_as_of_is_deterministic(session_factory, ledger):
    result = get_kpis(
        as_of=date(2026, 12, 31),
        session_factory=session_factory,
    )
    assert result.income == 0
    assert result.expense == 0
    assert result.available_balance == result.available_money
    assert result.net_cash_flow == 0

    boundary_result = get_kpis(
        as_of=date(2026, 11, 30),
        session_factory=session_factory,
    )
    assert boundary_result.income == 0
    assert boundary_result.expense == 0
    assert boundary_result.net_cash_flow == 0


def test_income_expense_month_boundaries_and_account_reconciliation(
    session_factory, ledger
):
    create_income(
        tx_date=date(2026, 12, 1),
        destination_account_id=ledger["bank"],
        received_amount=2_000,
        items=[ItemInput(ledger["salary"], 2_000)],
        session_factory=session_factory,
    )
    create_income(
        tx_date=date(2026, 11, 30),
        destination_account_id=ledger["bank"],
        received_amount=500,
        items=[ItemInput(ledger["salary"], 500)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 300)],
        payments=[PaymentInput(ledger["bank"], 300)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 30),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 100)],
        payments=[PaymentInput(ledger["bank"], 100)],
        session_factory=session_factory,
    )

    december = get_kpis(as_of=date(2026, 12, 31), session_factory=session_factory)
    november = get_kpis(as_of=date(2026, 11, 30), session_factory=session_factory)
    assert (december.income, december.expense, december.net_cash_flow) == (2_000, 300, 1_700)
    assert (november.income, november.expense, november.net_cash_flow) == (500, 100, 400)
    assert december.available_balance == december.available_money


def test_reserved_and_inactive_accounts_are_excluded_from_available_balance(
    session_factory, ledger
):
    result = get_kpis(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result.available_balance == 12_000
    assert result.available_balance != get_account_balance(
        ledger["reserved"], session_factory=session_factory
    )


def test_transfer_changes_cashflow_without_income_or_expense(
    session_factory, ledger
):
    create_transfer(
        tx_date=date(2026, 12, 3),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["reserved"],
        amount=700,
        session_factory=session_factory,
    )
    result = get_kpis(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result.income == 0
    assert result.expense == 0
    assert result.net_cash_flow == 0
    assert result.available_balance == 11_300


def test_cash_flow_exact_six_month_same_year_order(session_factory, ledger):
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert [month["month_key"] for month in result["months"]] == [
        "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12",
    ]
    assert [month["month_label"] for month in result["months"]] == [
        "Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026",
    ]


def test_cash_flow_cross_year_window(session_factory, ledger):
    result = get_cash_flow_months(as_of=date(2027, 2, 28), session_factory=session_factory)
    assert [month["month_key"] for month in result["months"]] == [
        "2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02",
    ]


def test_cash_flow_zero_filled_month(session_factory, ledger):
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert all(month["income"] == 0 and month["expense"] == 0 and month["net"] == 0
               for month in result["months"])
    assert result["common_scale"] == 0


def test_cash_flow_income_only_month(session_factory, ledger):
    create_income(
        tx_date=date(2026, 11, 15),
        destination_account_id=ledger["bank"],
        received_amount=2_500,
        items=[ItemInput(ledger["salary"], 2_500)],
        session_factory=session_factory,
    )
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    november = result["months"][4]
    assert (november["income"], november["expense"], november["net"]) == (2_500, 0, 2_500)
    assert november["net_state"] == "positive"


def test_cash_flow_expense_only_month(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 10, 15),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 800)],
        payments=[PaymentInput(ledger["bank"], 800)],
        session_factory=session_factory,
    )
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    october = result["months"][3]
    assert (october["income"], october["expense"], october["net"]) == (0, 800, -800)
    assert october["net_state"] == "negative"


def test_cash_flow_mixed_positive_negative_and_zero_net(session_factory, ledger):
    create_income(
        tx_date=date(2026, 12, 5),
        destination_account_id=ledger["bank"],
        received_amount=1_000,
        items=[ItemInput(ledger["salary"], 1_000)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 12, 6),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 400)],
        payments=[PaymentInput(ledger["bank"], 400)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 6),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 700)],
        payments=[PaymentInput(ledger["bank"], 700)],
        session_factory=session_factory,
    )
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    december, november, october = result["months"][5], result["months"][4], result["months"][3]
    assert (december["income"], december["expense"], december["net"]) == (1_000, 400, 600)
    assert november["net"] == -700
    assert october["net"] == 0
    assert december["net_state"] == "positive"
    assert november["net_state"] == "negative"
    assert october["net_state"] == "zero"


def test_cash_flow_transfer_is_not_income_or_expense_and_asset_transfer_is_neutral(
    session_factory, ledger
):
    create_transfer(
        tx_date=date(2026, 12, 7),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=900,
        session_factory=session_factory,
    )
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    december = result["months"][5]
    assert (december["income"], december["expense"], december["net"]) == (0, 0, 0)


def test_cash_flow_common_scale_is_safe_and_clamped(session_factory, ledger):
    create_income(
        tx_date=date(2026, 12, 8),
        destination_account_id=ledger["bank"],
        received_amount=5_000,
        items=[ItemInput(ledger["salary"], 5_000)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 11, 8),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 2_000)],
        payments=[PaymentInput(ledger["bank"], 2_000)],
        session_factory=session_factory,
    )
    result = get_cash_flow_months(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["common_scale"] == 5_000
    for month in result["months"]:
        for field in ("income_percent", "expense_percent", "net_percent"):
            assert 0 <= month[field] <= 100
            assert "nan" not in str(month[field]).lower()
            assert "inf" not in str(month[field]).lower()


def test_spending_insights_root_only_expense(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 600)],
        payments=[PaymentInput(ledger["bank"], 600)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["total_expense"] == 600
    assert result["top_category"]["name"] == "Food"
    assert result["top_category"]["amount"] == 600
    assert result["top_category"]["percentage"] == 100
    assert result["categories"][0]["children"] == []


def test_spending_insights_child_rolls_into_parent_no_double_count(session_factory, ledger):
    with session_factory.begin() as db:
        parent = Category(name="Living", tx_type=CategoryType.EXPENSE)
        db.add(parent)
        db.flush()
        child = Category(name="Groceries", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        db.add(child)
        db.flush()
        parent_id, child_id = parent.id, child.id
    create_expense(
        tx_date=date(2026, 12, 3),
        budget_period_id=ledger["period"],
        items=[ItemInput(child_id, 450, parent_category_id=parent_id)],
        payments=[PaymentInput(ledger["bank"], 450)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    parent_row = result["categories"][0]
    assert result["total_expense"] == 450
    assert parent_row["amount"] == 450
    assert parent_row["percentage"] == 100
    assert parent_row["children"][0]["amount"] == 450


def test_spending_insights_mixed_root_child_and_multiple_children(session_factory, ledger):
    with session_factory.begin() as db:
        parent = Category(name="Living", tx_type=CategoryType.EXPENSE)
        db.add(parent)
        db.flush()
        food_child = Category(name="Groceries", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        transport_child = Category(name="Transport", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        db.add_all([food_child, transport_child])
        db.flush()
        parent_id = parent.id
        food_id, transport_id = food_child.id, transport_child.id
    create_expense(
        tx_date=date(2026, 12, 4),
        budget_period_id=ledger["period"],
        items=[
            ItemInput(food_id, 300, parent_category_id=parent_id),
            ItemInput(transport_id, 200, parent_category_id=parent_id),
            ItemInput(ledger["household"], 500),
        ],
        payments=[PaymentInput(ledger["bank"], 1_000)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["total_expense"] == 1_000
    assert sum(item["amount"] for item in result["categories"]) == 1_000
    living = next(item for item in result["categories"] if item["name"] == "Living")
    assert living["amount"] == 500
    assert sum(child["amount"] for child in living["children"]) == 500
    assert living["percentage"] == 50


def test_spending_insights_zero_month(session_factory, ledger):
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["is_empty"] is True
    assert result["total_expense"] == 0
    assert result["categories"] == []
    assert result["top_category"] is None


def test_spending_insights_month_boundary(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 11, 30),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 300)],
        payments=[PaymentInput(ledger["bank"], 300)],
        session_factory=session_factory,
    )
    november = get_spending_insights(as_of=date(2026, 11, 30), session_factory=session_factory)
    december = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert november["total_expense"] == 300
    assert december["total_expense"] == 0


def test_spending_insights_as_of_excludes_future_month_dates(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 12),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 400)],
        payments=[PaymentInput(ledger["bank"], 400)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 2), session_factory=session_factory)
    assert result["total_expense"] == 0
    assert result["is_empty"] is True


def test_spending_insights_deterministic_tie_and_top_category(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 5),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 400), ItemInput(ledger["household"], 400)],
        payments=[PaymentInput(ledger["bank"], 800)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert [item["name"] for item in result["categories"]] == ["Food", "Household"]
    assert result["top_category"]["name"] == "Food"
    assert sum(item["percentage"] for item in result["categories"]) == 100


def test_spending_insights_percentages_and_scale_are_safe(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 6),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 333), ItemInput(ledger["household"], 667)],
        payments=[PaymentInput(ledger["bank"], 1_000)],
        session_factory=session_factory,
    )
    result = get_spending_insights(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["total_expense"] == 1_000
    assert sum(item["percentage"] for item in result["categories"]) in (99.99, 100, 100.01)
    for item in result["categories"]:
        assert 0 <= item["width_percent"] <= 100
        assert "nan" not in str(item["percentage"]).lower()
        assert "inf" not in str(item["percentage"]).lower()


def test_budget_health_ceiling_allocated_actual_unallocated_remaining(session_factory, ledger):
    with session_factory.begin() as db:
        parent = db.query(Category).filter(Category.id == ledger["food"]).first()
        parent.name = "Living"
        db.flush()
        child = Category(name="Groceries", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        db.add(child)
        db.flush()
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=parent.id, amount_limit=1_000
        ))
        db.add(BudgetChildAllocation(
            budget_period_id=ledger["period"], child_category_id=child.id, planned_amount=600
        ))
        parent_id, child_id = parent.id, child.id
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(child_id, 700, parent_category_id=parent_id)],
        payments=[PaymentInput(ledger["bank"], 700)],
        session_factory=session_factory,
    )
    result = get_budget_health(ledger["period"], session_factory=session_factory)
    row = next(item for item in result["parents"] if item["id"] == parent_id)
    # Auto ceiling: stored manual 1_000 with 600 allocated displays
    # and behaves as ceiling 600, no unallocated buffer.
    assert (row["ceiling"], row["allocated"], row["actual"]) == (600, 600, 700)
    assert row["ceiling_auto"] is True
    assert row["unallocated"] == 0
    assert row["remaining"] == -100
    assert row["utilization"] == round(700 * 100 / 600, 2)
    assert row["health_status"] == "OVER_BUDGET"
    assert row["allocation_status"] == "FULLY_ALLOCATED"


def test_budget_health_statuses_at_80_100_and_over(session_factory, ledger):
    parent = Category(name="Threshold Parent", tx_type=CategoryType.EXPENSE)
    with session_factory.begin() as db:
        db.add(parent)
        db.flush()
        parent_id = parent.id
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=parent_id, amount_limit=1_000
        ))
    for actual, expected in ((800, "APPROACHING_LIMIT"), (1_000, "APPROACHING_LIMIT"), (1_001, "OVER_BUDGET")):
        with session_factory.begin() as db:
            from app.models.domain import Transaction, TransactionItem
            tx = Transaction(tx_type="EXPENSE", tx_date=date(2026, 12, 2), budget_period_id=ledger["period"])
            db.add(tx)
            db.flush()
            db.add(TransactionItem(transaction_id=tx.id, category_id=parent_id, amount=actual))
        row = next(
            item for item in get_budget_health(ledger["period"], session_factory=session_factory)["parents"]
            if item["id"] == parent_id
        )
        assert row["health_status"] == expected
        from sqlalchemy import delete
        with session_factory.begin() as db:
            db.execute(delete(Transaction).where(Transaction.budget_period_id == ledger["period"], Transaction.tx_type == "EXPENSE"))


def test_budget_health_zero_ceiling_and_zero_actual(session_factory, ledger):
    parent = Category(name="Neutral Parent", tx_type=CategoryType.EXPENSE)
    with session_factory.begin() as db:
        db.add(parent)
        db.flush()
        parent_id = parent.id
    result = get_budget_health(ledger["period"], session_factory=session_factory)
    row = next(item for item in result["parents"] if item["id"] == parent_id)
    assert row["ceiling"] == 0
    assert row["actual"] == 0
    assert row["remaining"] == 0
    assert row["utilization"] is None
    assert row["health_status"] == "NEUTRAL"
    assert row["allocation_status"] == "FULLY_ALLOCATED"


def test_budget_health_over_allocated_and_under_allocated(session_factory, ledger):
    with session_factory.begin() as db:
        parent = Category(name="Allocation Parent", tx_type=CategoryType.EXPENSE)
        db.add(parent)
        db.flush()
        child = Category(name="Allocation Child", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        db.add(child)
        db.flush()
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=parent.id, amount_limit=1_000
        ))
        db.add(BudgetChildAllocation(
            budget_period_id=ledger["period"], child_category_id=child.id, planned_amount=1_200
        ))
        parent_id = parent.id
    row = next(
        item for item in get_budget_health(ledger["period"], session_factory=session_factory)["parents"]
        if item["id"] == parent_id
    )
    # Allocations above the stored manual ceiling become the ceiling.
    assert row["ceiling"] == 1_200
    assert row["allocated"] == 1_200
    assert row["unallocated"] == 0
    assert row["allocation_status"] == "FULLY_ALLOCATED"


def test_budget_health_mixed_parent_and_child_actual_no_double_count(session_factory, ledger):
    with session_factory.begin() as db:
        parent = Category(name="Mixed Parent", tx_type=CategoryType.EXPENSE)
        db.add(parent)
        db.flush()
        child = Category(name="Mixed Child", tx_type=CategoryType.EXPENSE, parent_category_id=parent.id)
        db.add(child)
        db.flush()
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=parent.id, amount_limit=1_000
        ))
        parent_id, child_id = parent.id, child.id
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(parent_id, 300), ItemInput(child_id, 200, parent_category_id=parent_id)],
        payments=[PaymentInput(ledger["bank"], 500)],
        session_factory=session_factory,
    )
    row = next(
        item for item in get_budget_health(ledger["period"], session_factory=session_factory)["parents"]
        if item["id"] == parent_id
    )
    assert row["actual"] == 500
    assert row["remaining"] == 500
    assert row["unallocated"] == 1_000
    assert row["health_status"] == "HEALTHY"


def test_budget_health_missing_period_is_empty(session_factory, ledger):
    result = get_budget_health(999_999, session_factory=session_factory)
    assert result["has_period"] is False
    assert result["parents"] == []


def test_budget_health_deterministic_sorting_and_safe_utilization(session_factory, ledger):
    with session_factory.begin() as db:
        beta = Category(name="Beta", tx_type=CategoryType.EXPENSE)
        alpha = Category(name="Alpha", tx_type=CategoryType.EXPENSE)
        db.add_all([beta, alpha])
        db.flush()
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=beta.id, amount_limit=100
        ))
        db.add(BudgetCategoryLimit(
            budget_period_id=ledger["period"], category_id=alpha.id, amount_limit=100
        ))
    result = get_budget_health(ledger["period"], session_factory=session_factory)
    names = [row["name"] for row in result["parents"]]
    assert names == sorted(names)


def test_financial_health_surplus_income_expense_and_no_division(session_factory, ledger):
    create_income(
        tx_date=date(2026, 12, 2),
        destination_account_id=ledger["bank"],
        received_amount=1_000,
        items=[ItemInput(ledger["salary"], 1_000)],
        session_factory=session_factory,
    )
    create_expense(
        tx_date=date(2026, 12, 3),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 800)],
        payments=[PaymentInput(ledger["bank"], 800)],
        session_factory=session_factory,
    )
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert (result["income"], result["expense"], result["surplus"]) == (1_000, 800, 200)
    assert result["surplus_rate"] == 20
    assert result["surplus_status"] == "POSITIVE"
    assert result["cash_flow_status"] == "POSITIVE"


def test_financial_health_negative_zero_surplus_and_no_income(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 3),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 300)],
        payments=[PaymentInput(ledger["bank"], 300)],
        session_factory=session_factory,
    )
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["income"] == 0
    assert result["surplus_rate"] is None
    assert result["surplus_status"] == "NEUTRAL"
    assert result["cash_flow_status"] == "NEGATIVE"


def test_financial_health_savings_goal_progress_normal_completed_and_over(session_factory, ledger):
    with session_factory.begin() as db:
        normal = SavingsGoal(name="Goal Normal", target_amount=1_000, target_date=None)
        zero = SavingsGoal(name="Goal Zero", target_amount=1_000, target_date=None)
        db.add_all([normal, zero])
        db.flush()
        db.add_all([
            SavingsGoalAccount(savings_goal_id=normal.id,
                               account_id=ledger["reserved"]),
            SavingsGoalAccount(savings_goal_id=zero.id,
                               account_id=ledger["cash"]),
        ])
    with session_factory.begin() as db:
        reserved = db.get(Account, ledger["reserved"])
        reserved.opening_balance = 1_200
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    by_name = {goal["name"]: goal for goal in result["goals"]}
    assert by_name["Goal Normal"]["current"] == 1_200
    assert by_name["Goal Normal"]["remaining"] == 0
    assert by_name["Goal Normal"]["progress"] == 120
    assert by_name["Goal Normal"]["width_percent"] == 100
    assert by_name["Goal Normal"]["status"] == "COMPLETED"
    assert by_name["Goal Zero"]["current"] == 2_000
    assert by_name["Goal Zero"]["progress"] == 200


def test_financial_health_goal_zero_current_and_no_goals(session_factory, ledger):
    empty = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert empty["goals"] == []
    assert empty["goal_summary"] == {"count": 0, "completed": 0, "in_progress": 0}

    with session_factory.begin() as db:
        goal = SavingsGoal(name="Goal In Progress", target_amount=1_000, target_date=None)
        db.add(goal)
        db.flush()
        db.add(SavingsGoalAccount(savings_goal_id=goal.id,
                                  account_id=ledger["reserved"]))
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    goal = result["goals"][0]
    assert goal["current"] == 500
    assert goal["remaining"] == 500
    assert goal["progress"] == 50
    assert goal["status"] == "IN_PROGRESS"


def test_financial_health_budget_and_goal_summary(session_factory, ledger):
    with session_factory.begin() as db:
        goal = SavingsGoal(name="Complete Goal", target_amount=500, target_date=None)
        db.add(goal)
        db.flush()
        db.add(SavingsGoalAccount(savings_goal_id=goal.id,
                                  account_id=ledger["reserved"]))
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert result["goal_summary"]["count"] == 1
    assert result["goal_summary"]["completed"] == 1
    assert result["goal_summary"]["in_progress"] == 0
    assert set(result["budget_summary"]) == {"healthy", "approaching_limit", "over_budget", "neutral"}


def test_financial_health_render_model_is_safe(session_factory, ledger):
    result = get_financial_health(as_of=date(2026, 12, 31), session_factory=session_factory)
    assert "nan" not in str(result["surplus"]).lower()
    assert "inf" not in str(result["surplus"]).lower()
    assert result["surplus_rate"] is None or -1000000 <= result["surplus_rate"] <= 1000000


def test_pay_cycle_calendar_fallback_has_three_buckets(session_factory, ledger):
    with session_factory.begin() as db:
        from app.models.domain import BudgetConfig, BudgetCycleType
        config = db.get(BudgetConfig, 1)
        config.cycle_type = BudgetCycleType.CALENDAR_MONTH
        config.payday_anchor = None
    result = get_pay_cycle_trend(
        as_of=date(2026, 12, 31),
        mode="PAY_CYCLE",
        cycle_count=3,
        session_factory=session_factory,
    )
    assert result["mode"] == "CALENDAR_MONTH"
    assert len(result["buckets"]) == 3
    assert [bucket["month_key"] for bucket in result["buckets"]] == [
        "2026-10", "2026-11", "2026-12",
    ]


def test_pay_cycle_calendar_mode_ranges_are_ordered(session_factory, ledger):
    for count in (3, 6, 12):
        result = get_pay_cycle_trend(
            as_of=date(2026, 12, 31),
            mode="CALENDAR_MONTH",
            cycle_count=count,
            session_factory=session_factory,
        )
        assert len(result["buckets"]) == count
        assert [bucket["period_start"] for bucket in result["buckets"]] == sorted(
            bucket["period_start"] for bucket in result["buckets"]
        )
        assert all(
            bucket["period_start"] < bucket["period_end_exclusive"]
            for bucket in result["buckets"]
        )


def test_expense_funding_asset_expense(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 500)],
        payments=[PaymentInput(ledger["bank"], 500)],
        session_factory=session_factory,
    )
    result = get_expense_funding_analytics(
        start_date=date(2026, 12, 1),
        end_date=date(2027, 1, 1),
        session_factory=session_factory,
    )
    row = result["transactions"][0]
    assert row["funding_class"] == "CASH_DEBIT_FUNDED"
    assert row["cash_debit_amount"] == 500
    assert row["expense_total"] == 500


def test_expense_funding_credit_card(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 3),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 600)],
        payments=[PaymentInput(ledger["card"], 600)],
        session_factory=session_factory,
    )
    result = get_expense_funding_analytics(
        start_date=date(2026, 12, 1),
        end_date=date(2027, 1, 1),
        session_factory=session_factory,
    )
    row = result["transactions"][0]
    assert row["funding_class"] == "CREDIT_CARD_FUNDED"
    assert row["credit_card_amount"] == 600
    assert row["expense_total"] == 600


def test_expense_funding_mixed_and_aggregate_invariant(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 4),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 1_000)],
        payments=[PaymentInput(ledger["bank"], 400), PaymentInput(ledger["card"], 600)],
        session_factory=session_factory,
    )
    result = get_expense_funding_analytics(
        start_date=date(2026, 12, 1),
        end_date=date(2027, 1, 1),
        session_factory=session_factory,
    )
    row = result["transactions"][0]
    assert row["funding_class"] == "MIXED_FUNDING"
    assert row["cash_debit_amount"] == 400
    assert row["credit_card_amount"] == 600
    assert row["cash_debit_amount"] + row["credit_card_amount"] == row["expense_total"]
    assert (
        result["cash_debit_amount"]
        + result["credit_card_amount"]
        + result["paylater_amount"]
        + result["other_debt_amount"]
        + result["unknown_amount"]
    ) == result["total_expense"]


def test_expense_funding_repayment_disbursement_and_transfer_excluded(session_factory, ledger):
    create_transfer(
        tx_date=date(2026, 12, 5),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=500,
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 12, 6),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=700,
        session_factory=session_factory,
    )
    result = get_expense_funding_analytics(
        start_date=date(2026, 12, 1),
        end_date=date(2027, 1, 1),
        session_factory=session_factory,
    )
    assert result["transactions"] == []
    assert result["total_expense"] == 0
    assert result["credit_funded_percent"] is None


def test_financial_position_as_of_and_historical_invariants(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 500)],
        payments=[PaymentInput(ledger["card"], 500)],
        session_factory=session_factory,
    )
    before = get_financial_position(as_of=date(2026, 12, 1), session_factory=session_factory)
    after = get_financial_position(as_of=date(2026, 12, 2), session_factory=session_factory)
    before_nw = before["tracked_net_worth"]
    after_nw = after["tracked_net_worth"]
    assert before_nw - after_nw == 500


def test_financial_position_repayment_net_worth_unchanged(session_factory, ledger):
    create_expense(
        tx_date=date(2026, 12, 2),
        budget_period_id=ledger["period"],
        items=[ItemInput(ledger["food"], 500)],
        payments=[PaymentInput(ledger["card"], 500)],
        session_factory=session_factory,
    )
    create_transfer(
        tx_date=date(2026, 12, 3),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["card"],
        amount=500,
        session_factory=session_factory,
    )
    before = get_financial_position(as_of=date(2026, 12, 2), session_factory=session_factory)
    after = get_financial_position(as_of=date(2026, 12, 3), session_factory=session_factory)
    assert before["tracked_net_worth"] == after["tracked_net_worth"]


def test_financial_position_asset_transfer_net_worth_unchanged(session_factory, ledger):
    before = get_financial_position(as_of=date(2026, 12, 1), session_factory=session_factory)
    create_transfer(
        tx_date=date(2026, 12, 2),
        source_account_id=ledger["bank"],
        destination_account_id=ledger["cash"],
        amount=750,
        session_factory=session_factory,
    )
    after = get_financial_position(as_of=date(2026, 12, 2), session_factory=session_factory)
    assert before["tracked_assets"] == after["tracked_assets"]
    assert before["tracked_net_worth"] == after["tracked_net_worth"]


def test_financial_position_future_transaction_excluded(session_factory, ledger):
    create_income(
        tx_date=date(2026, 12, 10),
        destination_account_id=ledger["bank"],
        received_amount=2_000,
        items=[ItemInput(ledger["salary"], 2_000)],
        session_factory=session_factory,
    )
    before = get_financial_position(as_of=date(2026, 12, 9), session_factory=session_factory)
    after = get_financial_position(as_of=date(2026, 12, 10), session_factory=session_factory)
    assert before["tracked_assets"] == 12_500
    assert after["tracked_assets"] == 14_500


def test_balance_correction_affects_position_but_not_income_expense_funding(
    session_factory, ledger
):
    before_kpis = get_kpis(
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        session_factory=session_factory,
    )
    before_position = get_financial_position(
        as_of=date(2026, 12, 1),
        session_factory=session_factory,
    )

    create_balance_correction(
        tx_date=date(2026, 12, 2),
        account_id=ledger["card"],
        amount=500,
        reason="historical negative liability remediation",
        classification="DATA_FIXTURE_ARTIFACT",
        evidence="FIN-DQ-01",
        session_factory=session_factory,
    )

    after_kpis = get_kpis(
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        session_factory=session_factory,
    )
    after_position = get_financial_position(
        as_of=date(2026, 12, 2),
        session_factory=session_factory,
    )
    funding = get_expense_funding_analytics(
        start_date=date(2026, 12, 1),
        end_date=date(2027, 1, 1),
        session_factory=session_factory,
    )
    pay_cycle = get_pay_cycle_trend(
        as_of=date(2026, 12, 31),
        mode="CALENDAR_MONTH",
        cycle_count=3,
        session_factory=session_factory,
    )

    assert after_kpis.income == before_kpis.income == 0
    assert after_kpis.expense == before_kpis.expense == 0
    assert after_kpis.net_cash_flow == before_kpis.net_cash_flow == 0
    assert after_position["tracked_liabilities"] == (
        before_position["tracked_liabilities"] + 500
    )
    assert after_position["tracked_net_worth"] == (
        before_position["tracked_net_worth"] - 500
    )
    assert funding["total_expense"] == 0
    assert funding["transactions"] == []
    assert all(
        bucket["net_asset_cash_flow"] == 0
        and bucket["liability_change"] == 0
        for bucket in pay_cycle["buckets"]
        if bucket["period_start"] == date(2026, 12, 1)
    )



def test_position_opening_balance_setup_signal(session_factory, ledger):
    """Setup checklist: opening_balance + movement_count per account.

    A fresh Rp0 account reports 0/0 (confirm opening balance); an
    account opened with a balance or with movements never does.
    """
    from app.models.domain import AccountKind

    with session_factory.begin() as db:
        fresh = Account(
            name="Fresh Zero", kind=AccountKind.ASSET, subtype="CASH",
            opening_balance=0, opening_date=date(2026, 11, 1))
        db.add(fresh)
        db.flush()
        fresh_id = fresh.id
    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ledger["cash"],
        received_amount=500,
        items=[ItemInput(ledger["salary"], 500)],
        session_factory=session_factory,
    )
    position = get_financial_position(
        as_of=date(2026, 12, 1), session_factory=session_factory)
    by_id = {a["account_id"]: a for a in position["asset_accounts"]}
    assert by_id[fresh_id]["opening_balance"] == 0
    assert by_id[fresh_id]["movement_count"] == 0
    assert by_id[fresh_id]["balance_as_of"] == 0
    assert by_id[ledger["bank"]]["opening_balance"] == 10_000
    assert by_id[ledger["bank"]]["movement_count"] == 0
    assert by_id[ledger["cash"]]["movement_count"] == 1
    liab = {a["account_id"]: a for a in position["liability_accounts"]}
    assert liab[ledger["card"]]["opening_balance"] == 1_000
    assert liab[ledger["card"]]["movement_count"] == 0
