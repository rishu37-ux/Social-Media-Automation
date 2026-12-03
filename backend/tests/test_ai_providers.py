"""Any AI provider for the agents, free voices and Pixabay visuals."""
import asyncio
from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import BaseModel

from app.core import ai_providers, integrations, llm
from app.pipeline import images, tts, visuals


def use(monkeypatch, **values):
    """Pretend these values were saved in the portal (and nothing in .env)."""
    monkeypatch.setattr(integrations, "portal_values", lambda: values)
    monkeypatch.setattr(integrations, "env_value", lambda field: None)


class Idea(BaseModel):
    title: str
    score: int


def test_provider_lists_match():
    assert tuple(ai_providers.PROVIDERS) == integrations.AI_PROVIDER_IDS
    assert set(tts.PROVIDERS) | {"auto"} == set(integrations.VOICE_PROVIDER_IDS)


def test_current_ai(monkeypatch):
    use(monkeypatch)
    cfg = ai_providers.current_ai()
    assert cfg.provider.id == "anthropic" and cfg.model == integrations.get_settings().llm_model

    use(monkeypatch, ai_provider="gemini")
    with pytest.raises(ai_providers.AINotConfigured, match="Gemini"):
        ai_providers.current_ai()
    use(monkeypatch, ai_provider="gemini", gemini_api_key="AIza-key")
    cfg = ai_providers.current_ai()
    assert (cfg.model, cfg.api_key) == ("gemini-2.5-flash", "AIza-key")
    assert "generativelanguage.googleapis.com" in cfg.base_url
    assert ai_providers.ai_ready()

    use(monkeypatch, ai_provider="openai", openai_api_key="sk-x", ai_model="my-model")
    assert ai_providers.current_ai().model == "my-model"
    use(monkeypatch, ai_provider="openai", openai_api_key="sk-x", groq_api_key="g", ai_model="my-model")
    assert ai_providers.current_ai("groq").model == "llama-3.3-70b-versatile"  # the typed model is for the chosen one

    use(monkeypatch, ai_provider="ollama")  # free and local: no key
    assert ai_providers.current_ai().base_url == "http://localhost:11434/v1"
    use(monkeypatch, ai_provider="custom", ai_model="m")
    with pytest.raises(ai_providers.AINotConfigured, match="base URL"):
        ai_providers.current_ai()
    use(monkeypatch, ai_provider="custom", ai_model="m", ai_base_url="https://llm.example.com/v1")
    assert ai_providers.current_ai().base_url == "https://llm.example.com/v1"


def test_extract_json():
    assert llm.extract_json('Sure!\n```json\n{"a": 1}\n```') == '{"a": 1}'
    assert llm.extract_json('Here: {"a": {"b": 2}} done') == '{"a": {"b": 2}}'


def _reply(content, finish="stop", refusal=None):
    msg = SimpleNamespace(content=content, refusal=refusal)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason=finish)])


def _fake_client(monkeypatch, replies):
    calls = []

    async def create(**kw):
        calls.append(kw)
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, "openai_client", lambda key, base: client)
    return calls


def _bad_request(msg):
    return openai.BadRequestError(msg, response=httpx.Response(400, request=httpx.Request("POST", "http://x")),
                                  body=None)


def test_compatible_call_falls_back_and_repairs(monkeypatch):
    use(monkeypatch, ai_provider="openrouter", openrouter_api_key="sk-or")
    calls = _fake_client(monkeypatch, [
        _bad_request("response_format json_schema is not supported by this model"),
        _reply('{"title": "x"}'),                        # missing field -> one repair turn
        _reply('```json\n{"title": "Mars", "score": 9}\n```'),
    ])
    out = asyncio.run(llm.structured_call(system="sys", user="go", schema=Idea))
    assert out == Idea(title="Mars", score=9)
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert calls[1]["response_format"] == {"type": "json_object"}
    assert "JSON schema" in calls[0]["messages"][0]["content"]          # schema always in the prompt
    assert calls[2]["messages"][-1]["role"] == "user" and "not valid" in calls[2]["messages"][-1]["content"]


