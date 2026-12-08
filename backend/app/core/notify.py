"""Alerts to your phone through a Telegram bot (free): failures, things waiting for you, a daily digest.

Set up on the System health page: create a bot with @BotFather, paste its token and your chat id.
Alerts never raise: a missing or wrong setting only means no message is sent.
"""
import logging

import httpx
import redis.asyncio as aioredis

from app.core.config import get_settings
from app.core.integrations import setting

log = logging.getLogger(__name__)
DEDUPE_S = 6 * 3600


def configured() -> bool:
    return bool(setting("telegram_bot_token") and setting("telegram_chat_id"))


async def send(text: str, raise_errors: bool = False) -> bool:
    token, chat = setting("telegram_bot_token"), setting("telegram_chat_id")
    if not (token and chat):
        if raise_errors:
            raise ValueError("Add the bot token and your chat id first")
        return False
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.post(f"https://api.telegram.org/bot{token}/sendMessage",
                                json={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True})
        if r.is_error:
            raise RuntimeError(r.json().get("description", r.text[:200]) if r.headers.get("content-type", "").startswith(
                "application/json") else r.text[:200])
        return True
    except Exception as exc:
        if raise_errors:
            raise ValueError(f"Telegram said: {exc}") from None
        log.warning("Telegram alert not sent: %s", exc)
        return False


async def alert(text: str, key: str | None = None) -> bool:
    """Send once per `key` per 6 hours (so a repeating problem doesn't flood your phone)."""
    if not configured():
        return False
    if key:
        try:
            r = aioredis.from_url(get_settings().redis_url)
            try:
                if not await r.set(f"alert:{key}", "1", nx=True, ex=DEDUPE_S):
                    return False
            finally:
                await r.aclose()
        except Exception as exc:
            log.warning("alert dedupe unavailable: %s", exc)
    return await send(text)
