"""Word-level burned-in captions as an ASS subtitle file."""
from app.pipeline.fonts import font_family
from app.pipeline.tts import Word

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,{align},80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
# Vertical: big captions in the middle of the frame. Landscape: subtitle-style at the bottom.
VERTICAL = dict(w=1080, h=1920, size=92, align=5, margin_v=760)
LANDSCAPE = dict(w=1920, h=1080, size=64, align=2, margin_v=90)
# Clips: captions in the lower third (the speaker sits in the middle of the frame)
CLIP = dict(w=1080, h=1920, size=74, align=2, margin_v=380)
# The clip's hook, at the top for the first seconds
HOOK_STYLE = ("Style: Hook,{font},64,&H0000FFFF,&H0000FFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,3,4,0,8,70,70,220,1")


def _ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_ass(words: list[Word], out_path: str, group: int = 3, landscape: bool = False,
              layout: str | None = None, hook: str | None = None, hook_until: float = 3.0) -> str:
    """layout: None (vertical / landscape by `landscape`) or "clip" (captions low, optional hook at the top)."""
    font = font_family(" ".join(w.text for w in words) + " " + (hook or ""))
    style = CLIP if layout == "clip" else LANDSCAPE if landscape else VERTICAL
    header = _HEADER.format(font=font, **style)
    if hook:
        header = header.replace("\n\n[Events]", "\n" + HOOK_STYLE.format(font=font) + "\n\n[Events]")
    lines = [header]
    if hook:
        clean = hook.replace("{", "").replace("}", "")
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(hook_until)},Hook,,0,0,0,,{clean}")
    for i in range(0, len(words), group):
        chunk = words[i : i + group]
        text = " ".join(w.text for w in chunk).upper().replace("{", "").replace("}", "")
        lines.append(f"Dialogue: 0,{_ts(chunk[0].start)},{_ts(chunk[-1].end)},Cap,,0,0,0,,{text}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def align_with_whisper(audio_path: str) -> list[Word]:
    from faster_whisper import WhisperModel  # optional dependency

    model = WhisperModel("small", compute_type="int8")
    segments, _ = model.transcribe(audio_path, word_timestamps=True)
    return [Word(w.word.strip(), w.start, w.end) for seg in segments for w in seg.words]
