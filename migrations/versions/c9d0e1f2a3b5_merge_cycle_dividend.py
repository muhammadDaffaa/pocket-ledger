"""Merge cycle-assignment branch with DEVTEST dividend branch.

TEST upgrades through this merge (applies c9d0e1f2a3b4 on top of
e8f9a0b1c2d3). Production stays on c9d0e1f2a3b4 until Alex
approves the dividend page for Production, then upgrades here.
"""
from typing import Sequence, Union

revision: str = "c9d0e1f2a3b5"
down_revision: Union[str, Sequence[str], None] = (
    "e8f9a0b1c2d3", "c9d0e1f2a3b4")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
