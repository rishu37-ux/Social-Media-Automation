"""Pre-publish rule checks (no database, no network)."""
from types import SimpleNamespace

import pytest

from app.agents.schemas import RenderedAsset, Scene, StaticPost, VideoScript
from app.compliance.rules import check_asset, check_platform_post, check_post, check_text


def codes(report):
    return sorted({i.code for i in report.issues})


@pytest.mark.parametrize("text,kind", [
    ("Like this post if you love space!", "react"),
    ("Smash that like button 👍", "react"),
    ("Comment YES if you knew this!", "comment"),
    ("Type 1 for Mars, 2 for Venus", "comment"),
    ("Share this video with your friends", "share"),
    ("Share if you agree", "share"),
    ("Tag a friend who needs to see this", "tag"),
    ("❤️ for Mars, 😂 for Venus", "vote"),
    ("Vote with a reaction below", "vote"),
    # Hindi / Hinglish
    ("अगर पसंद आया तो लाइक करें", "react"),
    ("कमेंट में हाँ लिखें", "comment"),
    ("इस पोस्ट को ज़्यादा से ज़्यादा शेयर करें", "share"),
    ("इसे ज़रूर शेयर करें", "share"),
    ("दोस्तों के साथ शेयर करो", "share"),
    ("अपने दोस्त को टैग करें", "tag"),
    ("Like karo aur share karo", "react"),
])
def test_engagement_bait_blocked(text, kind):
    r = check_text(text)
    assert f"engagement_bait_{kind}" in codes(r) and not r.ok


@pytest.mark.parametrize("text", [
    "Which planet would you visit first? Tell us in the comments.",
    "Planets like this one are rare: it orbits two suns.",
    "Let me share this fact with you: Venus spins backwards.",
    "People with type 1 diabetes need insulin every day.",
    "आप किस ग्रह पर जाना चाहेंगे? अपना जवाब कमेंट में बताइए।",
    "अपना अनुभव शेयर करें: क्या आपने कभी उल्का बौछार देखी है?",
    "Follow for more space facts.",
    "I love how Saturn's rings shimmer.",
])
def test_genuine_questions_and_normal_text_pass(text):
    assert check_text(text).issues == []


def test_banned_topics_whole_word_and_case_insensitive():
    r = check_text("The Astrology myth about Mars", banned_topics=["astrology"])
    assert codes(r) == ["banned_topic"] and not r.ok
    assert check_text("Astronomers mapped Mars", banned_topics=["astro"]).issues == []  # not a whole word
    assert codes(check_text("ज्योतिष के अनुसार", banned_topics=["ज्योतिष"])) == ["banned_topic"]


def test_warnings_do_not_block():
    r = check_text("You won't believe this cure for insomnia")
    assert codes(r) == ["clickbait", "health_or_money_claim"] and r.ok
    assert codes(check_text("शॉकिंग! पैसा डबल करने का तरीका")) == ["clickbait", "health_or_money_claim"]


def video(**kw):
    base = dict(idea_title="i", scenes=[Scene(voiceover="Venus spins backwards.", on_screen_text="Backwards!",
                                              visual_prompt="p", stock_keywords=["k"], est_seconds=5)],
                music_mood="calm", title="Venus spins backwards", description="Why Venus is odd.",
                hashtags=["#space"], youtube_tags=[], uses_realistic_synthetic_media=False)
    return VideoScript(**(base | kw))


def static(**kw):
    base = dict(title="Q", caption="Which planet would you visit first?", overlay_text="", image_prompt="",
                stock_keywords=[], alt_text="", hashtags=["#space"])
    return StaticPost(**(base | kw))


def test_check_post_reads_voiceover_and_overlay():
    bad = video(scenes=[Scene(voiceover="Comment YES if you knew!", on_screen_text="x", visual_prompt="p",
                              stock_keywords=["k"], est_seconds=5)])
    assert "engagement_bait_comment" in codes(check_post(bad, []))
    assert "engagement_bait_share" in codes(check_post(static(overlay_text="इसे ज़रूर शेयर करें"), []))
    assert check_post(video(), []).issues == []


def test_hashtag_stuffing_warns():
    r = check_post(static(hashtags=[f"#t{i}" for i in range(7)]), [])
    assert codes(r) == ["hashtag_stuffing"] and r.ok


def test_duplicate_of_earlier_post_blocks():
    caption = "Which planet would you visit first, and what would you pack for the trip?"
    r = check_post(static(caption=caption), [], previous_texts=["Something else entirely", caption.upper() + "!!"])
    assert codes(r) == ["duplicate"] and not r.ok
    assert check_post(static(caption="Short"), [], previous_texts=["short"]).issues == []  # too short to judge


@pytest.mark.parametrize("licence,ok", [
    ("YouTube Audio Library - no attribution required", True),
    ("", False), (None, False),
    ("Replace with the exact licence text/URL for each track you add", False),
])
def test_music_licence(licence, ok):
    asset = RenderedAsset(media_type="video", media_s3_key="v", music_license=licence, music_source="lib")
    assert check_asset(asset, "reel").ok is ok
    assert check_asset(RenderedAsset(media_type="image", media_s3_key="i"), "photo").ok  # no music in images
    assert check_asset(RenderedAsset(media_type="video", media_s3_key="v"), "reel").ok    # voice-only video


def test_platform_limits():
    assert codes(check_platform_post("youtube", "ok", "x" * 101, [], [])) == ["title_too_long"]
    assert codes(check_platform_post("instagram", "x" * 2201, None, [], [])) == ["caption_too_long"]
    ig = check_platform_post("instagram", " ".join(f"#t{i}" for i in range(31)), None, [], [])
    assert "too_many_hashtags" in codes(ig) and not ig.ok
    fb = check_platform_post("facebook", "x" * 2500, None, [], [])
    assert codes(fb) == ["caption_too_long"] and fb.ok  # long Facebook captions only warn
    assert not check_platform_post("facebook", "Tag a friend!", None, [], []).ok


def test_report_notes_for_writer():
    r = check_text("Share this post and tag a friend")
    notes = r.notes_for_writer()
    assert "share baiting" in notes and "tag baiting" in notes and '"tag a friend"' in notes
    assert SimpleNamespace(**r.to_dict()).ok is False
