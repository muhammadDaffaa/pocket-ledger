"""Liquid definition regressions.

History: EWALLET vs legacy E_WALLET, then SAVINGS (BCA) dropped out of
a subtype whitelist. Alex rule (23 Dec 2026): only locked money is
non-liquid -- reserved accounts and investment/locked subtypes such
as stocks/funds. Every other asset subtype counts.
"""

from datetime import date
import importlib.util
from pathlib import Path

from app.models.domain import Account, AccountKind
from app.services import kpis, reimbursement
from app.services.kpis import get_financial_position, get_kpis
from app.services.liquidity import NON_LIQUID_SUBTYPES, is_liquid_subtype
from features.telegram import menu as telegram_menu

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "finance_reminder.py"
_spec = importlib.util.spec_from_file_location("finance_reminder_ewallet", SCRIPT)
reminder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reminder)


def test_all_liquid_definitions_agree_on_locked_subtypes():
    for subtypes in (
        kpis.NON_LIQUID_SUBTYPES,
        reimbursement.NON_LIQUID_SUBTYPES,
        reminder.NON_LIQUID_SUBTYPES,
        telegram_menu._NON_LIQUID_SUBTYPES,
    ):
        assert subtypes == NON_LIQUID_SUBTYPES
    # Bank/e-wallet/cash subtypes are liquid; stocks/funds are not.
    for subtype in ("CASH", "CHECKING", "EWALLET", "E_WALLET", "BANK",
                    "SAVINGS", "SOME_FUTURE_BANK_SUBTYPE", "", None):
        assert is_liquid_subtype(subtype)
    for subtype in ("SAVINGS_FUND", "INVESTMENT", "STOCK", "RDPU",
                    "TIME_DEPOSIT"):
        assert not is_liquid_subtype(subtype)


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


def test_only_locked_money_is_excluded_from_liquid(session_factory):
    with session_factory.begin() as db:
        db.add_all([
            Account(name="BCA", kind=AccountKind.ASSET, subtype="SAVINGS",
                    opening_balance=100_000, opening_date=date(2026, 12, 22)),
            Account(name="Future Bank", kind=AccountKind.ASSET,
                    subtype="SOME_FUTURE_BANK_SUBTYPE",
                    opening_balance=10_000, opening_date=date(2026, 12, 22)),
            # Stocks/funds stay out even when not flagged reserved.
            Account(name="IDX Stocks", kind=AccountKind.ASSET,
                    subtype="SAVINGS_FUND", is_reserved=False,
                    opening_balance=500_000, opening_date=date(2026, 12, 22)),
            Account(name="Locked Savings", kind=AccountKind.ASSET,
                    subtype="SAVINGS", is_reserved=True,
                    opening_balance=700_000, opening_date=date(2026, 12, 22)),
            Account(name="Inactive Cash", kind=AccountKind.ASSET,
                    subtype="CASH", active=False,
                    opening_balance=900_000, opening_date=date(2026, 12, 22)),
        ])
    position = get_financial_position(
        as_of=date(2026, 12, 22), session_factory=session_factory)
    assert position["available_balance"] == 110_000
    kpis = get_kpis(as_of=date(2026, 12, 22),
                    session_factory=session_factory)
    assert kpis.available_money == 110_000
    assert kpis.available_balance == 110_000
