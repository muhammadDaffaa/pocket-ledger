"""Multi-account savings goals + optional account description.

Alex, 21 Dec 2026: one savings goal may link many asset accounts
(full native balance each). The junction table
``savings_goal_accounts`` becomes the single source of truth;
existing ``savings_goals.account_id`` links are backfilled before
the legacy column is dropped. Accounts gain a nullable
``description`` (optional note, blank stored as NULL by services).

Downgrade refuses when it would silently lose data: a goal with
more than one linked account, or any non-null account description.
Backup/restore remains the catastrophic rollback path.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "b3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _foreign_keys_off() -> None:
    """Batch-recreating savings_goals with FK enforcement on would
    cascade-delete junction rows and fail on allocation rows.
    PRAGMA is a no-op inside a transaction, so verify it stuck and
    refuse rather than silently lose links."""
    bind = op.get_bind()
    bind.exec_driver_sql("PRAGMA foreign_keys=OFF")
    if bind.exec_driver_sql("PRAGMA foreign_keys").scalar() != 0:
        raise RuntimeError(
            "Refusing migration: could not disable SQLite foreign "
            "keys before rebuilding savings_goals; links/allocations "
            "could be lost. Run the migration outside a transaction."
        )


def _foreign_keys_on() -> None:
    bind = op.get_bind()
    violations = bind.exec_driver_sql(
        "PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(
            f"Foreign key violations after migration: {violations!r}")
    bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def upgrade() -> None:
    _foreign_keys_off()
    op.add_column(
        "accounts", sa.Column("description", sa.String(length=500), nullable=True)
    )
    op.create_table(
        "savings_goal_accounts",
        sa.Column(
            "savings_goal_id",
            sa.Integer(),
            sa.ForeignKey("savings_goals.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_savings_goal_accounts_account",
        "savings_goal_accounts",
        ["account_id"],
    )
    op.execute(
        "INSERT INTO savings_goal_accounts (savings_goal_id, account_id) "
        "SELECT id, account_id FROM savings_goals "
        "WHERE account_id IS NOT NULL"
    )
    with op.batch_alter_table("savings_goals") as batch_op:
        batch_op.drop_column("account_id")
    _foreign_keys_on()


def downgrade() -> None:
    _foreign_keys_off()
    bind = op.get_bind()
    multi = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM ("
            "SELECT savings_goal_id FROM savings_goal_accounts "
            "GROUP BY savings_goal_id HAVING COUNT(*) > 1)"
        )
    ).scalar()
    if multi:
        raise RuntimeError(
            "Refusing downgrade: savings goals with multiple linked "
            "accounts exist; unlink down to one account per goal or "
            "restore the pre-deploy backup instead."
        )
    described = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM accounts WHERE description IS NOT NULL"
        )
    ).scalar()
    if described:
        raise RuntimeError(
            "Refusing downgrade: account descriptions exist and would "
            "be lost; clear them first or restore the pre-deploy "
            "backup instead."
        )
    with op.batch_alter_table("savings_goals") as batch_op:
        batch_op.add_column(
            sa.Column(
                "account_id",
                sa.Integer(),
                sa.ForeignKey("accounts.id", name="fk_savings_goals_account_id"),
                nullable=True,
            )
        )
    op.execute(
        "UPDATE savings_goals SET account_id = ("
        "SELECT account_id FROM savings_goal_accounts "
        "WHERE savings_goal_accounts.savings_goal_id = savings_goals.id)"
    )
    op.drop_index(
        "ix_savings_goal_accounts_account",
        table_name="savings_goal_accounts",
    )
    op.drop_table("savings_goal_accounts")
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_column("description")
    _foreign_keys_on()
