"""recurring obligation date bounds (one-time calendar marks)

Revision ID: b9c8d7e6f5a4
Revises: a7b8c9d0e1f2
Create Date: 2026-12-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b9c8d7e6f5a4"
down_revision: Union[str, Sequence[str], None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Some legacy/test databases were stamped past the recurring
    # table creation without materialising it; nothing to bound then.
    if "recurring_obligations" not in sa.inspect(
            op.get_bind()).get_table_names():
        return
    with op.batch_alter_table("recurring_obligations") as batch:
        batch.add_column(sa.Column("start_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("end_date", sa.Date(), nullable=True))
        batch.create_check_constraint(
            "ck_recurring_date_bounds",
            "start_date IS NULL OR end_date IS NULL "
            "OR start_date <= end_date",
        )


def downgrade() -> None:
    if "recurring_obligations" not in sa.inspect(
            op.get_bind()).get_table_names():
        return
    with op.batch_alter_table("recurring_obligations") as batch:
        batch.drop_constraint("ck_recurring_date_bounds", type_="check")
        batch.drop_column("end_date")
        batch.drop_column("start_date")
