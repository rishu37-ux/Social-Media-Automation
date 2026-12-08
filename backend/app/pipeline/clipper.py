"""Clipper: turns your long videos and live streams into vertical reels.

1. Source: a link (YouTube, Facebook and most video sites, via yt-dlp) or an uploaded file.
   Long videos are read up to `max_minutes`; a live stream is recorded for `max_minutes` from now,
   so clips come out while it is still running.
2. Transcript: the video's own subtitles when it has them (fast, free), else faster-whisper
   (open-source speech recognition, runs on your server).
3. Moments: your AI model reads the transcript and picks stand-alone moments with a strong hook;
   code then checks every pick (length 15-60 s, inside the video, on word boundaries, no overlaps).
4. Render: each moment becomes a 1080x1920 reel, the original frame over a blurred copy of itself,
   with burned-in captions and the hook at the top for the first seconds.

Only use content you own or have the rights to; the Clipper asks you to confirm that.
"""
import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from app.pipeline.captions import build_ass
from app.pipeline.tts import Word, estimate_words, probe_duration

log = logging.getLogger(__name__)
MIN_CLIP_S, MAX_CLIP_S = 15.0, 60.0
WINDOW_S = 20 * 60  # transcript sent to the model in windows of this length


# ---------- 1. Source ----------

@dataclass
class Source:
    path: str
    title: str
    duration_s: float
    is_live: bool
    words: list[Word]  # from subtitles when available; empty means "transcribe it"


def _ff(*args: str, timeout: float | None = None) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True, timeout=timeout)


def fetch_source(url: str, workdir: Path, max_minutes: int) -> Source:
    """Download (or record, for live streams) up to max_minutes of `url` into workdir."""
    import yt_dlp

    try:
        return _fetch(url, workdir, max_minutes)
    except yt_dlp.utils.DownloadError as exc:
        reason = re.sub(r"^ERROR:\s*(\[\w+\]\s*[\w-]+:\s*)?", "", str(exc)).split(" (caused by")[0].split("; please")[0]
        if "Sign in to confirm" in reason or "not a bot" in reason:
            reason = "the site blocked the download from this server"
        raise ValueError(f"Couldn't read the video from that link: {reason[:200]}. Check the link, or download the "
                         "video and upload the file instead.") from None


def _fetch(url: str, workdir: Path, max_minutes: int) -> Source:
    import yt_dlp

    limit = max_minutes * 60
    probe = {"quiet": True, "no_warnings": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(probe) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") == "playlist":
        raise ValueError("That link is a playlist; paste the link of one video")
    is_live = bool(info.get("is_live"))
    out = workdir / "source.mp4"
    if is_live:
        # Record the stream from now for `limit` seconds; clips come out while it is still running
        live = {**probe, "format": "best[height<=1080]/best"}
        with yt_dlp.YoutubeDL(live) as ydl:
            fmt = ydl.extract_info(url, download=False)
        headers = fmt.get("http_headers") or {}
        header_args = ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())] if headers else []
        _ff(*header_args, "-i", fmt["url"], "-t", str(limit), "-c", "copy", "-movflags", "+faststart", str(out),
            timeout=limit + 600)
        words: list[Word] = []
    else:
        opts = {**probe, "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
                "merge_output_format": "mp4", "outtmpl": str(workdir / "source.%(ext)s")}
        if (info.get("duration") or 0) > limit:
            opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(0, limit)])
            opts["force_keyframes_at_cuts"] = True
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        got = next(iter(sorted(workdir.glob("source.*"))), None)
        if got is None:
            raise ValueError("The video couldn't be downloaded")
        if got != out:
            _ff("-i", str(got), "-c", "copy", "-movflags", "+faststart", str(out))
        words = _subtitle_words(info, workdir)
    return Source(str(out), info.get("title") or "video", probe_duration(str(out)), is_live,
                  [w for w in words if w.end <= limit])


def local_source(path: str, title: str, max_minutes: int, workdir: Path) -> Source:
    """An uploaded file, trimmed to max_minutes."""
    out = workdir / "source.mp4"
    _ff("-i", path, "-t", str(max_minutes * 60), "-c", "copy", "-movflags", "+faststart", str(out))
    return Source(str(out), title, probe_duration(str(out)), False, [])


