"""Automation agents without a database: Analyst learning, Share kit writer, music starter search."""
import asyncio
from datetime import UTC, datetime

import httpx

from app.automation import analyst, distributor
from app.pipeline import music_starter


def at(hour):
    return datetime(2026, 11, 20, hour, 15, tzinfo=UTC)


def test_analyst_learns_hours_and_formats():
    rows = [
        {"scheduled_for": at(18), "format": "reel", "views": 900},
        {"scheduled_for": at(18), "format": "reel", "views": 700},
        {"scheduled_for": at(9), "format": "photo", "views": 100},
        {"scheduled_for": at(9), "format": "text", "views": 50},
        {"scheduled_for": at(13), "format": "reel", "views": 5000},  # one post: not enough for an hour
    ]
    got = analyst.learn(rows)
    assert got["best_hours_utc"] == [18, 9]
    assert [f["format"] for f in got["top_formats"]] == ["reel", "photo", "text"]
    assert got["top_formats"][0] == {"format": "reel", "avg_views": 2200, "posts": 3}
    text = analyst.summary_text(got)
    assert "18:00, 09:00" in text and text.startswith("Analyst notes:")
    assert analyst.summary_text({"posts_analyzed": 2}) == "" and analyst.summary_text(None) == ""


def test_share_kit_writer_rewrites_or_drops_bait():
    calls = []

    async def fake_call(*, system, user, schema, effort):
        calls.append(user)
        if len(calls) == 1:
            return schema(texts=[{"target_index": 0, "text": "A calm look at Saturn's rings for this group."},
                                 {"target_index": 1, "text": "Like and share if you agree!"},
                                 {"target_index": 2, "text": "Comment YES below!"},
                                 {"target_index": 9, "text": "out of range"}])
        return schema(texts=[{"target_index": 1, "text": "Members here asked about ring ages; this answers it."},
                             {"target_index": 2, "text": "Type YES in the comments!"}])
    targets = [{"name": "Space fans", "kind": "group", "notes": "No self-promo on weekdays"},
               {"name": "Astronomy India", "kind": "group"}, {"name": "Sky watchers", "kind": "group"}]
    texts = asyncio.run(distributor.write_share_texts({"title": "Saturn", "platform": "facebook"}, targets, fake_call))
    assert set(texts) == {0, 1}                     # 2 still baited after the rewrite: dropped
    assert texts[1].startswith("Members here")
    assert "No self-promo on weekdays" in calls[0] and "rewrite" in calls[1]


def test_music_starter_filters_licences_and_length(monkeypatch):
    monkeypatch.setattr(music_starter.time, "sleep", lambda s: None)
    pages = [
        {"title": "File:Calm A.ogg", "index": 1, "imageinfo": [{"mime": "application/ogg", "duration": 120,
                                                               "extmetadata": {"LicenseShortName": {"value": "CC BY 4.0"}}}]},
        {"title": "File:Share.ogg", "index": 2, "imageinfo": [{"mime": "audio/ogg", "duration": 120,
                                                              "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}]},
        {"title": "File:Short.ogg", "index": 3, "imageinfo": [{"mime": "audio/ogg", "duration": 8,
                                                              "extmetadata": {"LicenseShortName": {"value": "Public domain"}}}]},
        {"title": "File:Pic.jpg", "index": 4, "imageinfo": [{"mime": "image/jpeg",
                                                            "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]},
        {"title": "File:PD.flac", "index": 5, "imageinfo": [{"mime": "audio/x-flac", "duration": 200,
                                                            "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]},
    ]
    seen = []

    def handler(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, json={"query": {"pages": pages}})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert music_starter.find_candidates(client, "calm piano") == ["File:Calm A.ogg", "File:PD.flac"]
    assert len(seen) == 2 and "filetype:audio calm piano" in str(seen[1].url).replace("+", " ").replace("%3A", ":")
    assert seen[1].headers["user-agent"].startswith("social-studio-music-sync")
