"""Voiceover synthesis with word timings (for captions)."""
import base64
import subprocess
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Voiceover:
    audio_path: str
    words: list[Word]
    duration_s: float


class TTSProvider(Protocol):
    def synthesize(self, text: str, out_path: str, voice_id: str | None = None) -> Voiceover: ...


class ElevenLabsTTS:
    BASE = "https://api.elevenlabs.io/v1"

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None) -> Voiceover:
        s = get_settings()
        voice = voice_id or s.elevenlabs_default_voice_id
        r = httpx.post(
            f"{self.BASE}/text-to-speech/{voice}/with-timestamps",
            headers={"xi-api-key": s.elevenlabs_api_key or ""},
            json={"text": text, "model_id": "eleven_multilingual_v2", "output_format": "mp3_44100_128"},
            timeout=120,
        )
        r.raise_for_status()
        body = r.json()
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(body["audio_base64"]))
        words = _chars_to_words(body["alignment"])
        return Voiceover(out_path, words, words[-1].end if words else probe_duration(out_path))


class PiperTTS:
    """Free, local fallback (no timings -> captions via faster-whisper alignment)."""

    def __init__(self, model_path: str = "/models/en_US-lessac-medium.onnx"):
        self.model_path = model_path

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None) -> Voiceover:
        wav = out_path.rsplit(".", 1)[0] + ".wav"
        subprocess.run(["piper", "--model", self.model_path, "--output_file", wav],
                       input=text.encode(), check=True)
        from app.pipeline.captions import align_with_whisper
        return Voiceover(wav, align_with_whisper(wav), probe_duration(wav))


def _chars_to_words(alignment: dict) -> list[Word]:
    words, buf, start, prev_end = [], "", None, 0.0
    chars = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    for ch, st, en in zip(chars, starts, ends):
        if ch.isspace():
            if buf:
                words.append(Word(buf, start, prev_end))
            buf, start = "", None
            continue
        if start is None:
            start = st
        buf += ch
        prev_end = en
    if buf:
        words.append(Word(buf, start, prev_end))
    return words


def probe_duration(path: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def get_tts() -> TTSProvider:
    return ElevenLabsTTS() if get_settings().elevenlabs_api_key else PiperTTS()