def _subtitle_words(info: dict, workdir: Path) -> list[Word]:
    """Words from the video's own or automatic subtitles (WebVTT), preferring Hindi, then English."""
    tracks = {**(info.get("automatic_captions") or {}), **(info.get("subtitles") or {})}
    for lang in ("hi", "en", "en-orig", *tracks):
        vtt = next((t for t in tracks.get(lang, []) if t.get("ext") == "vtt"), None)
        if not vtt:
            continue
        try:
            import httpx

            text = httpx.get(vtt["url"], timeout=60, follow_redirects=True).text
        except Exception as exc:
            log.info("subtitles %s unavailable: %s", lang, exc)
            continue
        words = vtt_words(text)
        if words:
            return words
    return []


_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})|(\d{2}):(\d{2})[.,](\d{3})")


def _secs(stamp: str) -> float:
    m = _TS.fullmatch(stamp.strip())
    if not m:
        raise ValueError(stamp)
    if m.group(1):
        h, mi, s, ms = m.group(1, 2, 3, 4)
    else:
        h, (mi, s, ms) = "0", m.group(5, 6, 7)
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000


def vtt_words(text: str) -> list[Word]:
    """WebVTT cues -> words, spread over each cue; repeated rolling-caption lines are dropped."""
    words: list[Word] = []
    seen_tail = ""
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [ln for ln in block.strip().split("\n") if ln.strip()]
        timing = next((ln for ln in lines if "-->" in ln), None)
        if not timing:
            continue
        start_s, end_s = (part.split()[0] for part in timing.split("-->"))
        try:
            start, end = _secs(start_s), _secs(end_s)
        except ValueError:
            continue
        body = " ".join(re.sub(r"<[^>]+>", "", ln) for ln in lines[lines.index(timing) + 1:]).strip()
        if not body or end <= start:
            continue
        if seen_tail and body.startswith(seen_tail):  # YouTube auto-captions repeat the previous line
            body = body[len(seen_tail):].strip()
        seen_tail = " ".join(re.sub(r"<[^>]+>", "", lines[-1]).split())
        if body:
            words += [Word(w.text, start + w.start, start + w.end) for w in estimate_words(body, end - start)]
    return words


# ---------- 2. Transcript ----------

def transcribe(source: Source, model_size: str = "small") -> list[Word]:
    """The source's subtitle words, else faster-whisper word timings."""
    if source.words:
        return source.words
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("This video has no subtitles and speech recognition (faster-whisper) isn't installed "
                           "on the server") from exc
    try:
        model = WhisperModel(model_size, compute_type="int8")
    except Exception as exc:  # first use downloads the model (~500 MB for "small") from huggingface.co
        raise RuntimeError(f"The speech recognition model couldn't be loaded ({exc}). The server needs internet "
                           "access to huggingface.co the first time; or use a video that has subtitles") from exc
    segments, _ = model.transcribe(source.path, word_timestamps=True, vad_filter=True)
    return [Word(w.word.strip(), w.start, w.end) for seg in segments for w in (seg.words or []) if w.word.strip()]


def transcript_lines(words: list[Word], start: float = 0, end: float = float("inf"), every: float = 8.0) -> str:
    """'[mm:ss] text' lines about every `every` seconds, for the model."""
    out, line, line_start = [], [], None
    for w in words:
        if not start <= w.start < end:
            continue
        if line_start is None:
            line_start = w.start
        line.append(w.text)
        if w.end - line_start >= every:
            out.append(f"[{int(line_start // 60):02d}:{line_start % 60:04.1f}] {' '.join(line)}")
            line, line_start = [], None
    if line:
        out.append(f"[{int(line_start // 60):02d}:{line_start % 60:04.1f}] {' '.join(line)}")
    return "\n".join(out)


# ---------- 3. Moments ----------

class ClipPick(BaseModel):
    start_s: float = Field(description="Start, seconds from the beginning of the video")
    end_s: float = Field(description="End, seconds from the beginning; 15-60 s after start")
    title: str = Field(description="Reel title, <= 80 chars, plain and specific")
    hook: str = Field(description="Max 8 words shown at the top for the first 3 seconds")
    caption: str = Field(description="1-3 sentences for the post, no engagement bait")
    hashtags: list[str]
    why: str = Field(description="Why this moment works on its own")
    score: int = Field(description="1-10: how likely it is to hold viewers to the end")


