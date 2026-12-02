"""Word-level burned-in captions as an ASS subtitle file."""
from app.pipeline.tts import Word

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Montserrat ExtraBold,92,&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,5,80,80,760,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_ass(words: list[Word], out_path: str, group: int = 3) -> str:
    lines = [ASS_HEADER]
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
