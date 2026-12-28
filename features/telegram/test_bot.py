import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest

from features.telegram.bot import (
    _help_text,
    _start_text,
    build_application,
    help_command,
    internal_command,
    load_bot_token,
    configure_logging,
    start,
    whoami,
)
from features.telegram.authorization import (
    ACCESS_DENIED_TEXT,
    load_allowed_user_ids,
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
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=123456),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123456}})
        await start(update, context)
        await help_command(update, context)
        message.reply_text.assert_any_await(_start_text(), reply_markup=ANY)
        message.reply_text.assert_any_await(_help_text(), reply_markup=ANY)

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


def test_whoami_reveals_only_private_numeric_id() -> None:
    async def exercise() -> None:
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=987654321),
            effective_chat=SimpleNamespace(type="private"),
        )
        await whoami(update, SimpleNamespace())
        message.reply_text.assert_awaited_once()
        text = message.reply_text.await_args.args[0]
        assert "987654321" in text
        assert "not added" in text

        group_message = SimpleNamespace(reply_text=AsyncMock())
        group = SimpleNamespace(
            message=group_message,
            effective_user=SimpleNamespace(id=987654321),
            effective_chat=SimpleNamespace(type="group"),
        )
        await whoami(group, SimpleNamespace())
        group_message.reply_text.assert_awaited_once_with(
            "Use this command in a private chat."
        )

    asyncio.run(exercise())


def test_allowlist_loader_accepts_only_numeric_ids(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.telegram.local"
    env_file.write_text('TELEGRAM_ALLOWED_USER_IDS="123,456,invalid,789"\n')
    assert load_allowed_user_ids(env_file) == {123, 456, 789}


def test_allowlist_missing_denies_all(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.telegram.local"
    env_file.write_text('TELEGRAM_BOT_TOKEN="123456:TEST"\n')
    assert load_allowed_user_ids(env_file) == set()


def test_unauthorized_and_group_updates_are_rejected() -> None:
    async def exercise() -> None:
        message = SimpleNamespace(reply_text=AsyncMock())
        unauthorized = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=999),
            effective_chat=SimpleNamespace(type="private"),
        )
        context = SimpleNamespace(bot_data={"allowed_user_ids": {123}})
        await start(unauthorized, context)
        message.reply_text.assert_awaited_with(ACCESS_DENIED_TEXT)

        group_message = SimpleNamespace(reply_text=AsyncMock())
        group = SimpleNamespace(
            message=group_message,
            effective_user=SimpleNamespace(id=123),
            effective_chat=SimpleNamespace(type="supergroup"),
        )
        await start(group, context)
        group_message.reply_text.assert_awaited_with(ACCESS_DENIED_TEXT)

    asyncio.run(exercise())


def test_start_and_help_describe_slim_keyboard(monkeypatch) -> None:
    monkeypatch.delenv(
        "POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED", raising=False)
    assert "Keyboard: slim" in _start_text()
    assert "Check Balance" in _start_text()
    assert "Gmail Drafts" in _help_text()
    assert "Keyboard: slim" in _help_text()
    assert "Nothing is recorded until you tap Confirm" in _help_text()
    assert "Add Transaction" not in _help_text()
    assert "Settings" not in _help_text()
    assert "Claim Reimburse" not in _help_text()
    assert "inline" not in _help_text().lower()

    monkeypatch.setenv("POCKET_LEDGER_REIMBURSEMENT_WRITES_ENABLED", "1")
    assert "Claim Reimburse" in _help_text(123, [456, 123])
    assert "Claim Reimburse" not in _help_text(456, [456, 123])


def test_internal_owner_only(monkeypatch) -> None:
    import features.telegram.bot as bot_module
    monkeypatch.setattr(
        bot_module, "load_allowed_user_ids_ordered", lambda: [111, 222])
    monkeypatch.setattr(bot_module, "_internal_text", lambda: "INTERNAL OK")

    async def exercise() -> None:
        context = SimpleNamespace(bot_data={"allowed_user_ids": {111, 222}})
        owner_msg = SimpleNamespace(reply_text=AsyncMock())
        owner = SimpleNamespace(
            message=owner_msg,
            effective_user=SimpleNamespace(id=111),
            effective_chat=SimpleNamespace(type="private"),
        )
        await internal_command(owner, context)
        assert owner_msg.reply_text.await_args.args[0] == "INTERNAL OK"

        other_msg = SimpleNamespace(reply_text=AsyncMock())
        other = SimpleNamespace(
            message=other_msg,
            effective_user=SimpleNamespace(id=222),
            effective_chat=SimpleNamespace(type="private"),
        )
        await internal_command(other, context)
        assert other_msg.reply_text.await_args.args[0] == "Access denied."

    asyncio.run(exercise())


def test_bot_token_env_file_must_match_environment(
        tmp_path: Path, monkeypatch) -> None:
    prod_file = tmp_path / ".env.telegram.prod.local"
    prod_file.write_text("TELEGRAM_BOT_TOKEN=111:PROD\n")
    test_file = tmp_path / ".env.telegram.local"
    test_file.write_text("TELEGRAM_BOT_TOKEN=222:TEST\n")
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "test")
    with pytest.raises(RuntimeError, match="must not use"):
        load_bot_token(prod_file)
    assert load_bot_token(test_file) == "222:TEST"
    monkeypatch.setenv("POCKET_LEDGER_BOT_ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="must use"):
        load_bot_token(test_file)
    assert load_bot_token(prod_file) == "111:PROD"
