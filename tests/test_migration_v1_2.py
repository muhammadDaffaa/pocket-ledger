from datetime import date
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text

from app.models.domain import Account


def test_v1_1_database_upgrades_to_v1_2_without_losing_existing_rows(tmp_path):
    database_path = tmp_path / "migration.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    command.upgrade(config, "edb19e8d8bed")
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        # Raw insert against the v1.1 schema (ORM table carries columns
        # added by later migrations, e.g. accounts.currency).
        connection.execute(
            text(
                "INSERT INTO accounts (name, kind, subtype, is_reserved,"
                " opening_balance, opening_date, active) VALUES"
                " (:name, :kind, :subtype, :reserved, :balance, :opened,"
                " :active)"
            ),
            {"name": "Migration bank", "kind": "ASSET", "subtype": "BANK",
             "reserved": False, "balance": 1_000,
             "opened": date(2026, 11, 1), "active": True},
        )
    assert "savings_goals" not in inspect(engine).get_table_names()

    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert {"savings_goals", "savings_goal_allocations"} <= set(inspector.get_table_names())
    with engine.connect() as connection:
        assert connection.scalar(
            select(Account.__table__.c.opening_balance).where(
                Account.__table__.c.name == "Migration bank"
            )
        ) == 1_000
    assert any(
        item["name"] == "uq_savings_goal_period_allocation"
        for item in inspector.get_unique_constraints("savings_goal_allocations")
    )
    engine.dispose()