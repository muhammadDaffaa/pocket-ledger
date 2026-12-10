"""hierarchical budget category schema

Revision ID: 436635b7f223
Revises: b68d07c2727a
Create Date: 2026-11-19 06:29:54.170554

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '436635b7f223'
down_revision: Union[str, Sequence[str], None] = 'b68d07c2727a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _disable_foreign_keys_for_sqlite_rebuild() -> None:
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")
        foreign_keys = op.get_bind().execute(
            sa.text("PRAGMA foreign_keys")
        ).scalar_one()
        if foreign_keys != 0:
            raise RuntimeError(
                "SQLite foreign-key enforcement could not be suspended for "
                "the categories table rebuild"
            )


def _restore_foreign_keys_after_sqlite_rebuild() -> None:
    violations = op.get_bind().execute(
        sa.text("PRAGMA foreign_key_check")
    ).all()
    if violations:
        raise RuntimeError(
            f"SQLite foreign-key violations after categories rebuild: {violations}"
        )
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=ON")
        foreign_keys = op.get_bind().execute(
            sa.text("PRAGMA foreign_keys")
        ).scalar_one()
        if foreign_keys != 1:
            raise RuntimeError(
                "SQLite foreign-key enforcement was not restored after "
                "the categories table rebuild"
            )


def upgrade() -> None:
    _disable_foreign_keys_for_sqlite_rebuild()
    op.execute("PRAGMA legacy_alter_table=ON")
    op.rename_table("categories", "categories_v1")
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "tx_type",
            sa.Enum("EXPENSE", "INCOME", name="categorytype"),
            nullable=False,
        ),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("parent_category_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "parent_category_id IS NULL OR parent_category_id <> id",
            name="ck_category_parent_not_self",
        ),
        sa.ForeignKeyConstraint(
            ["parent_category_id"],
            ["categories.id"],
            name="fk_categories_parent_category_id",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        "INSERT INTO categories "
        "(id, name, tx_type, active, parent_category_id) "
        "SELECT id, name, tx_type, active, NULL FROM categories_v1"
    )
    op.drop_table("categories_v1")
    op.execute("PRAGMA legacy_alter_table=OFF")

    op.create_index(
        "uq_category_root_name_type",
        "categories",
        ["name", "tx_type"],
        unique=True,
        sqlite_where=sa.text("parent_category_id IS NULL"),
    )
    op.create_index(
        "uq_category_child_parent_name",
        "categories",
        ["parent_category_id", "name"],
        unique=True,
        sqlite_where=sa.text("parent_category_id IS NOT NULL"),
    )
    op.create_index("ix_category_parent", "categories", ["parent_category_id"])

    op.create_table(
        "budget_child_allocations",
        sa.Column("budget_period_id", sa.Integer(), nullable=False),
        sa.Column("child_category_id", sa.Integer(), nullable=False),
        sa.Column("planned_amount", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "planned_amount >= 0",
            name="ck_child_allocation_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["budget_period_id"],
            ["budget_periods.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["child_category_id"], ["categories.id"]),
        sa.PrimaryKeyConstraint("budget_period_id", "child_category_id"),
    )
    op.create_index(
        "ix_budget_child_allocation_child",
        "budget_child_allocations",
        ["child_category_id"],
    )
    _restore_foreign_keys_after_sqlite_rebuild()


def downgrade() -> None:
    h05_data_exists = op.get_bind().execute(
        sa.text(
            "SELECT "
            "EXISTS("
            "SELECT 1 FROM categories WHERE parent_category_id IS NOT NULL"
            ") OR EXISTS("
            "SELECT 1 FROM budget_child_allocations"
            ")"
        )
    ).scalar_one()
    if h05_data_exists:
        raise RuntimeError(
            "H05 category or allocation data exists; restore the pre-migration "
            "backup instead of downgrading"
        )

    _disable_foreign_keys_for_sqlite_rebuild()
    op.drop_index(
        "ix_budget_child_allocation_child",
        table_name="budget_child_allocations",
    )
    op.drop_table("budget_child_allocations")

    op.drop_index("ix_category_parent", table_name="categories")
    op.drop_index("uq_category_child_parent_name", table_name="categories")
    op.drop_index("uq_category_root_name_type", table_name="categories")

    op.execute("PRAGMA legacy_alter_table=ON")
    op.rename_table("categories", "categories_h05")
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "tx_type",
            sa.Enum("EXPENSE", "INCOME", name="categorytype"),
            nullable=False,
        ),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "name",
            "tx_type",
            name="uq_category_name_type",
        ),
    )
    op.execute(
        "INSERT INTO categories (id, name, tx_type, active) "
        "SELECT id, name, tx_type, active FROM categories_h05"
    )
    op.drop_table("categories_h05")
    op.execute("PRAGMA legacy_alter_table=OFF")
    _restore_foreign_keys_after_sqlite_rebuild()
