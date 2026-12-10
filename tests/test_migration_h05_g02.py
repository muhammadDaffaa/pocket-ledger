from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.db import enforce_sqlite_foreign_keys
from app.models.domain import BudgetChildAllocation, Category, CategoryType


ROOT = Path(__file__).parents[1]
H05_REVISION = "436635b7f223"
V1_2_REVISION = "b68d07c2727a"


def alembic_config(database_path: Path) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    return config


def prepare_v1_2_database(database_path: Path) -> tuple[dict[str, object], list[tuple]]:
    command.upgrade(alembic_config(database_path), V1_2_REVISION)
    engine = create_engine(f"sqlite:///{database_path}")
    enforce_sqlite_foreign_keys(engine)
    with engine.begin() as connection:
        account_id = connection.execute(
            text(
                "INSERT INTO accounts "
                "(name, kind, subtype, is_reserved, opening_balance, opening_date, active) "
                "VALUES ('Migration Test Asset', 'ASSET', 'CHECKING', 0, 100000, "
                "'2026-01-01', 1)"
            )
        ).lastrowid
        category_id = connection.execute(
            text(
                "INSERT INTO categories "
                "(name, tx_type, active) "
                "VALUES ('Migration Test Expense', 'EXPENSE', 1)"
            )
        ).lastrowid
        connection.execute(
            text(
                "INSERT INTO budget_configs "
                "(id, cycle_type, payday_anchor, active) "
                "VALUES (1, 'CALENDAR_MONTH', NULL, 1)"
            )
        )
        period_id = connection.execute(
            text(
                "INSERT INTO budget_periods "
                "(budget_config_id, start_date, end_date, overall_limit) "
                "VALUES (1, '2026-11-25', '2026-12-24', 0)"
            )
        ).lastrowid
        connection.execute(
            text(
                "INSERT INTO budget_category_limits "
                "(budget_period_id, category_id, amount_limit) "
                "VALUES (:period_id, :category_id, 125000)"
            ),
            {"period_id": period_id, "category_id": category_id},
        )
        transaction_id = connection.execute(
            text(
                "INSERT INTO transactions "
                "(tx_type, tx_date, counterparty, description, budget_period_id) "
                "VALUES ('EXPENSE', '2026-11-26', 'Migration merchant', "
                "'Migration item', :period_id)"
            ),
            {"period_id": period_id},
        ).lastrowid
        item_id = connection.execute(
            text(
                "INSERT INTO transaction_items "
                "(transaction_id, category_id, description, amount) "
                "VALUES (:transaction_id, :category_id, 'Migrated reference', 25000)"
            ),
            {"transaction_id": transaction_id, "category_id": category_id},
        ).lastrowid
        movement_id = connection.execute(
            text(
                "INSERT INTO account_movements "
                "(transaction_id, account_id, role, balance_delta) "
                "VALUES (:transaction_id, :account_id, 'SOURCE', -25000)"
            ),
            {"transaction_id": transaction_id, "account_id": account_id},
        ).lastrowid

    with engine.connect() as connection:
        snapshot = {
            "categories": connection.execute(
                text(
                    "SELECT id, name, tx_type, active FROM categories "
                    "ORDER BY id"
                )
            ).all(),
            "limits": connection.execute(
                text(
                    "SELECT budget_period_id, category_id, amount_limit "
                    "FROM budget_category_limits "
                    "ORDER BY budget_period_id, category_id"
                )
            ).all(),
            "items": connection.execute(
                text(
                    "SELECT id, transaction_id, category_id, amount "
                    "FROM transaction_items ORDER BY id"
                )
            ).all(),
            "transactions": connection.execute(
                text(
                    "SELECT id, tx_type, tx_date, budget_period_id "
                    "FROM transactions ORDER BY id"
                )
            ).all(),
            "movements": connection.execute(
                text(
                    "SELECT id, transaction_id, account_id, role, balance_delta "
                    "FROM account_movements ORDER BY id"
                )
            ).all(),
        }
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
        assert snapshot["items"] == [(item_id, transaction_id, category_id, 25000)]
        assert snapshot["movements"] == [
            (movement_id, transaction_id, account_id, "SOURCE", -25000)
        ]
    engine.dispose()
    return snapshot, [*snapshot["categories"]]


def assert_v1_2_rows_preserved(engine, snapshot: dict[str, object]) -> None:
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT id, name, tx_type, active FROM categories ORDER BY id")
        ).all() == snapshot["categories"]
        assert connection.execute(
            text(
                "SELECT budget_period_id, category_id, amount_limit "
                "FROM budget_category_limits "
                "ORDER BY budget_period_id, category_id"
            )
        ).all() == snapshot["limits"]
        assert connection.execute(
            text(
                "SELECT id, transaction_id, category_id, amount "
                "FROM transaction_items ORDER BY id"
            )
        ).all() == snapshot["items"]
        assert connection.execute(
            text(
                "SELECT id, tx_type, tx_date, budget_period_id "
                "FROM transactions ORDER BY id"
            )
        ).all() == snapshot["transactions"]
        assert connection.execute(
            text(
                "SELECT id, transaction_id, account_id, role, balance_delta "
                "FROM account_movements ORDER BY id"
            )
        ).all() == snapshot["movements"]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
        assert connection.execute(text("PRAGMA integrity_check")).scalar_one() == "ok"


