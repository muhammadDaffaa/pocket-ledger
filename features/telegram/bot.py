from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from dotenv import dotenv_values
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from features.telegram.authorization import (
    is_wife_user,
    load_allowed_user_ids,
    load_allowed_user_ids_ordered,
    reject_if_unauthorized,
)
from features.telegram.write_api import (
    api_base_url,
    full_feature_enabled,
    mode_label,
    reimbursement_writes_enabled,
    writes_enabled,
)
from features.telegram.gmail_intake import gmail_intake_enabled
from features.telegram.menu import (
    callback,
    process_gmail_intake_queue,
    main_reply_keyboard,
    menu_text,
)


LOG = logging.getLogger("pocket-ledger.telegram")
PROCESS_STARTED = time.time()


def load_bot_token(env_file: str | Path | None = None) -> str:
    env_file = env_file or os.getenv("POCKET_LEDGER_BOT_ENV_FILE", ".env.telegram.local")
    path = Path(env_file)
    # Environment isolation: a bot must never load the other
    # environment's token file (TEST claim -> Production bot leak).
    bot_env = os.getenv("POCKET_LEDGER_BOT_ENVIRONMENT", "").strip().lower()
    if bot_env in {"prod", "production"} and \
            path.name != ".env.telegram.prod.local":
        raise RuntimeError(
            "Production bot must use .env.telegram.prod.local")
    if bot_env in {"dev", "development", "test", "testing"} and \
            path.name == ".env.telegram.prod.local":
        raise RuntimeError(
            "TEST bot must not use the Production bot env file")
    if not path.is_file():
        raise RuntimeError("Telegram bot environment file is missing")

    values = dotenv_values(path)
    token = values.get("TELEGRAM_BOT_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("Telegram bot token is not configured")

    token = token.strip()
    if ":" not in token:
        raise RuntimeError("Telegram bot token format is invalid")
    return token


def _claim_available(user_id=None, ordered_user_ids=None) -> bool:
    return reimbursement_writes_enabled() and (
        full_feature_enabled()
        or is_wife_user(user_id, ordered_user_ids))


def _start_text(user_id=None, ordered_user_ids=None) -> str:
    claim = (
        "Claim Reimbursement: amount, what for, date, category\n"
        if _claim_available(user_id, ordered_user_ids) else ""
    )
    full = full_feature_enabled()
    features = (
        "Add Transaction: expense, income, transfer\n"
        "Settings: categories\n"
        if full else "")
    note = (
        "Mode: DEV/TEST full features for testing.\n"
        if full else
        "Keyboard: slim. Everything else is in the Mini App.\n")
    return (
    "💰 Pocket Ledger\n"
    "━━━━━━━━━━━━━━━\n"
    "Tap a button below.\n\n"
    "👇 Buttons\n"
    f"{features}"
    "Check Balance: available balance and net worth\n"
    "Monthly Summary: income, expense, surplus\n"
    "Budget: ceilings and actuals\n"
    "Investment: holdings, dividends (not available money)\n"
    "Show Reimburse: claims and outstanding\n"
    "Gmail Drafts: review intake drafts\n"
    f"{claim}"
    "\n"
    f"{mode_label()}\n"
    f"{note}"
    "Send /start anytime to re-issue the buttons."
    )

def _help_text(user_id=None, ordered_user_ids=None) -> str:
    claim = (
        "Claim Reimbursement: tap, then follow Steps 1-5\n"
        "  Amount, what for, date, category, check + Confirm\n"
        "  Nothing is recorded until you tap Confirm.\n"
        if _claim_available(user_id, ordered_user_ids) else "")
    full = full_feature_enabled()
    features = (
        "Add Transaction: expense, income, transfer\n"
        "Settings: add expense, income, allocation category\n"
        if full else "")
    note = (
        "Mode: DEV/TEST full features for testing."
        if full else
        "Keyboard: slim. Everything else is in the Mini App.")
    return (
    "💰 Pocket Ledger Help\n"
    "━━━━━━━━━━━━━━━\n\n"
    "⌨️ Commands\n"
    "/start: main menu\n"
    "/help: show this help\n"
    "/internal: internal bot status (owner only)\n\n"
    "👇 Buttons\n"
    f"{features}"
    "Check Balance: available balance and net worth\n"
    "Monthly Summary: income, expense, surplus\n"
    "Budget: ceilings and actuals\n"
    "Investment: holdings, dividends (not available money)\n"
    "Show Reimburse: claims and outstanding\n"
    "Gmail Drafts: review intake drafts\n"
    f"{claim}"
    "\n"
    "📸 Shortcut intake\n"
    "Share OCR text to the bot.\n"
    "Check the draft, edit if needed.\n"
    "Nothing is recorded until you tap Confirm.\n\n"
    f"{note}\n"
    f"{mode_label()}"
    )

def _ordered(context) -> list[int]:
    ordered = (
        context.bot_data.get("ordered_allowed_user_ids")
        or context.bot_data.get("allowed_user_ids_ordered")
    )
    return [int(x) for x in ordered] if ordered else load_allowed_user_ids_ordered()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return
    # One message only: the persistent reply keyboard is the only
    # navigation surface; inline keyboards are retired.
    user_id = getattr(getattr(update, "effective_user", None), "id", None)
    ordered = _ordered(context)
    await update.message.reply_text(
        _start_text(user_id, ordered),
        reply_markup=main_reply_keyboard(user_id, ordered),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return
    user_id = getattr(getattr(update, "effective_user", None), "id", None)
    ordered = _ordered(context)
    await update.message.reply_text(
        _help_text(user_id, ordered),
        reply_markup=main_reply_keyboard(user_id, ordered))



def _internal_text() -> str:
    """Internal health for the owner only (Alex, 17 Dec 2026).
    Read-only; no balances, transactions, tokens, or chat IDs."""
    up_min = int((time.time() - PROCESS_STARTED) // 60)
    try:
        with urllib.request.urlopen(api_base_url() + "/health", timeout=3) as r:
            health = f"HTTP {r.status}"
    except Exception:
        health = "UNREACHABLE"
    db = Path(os.getenv("POCKET_LEDGER_DB_PATH", str(Path.home() / "pocket-ledger/production-data/pocket_ledger.db")))
    try:
        age_min = max(0, int((time.time() - db.stat().st_mtime) // 60))
        db_age = f"{age_min} min ago"
    except OSError:
        db_age = "not found"
    disk = shutil.disk_usage("/")
    return (
        "🛠️ Internal — Pocket Ledger Bot\n"
        "━━━━━━━━━━━━━━━\n"
        "Bot: alive, polling running\n"
        f"Process up: {up_min // 60}h {up_min % 60}m\n"
        f"Mode: {mode_label()}\n"
        f"API health: {health}\n"
        f"Writes: {'enabled' if writes_enabled() else 'disabled'}\n"
        f"Production DB changed: {db_age}\n"
        f"Disk free: {disk.free / 1e9:.1f} GB "
        f"({100 * disk.used / disk.total:.0f}% used)"
    )


async def internal_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    allowed = context.bot_data.get("allowed_user_ids", set())
    if await reject_if_unauthorized(update, allowed):
        return
    if update.message is None:
        return
    # Owner only: first allowlisted ID is Alex; other allowlisted
    # household members never see internal status.
    ordered = _ordered(context)
    user_id = getattr(getattr(update, "effective_user", None), "id", None)
    if not ordered or user_id != ordered[0]:
        await update.message.reply_text("Access denied.")
        return
    await update.message.reply_text(
        _internal_text(),
        reply_markup=main_reply_keyboard(user_id, ordered))


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    del context
    chat = getattr(update, "effective_chat", None)
    user = getattr(update, "effective_user", None)
    if getattr(chat, "type", None) != "private":
        if update.message is not None:
            await update.message.reply_text("Use this command in a private chat.")
        return
    user_id = getattr(user, "id", None)
    if not isinstance(user_id, int):
        if update.message is not None:
            await update.message.reply_text("Unable to determine Telegram user ID.")
        return
    if update.message is not None:
        await update.message.reply_text(
            "🪪 Telegram ID\n"
            "━━━━━━━━━━━━━━━\n"
            f"User ID: {user_id}\n"
            "Allowlist: not added automatically"
        )


async def telegram_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    del update
    LOG.error("Telegram handler error", exc_info=context.error)



async def _gmail_intake_loop(application) -> None:
    while True:
        try:
            await process_gmail_intake_queue(
                SimpleNamespace(bot=application.bot,
                                bot_data=application.bot_data))
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("Gmail BCA intake queue failed")
        await asyncio.sleep(30)


async def _post_init(application) -> None:
    if gmail_intake_enabled():
        application.bot_data["gmail_intake_task"] = asyncio.create_task(
            _gmail_intake_loop(application))
        LOG.info("Gmail BCA intake queue enabled")


async def _post_shutdown(application) -> None:
    task = application.bot_data.pop("gmail_intake_task", None)
    if task is not None:
        task.cancel()

def build_application(token: str) -> Application:
    application = (ApplicationBuilder().token(token)
                   .post_init(_post_init).post_shutdown(_post_shutdown)
                   .build())
    application.bot_data["allowed_user_ids"] = set()
    application.bot_data["ordered_allowed_user_ids"] = []
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("whoami", whoami))
    application.add_handler(CommandHandler(["internal", "ping"], internal_command))
    application.add_handler(CallbackQueryHandler(callback))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, menu_text)
    )
    return application


def configure_logging() -> None:
    load_dotenv(os.getenv("POCKET_LEDGER_BOT_ENV_FILE", ".env.telegram.local"), override=False)
    logging.basicConfig(
        level=os.getenv("POCKET_LEDGER_BOT_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    for logger_name in ("httpx", "httpcore", "telegram", "telegram.ext"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)


def run() -> None:
    configure_logging()
    token = load_bot_token()
    application = build_application(token)
    application.bot_data["allowed_user_ids"] = load_allowed_user_ids()
    application.bot_data["ordered_allowed_user_ids"] = (
        load_allowed_user_ids_ordered())
    application.add_error_handler(telegram_error)
    LOG.info("Starting Pocket Ledger Telegram bot")
    try:
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
    except KeyboardInterrupt:
        LOG.info("Telegram bot shutdown requested")
    finally:
        LOG.info("Telegram bot stopped")


if __name__ == "__main__":
    run()
