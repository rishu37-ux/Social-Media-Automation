"""Carousels: Creator schema limits, slide rendering, Instagram and Facebook publishing (no network)."""
import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from PIL import Image

from app.agents import creator, strategist
from app.agents.schemas import CarouselPost, ChannelBrief, ContentIdea, ContentPlan, Platform, PostFormat, Slide
from app.compliance import check_post
from app.connectors import facebook, instagram
from app.connectors.base import PublishRequest
from app.pipeline import images

BRIEF = ChannelBrief(niche="space", audience="a", tone="t", platforms=["facebook", "instagram", "youtube"],
                     formats=["carousel"])


def post(n=4, text="Saturn's rings are young"):
    return CarouselPost(title="Rings", caption="Five facts about Saturn.", hashtags=["#space"],
                        slides=[Slide(headline=f"{text} {i}", body="Short, concrete point." if i else "",
                                      image_keywords=["saturn"]) for i in range(n)])


def test_strategist_sends_carousels_to_instagram_and_facebook_only(monkeypatch):
    async def fake(*, system, user, schema, effort):
        return ContentPlan(strategy_notes="", ideas=[ContentIdea(
            working_title="w", format="carousel", hook="h", angle="a", why_now="n", target_platforms=["youtube"],
            suggested_publish_at="2026-12-10T15:00:00Z")])
    monkeypatch.setattr(strategist, "structured_call", fake)
    plan = asyncio.run(strategist.strategist_node({"brief": BRIEF, "recent_titles": []}))["plan"]
    assert set(plan.ideas[0].target_platforms) == {Platform.FACEBOOK, Platform.INSTAGRAM}


def test_creator_rejects_too_few_slides(monkeypatch):
    async def fake(*, system, user, schema, effort):
        assert "carousel" in system.lower()
        return post(2)
    monkeypatch.setattr(creator, "structured_call", fake)
    idea = ContentIdea(working_title="w", format="carousel", hook="h", angle="a", why_now="n",
                       target_platforms=["instagram"], suggested_publish_at="2026-12-10T15:00:00Z")
    with pytest.raises(ValueError, match="3-10"):
        asyncio.run(creator.creator_node({"idea": idea, "brief": BRIEF}))


def test_rules_check_reads_slides():
    report = check_post(post(3, "Like and share if you agree"), [])
    assert not report.ok and any(i.code.startswith("engagement_bait") for i in report.issues)


def test_render_carousel(monkeypatch, tmp_path):
    uploaded = {}

    def stock(keywords, orientation, out):
        if len(uploaded) == 1:
            raise LookupError("nothing found")  # second slide falls back to a gradient
        Image.new("RGB", (1600, 1000), (30, 60, 90)).save(out)
        return out, "Photo by A on Pexels"

    def upload(path, key, content_type):
        uploaded[key] = Image.open(path).size
        return key
    monkeypatch.setattr(images, "find_stock_photo", stock)
    monkeypatch.setattr(images, "upload_file", upload)
    asset = images.render_carousel("item-9", post(5))
    assert asset.media_type == "carousel" and len(asset.media_s3_keys) == 5
    assert asset.media_s3_key == asset.media_s3_keys[0] == "renders/item-9/slide-1.jpg"
    assert set(uploaded.values()) == {(1080, 1350)} and asset.attributions == ["Photo by A on Pexels"]


def _graph(monkeypatch, module, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(module, "presigned_get_url", lambda key, expires_s: f"https://media.test/{key}")
    monkeypatch.setattr(module, "decrypt_secret", lambda blob: {"access_token": "TOKEN"})


REQ = PublishRequest(idempotency_key="k", format=PostFormat.CAROUSEL, media_s3_key="s1.jpg",
                     media_s3_keys=["s1.jpg", "s2.jpg", "s3.jpg"], title="t", caption="Five facts",
                     publish_at=datetime(2026, 12, 10, tzinfo=UTC))


def test_instagram_carousel(monkeypatch):
    calls = []

    def handler(request):
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        path = request.url.path.split("/", 2)[-1]
        calls.append((request.method, path, body))
        if path.endswith("content_publishing_limit"):
            return httpx.Response(200, json={"data": [{"quota_usage": 1, "config": {"quota_total": 50}}]})
        if path == "ig1/media":
            return httpx.Response(200, json={"id": "carousel" if body.get("media_type") == "CAROUSEL"
                                             else f"child{sum(1 for c in calls if c[1] == 'ig1/media')}"})
        if path == "ig1/media_publish":
            return httpx.Response(200, json={"id": "m1"})
        if request.method == "GET" and path in ("m1",):
            return httpx.Response(200, json={"permalink": "https://instagram.com/p/x"})
        return httpx.Response(200, json={"status_code": "FINISHED"})
    _graph(monkeypatch, instagram, handler)
    conn = instagram.InstagramReelsConnector(SimpleNamespace(external_id="ig1", encrypted_token="x"))
    assert PostFormat.CAROUSEL in conn.formats
    result = asyncio.run(conn.publish(REQ))
    posts = [c for c in calls if c[0] == "POST"]
    children = [c[2] for c in posts if c[1] == "ig1/media" and c[2].get("is_carousel_item") == "true"]
    assert [c["image_url"] for c in children] == [f"https://media.test/s{i}.jpg" for i in (1, 2, 3)]
    parent = next(c[2] for c in posts if c[2].get("media_type") == "CAROUSEL")
    assert parent["children"] == "child1,child2,child3" and parent["caption"] == "Five facts"
    assert result.remote_id == "m1" and result.permalink == "https://instagram.com/p/x"


def test_facebook_carousel(monkeypatch):
    calls = []

    def handler(request):
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        path = request.url.path.split("/", 2)[-1]
        calls.append((path, body))
        if path == "pg/photos":
            return httpx.Response(200, json={"id": f"ph{len(calls)}"})
        if path == "pg/feed":
            return httpx.Response(200, json={"id": "pg_post1"})
        return httpx.Response(404, json={})
    _graph(monkeypatch, facebook, handler)
    result = asyncio.run(facebook.FacebookConnector(SimpleNamespace(external_id="pg", encrypted_token="x")).publish(REQ))
    photos = [b for p, b in calls if p == "pg/photos"]
    assert all(b["published"] == "false" for b in photos) and len(photos) == 3
    feed = next(b for p, b in calls if p == "pg/feed")
    assert feed["message"] == "Five facts" and feed["attached_media[2]"] == '{"media_fbid":"ph3"}'
    assert result.remote_id == "pg_post1"
