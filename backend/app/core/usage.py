"""Daily AI usage and an optional budget (calls per UTC day), so a free tier or a bill can't run away.

Counted in Redis per day; the limit is set on the AI page ("Daily AI call limit"). When Redis is
unreachable, calls go ahead (the budget is a guard, not a dependency).
"""
import logging
from datetime import UTC, datetime

import redis.asyncio as aioredis

from app.core.config import get_settings
from app.core.integrations import setting

log = logging.getLogger(__name__)
TTL_S = 3 * 24 * 3600


class AIBudgetExceeded(RuntimeError):
    pass


def _day() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def limit() -> int:
    try:
        return max(0, int(setting("ai_daily_call_limit") or 0))
    except ValueError:
        return 0


async def _client():
    return aioredis.from_url(get_settings().redis_url, decode_responses=True)  # one per call: workers change loops


async def today() -> dict:
    try:
        r = await _client()
        try:
            calls, tokens = await r.mget(f"ai:calls:{_day()}", f"ai:tokens:{_day()}")
        finally:
            await r.aclose()
    except Exception as exc:
        log.warning("AI usage unavailable: %s", exc)
        calls = tokens = None
    return {"calls": int(calls or 0), "tokens": int(tokens or 0), "limit": limit(), "day": _day()}


async def check_budget() -> None:
    cap = limit()
    if not cap:
        return
    used = (await today())["calls"]
    if used >= cap:
        raise AIBudgetExceeded(f"Today's AI limit of {cap} calls is used up; it resets at midnight UTC. "
                               "Raise it on the AI page if you need more.")


async def record(tokens: int = 0) -> None:
    try:
        r = await _client()
        try:
            pipe = r.pipeline()
            pipe.incr(f"ai:calls:{_day()}")
            pipe.expire(f"ai:calls:{_day()}", TTL_S)
            if tokens:
                pipe.incrby(f"ai:tokens:{_day()}", tokens)
                pipe.expire(f"ai:tokens:{_day()}", TTL_S)
            await pipe.execute()
        finally:
            await r.aclose()
    except Exception as exc:
        log.warning("AI usage not recorded: %s", exc)


async def near_budget(share: float = 0.8) -> bool:
    """True when today's calls have used `share` of the limit (Autopilot stops starting runs then)."""
    cap = limit()
    return bool(cap) and (await today())["calls"] >= cap * share
