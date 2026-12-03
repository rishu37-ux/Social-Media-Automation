"""Facebook connector: the Graph API calls made for each post format (no network)."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from app.agents.schemas import PostFormat
from app.connectors import facebook
from app.connectors.base import PublishRequest

PAGE = "1234"


@pytest.fixture
def graph(monkeypatch):
    """Fake Graph API: records each request and answers like Facebook would."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        path = request.url.path.split("/", 2)[-1] if request.url.host != "rupload.facebook.com" else "rupload"
        calls.append((request.method, request.url.host, path, body, dict(request.url.params), dict(request.headers)))
        if path == f"{PAGE}/video_reels":
            return httpx.Response(200, json={"video_id": "r1", "success": True})
        if path == "rupload":
            return httpx.Response(200, json={"success": True})
        if path == f"{PAGE}/videos":
            return httpx.Response(200, json={"id": "v1"})
        if path == f"{PAGE}/feed":
            return httpx.Response(200, json={"id": f"{PAGE}_t1"})
        if path == f"{PAGE}/photos":
            return httpx.Response(200, json={"id": "p1", "post_id": f"{PAGE}_p1"} if body.get("published") != "false"
                                  else {"id": "p2"})
        if path == f"{PAGE}/photo_stories":
            return httpx.Response(200, json={"success": True, "post_id": f"{PAGE}_s1"})
        if path.endswith("/video_insights"):
            return httpx.Response(200, json={"data": [{"name": "blue_reels_play_count", "values": [{"value": 4200}]},
                                                      {"name": "post_video_likes_by_reaction_type",
                                                       "values": [{"value": {"LIKE": 3}}]}]})
        if path.endswith("/insights"):
            if request.url.params.get("metric") == "post_media_view":
                return httpx.Response(400, json={"error": {"message": "invalid metric"}})
            return httpx.Response(200, json={"data": [{"name": "post_impressions", "values": [{"value": 900}]}]})
        return httpx.Response(404, json={"error": "unexpected"})

    transport = httpx.MockTransport(handler)
    real = httpx.AsyncClient
    monkeypatch.setattr(facebook.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw))
    monkeypatch.setattr(facebook, "presigned_get_url", lambda key, expires_s: f"https://s3.test/{key}")
    monkeypatch.setattr(facebook, "decrypt_secret", lambda blob: {"access_token": "PAGE_TOKEN"})
    return calls


def connector():
    return facebook.FacebookConnector(SimpleNamespace(external_id=PAGE, encrypted_token="x"))


def req(fmt, in_hours=0.0, media="renders/x/m"):
    return PublishRequest(idempotency_key="k", format=fmt, media_s3_key=None if fmt == "text" else media,
                          title="Title", caption="Caption text", publish_at=datetime.now(UTC) + timedelta(hours=in_hours))


def test_reel_scheduled(graph):
    res = asyncio.run(connector().publish(req(PostFormat.REEL, in_hours=5)))
    assert (res.remote_id, res.status) == ("r1", "scheduled")
    finish = graph[-1][3]
    assert finish["upload_phase"] == "finish" and finish["video_state"] == "SCHEDULED"
    assert graph[1][5]["file_url"] == "https://s3.test/renders/x/m"  # hosted-file upload header


def test_long_video_uses_graph_video_host_and_schedules(graph):
    res = asyncio.run(connector().publish(req(PostFormat.VIDEO, in_hours=48)))
    method, host, path, body, _, _ = graph[0]
    assert host == "graph-video.facebook.com" and path == f"{PAGE}/videos"
    assert body["published"] == "false" and int(body["scheduled_publish_time"]) > datetime.now(UTC).timestamp()
    assert body["file_url"] == "https://s3.test/renders/x/m" and res.status == "scheduled"


def test_text_post_now_and_scheduled(graph):
    now = asyncio.run(connector().publish(req(PostFormat.TEXT)))
    assert graph[0][2] == f"{PAGE}/feed" and graph[0][3]["message"] == "Caption text"
    assert "published" not in graph[0][3] and now.status == "published" and now.remote_id == f"{PAGE}_t1"
    later = asyncio.run(connector().publish(req(PostFormat.TEXT, in_hours=3)))
    assert graph[1][3]["published"] == "false" and later.status == "scheduled"


def test_photo_returns_post_id(graph):
    res = asyncio.run(connector().publish(req(PostFormat.PHOTO)))
    assert graph[0][3]["url"] == "https://s3.test/renders/x/m" and graph[0][3]["caption"] == "Caption text"
    assert res.remote_id == f"{PAGE}_p1"


def test_story_uploads_unpublished_photo_then_story(graph):
    res = asyncio.run(connector().publish(req(PostFormat.STORY)))
    assert [c[2] for c in graph] == [f"{PAGE}/photos", f"{PAGE}/photo_stories"]
    assert graph[0][3]["published"] == "false" and graph[1][3]["photo_id"] == "p2"
    assert res.remote_id == f"{PAGE}_s1" and res.status == "published"


@pytest.mark.parametrize("fmt,hours,native", [
    ("reel", 2, True), ("text", 2, True), ("video", 2, True),
    ("photo", 2, False), ("story", 2, False),   # no Facebook scheduling: our scheduler
    ("reel", 0.05, False), ("text", 24 * 40, False),  # outside Facebook's 10 min - ~1 month window
])
def test_native_scheduling_window(fmt, hours, native):
    assert connector().schedules_natively(PostFormat(fmt), datetime.now(UTC) + timedelta(hours=hours)) is native


def test_metrics_normalized_to_views(graph):
    reel = asyncio.run(connector().fetch_metrics("r1", PostFormat.REEL))
    assert reel["views"] == 4200 and "post_video_likes_by_reaction_type" not in reel  # non-numeric dropped
    photo = asyncio.run(connector().fetch_metrics(f"{PAGE}_p1", PostFormat.PHOTO))
    assert photo["views"] == 900  # fell back from post_media_view to post_impressions
    assert asyncio.run(connector().fetch_metrics("s", PostFormat.STORY)) == {}


def test_media_required_except_text():
    with pytest.raises(ValueError):
        asyncio.run(connector().publish(req(PostFormat.PHOTO, media=None)))
