import asyncio

from features.telegram.read_api import (
    get_accounts,
    get_financial_position,
    get_history,
    get_monthly_summary,
)


def test_test_api_read_contracts_are_empty_and_typed() -> None:
    async def exercise() -> None:
        accounts = await get_accounts()
        history = await get_history()
        position = await get_financial_position()
        monthly = await get_monthly_summary()
        assert isinstance(accounts, list)
        assert isinstance(history, dict)
        assert history["items"] == []
        assert isinstance(position, dict)
        assert isinstance(monthly, dict)
        assert set(monthly) == {"cash_flow", "funding", "classification"}

    asyncio.run(exercise())
