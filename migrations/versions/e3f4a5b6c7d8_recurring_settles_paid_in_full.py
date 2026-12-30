"""Bills: paid-in-full marker for early/cheaper payments

Revision ID: e3f4a5b6c7d8
Revises: d8e9f0a1b2c3
Create Date: 2026-12-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e3f4a5b6c7d8"
down_revision: Union[str, Sequence[str], None] = "d8e9f0a1b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if "transactions" not in sa.inspect(bind).get_table_names():
        return
    cols = {c["name"] for c in sa.inspect(bind).get_columns(
        "transactions")}
    if "recurring_settles" not in cols:
        # Plain ADD COLUMN with a constant default: no table
        # rebuild, existing rows read as not-settled (partial
        # payments keep the remainder due, as before).
        op.add_column(
            "transactions",
            sa.Column("recurring_settles", sa.Boolean(),
                      nullable=False, server_default="0"))


def downgrade() -> None:
    bind = op.get_bind()
    if "transactions" not in sa.inspect(bind).get_table_names():
        return
    cols = {c["name"] for c in sa.inspect(bind).get_columns(
        "transactions")}
    if "recurring_settles" in cols:
        op.drop_column("transactions", "recurring_settles")
