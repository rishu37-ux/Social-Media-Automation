"""Publisher: per-platform captions are rules-checked, retried once, then dropped with a reason."""
import asyncio
from datetime import UTC, datetime, timedelta

from app.agents import publisher
from app.agents.schemas import (
    ChannelBrief,
    ContentIdea,
    PlatformPost,
    PublishPlan,
    RenderedAsset,
    StaticPost,
)

BRIEF = ChannelBrief(niche="Space", audience="a", tone="t", platforms=["facebook", "youtube"])
IDEA = ContentIdea(working_title="w", format="reel", hook="h", angle="a", why_now="n",
                   target_platforms=["facebook", "youtube"], suggested_publish_at=datetime.now(UTC) + timedelta(days=1))
STATE = {"content_item_id": "item-p", "brief": BRIEF, "idea": IDEA, "asset": RenderedAsset(media_type="none"),
         "script": StaticPost(title="t", caption="c", overlay_text="", image_prompt="", stock_keywords=[],
                              alt_text="", hashtags=[])}


def plan(fb_caption, yt_caption="Why Venus spins backwards"):
    at = datetime.now(UTC) + timedelta(days=1)
    return PublishPlan(posts=[PlatformPost(platform="facebook", caption=fb_caption, publish_at=at),
                              PlatformPost(platform="youtube", caption=yt_caption, title="Venus", publish_at=at)])


def run_with(monkeypatch, plans):
    prompts, errors = [], []
    it = iter(plans)

    async def fake_call(**kw):
        prompts.append(kw["user"])
        return next(it)

    async def record_error(item_id, platform, message):
        errors.append((str(platform), message))

    monkeypatch.setattr(publisher, "structured_call", fake_call)
    monkeypatch.setattr(publisher.repo, "record_publish_error", record_error)

    async def log_event(*a, **k):
        logged.append(a[2])
    logged = []
    monkeypatch.setattr(publisher.repo, "log_event", log_event)
    out = asyncio.run(publisher.plan_publish_node(STATE))["publish_plan"]
    assert logged[-1] == "publish_planned"
    return out, prompts, errors


def test_clean_plan_single_call(monkeypatch):
    out, prompts, errors = run_with(monkeypatch, [plan("Venus spins the other way. Why?")])
    assert len(prompts) == 1 and errors == [] and len(out.posts) == 2


def test_bait_caption_retried_with_notes(monkeypatch):
    out, prompts, errors = run_with(monkeypatch, [plan("Share this video with your friends!"),
                                                  plan("Venus spins the other way. Why?")])
    assert len(prompts) == 2 and "share baiting" in prompts[1] and errors == []
    assert [p.platform for p in out.posts] == ["facebook", "youtube"]


def test_still_bad_after_retry_skips_only_that_platform(monkeypatch):
    out, prompts, errors = run_with(monkeypatch, [plan("Tag a friend!"), plan("Tag your best friend!")])
    assert [p.platform for p in out.posts] == ["youtube"]
    assert errors and errors[0][0] == "facebook" and "tag baiting" in errors[0][1]
