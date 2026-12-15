"""ALLOCATION category type + category-account links (15 Dec 2026)

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-15

Design (Alex approved): third CategoryType ALLOCATION beside
EXPENSE/INCOME. Saving budgets fill from transfers into linked
saving accounts; car installment (principal) fills from repayments
of the linked liability. Allocation is excluded from expense
reports/totals and included in budget-vs-actual.

Data changes, by name, only where the rows exist (DEV/TEST seeds
without these names are untouched):
- Root "Financial Allocation" and "Future/Sinking Fund" /
  "Future / Sinking Fund" (and their subcategories) -> ALLOCATION.
- Under root "Transport": an existing car-installment-like
  subcategory is converted to ALLOCATION; otherwise a new
  "Car Installment" ALLOCATION subcategory is created.
- Links: "Calm Fund" + "Hamzah's Saving" (either apostrophe) ->
  Financial Allocation; "Car Debt" -> the car installment category.

categories.tx_type is a plain VARCHAR in SQLite (no CHECK), so the
new enum value needs no table rebuild.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "e6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ALLOCATION_ROOTS = (
    "Financial Allocation",
    "Future/Sinking Fund",
    "Future / Sinking Fund",
)
CAR_INSTALLMENT_PATTERNS = (
    "%car%install%",
    "%cicilan mobil%",
    "%car loan%",
    "%installment%",
    "%cicilan%",
)


def _root_id(conn, name):
    return conn.execute(
        sa.text(
            "SELECT id FROM categories "
            "WHERE name = :name AND parent_category_id IS NULL"
        ),
        {"name": name},
    ).scalar()


def upgrade() -> None:
    op.create_table(
        "category_account_links",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "category_id", "account_id", name="uq_category_account_link"
        ),
    )
    op.create_index(
        "ix_category_account_link_account",
        "category_account_links",
        ["account_id"],
    )

    conn = op.get_bind()
    for name in ALLOCATION_ROOTS:
        root_id = _root_id(conn, name)
        if root_id is None:
            continue
        conn.execute(
            sa.text(
                "UPDATE categories SET tx_type = 'ALLOCATION' "
                "WHERE id = :id OR parent_category_id = :id"
            ),
            {"id": root_id},
        )

    car_category_id = None
    transport_id = _root_id(conn, "Transport")
    if transport_id is not None:
        for pattern in CAR_INSTALLMENT_PATTERNS:
            car_category_id = conn.execute(
                sa.text(
                    "SELECT id FROM categories "
                    "WHERE parent_category_id = :parent "
                    "AND lower(name) LIKE :pattern ORDER BY id LIMIT 1"
                ),
                {"parent": transport_id, "pattern": pattern},
            ).scalar()
            if car_category_id is not None:
                break
        if car_category_id is None:
            conn.execute(
                sa.text(
                    "INSERT INTO categories "
                    "(name, tx_type, active, parent_category_id, "
                    "expense_classification) VALUES "
                    "('Car Installment', 'ALLOCATION', 1, :parent, "
                    "'UNCLASSIFIED')"
                ),
                {"parent": transport_id},
            )
            car_category_id = conn.execute(
                sa.text(
                    "SELECT id FROM categories "
                    "WHERE parent_category_id = :parent "
                    "AND name = 'Car Installment'"
                ),
                {"parent": transport_id},
            ).scalar()
        else:
            conn.execute(
                sa.text(
                    "UPDATE categories SET tx_type = 'ALLOCATION' "
                    "WHERE id = :id"
                ),
                {"id": car_category_id},
            )

    def link(category_id, account_names):
        if category_id is None:
            return
        for account_name in account_names:
            account_id = conn.execute(
                sa.text("SELECT id FROM accounts WHERE name = :name"),
                {"name": account_name},
            ).scalar()
            if account_id is None:
                continue
            exists = conn.execute(
                sa.text(
                    "SELECT id FROM category_account_links "
                    "WHERE category_id = :category_id "
                    "AND account_id = :account_id"
                ),
                {"category_id": category_id, "account_id": account_id},
            ).scalar()
            if exists is None:
                conn.execute(
                    sa.text(
                        "INSERT INTO category_account_links "
                        "(category_id, account_id) VALUES "
                        "(:category_id, :account_id)"
                    ),
                    {
                        "category_id": category_id,
                        "account_id": account_id,
                    },
                )

    link(
        _root_id(conn, "Financial Allocation"),
        ("Calm Fund", "Hamzah’s Saving", "Hamzah's Saving"),
    )
    link(car_category_id, ("Car Debt",))


def downgrade() -> None:
    conn = op.get_bind()
    for name in ALLOCATION_ROOTS:
        root_id = _root_id(conn, name)
        if root_id is not None:
            conn.execute(
                sa.text(
                    "UPDATE categories SET tx_type = 'EXPENSE' "
                    "WHERE id = :id OR parent_category_id = :id"
                ),
                {"id": root_id},
            )
    transport_id = _root_id(conn, "Transport")
    if transport_id is not None:
        # A created "Car Installment" row stays as an Expense
        # subcategory; deleting it could lose budget history.
        conn.execute(
            sa.text(
                "UPDATE categories SET tx_type = 'EXPENSE' "
                "WHERE parent_category_id = :parent "
                "AND tx_type = 'ALLOCATION'"
            ),
            {"parent": transport_id},
        )
    op.drop_index(
        "ix_category_account_link_account",
        table_name="category_account_links",
    )
    op.drop_table("category_account_links")
