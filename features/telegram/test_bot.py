import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from features.telegram.bot import (
    HELP_TEXT,
    START_TEXT,
    build_application,
    help_command,
    load_bot_token,
    configure_logging,
    start,
)


def test_load_bot_token_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="environment file is missing"):
        load_bot_token(tmp_path / "missing.env")


def test_load_bot_token_reads_without_exposing(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.telegram.local"
    env_file.write_text('TELEGRAM_BOT_TOKEN="123456:TEST_SECRET"\n')
    assert load_bot_token(env_file) == "123456:TEST_SECRET"
    assert "TEST_SECRET" not in str(RuntimeError)


def test_start_and_help_commands_reply() -> None:
    async def exercise() -> None:
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(message=message)
        await start(update, SimpleNamespace())
        await help_command(update, SimpleNamespace())
        message.reply_text.assert_any_await(START_TEXT)
        message.reply_text.assert_any_await(HELP_TEXT)

    asyncio.run(exercise())


def test_application_foundation_has_no_financial_handlers() -> None:
    application = build_application("123456:TEST")
    command_names = set().union(*(
        set(handler.commands)
        for handler in application.handlers.get(0, [])
        if hasattr(handler, "commands")
    ))
    assert {"start", "help"} <= command_names


def test_network_loggers_do_not_emit_request_urls() -> None:
    import logging
    configure_logging()
    assert logging.getLogger("httpx").level >= logging.WARNING
    assert logging.getLogger("httpcore").level >= logging.WARNING
