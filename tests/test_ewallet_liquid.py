"""Regression: canonical EWALLET subtype must count as liquid.

Settings/Mini App create e-wallet accounts with subtype EWALLET, while
older liquid calculations only listed E_WALLET, so GoPay/Jago balances
were excluded from Available/liquid. Both spellings stay supported.
"""

from datetime import date
import importlib.util
from pathlib import Path

from app.models.domain import Account, AccountKind
from app.services import kpis, reimbursement
from app.services.kpis import get_financial_position
from features.telegram import menu as telegram_menu

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "finance_reminder.py"
_spec = importlib.util.spec_from_file_location("finance_reminder_ewallet", SCRIPT)
reminder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reminder)


def test_all_liquid_definitions_include_canonical_and_legacy_ewallet():
    for subtypes in (
        kpis.LIQUID_SUBTYPES,
        reimbursement.LIQUID_SUBTYPES,
        reminder.LIQUID_SUBTYPES,
        telegram_menu._LIQUID_SUBTYPES,
    ):
        assert {"EWALLET", "E_WALLET", "SAVINGS"} <= subtypes


def test_ewallet_accounts_count_toward_available_balance(session_factory):
    with session_factory.begin() as db:
        db.add_all([
            Account(name="GoPay", kind=AccountKind.ASSET, subtype="EWALLET",
                    opening_balance=75_000, opening_date=date(2026, 12, 22)),
            Account(name="Legacy Wallet", kind=AccountKind.ASSET,
                    subtype="E_WALLET", opening_balance=25_000,
                    opening_date=date(2026, 12, 22)),
            Account(name="Reserved Wallet", kind=AccountKind.ASSET,
                    subtype="EWALLET", is_reserved=True,
                    opening_balance=999_000, opening_date=date(2026, 12, 22)),
            # Plain bank savings (BCA) is liquid (23 Dec 2026 fix).
            Account(name="BCA", kind=AccountKind.ASSET, subtype="SAVINGS",
                    opening_balance=50_000, opening_date=date(2026, 12, 22)),
            Account(name="Reserved Savings", kind=AccountKind.ASSET,
                    subtype="SAVINGS", is_reserved=True,
                    opening_balance=888_000, opening_date=date(2026, 12, 22)),
        ])
    position = get_financial_position(
        as_of=date(2026, 12, 22), session_factory=session_factory)
    assert position["available_balance"] == 150_000
