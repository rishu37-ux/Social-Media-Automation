"""Post formats: Strategist constraints, Creator duration checks, image rendering."""
import asyncio
from datetime import UTC, datetime

import pytest
from PIL import Image

from app.agents import creator, strategist
from app.agents.schemas import ChannelBrief, ContentIdea, ContentPlan, Scene, VideoScript
from app.pipeline import images
from app.pipeline.fonts import DEVANAGARI_BOLD, FONT_DIR, has_devanagari


def idea(fmt, platforms=("youtube", "instagram", "facebook")):
    return ContentIdea(working_title=f"{fmt} idea", format=fmt, hook="h", angle="a", why_now="n",
                       target_platforms=list(platforms), suggested_publish_at=datetime(2026, 12, 10, tzinfo=UTC))


BRIEF = ChannelBrief(niche="Space", audience="a", tone="t", platforms=["youtube", "facebook"],
                     formats=["reel", "photo", "text"])


def test_strategist_enforces_formats_and_platforms(monkeypatch):
    plan = ContentPlan(strategy_notes="s", ideas=[idea("reel"), idea("photo"), idea("story"), idea("text")])

    async def fake_call(**kwargs):
        assert "photo" in kwargs["user"] and "story" not in kwargs["user"].split("formats:")[1].split("\n")[0]
        return plan
    monkeypatch.setattr(strategist, "structured_call", fake_call)
    out = asyncio.run(strategist.strategist_node({"brief": BRIEF}))["plan"].ideas
    assert [i.format for i in out] == ["reel", "photo", "reel", "text"]  # story isn't in the brief -> reel
    assert out[0].target_platforms == ["youtube", "facebook"]             # instagram isn't in the brief
    assert out[1].target_platforms == ["facebook"] and out[3].target_platforms == ["facebook"]


def script(seconds_each, n):
    return VideoScript(idea_title="i", scenes=[Scene(voiceover="v", on_screen_text="o", visual_prompt="p",
                                                     stock_keywords=["k"], est_seconds=seconds_each)] * n,
                       music_mood="calm", title="t", description="d", hashtags=[], youtube_tags=[],
                       uses_realistic_synthetic_media=False)


@pytest.mark.parametrize("fmt,secs,n,ok", [
    ("reel", 8, 6, True), ("reel", 15, 6, False),     # 48 s ok, 90 s too long for a reel
    ("video", 12, 20, True), ("video", 8, 10, False),  # 240 s ok, 80 s too short for a long video
])
def test_creator_duration_limits(monkeypatch, fmt, secs, n, ok):
    async def fake_call(**kwargs):
        assert ("16:9" in kwargs["system"]) == (fmt == "video")
        return script(secs, n)
    monkeypatch.setattr(creator, "structured_call", fake_call)
    state = {"idea": idea(fmt), "brief": BRIEF}
    if ok:
        assert asyncio.run(creator.creator_node(state))["script"].scenes
    else:
        with pytest.raises(ValueError):
            asyncio.run(creator.creator_node(state))


@pytest.mark.parametrize("fmt", ["photo", "story"])
@pytest.mark.parametrize("text", ["Saturn could float in your bathtub", "शनि ग्रह पानी पर तैर सकता है"])
def test_compose_image(tmp_path, fmt, text):
    src = tmp_path / "src.jpg"
    Image.new("RGB", (1600, 1000), (40, 90, 160)).save(src)  # landscape source, must be cover-cropped
    out = images.compose_image(str(src), text, images.SIZES[fmt], str(tmp_path / "out.jpg"))
    img = Image.open(out)
    assert img.size == images.SIZES[fmt]
    # text was drawn: the centre has white (fill) and near-black (stroke) pixels
    centre = img.crop((0, img.height // 2 - 150, img.width, img.height // 2 + 150)).convert("L")
    lo, hi = centre.getextrema()
    assert lo < 40 and hi > 220


def test_devanagari_font_available():
    import os

    from PIL import features
    assert has_devanagari("शनि") and not has_devanagari("Saturn")
    if not os.path.exists(os.path.join(FONT_DIR, DEVANAGARI_BOLD)):
        pytest.skip("fonts-noto-core not installed")
    assert features.check("raqm"), "Pillow needs raqm to shape Devanagari"