class ClipPlan(BaseModel):
    clips: list[ClipPick]


CLIPPER_SYSTEM = """You are a short-video editor. From a transcript with timestamps, pick the moments that
make the best stand-alone vertical reels (Instagram Reels, Facebook Reels, YouTube Shorts).

A good moment:
- makes sense without the rest of the video and starts strong: a claim, a question, a surprising fact or
  a punchline in its first 2 seconds (start where that sentence starts, never mid-sentence);
- ends on a complete thought or payoff; 15-60 seconds long;
- has no ads, sponsor reads, "like and subscribe" requests or long silences;
- doesn't overlap another pick.
Prefer fewer, stronger moments. Write title, hook and caption in the language spoken in the video.

Channel brief:
{brief}
"""


async def pick_moments(words: list[Word], duration: float, brief_json: str, lessons: str, max_clips: int,
                       call=None) -> list[ClipPick]:
    if call is None:
        from app.core.llm import structured_call as call
    picks: list[ClipPick] = []
    start = 0.0
    while start < duration:
        lines = transcript_lines(words, start, start + WINDOW_S)
        if lines:
            user = (f"Pick up to {max_clips} moments from this part of the video "
                    f"({int(start // 60)}-{int(min(duration, start + WINDOW_S) // 60)} min).\n\n{lines}")
            if lessons:
                user += f"\n\n{lessons}"
            plan = await call(system=CLIPPER_SYSTEM.format(brief=brief_json), user=user, schema=ClipPlan,
                              effort="medium")
            picks += plan.clips
        start += WINDOW_S
    return validate_picks(picks, words, duration, max_clips)


def validate_picks(picks: list[ClipPick], words: list[Word], duration: float, max_clips: int) -> list[ClipPick]:
    """Snap to word boundaries, enforce 15-60 s inside the video, drop overlaps (best score first)."""
    out: list[ClipPick] = []
    for p in sorted(picks, key=lambda p: -p.score):
        start = max(0.0, min(p.start_s, duration))
        end = max(0.0, min(p.end_s, duration))
        if words:  # start at the first word that begins at/after start-0.5 s; end at the last word ending by end+1 s
            first = next((w for w in words if w.start >= start - 0.5), None)
            last = next((w for w in reversed(words) if w.end <= end + 1.0), None)
            if first and last and last.end > first.start:
                start, end = max(0.0, first.start - 0.15), min(duration, last.end + 0.3)
        if end - start > MAX_CLIP_S:
            end = start + MAX_CLIP_S
        if end - start < MIN_CLIP_S:
            continue
        if any(start < o.end_s and o.start_s < end for o in out):
            continue
        out.append(p.model_copy(update={"start_s": round(start, 2), "end_s": round(end, 2)}))
        if len(out) >= max_clips:
            break
    return sorted(out, key=lambda p: p.start_s)


# ---------- 4. Render ----------

def render_clip(source: str, pick: ClipPick, words: list[Word], out: str, workdir: Path) -> float:
    """1080x1920 reel: the original frame over a blurred copy of itself, captions low, hook on top."""
    seg = [Word(w.text, w.start - pick.start_s, w.end - pick.start_s) for w in words
           if w.start >= pick.start_s and w.end <= pick.end_s + 0.2]
    ass = build_ass(seg, str(workdir / f"clip_{int(pick.start_s)}.ass"), layout="clip", hook=pick.hook or None)
    vf = ("[0:v]split[a][b];"
          "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2[bg];"
          "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,ass={_escape(ass)}[v]")
    _ff("-ss", f"{pick.start_s:.2f}", "-to", f"{pick.end_s:.2f}", "-i", source, "-filter_complex", vf,
        "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "160k", "-r", "30", "-movflags", "+faststart", out)
    return probe_duration(out)


def _escape(path: str) -> str:
    return path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def plan_summary(picks: list[ClipPick]) -> str:
    return json.dumps([{"start": p.start_s, "end": p.end_s, "title": p.title, "score": p.score} for p in picks])
