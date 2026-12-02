"""Assemble a video: b-roll + voiceover + ducked music (if the library has any) + captions."""
import logging
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from app.agents.schemas import ChannelBrief, RenderedAsset, VideoScript
from app.pipeline.captions import build_ass
from app.pipeline.fonts import bold_font
from app.pipeline.music import pick_track
from app.pipeline.storage import download_to, upload_file
from app.pipeline.tts import Word, synthesize
from app.pipeline.visuals import get_visual_provider

log = logging.getLogger(__name__)
FPS = 30
VERTICAL = (1080, 1920)
LANDSCAPE = (1920, 1080)


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def scene_spans(script: VideoScript, words: list[Word], total: float) -> list[tuple[float, float]]:
    """Use TTS word timings to find where each scene's narration starts/ends."""
    spans, idx = [], 0
    for i, scene in enumerate(script.scenes):
        n = len(scene.voiceover.split())
        start = words[idx].start if idx < len(words) else total
        idx += n
        end = words[min(idx, len(words)) - 1].end if words else total
        if i == len(script.scenes) - 1:
            end = total
        spans.append((start if i else 0.0, max(end, start + 0.5)))
    # make spans contiguous so the video has no gaps
    return [(spans[i][0], spans[i + 1][0] if i + 1 < len(spans) else total) for i in range(len(spans))]


def normalize_clip(src: str, dst: str, seconds: float, size: tuple[int, int] = VERTICAL) -> None:
    """Scale-to-cover + center-crop to the target size, fixed fps, strip audio, loop if short."""
    W, H = size
    _ff("-stream_loop", "-1", "-i", src, "-t", f"{seconds:.3f}",
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", dst)


def compose(clips: list[str], voice: str, music: str | None, ass: str, duration: float, out: str,
            workdir: Path) -> None:
    """music=None renders the voiceover alone (empty music library)."""
    concat_list = workdir / "concat.txt"
    concat_list.write_text("".join(f"file '{c}'\n" for c in clips))
    if music:
        filter_complex = (
            f"[0:v]subtitles='{ass}'[v];"
            "[1:a]asplit=2[vo1][vo2];"
            "[2:a]volume=0.30[m];"
            "[m][vo1]sidechaincompress=threshold=0.05:ratio=8:attack=20:release=400[duck];"
            "[vo2][duck]amix=inputs=2:duration=first:normalize=0,"
            "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
        )
        music_input = ["-stream_loop", "-1", "-i", music]
    else:
        filter_complex = f"[0:v]subtitles='{ass}'[v];[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
        music_input = []
    _ff("-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-i", voice,
        *music_input,
        "-filter_complex", filter_complex,
        "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "19", "-r", str(FPS),
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", out)


def make_thumbnail(video: str, title: str, out: str, size: tuple[int, int] = VERTICAL) -> None:
    W, H = size
    frame = out + ".frame.jpg"
    _ff("-ss", "1", "-i", video, "-frames:v", "1", frame)
    img = Image.open(frame).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = bold_font(title, 96 if H > W else 80)
    draw.multiline_text((W // 2, H // 3), wrap_text(title, 16 if H > W else 28), font=font, fill="white",
                        anchor="mm", align="center", stroke_width=8, stroke_fill="black")
    img.save(out, quality=90)


def wrap_text(text: str, width: int) -> str:
    lines, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width and cur:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return "\n".join(lines + [cur])


def render_video(content_item_id: str, script: VideoScript, brief: ChannelBrief, landscape: bool = False) -> RenderedAsset:
    """Reels render vertical 9:16; long videos (format "video") render landscape 16:9."""
    size = LANDSCAPE if landscape else VERTICAL
    orientation = "landscape" if landscape else "portrait"
    with tempfile.TemporaryDirectory(prefix="render_") as tmp:
        work = Path(tmp)
        narration = " ".join(s.voiceover.strip() for s in script.scenes)
        vo = synthesize(narration, str(work / "voice.mp3"), brief.language)
        duration = vo.duration_s + 0.6  # small tail so the last caption isn't clipped

        attributions: list[str] = []
        provider = get_visual_provider()
        clips = []
        for i, ((start, end), scene) in enumerate(zip(scene_spans(script, vo.words, duration), script.scenes)):
            raw, credit = provider.clip_for_scene(scene.visual_prompt, scene.stock_keywords, end - start,
                                                  str(work / f"raw_{i}.mp4"), orientation)
            if credit:
                attributions.append(credit)
            norm = str(work / f"scene_{i}.mp4")
            normalize_clip(raw, norm, end - start, size)
            clips.append(norm)

        track = pick_track(script.music_mood, duration)  # None: empty library, voice only
        music = download_to(track.file, str(work / "music.mp3")) if track else None
        if track and track.attribution:
            attributions.append(track.attribution)

        ass = build_ass(vo.words, str(work / "captions.ass"), landscape=landscape)
        final = str(work / "final.mp4")
        compose(clips, vo.audio_path, music, ass, duration, final, work)
        thumb = str(work / "thumb.jpg")
        make_thumbnail(final, script.title, thumb, size)

        prefix = f"renders/{content_item_id}"
        upload_file(final, f"{prefix}/final.mp4", "video/mp4")
        upload_file(thumb, f"{prefix}/thumb.jpg", "image/jpeg")
        log.info("rendered %s (%.1fs, %d scenes)", content_item_id, duration, len(clips))
        return RenderedAsset(
            media_type="video",
            media_s3_key=f"{prefix}/final.mp4",
            thumbnail_s3_key=f"{prefix}/thumb.jpg",
            duration_s=duration,
            attributions=sorted(set(attributions)),
            music_source=track.file if track else None,
            music_license=track.license if track else None,
        )
