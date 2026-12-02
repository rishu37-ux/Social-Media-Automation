"""Voiceover synthesis with word timings (for captions)."""
import base64
import subprocess
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.integrations import setting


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
    def synthesize(self, text: str, out_path: str, voice_id: str | None = None, language: str = "en") -> Voiceover: ...


# Default voices per post language. Edge: Microsoft's neural voices (free, online). Piper: free, offline models.
EDGE_VOICES = {"hi": "hi-IN-SwaraNeural", "en": "en-US-AriaNeural", "es": "es-ES-ElviraNeural",
               "fr": "fr-FR-DeniseNeural", "de": "de-DE-KatjaNeural", "pt": "pt-BR-FranciscaNeural",
               "bn": "bn-IN-TanishaaNeural", "ta": "ta-IN-PallaviNeural", "te": "te-IN-ShrutiNeural",
               "mr": "mr-IN-AarohiNeural", "gu": "gu-IN-DhwaniNeural", "ur": "ur-IN-GulNeural",
               "ar": "ar-SA-ZariyahNeural"}
PIPER_VOICES = {"hi": "hi_IN-pratham-medium", "en": "en_US-lessac-medium"}
OPENAI_VOICE = "alloy"
PIPER_DIR = "/models/piper"


def piper_model_path(voice: str) -> str:
    return f"{PIPER_DIR}/{voice}.onnx"


def voice_plan(language: str = "en") -> tuple[str, str]:
    """(provider, voice) for a post in `language`, from the "AI & Voice" settings.

    "auto" uses ElevenLabs when its key is saved, otherwise the free Edge voices.
    A voice name typed in the portal applies to every language.
    """
    lang = (language or "en").split("-")[0].lower()
    provider = setting("voice_provider") or "auto"
    if provider == "auto":
        provider = "elevenlabs" if setting("elevenlabs_api_key") else "edge"
    custom = setting("voice_name")
    if provider == "elevenlabs":
        return provider, custom or setting("elevenlabs_default_voice_id") or ""
    if provider == "openai":
        return provider, custom or OPENAI_VOICE
    if provider == "piper":
        return provider, custom or PIPER_VOICES.get(lang, PIPER_VOICES["en"])
    return "edge", custom or EDGE_VOICES.get(lang, EDGE_VOICES["en"])


class ElevenLabsTTS:
    BASE = "https://api.elevenlabs.io/v1"

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None, language: str = "en") -> Voiceover:
        voice = voice_id or setting("elevenlabs_default_voice_id")
        r = httpx.post(
            f"{self.BASE}/text-to-speech/{voice}/with-timestamps",
            headers={"xi-api-key": setting("elevenlabs_api_key") or ""},
            json={"text": text, "model_id": "eleven_multilingual_v2", "output_format": "mp3_44100_128"},
            timeout=120,
        )
        r.raise_for_status()
        body = r.json()
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(body["audio_base64"]))
        words = _chars_to_words(body["alignment"])
        return Voiceover(out_path, words, words[-1].end if words else probe_duration(out_path))


class EdgeTTS:
    """Free Microsoft Edge neural voices (Hindi and 70+ languages), with word timings for captions.

    Uses the `edge-tts` package, which talks to the online read-aloud service behind
    Microsoft Edge. It needs no key or account, but it is not an official, supported
    API: if it stops working, switch the voice to Piper (offline) or ElevenLabs.
    """

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None, language: str = "en") -> Voiceover:
        import asyncio
        import concurrent.futures

        voice = voice_id or EDGE_VOICES.get(language, EDGE_VOICES["en"])

        async def run() -> list[Word]:
            import edge_tts

            words: list[Word] = []
            with open(out_path, "wb") as f:
                async for chunk in edge_tts.Communicate(text, voice, boundary="WordBoundary").stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start = chunk["offset"] / 1e7  # 100-nanosecond units
                        words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
            return words

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            words = asyncio.run(run())
        else:  # called from async code: run on a fresh loop in another thread
            with concurrent.futures.ThreadPoolExecutor(1) as pool:
                words = pool.submit(asyncio.run, run()).result()
        duration = probe_duration(out_path)
        return Voiceover(out_path, words or estimate_words(text, duration), duration)


class PiperTTS:
    """Free, offline voices (MIT-licensed engine). Models live in /models/piper (see the Dockerfile)."""

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None, language: str = "en") -> Voiceover:
        voice = voice_id or PIPER_VOICES.get(language, PIPER_VOICES["en"])
        wav = out_path.rsplit(".", 1)[0] + ".wav"
        subprocess.run(["piper", "--model", piper_model_path(voice), "--output_file", wav],
                       input=text.encode(), check=True)
        return _untimed(wav, text)


class OpenAITTS:
    """OpenAI voices (paid, uses the OpenAI key from the AI model settings)."""

    def synthesize(self, text: str, out_path: str, voice_id: str | None = None, language: str = "en") -> Voiceover:
        r = httpx.post("https://api.openai.com/v1/audio/speech",
                       headers={"Authorization": f"Bearer {setting('openai_api_key') or ''}"},
                       json={"model": "gpt-4o-mini-tts", "voice": voice_id or OPENAI_VOICE, "input": text,
                             "response_format": "mp3"}, timeout=180)
        r.raise_for_status()
        with open(out_path, "wb") as f:
            f.write(r.content)
        return _untimed(out_path, text)


def _untimed(path: str, text: str) -> Voiceover:
    """Voices without word timings: align with Whisper when installed, else spread words by length."""
    duration = probe_duration(path)
    try:
        from app.pipeline.captions import align_with_whisper

        words = align_with_whisper(path)
    except ImportError:
        words = estimate_words(text, duration)
    return Voiceover(path, words or estimate_words(text, duration), duration)


def estimate_words(text: str, duration: float) -> list[Word]:
    """Word timings proportional to word length (plus a little per word): close enough for captions."""
    tokens = text.split()
    if not tokens or duration <= 0:
        return []
    weights = [len(t) + 2 for t in tokens]
    scale = duration / sum(weights)
    words, t = [], 0.0
    for tok, w in zip(tokens, weights):
        words.append(Word(tok, round(t, 3), round(t + w * scale, 3)))
        t += w * scale
    return words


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


PROVIDERS: dict[str, type] = {"edge": EdgeTTS, "piper": PiperTTS, "elevenlabs": ElevenLabsTTS, "openai": OpenAITTS}


def synthesize(text: str, out_path: str, language: str = "en") -> Voiceover:
    """Voiceover with the voice chosen in the portal for this language."""
    provider, voice = voice_plan(language)
    return PROVIDERS[provider]().synthesize(text, out_path, voice or None, language)
