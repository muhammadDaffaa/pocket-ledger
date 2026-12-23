"""Canonical liquid/available definition (Alex, 23 Dec 2026).

Liquid = an active IDR asset that is NOT locked. Locked means either
the account is reserved (the lock flag) or its subtype is an
investment/locked instrument (stocks, funds, time deposits, ...).
Every other asset subtype counts as liquid, so a new bank/e-wallet
subtype can never silently drop out of Available the way SAVINGS
(BCA) once did. Currency/active/reserved checks stay at call sites
that already own them; this module owns only the subtype rule.
"""

NON_LIQUID_SUBTYPES = {
    "SAVINGS_FUND",
    "INVESTMENT",
    "BROKERAGE",
    "STOCK",
    "STOCKS",
    "MUTUAL_FUND",
    "RDPU",
    "ETF",
    "BOND",
    "DEPOSIT",
    "TIME_DEPOSIT",
    "FIXED_DEPOSIT",
}


def is_liquid_subtype(subtype) -> bool:
    return str(subtype or "").upper() not in NON_LIQUID_SUBTYPES


def is_liquid_account(account) -> bool:
    """Active, non-reserved asset with a liquid subtype.

    Currency is deliberately not checked here: IDR-only totals are a
    display-currency rule owned by each call site.
    """
    kind = getattr(account, "kind", None)
    kind_value = getattr(kind, "value", kind)
    return (
        str(kind_value or "").upper() == "ASSET"
        and bool(getattr(account, "active", True))
        and not bool(getattr(account, "is_reserved", False))
        and is_liquid_subtype(getattr(account, "subtype", None))
    )
