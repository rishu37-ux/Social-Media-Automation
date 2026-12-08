"""Telegram alerts, the daily AI budget and the alert hooks on agent events (no network, no Redis)."""
import asyncio

import pytest

from app.core import notify, usage


def run(coro):
    return asyncio.run(coro)


class FakeRedis:
    def __init__(self):
        self.data: dict = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    async def mget(self, *keys):
        return [self.data.get(k) for k in keys]

    async def aclose(self):
        pass

    def pipeline(self):
        outer = self

        class P:
            def __init__(self):
                self.ops = []

            def incr(self, k):
                self.ops.append((k, 1))

            def incrby(self, k, n):
                self.ops.append((k, n))

            def expire(self, *a):
                pass

            async def execute(self):
                for k, n in self.ops:
                    outer.data[k] = str(int(outer.data.get(k) or 0) + n)
        return P()


@pytest.fixture
def fake(monkeypatch):
    r = FakeRedis()
    monkeypatch.setattr(notify.aioredis, "from_url", lambda *a, **k: r)
    monkeypatch.setattr(usage.aioredis, "from_url", lambda *a, **k: r)
    return r


def _settings(monkeypatch, **values):
    get = lambda key: values.get(key)  # noqa: E731
    monkeypatch.setattr(notify, "setting", get)
    monkeypatch.setattr(usage, "setting", get)


def test_alert_needs_setup_and_dedupes(monkeypatch, fake):
    sent = []

    async def fake_send(text, raise_errors=False):
        sent.append(text)
        return True
    monkeypatch.setattr(notify, "send", fake_send)

    _settings(monkeypatch)
    assert not notify.configured()
    assert run(notify.alert("x")) is False and sent == []

    _settings(monkeypatch, telegram_bot_token="1:abc", telegram_chat_id="42")
    assert run(notify.alert("first", key="k1")) is True
    assert run(notify.alert("again", key="k1")) is False       # same problem within 6 h: no repeat
    assert run(notify.alert("other", key="k2")) is True
    assert run(notify.alert("no key")) is True and run(notify.alert("no key")) is True
    assert sent == ["first", "other", "no key", "no key"]


def test_send_reports_telegram_errors(monkeypatch):
    import httpx

    _settings(monkeypatch, telegram_bot_token="1:abc", telegram_chat_id="42")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})
    real = httpx.AsyncClient
    monkeypatch.setattr(notify.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler)))
    assert run(notify.send("hi")) is False                       # alerts never raise
    with pytest.raises(ValueError, match="chat not found"):
        run(notify.send("hi", raise_errors=True))                # the Test button shows the reason
    assert str(calls[0].url).endswith("/bot1:abc/sendMessage")

    _settings(monkeypatch)
    with pytest.raises(ValueError, match="bot token"):
        run(notify.send("hi", raise_errors=True))


def test_daily_budget(monkeypatch, fake):
    _settings(monkeypatch)
    run(usage.record(100))
    run(usage.check_budget())                                    # no limit set: never blocks
    assert run(usage.today())["calls"] == 1 and run(usage.today())["tokens"] == 100
    assert not run(usage.near_budget())

    _settings(monkeypatch, ai_daily_call_limit="5")
    for _ in range(3):
        run(usage.record(10))
    assert run(usage.near_budget())                              # 4 of 5 used: Autopilot holds back
    run(usage.check_budget())
    run(usage.record())
    with pytest.raises(usage.AIBudgetExceeded, match="limit of 5"):
        run(usage.check_budget())

    _settings(monkeypatch, ai_daily_call_limit="abc")
    assert usage.limit() == 0


def test_usage_fails_open_without_redis(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("no redis")
    monkeypatch.setattr(usage.aioredis, "from_url", boom)
    _settings(monkeypatch, ai_daily_call_limit="5")
    run(usage.record(1))
    run(usage.check_budget())
    assert run(usage.today())["calls"] == 0


def test_structured_call_checks_the_budget(monkeypatch):
    from pydantic import BaseModel

    from app.core import llm

    async def over():
        raise usage.AIBudgetExceeded("used up")
    monkeypatch.setattr(usage, "check_budget", over)

    class Out(BaseModel):
        x: int
    with pytest.raises(usage.AIBudgetExceeded):
        run(llm.structured_call(system="sys", user="user", schema=Out))


def test_agent_events_that_alert():
    from app.automation.common import ALERT_KINDS

    assert ("autopilot", "paused") in ALERT_KINDS and ("clipper", "clips_ready") in ALERT_KINDS
    assert ("autopilot", "started_run") not in ALERT_KINDS      # routine work stays quiet
