"""wife gift subcategory parent configurable, default Charity

Revision ID: a2b3c4d5e6f7
Revises: f1e2d3c4b5a6

Moves the existing "Hadiah / uang saku istri" category row (same id,
so transactions, child ceilings and audit history are preserved)
from Lifestyle to Charity and stores the selected parent on
budget_configs so Alex can change it in Mini App Settings.
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "a2b3c4d5e6f7"
down_revision = "f1e2d3c4b5a6"
branch_labels = None
depends_on = None

GIFT_NAME = "Hadiah / uang saku istri"


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "budget_configs" in tables:
        cols = {c["name"] for c in sa.inspect(bind).get_columns("budget_configs")}
        if "wife_gift_parent_category_id" not in cols:
            # Raw ADD COLUMN: batch recreate fails FK drop because
            # budget_periods references budget_configs.
            bind.execute(sa.text(
                "ALTER TABLE budget_configs ADD COLUMN "
                "wife_gift_parent_category_id INTEGER "
                "REFERENCES categories(id)"))

    charity_id = bind.execute(sa.text(
        "SELECT id FROM categories WHERE name='Charity' "
        "AND tx_type='EXPENSE' AND parent_category_id IS NULL")
    ).scalar()
    if charity_id is None:
        bind.execute(sa.text(
            "INSERT INTO categories "
            "(name, tx_type, active, expense_classification, "
            "parent_category_id) VALUES "
            "('Charity', 'EXPENSE', 1, 'UNCLASSIFIED', NULL)"))
        charity_id = bind.execute(sa.text(
            "SELECT id FROM categories WHERE name='Charity' "
            "AND tx_type='EXPENSE' AND parent_category_id IS NULL")
        ).scalar()
    else:
        bind.execute(sa.text(
            "UPDATE categories SET active=1 WHERE id=:id"),
            {"id": charity_id})

    gift = bind.execute(sa.text(
        "SELECT id, parent_category_id FROM categories "
        "WHERE name=:name AND tx_type='EXPENSE' ORDER BY id LIMIT 1"),
        {"name": GIFT_NAME}).first()
    old_parent_id = gift[1] if gift else None
    old_parent_name = None
    if old_parent_id is not None:
        old_parent_name = bind.execute(sa.text(
            "SELECT name FROM categories WHERE id=:id"),
            {"id": old_parent_id}).scalar()
    if gift is not None and old_parent_id != charity_id:
        bind.execute(sa.text(
            "UPDATE categories SET parent_category_id=:parent, active=1, "
            "expense_classification='OTHER' WHERE id=:id"),
            {"parent": charity_id, "id": gift[0]})
        if "audit_events" in tables:
            bind.execute(sa.text(
            "INSERT INTO audit_events "
            "(created_at, operation, source, actor, entity_type, "
            "entity_id, reason, payload) VALUES "
            "(CURRENT_TIMESTAMP, 'WIFE_GIFT_CATEGORY_PARENT_CHANGED', "
            "'MIGRATION', 'ALEX', 'Category', :entity_id, "
            "'Wife gift subcategory moved to Charity', :payload)"),
            {"entity_id": gift[0], "payload": json.dumps({
                "gift_category_id": gift[0],
                "gift_category_name": GIFT_NAME,
                "old_parent_category_id": old_parent_id,
                "old_parent_category_name": old_parent_name,
                "new_parent_category_id": charity_id,
                "new_parent_category_name": "Charity",
                "moved_existing_category": True,
            }, sort_keys=True)})
    if "budget_configs" in tables:
        bind.execute(sa.text(
            "UPDATE budget_configs SET wife_gift_parent_category_id=:id "
            "WHERE id=1"), {"id": charity_id})


def downgrade() -> None:
    # Keep the category move/history; only drop the setting column.
    bind = op.get_bind()
    if "budget_configs" in set(sa.inspect(bind).get_table_names()):
        cols = {c["name"] for c in sa.inspect(bind).get_columns("budget_configs")}
        if "wife_gift_parent_category_id" in cols:
            bind.execute(sa.text(
                "ALTER TABLE budget_configs "
                "DROP COLUMN wife_gift_parent_category_id"))
