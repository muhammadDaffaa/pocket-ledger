from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

from dotenv import dotenv_values
from telegram import Update


ACCESS_DENIED_TEXT = "Access denied."


def load_allowed_user_ids(env_file: str | Path | None = None) -> set[int]:
    path = Path(env_file or os.getenv("POCKET_LEDGER_BOT_ENV_FILE", ".env.telegram.local"))
    if not path.is_file():
        return set()

    values = dotenv_values(path)
    raw = values.get("TELEGRAM_ALLOWED_USER_IDS")
    if not isinstance(raw, str) or not raw.strip():
        return set()

    allowed: set[int] = set()
    for item in raw.split(","):
        item = item.strip()
        if item.isdigit():
            allowed.add(int(item))
    return allowed


def is_authorized_private_update(update: Update, allowed_user_ids: set[int]) -> bool:
    user = getattr(update, "effective_user", None)
    chat = getattr(update, "effective_chat", None)
    user_id = getattr(user, "id", None)
    chat_type = getattr(chat, "type", None)
    return (
        isinstance(user_id, int)
        and user_id in allowed_user_ids
        and chat_type == "private"
    )


async def reject_if_unauthorized(update: Update, allowed_user_ids: set[int]) -> bool:
    if is_authorized_private_update(update, allowed_user_ids):
        return False
    message = getattr(update, "message", None)
    if message is not None:
        await message.reply_text(ACCESS_DENIED_TEXT)
    return True


def load_allowed_user_ids_ordered(env_file: str | Path | None = None) -> list[int]:
    """Allowlist in file order; first entry is the owner (Alex)."""
    path = Path(env_file or os.getenv("POCKET_LEDGER_BOT_ENV_FILE", ".env.telegram.local"))
    if not path.is_file():
        return []
    raw = dotenv_values(path).get("TELEGRAM_ALLOWED_USER_IDS")
    if not isinstance(raw, str):
        return []
    return [int(x.strip()) for x in raw.split(",") if x.strip().isdigit()]


def wife_user_id(ordered_user_ids=None) -> int | None:
    """Wife identity for the claim shortcut.

    An explicit POCKET_LEDGER_WIFE_TELEGRAM_ID wins. Otherwise the
    household allowlist convention applies: first entry is Alex
    (owner), second entry is his wife. No ID is ever displayed.
    """
    raw = os.getenv("POCKET_LEDGER_WIFE_TELEGRAM_ID", "").strip()
    if raw.isdigit():
        return int(raw)
    ordered = (
        list(ordered_user_ids)
        if ordered_user_ids is not None
        else load_allowed_user_ids_ordered()
    )
    return ordered[1] if len(ordered) > 1 else None


def is_wife_user(user_id, ordered_user_ids=None) -> bool:
    wife_id = wife_user_id(ordered_user_ids)
    return isinstance(user_id, int) and wife_id is not None and user_id == wife_id