def test_h05_revision_upgrades_preserves_rows_and_creates_no_synthetic_data(tmp_path):
    database_path = tmp_path / "h05-upgrade.db"
    snapshot, category_rows = prepare_v1_2_database(database_path)

    command.upgrade(alembic_config(database_path), H05_REVISION)

    engine = create_engine(f"sqlite:///{database_path}")
    enforce_sqlite_foreign_keys(engine)
    inspector = inspect(engine)
    assert {"budget_child_allocations"} <= set(inspector.get_table_names())
    assert any(
        index["name"] == "uq_category_root_name_type"
        and index["unique"]
        for index in inspector.get_indexes("categories")
    )
    assert any(
        index["name"] == "uq_category_child_parent_name"
        and index["unique"]
        for index in inspector.get_indexes("categories")
    )
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert connection.scalar(
            text("SELECT version_num FROM alembic_version")
        ) == H05_REVISION
        assert connection.scalar(
            text("SELECT count(*) FROM categories WHERE parent_category_id IS NOT NULL")
        ) == 0
        assert connection.scalar(
            text("SELECT count(*) FROM budget_child_allocations")
        ) == 0
        assert connection.execute(
            text("SELECT id FROM categories ORDER BY id")
        ).scalars().all() == [row[0] for row in category_rows]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
        upgraded_categories = connection.execute(
            text(
                "SELECT id, name, tx_type, active, parent_category_id "
                "FROM categories ORDER BY id"
            )
        ).all()
    assert_v1_2_rows_preserved(engine, snapshot)
    assert len(upgraded_categories) == len(snapshot["categories"])
    assert all(row[4] is None for row in upgraded_categories)
    engine.dispose()


def test_h05_revision_downgrades_clean_pre_h05_dataset(tmp_path):
    database_path = tmp_path / "h05-downgrade.db"
    snapshot, _ = prepare_v1_2_database(database_path)
    config = alembic_config(database_path)

    command.upgrade(config, H05_REVISION)
    command.downgrade(config, V1_2_REVISION)

    engine = create_engine(f"sqlite:///{database_path}")
    enforce_sqlite_foreign_keys(engine)
    inspector = inspect(engine)
    assert "budget_child_allocations" not in inspector.get_table_names()
    assert "parent_category_id" not in {
        column["name"] for column in inspector.get_columns("categories")
    }
    assert any(
        constraint["name"] == "uq_category_name_type"
        for constraint in inspector.get_unique_constraints("categories")
    )
    with engine.connect() as connection:
        assert connection.scalar(
            text("SELECT version_num FROM alembic_version")
        ) == V1_2_REVISION
    assert_v1_2_rows_preserved(engine, snapshot)
    engine.dispose()


def test_h05_model_constraints_and_relationships(session_factory, ledger):
    with session_factory.begin() as session:
        parent_a = Category(
            name="Hierarchy Parent A",
            tx_type=CategoryType.EXPENSE,
        )
        parent_b = Category(
            name="Hierarchy Parent B",
            tx_type=CategoryType.EXPENSE,
        )
        session.add_all([parent_a, parent_b])
        session.flush()
        child_a = Category(
            name="Shared Child",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=parent_a.id,
        )
        child_b = Category(
            name="Shared Child",
            tx_type=CategoryType.EXPENSE,
            parent_category_id=parent_b.id,
        )
        session.add_all([child_a, child_b])
        session.flush()
        allocation = BudgetChildAllocation(
            budget_period_id=ledger["period"],
            child_category_id=child_a.id,
            planned_amount=125_000,
        )
        session.add(allocation)
        parent_a_id = parent_a.id
        child_a_id = child_a.id

    with session_factory() as session:
        parent = session.get(Category, parent_a_id)
        assert {child.name for child in parent.children} == {"Shared Child"}
        assert session.get(
            BudgetChildAllocation,
            (ledger["period"], child_a_id),
        ).planned_amount == 125_000

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                Category(
                    name="Hierarchy Parent A",
                    tx_type=CategoryType.EXPENSE,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                Category(
                    name="Shared Child",
                    tx_type=CategoryType.EXPENSE,
                    parent_category_id=parent_a_id,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                Category(
                    name="Orphan Child",
                    tx_type=CategoryType.EXPENSE,
                    parent_category_id=999_999,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                BudgetChildAllocation(
                    budget_period_id=ledger["period"],
                    child_category_id=999_999,
                    planned_amount=1,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                BudgetChildAllocation(
                    budget_period_id=ledger["period"],
                    child_category_id=child_b.id,
                    planned_amount=-1,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.add(
                BudgetChildAllocation(
                    budget_period_id=ledger["period"],
                    child_category_id=child_a_id,
                    planned_amount=500,
                )
            )

    with pytest.raises(IntegrityError):
        with session_factory.begin() as session:
            session.delete(session.get(Category, parent_a_id))

    with session_factory() as session:
        assert session.execute(text("PRAGMA foreign_key_check")).all() == []
        assert session.get(Category, parent_a_id) is not None