def test_compatible_call_errors(monkeypatch):
    use(monkeypatch, ai_provider="groq", groq_api_key="g")
    _fake_client(monkeypatch, [_reply(None, refusal="I can't help with that")])
    with pytest.raises(llm.LLMRefusal):
        asyncio.run(llm.structured_call(system="s", user="u", schema=Idea))
    _fake_client(monkeypatch, [_reply('{"title": "x", "sc', finish="length")])
    with pytest.raises(RuntimeError, match="length"):
        asyncio.run(llm.structured_call(system="s", user="u", schema=Idea))
    _fake_client(monkeypatch, [_reply("nope"), _reply("still nope")])
    with pytest.raises(RuntimeError, match="doesn't match"):
        asyncio.run(llm.structured_call(system="s", user="u", schema=Idea))
    _fake_client(monkeypatch, [_bad_request("model not found")])
    with pytest.raises(openai.BadRequestError):  # not a format problem: no silent retry
        asyncio.run(llm.structured_call(system="s", user="u", schema=Idea))


def test_voice_plan(monkeypatch):
    use(monkeypatch)
    assert tts.voice_plan("hi") == ("edge", "hi-IN-SwaraNeural")     # free by default
    assert tts.voice_plan("en-US") == ("edge", "en-US-AriaNeural")
    assert tts.voice_plan("xx") == ("edge", "en-US-AriaNeural")
    use(monkeypatch, elevenlabs_api_key="k", elevenlabs_default_voice_id="v1")
    assert tts.voice_plan("hi") == ("elevenlabs", "v1")
    use(monkeypatch, voice_provider="piper")
    assert tts.voice_plan("hi") == ("piper", "hi_IN-pratham-medium")
    use(monkeypatch, voice_provider="edge", voice_name="hi-IN-MadhurNeural")
    assert tts.voice_plan("en") == ("edge", "hi-IN-MadhurNeural")


def test_estimate_words():
    words = tts.estimate_words("नमस्ते दोस्तों आज", 3.0)
    assert [w.text for w in words] == ["नमस्ते", "दोस्तों", "आज"]
    assert words[0].start == 0 and words[-1].end == pytest.approx(3.0)
    assert all(a.end <= b.start + 1e-6 for a, b in zip(words, words[1:]))


def test_edge_tts_word_timings(monkeypatch, tmp_path):
    class Communicate:
        def __init__(self, text, voice, boundary):
            assert (voice, boundary) == ("hi-IN-SwaraNeural", "WordBoundary")

        async def stream(self):
            yield {"type": "audio", "data": b"ID3"}
            yield {"type": "WordBoundary", "offset": 1_000_000, "duration": 5_000_000, "text": "नमस्ते"}
    import edge_tts
    monkeypatch.setattr(edge_tts, "Communicate", Communicate)
    monkeypatch.setattr(tts, "probe_duration", lambda p: 1.2)
    vo = tts.EdgeTTS().synthesize("नमस्ते", str(tmp_path / "v.mp3"), None, "hi")
    assert (vo.words[0].text, vo.words[0].start, vo.words[0].end) == ("नमस्ते", 0.1, 0.6)
    assert (tmp_path / "v.mp3").read_bytes() == b"ID3"


def test_pixabay_sources(monkeypatch, tmp_path):
    use(monkeypatch, pixabay_api_key="px")
    assert [type(p).__name__ for p in visuals.get_visual_provider().providers] == ["PixabayStock"]

    def get(url, params=None, **kw):
        assert params["key"] == "px"
        if "videos" in url:
            return httpx.Response(200, request=httpx.Request("GET", url), json={"hits": [
                {"duration": 2, "user": "short", "videos": {}},
                {"duration": 20, "user": "ana", "videos": {
                    "large": {"url": "https://cdn/l.mp4", "width": 1080, "height": 1920},
                    "small": {"url": "https://cdn/s.mp4", "width": 540, "height": 960}}}]})
        return httpx.Response(200, request=httpx.Request("GET", url),
                              json={"hits": [{"largeImageURL": "https://cdn/p.jpg", "user": "raj"}]})
    saved = []
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(visuals, "_download", lambda url, path: saved.append(url))
    monkeypatch.setattr(images, "_save", lambda url, path: saved.append(url))
    out = visuals.get_visual_provider().clip_for_scene("p", ["space"], 5, str(tmp_path / "c.mp4"))
    assert out[1] == "Video by ana on Pixabay" and saved == ["https://cdn/l.mp4"]
    assert images.find_stock_photo(["space"], "portrait", str(tmp_path / "p.jpg"))[1] == "Photo by raj on Pixabay"
