from datetime import date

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
from app.services.transactions import ItemInput, PaymentInput, create_expense, create_income, create_transfer


REPORT_START = date(2026, 11, 1)
REPORT_END = date(2026, 11, 30)


def test_domain_reconciliation_after_each_transaction(session_factory):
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
        rent_fund = Account(
            name="Rent Fund",
            kind=AccountKind.ASSET,
            subtype="SAVINGS_FUND",
            is_reserved=True,
            opening_balance=0,
            opening_date=date(2026, 11, 1),
        )
        credit_card = Account(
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
        budget_config = BudgetConfig(
            id=1,
            cycle_type=BudgetCycleType.PAYDAY,
            payday_anchor=25,
        )
        db.add_all(
            [bank, cash, rent_fund, credit_card, friend_debt, food, household, salary, budget_config]
        )
        db.flush()
        period = BudgetPeriod(
            budget_config_id=budget_config.id,
            start_date=date(2026, 11, 25),
            end_date=date(2026, 12, 24),
            overall_limit=0,
        )
        db.add(period)
        db.flush()
        ids = {
            "bank": bank.id,
            "cash": cash.id,
            "rent_fund": rent_fund.id,
            "credit_card": credit_card.id,
            "friend_debt": friend_debt.id,
            "food": food.id,
            "household": household.id,
            "salary": salary.id,
            "period": period.id,
        }

    def assert_snapshot(label, expected):
        actual_accounts = {
            name: get_account_balance(ids[name], session_factory=session_factory)
            for name in ("bank", "cash", "rent_fund", "credit_card", "friend_debt")
        }
        kpis = get_kpis(
            start_date=REPORT_START,
            end_date=REPORT_END,
            session_factory=session_factory,
        )
        actual = {
            "accounts": actual_accounts,
            "net_worth": kpis.net_worth,
            "cashflow": kpis.cashflow,
            "spending": kpis.spending,
            "available_money": kpis.available_money,
        }
        assert actual == expected, f"{label}: expected {expected}, got {actual}"

    assert_snapshot(
        "initial state",
        {
            "accounts": {
                "bank": 10_000_000,
                "cash": 500_000,
                "rent_fund": 0,
                "credit_card": 0,
                "friend_debt": 500_000,
            },
            "net_worth": 10_000_000,
            "cashflow": 0,
            "spending": 0,
            "available_money": 10_500_000,
        },
    )

    create_income(
        tx_date=date(2026, 11, 22),
        destination_account_id=ids["bank"],
        received_amount=7_000_000,
        items=[ItemInput(ids["salary"], 7_000_000)],
        session_factory=session_factory,
    )
    assert_snapshot(
        "after salary income",
        {
            "accounts": {
                "bank": 17_000_000,
                "cash": 500_000,
                "rent_fund": 0,
                "credit_card": 0,
                "friend_debt": 500_000,
            },
            "net_worth": 17_000_000,
            "cashflow": 7_000_000,
            "spending": 0,
            "available_money": 17_500_000,
        },
    )

    create_expense(
        tx_date=date(2026, 11, 23),
        budget_period_id=ids["period"],
        items=[
            ItemInput(ids["food"], 300_000),
            ItemInput(ids["household"], 200_000),
        ],
        payments=[
            PaymentInput(ids["bank"], 300_000),
            PaymentInput(ids["credit_card"], 200_000),
        ],
        session_factory=session_factory,
    )
    assert_snapshot(
        "after split expense",
        {
            "accounts": {
                "bank": 16_700_000,
                "cash": 500_000,
                "rent_fund": 0,
                "credit_card": 200_000,
                "friend_debt": 500_000,
            },
            "net_worth": 16_500_000,
            "cashflow": 6_700_000,
            "spending": 500_000,
            "available_money": 17_200_000,
        },
    )

    create_transfer(
        tx_date=date(2026, 11, 24),
        source_account_id=ids["bank"],
        destination_account_id=ids["rent_fund"],
        amount=2_000_000,
        session_factory=session_factory,
    )
    assert_snapshot(
        "after reserved fund transfer",
        {
            "accounts": {
                "bank": 14_700_000,
                "cash": 500_000,
                "rent_fund": 2_000_000,
                "credit_card": 200_000,
                "friend_debt": 500_000,
            },
            "net_worth": 16_500_000,
            "cashflow": 6_700_000,
            "spending": 500_000,
            "available_money": 15_200_000,
        },
    )

    create_transfer(
        tx_date=date(2026, 11, 25),
        source_account_id=ids["bank"],
        destination_account_id=ids["credit_card"],
        amount=200_000,
        session_factory=session_factory,
    )
    assert_snapshot(
        "after credit card repayment",
        {
            "accounts": {
                "bank": 14_500_000,
                "cash": 500_000,
                "rent_fund": 2_000_000,
                "credit_card": 0,
                "friend_debt": 500_000,
            },
            "net_worth": 16_500_000,
            "cashflow": 6_500_000,
            "spending": 500_000,
            "available_money": 15_000_000,
        },
    )