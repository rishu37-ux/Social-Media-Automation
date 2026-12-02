"""Renders a real 9:16 MP4 from synthetic inputs (needs ffmpeg, no network)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.agents.schemas import Scene, VideoScript
from app.pipeline import composer
from app.pipeline.captions import build_ass
from app.pipeline.tts import Word

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def _ff(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)


def _script(n=3) -> VideoScript:
    return VideoScript(
        idea_title="t",
        scenes=[Scene(voiceover="one two three", on_screen_text="x", visual_prompt="p",
                      stock_keywords=["k"], est_seconds=2) for _ in range(n)],
        music_mood="calm", title="Three facts about owls", description="d", hashtags=[], youtube_tags=[],
        uses_realistic_synthetic_media=False,
    )


def test_scene_spans_are_contiguous():
    words = [Word(str(i), i * 0.5, i * 0.5 + 0.4) for i in range(9)]
    spans = composer.scene_spans(_script(), words, total=5.0)
    assert spans[0][0] == 0.0 and spans[-1][1] == 5.0
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))


def test_compose_produces_vertical_mp4(tmp_path: Path):
    clips = []
    for i, (w, h) in enumerate([(1920, 1080), (720, 1280), (640, 640)]):  # landscape, portrait, square
        raw = tmp_path / f"raw{i}.mp4"
        _ff("-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=25", "-t", "1", str(raw))
        norm = tmp_path / f"n{i}.mp4"
        composer.normalize_clip(str(raw), str(norm), 1.5)  # longer than source -> loops
        clips.append(str(norm))
    voice = tmp_path / "v.mp3"
    _ff("-f", "lavfi", "-i", "sine=frequency=300:duration=4", str(voice))
    music = tmp_path / "m.mp3"
    _ff("-f", "lavfi", "-i", "sine=frequency=600:duration=2", str(music))  # shorter -> loops
    ass = build_ass([Word(f"w{i}", i * 0.4, i * 0.4 + 0.35) for i in range(10)], str(tmp_path / "c.ass"))

    out = tmp_path / "final.mp4"
    composer.compose(clips, str(voice), str(music), ass, 4.5, str(out), tmp_path)

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out)],
        capture_output=True, text=True, check=True).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert v["codec_name"] == "h264" and a["codec_name"] == "aac" and a["sample_rate"] == "48000"
    assert 4.0 <= float(probe["format"]["duration"]) <= 4.6

    thumb = tmp_path / "t.jpg"
    composer.make_thumbnail(str(out), "Three facts about owls", str(thumb))
    assert thumb.stat().st_size > 0


def test_compose_voice_only_when_library_empty(tmp_path: Path):
    raw = tmp_path / "raw.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25", "-t", "1", str(raw))
    clip = tmp_path / "n.mp4"
    composer.normalize_clip(str(raw), str(clip), 2.0)
    voice = tmp_path / "v.mp3"
    _ff("-f", "lavfi", "-i", "sine=frequency=300:duration=2", str(voice))
    ass = build_ass([Word("hi", 0.1, 0.5)], str(tmp_path / "c.ass"))
    out = tmp_path / "final.mp4"
    composer.compose([str(clip)], str(voice), None, ass, 2.0, str(out), tmp_path)
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)],
                                      capture_output=True, text=True, check=True).stdout)
    assert {s["codec_type"] for s in probe["streams"]} == {"video", "audio"}
