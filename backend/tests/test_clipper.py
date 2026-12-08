"""Clipper: subtitles, moment validation, rendering, sources and the clip graph (no network)."""
import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents import clips as C
from app.agents import graph as G
from app.agents.schemas import ChannelBrief, ContentIdea, RenderedAsset, Scene, VideoScript
from app.pipeline import clipper
from app.pipeline.tts import Word

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")

VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000
namaste dosto aaj

00:00:03.000 --> 00:00:05.500 align:start
namaste dosto aaj
hum <c>Saturn</c> ke baare mein

00:01:02.000 --> 00:01:04.000
1:02 wala hissa
"""


def words_every(seconds: float, total: float):
    out, t = [], 0.0
    while t + 0.4 < total:
        out.append(Word(f"w{int(t)}", t, t + 0.4))
        t += seconds
    return out


def test_vtt_words_drop_rolling_repeats():
    words = clipper.vtt_words(VTT)
    assert [w.text for w in words] == ["namaste", "dosto", "aaj", "hum", "Saturn", "ke", "baare", "mein",
                                       "1:02", "wala", "hissa"]
    assert words[0].start == 1.0 and words[3].start >= 3.0 and words[-1].end == pytest.approx(64.0)


def test_transcript_lines():
    text = clipper.transcript_lines(words_every(1, 30), every=10)
    lines = text.splitlines()
    assert lines[0].startswith("[00:00.0] w0 w1") and lines[1].startswith("[00:11.0] w11") and len(lines) == 3


def test_validate_picks_snaps_limits_and_drops_overlaps():
    words = words_every(1, 300)
    p = lambda s, e, score: clipper.ClipPick(start_s=s, end_s=e, title=f"t{s}", hook="h", caption="c",  # noqa: E731
                                             hashtags=[], why="w", score=score)
    out = clipper.validate_picks([p(10.3, 40, 7), p(20, 50, 9), p(100, 105, 8), p(200, 290, 6), p(-5, 400, 5)],
                                 words, 300, 5)
    starts = [round(o.start_s) for o in out]
    assert starts == [20, 200]                                   # 9 wins over the overlapping 7; 5 s pick dropped
    assert all(clipper.MIN_CLIP_S <= o.end_s - o.start_s <= clipper.MAX_CLIP_S + 0.01 for o in out)
    assert out[0].start_s == pytest.approx(19.85)                # snapped to a word start (minus 0.15 s)


def test_pick_moments_reads_in_windows():
    calls = []

    async def fake(*, system, user, schema, effort):
        calls.append(user)
        first = "(0-20 min)" in user
        return clipper.ClipPlan(clips=[clipper.ClipPick(start_s=60 if first else 1300, end_s=90 if first else 1330,
                                                        title="t", hook="h", caption="c", hashtags=["#a"], why="w",
                                                        score=8)])
    picks = asyncio.run(clipper.pick_moments(words_every(2, 1500), 1500, "{}", "Lessons: x", 5, fake))
    assert len(calls) == 2 and "Lessons: x" in calls[0] and [round(p.start_s) for p in picks] == [60, 1300]


@ffmpeg
def test_render_clip_vertical_with_captions(tmp_path):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "30", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", str(src)], check=True)
    pick = clipper.ClipPick(start_s=5, end_s=22, title="t", hook="यह देखिए", caption="c", hashtags=[], why="w",
                            score=9)
    out = tmp_path / "clip.mp4"
    duration = clipper.render_clip(str(src), pick, words_every(0.5, 30), str(out), tmp_path)
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)],
                                      capture_output=True, text=True, check=True).stdout)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920) and 16 <= duration <= 18
    assert any(s["codec_type"] == "audio" for s in probe["streams"])


def test_fetch_source_live_records_and_vod_downloads(monkeypatch, tmp_path):
    import yt_dlp

    recorded = []
    downloads = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            if "live" in url:
                return {"is_live": True, "title": "Live now", "url": "https://cdn.test/live.m3u8",
                        "http_headers": {"User-Agent": "x"}}
            return {"title": "Long talk", "duration": 7200, "subtitles": {}, "automatic_captions": {}}

        def download(self, urls):
            downloads.append(self.opts)
            (tmp_path / "vod" / "source.webm").write_bytes(b"x")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(clipper, "_ff", lambda *a, timeout=None: recorded.append(a) or Path(a[-1]).write_bytes(b"x"))
    monkeypatch.setattr(clipper, "probe_duration", lambda p: 600.0)
    (tmp_path / "live").mkdir()
    (tmp_path / "vod").mkdir()
    live = clipper.fetch_source("https://youtube.test/live", tmp_path / "live", 10)
    assert live.is_live and "-t" in recorded[0] and recorded[0][recorded[0].index("-t") + 1] == "600"
    assert recorded[0][recorded[0].index("-i") + 1] == "https://cdn.test/live.m3u8"
    vod = clipper.fetch_source("https://youtube.test/watch", tmp_path / "vod", 30)
    assert not vod.is_live and vod.title == "Long talk" and "download_ranges" in downloads[0]
    assert downloads[0]["merge_output_format"] == "mp4"


def test_fetch_source_friendly_error(monkeypatch, tmp_path):
    import yt_dlp

    class Failing:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc: Sign in to confirm you're not a bot")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Failing)
    with pytest.raises(ValueError, match="blocked the download.*upload the file instead"):
        clipper.fetch_source("https://youtube.test/watch?v=abc", tmp_path, 10)


def test_transcribe_prefers_subtitles():
    src = clipper.Source("x.mp4", "t", 10, False, [Word("hi", 0, 1)])
    assert clipper.transcribe(src) == [Word("hi", 0, 1)]


# ---------- clip graph ----------

def stub_repo(monkeypatch, events):
    async def noop(*a, **k):
        return None

    async def log_event(item_id, actor, kind, message, data=None, user_id=None):
        events.append(kind)

    async def none(*a, **k):
        return []

    async def no_lessons(*a, **k):
        return "Lessons for this page:\n- Keep titles short"

    async def auto(*a, **k):
        return False
    for mod in (G.repo, C.repo):
        for fn in ("save_script", "set_item_status", "save_compliance", "reset_streak_for_block"):
            monkeypatch.setattr(mod, fn, noop)
        monkeypatch.setattr(mod, "log_event", log_event)
        monkeypatch.setattr(mod, "previous_post_texts", none)
        monkeypatch.setattr(mod, "page_lessons", no_lessons)
        monkeypatch.setattr(mod, "channel_auto_publish", auto)


def test_clip_graph_fixes_bait_then_review_and_publish(monkeypatch):
    events, rewrites, published = [], [], []

    async def rewrite(*, system, user, schema, effort):
        rewrites.append(user)
        return C.ClipText(title=f"Saturn's rings are young ({len(rewrites)})", caption="A short, surprising fact.",
                          hashtags=["#space"])

    async def plan(state):
        return {"publish_plan": None}

    async def publish(state):
        published.append(state["script"].title)
        return {"results": [{"platform": "facebook", "status": "scheduled"}]}
    stub_repo(monkeypatch, events)
    monkeypatch.setattr(C, "structured_call", rewrite)
    monkeypatch.setattr(C, "plan_publish_node", plan)
    monkeypatch.setattr(C, "publish_node", publish)
    script = VideoScript(idea_title="t", title="Like and share if you love space!", description="Comment YES below",
                         hashtags=["#space"], youtube_tags=[], music_mood="calm", uses_realistic_synthetic_media=False,
                         scenes=[Scene(voiceover="like and subscribe, today Saturn", on_screen_text="Saturn",
                                       visual_prompt="original footage", stock_keywords=[], est_seconds=30)])
    brief = ChannelBrief(niche="space", audience="a", tone="t", platforms=["facebook"])
    idea = ContentIdea(working_title="t", format="reel", hook="h", angle="a", why_now="w", target_platforms=["facebook"],
                       suggested_publish_at="2026-12-10T15:00:00Z")
    graph = C.build_clip_graph().compile(checkpointer=InMemorySaver(serde=G.CHECKPOINT_SERDE))
    cfg = {"configurable": {"thread_id": "clip-1"}}

    async def run():
        r = await graph.ainvoke({"content_item_id": "clip-1", "brief": brief, "idea": idea, "script": script,
                                 "asset": RenderedAsset(media_type="video", media_s3_key="k", duration_s=30),
                                 "revisions": 0, "results": []}, cfg)
        assert "__interrupt__" in r and len(rewrites) == 1           # bait in the caption fixed automatically
        assert "like and subscribe" not in rewrites[0].split("Change requested")[1]  # speech isn't "fixed"
        assert "Keep titles short" in rewrites[0]
        r = await graph.ainvoke(Command(resume={"decision": "revise", "notes": "Hindi title please"}), cfg)
        assert "__interrupt__" in r and len(rewrites) == 2 and "Hindi title please" in rewrites[1]
        r = await graph.ainvoke(Command(resume={"decision": "approved"}), cfg)
        assert published == ["Saturn's rings are young (2)"] and r["review"] == "approved"
    asyncio.run(run())
    assert events.count("review_requested") == 2 and "rules_blocked" in events
