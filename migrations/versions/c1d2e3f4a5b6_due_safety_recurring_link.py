"""Due safety: obligation liability link + payment occurrence link

Revision ID: c1d2e3f4a5b6
Revises: b9c8d7e6f5a4
Create Date: 2026-12-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "b9c8d7e6f5a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _fk_off() -> None:
    # Batch rebuild of transactions (FK children in movements/items)
    # needs enforcement suspended, same pattern as 436635b7f223.
    if op.get_bind().dialect.name != "sqlite":
        return
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")


def _fk_on() -> None:
    if op.get_bind().dialect.name != "sqlite":
        return
    violations = op.get_bind().execute(
        sa.text("PRAGMA foreign_key_check")).all()
    if violations:
        raise RuntimeError(f"FK violations after rebuild: {violations}")
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=ON")


def upgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "recurring_obligations" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns(
            "recurring_obligations")}
        if "account_id" not in cols:
            with op.batch_alter_table("recurring_obligations") as batch:
                batch.add_column(sa.Column("account_id", sa.Integer(),
                                           nullable=True))
                batch.create_foreign_key(
                    "fk_recurring_obligation_account", "accounts",
                    ["account_id"], ["id"], ondelete="SET NULL")
    if "transactions" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns(
            "transactions")}
        if "recurring_obligation_id" not in cols:
            _fk_off()
            with op.batch_alter_table("transactions") as batch:
                batch.add_column(sa.Column(
                    "recurring_obligation_id", sa.Integer(), nullable=True))
                batch.add_column(sa.Column(
                    "recurring_due_date", sa.Date(), nullable=True))
                # Legacy DBs stamped past recurring-table creation
                # have no table to reference; columns only there.
                if "recurring_obligations" in tables:
                    batch.create_foreign_key(
                        "fk_transaction_recurring_obligation",
                        "recurring_obligations",
                        ["recurring_obligation_id"], ["id"],
                        ondelete="SET NULL")
                batch.create_check_constraint(
                    "ck_transaction_recurring_link",
                    "(recurring_obligation_id IS NULL AND "
                    "recurring_due_date IS NULL) OR "
                    "(recurring_obligation_id IS NOT NULL AND "
                    "recurring_due_date IS NOT NULL)")
            op.create_index("ix_transaction_recurring_obligation",
                            "transactions", ["recurring_obligation_id"])
            _fk_on()


def downgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "transactions" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns(
            "transactions")}
        if "recurring_obligation_id" in cols:
            op.drop_index("ix_transaction_recurring_obligation",
                          table_name="transactions")
            _fk_off()
            with op.batch_alter_table("transactions") as batch:
                batch.drop_constraint("ck_transaction_recurring_link",
                                      type_="check")
                batch.drop_column("recurring_due_date")
                batch.drop_column("recurring_obligation_id")
            _fk_on()
    if "recurring_obligations" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns(
            "recurring_obligations")}
        if "account_id" in cols:
            with op.batch_alter_table("recurring_obligations") as batch:
                batch.drop_column("account_id")
