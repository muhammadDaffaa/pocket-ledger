from datetime import date

from sqlalchemy import select

from app.category_defaults import DEFAULT_CATEGORIES
from app.db import SessionLocal
from app.models.domain import (
    Account,
    AccountKind,
    BudgetConfig,
    BudgetCycleType,
    Category,
    CategoryType,
)


def run(session_factory=SessionLocal) -> None:
    with session_factory.begin() as db:
        if db.scalar(select(Account.id).limit(1)) is None:
            db.add_all(
                [
                    Account(
                        name="Bank",
                        kind=AccountKind.ASSET,
                        subtype="BANK",
                        opening_balance=10_000_000,
                        opening_date=date(2026, 11, 1),
                    ),
                    Account(
                        name="Cash",
                        kind=AccountKind.ASSET,
                        subtype="CASH",
                        opening_balance=500_000,
                        opening_date=date(2026, 11, 1),
                    ),
                    Account(
                        name="Rent Fund",
                        kind=AccountKind.ASSET,
                        subtype="SAVINGS_FUND",
                        is_reserved=True,
                        opening_balance=0,
                        opening_date=date(2026, 11, 1),
                    ),
                    Account(
                        name="Credit Card",
                        kind=AccountKind.LIABILITY,
                        subtype="CREDIT_CARD",
                        opening_balance=0,
                        opening_date=date(2026, 11, 1),
                    ),
                    Account(
                        name="Friend Debt",
                        kind=AccountKind.LIABILITY,
                        subtype="PERSONAL_DEBT",
                        opening_balance=500_000,
                        opening_date=date(2026, 11, 1),
                    ),
                ]
            )

        for name, tx_type, _ in DEFAULT_CATEGORIES:
            category_type = CategoryType(tx_type)
            exists = db.scalar(
                select(Category.id).where(
                    Category.name == name,
                    Category.tx_type == category_type,
                )
            )
            if exists is None:
                db.add(Category(name=name, tx_type=category_type, active=True))

        if db.get(BudgetConfig, 1) is None:
            db.add(
                BudgetConfig(
                    id=1,
                    cycle_type=BudgetCycleType.PAYDAY,
                    payday_anchor=25,
                )
            )


if __name__ == "__main__":
    run()
    print("Seed complete")