from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dotenv import dotenv_values
from telegram import Update


ACCESS_DENIED_TEXT = "Access denied."


def load_allowed_user_ids(env_file: str | Path = ".env.telegram.local") -> set[int]:
    path = Path(env_file)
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
