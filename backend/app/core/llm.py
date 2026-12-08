"""One structured-output call used by every agent, for whichever AI provider the admin picked.

* Anthropic: `messages.parse` straight into the Pydantic model, server-side refusal
  fallbacks ("default" routing), and a cache breakpoint on the stable system prompt.
* Everyone else (OpenAI, Gemini, Groq, OpenRouter, DeepSeek, Mistral, Ollama, custom):
  the OpenAI-compatible Chat Completions API. We ask for JSON (a JSON schema where the
  provider supports it, else JSON mode, else plain text), always validate the reply
  against the Pydantic model, and give the model one chance to fix invalid JSON.
"""
import json
import logging
import re
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.core.ai_providers import AIConfig, current_ai

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]

_anthropic: dict[str | None, anthropic.AsyncAnthropic] = {}
_openai: dict[tuple[str | None, str | None], object] = {}


def anthropic_client(key: str | None) -> anthropic.AsyncAnthropic:
    """One client per API key, so a key changed in the portal takes effect without a restart."""
    if key not in _anthropic:
        # api_key=None lets the SDK use its own credential chain (ANTHROPIC_API_KEY, profiles)
        _anthropic[key] = anthropic.AsyncAnthropic(api_key=key, max_retries=4)
    return _anthropic[key]


def openai_client(key: str | None, base_url: str | None):
    import openai

    if (key, base_url) not in _openai:
        # Local servers (Ollama) ignore the key, but the SDK requires one
        _openai[(key, base_url)] = openai.AsyncOpenAI(api_key=key or "not-needed", base_url=base_url,
                                                     max_retries=4, timeout=600)
    return _openai[(key, base_url)]


class LLMRefusal(RuntimeError):
    pass


async def structured_call(
    *,
    system: str,
    user: str,
    schema: type[T],
    effort: Effort = "medium",
    max_tokens: int = 16000,
) -> T:
    from app.core import usage

    await usage.check_budget()
    cfg = current_ai()
    if cfg.provider.id == "anthropic":
        return await _anthropic_call(cfg, system, user, schema, effort, max_tokens)
    return await _compatible_call(cfg, system, user, schema)


async def _anthropic_call(cfg: AIConfig, system: str, user: str, schema: type[T], effort: Effort,
                          max_tokens: int) -> T:
    response = await anthropic_client(cfg.api_key).beta.messages.parse(
        model=cfg.model,
        max_tokens=max_tokens,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": effort},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    )
    from app.core import usage

    u = getattr(response, "usage", None)
    await usage.record((getattr(u, "input_tokens", 0) or 0) + (getattr(u, "output_tokens", 0) or 0))
    if response.stop_reason == "refusal":
        raise LLMRefusal(str(response.stop_details))
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise RuntimeError(f"Incomplete structured output (stop_reason={response.stop_reason})")
    return response.parsed_output


# ---------- OpenAI-compatible providers ----------

MODES = ("json_schema", "json_object", "text")


def _response_format(mode: str, schema: type[BaseModel]) -> dict | None:
    if mode == "json_schema":
        # strict=False: Pydantic schemas with defaults aren't valid "strict" schemas; we validate ourselves
        return {"type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema(), "strict": False}}
    if mode == "json_object":
        return {"type": "json_object"}
    return None


def _schema_instructions(schema: type[BaseModel]) -> str:
    return ("\n\nReply with one JSON object only (no prose, no code fences) that matches this JSON schema:\n"
            + json.dumps(schema.model_json_schema(), ensure_ascii=False))


def extract_json(text: str) -> str:
    """The JSON object in a reply, tolerating code fences or a sentence around it."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def _unsupported_format(exc: Exception) -> bool:
    """A 400 that complains about response_format: retry with a simpler JSON mode."""
    status = getattr(exc, "status_code", None)
    return status in (400, 422) and re.search(r"response_format|json_schema|json_object|schema", str(exc), re.I) is not None


async def _compatible_call(cfg: AIConfig, system: str, user: str, schema: type[T]) -> T:
    import openai

    client = openai_client(cfg.api_key, cfg.base_url)
    messages = [{"role": "system", "content": system + _schema_instructions(schema)},
                {"role": "user", "content": user}]
    mode_i = MODES.index(cfg.provider.json_mode)
    repaired = False
    while True:
        fmt = _response_format(MODES[mode_i], schema)
        try:
            resp = await client.chat.completions.create(model=cfg.model, messages=messages,
                                                        **({"response_format": fmt} if fmt else {}))
        except openai.BadRequestError as exc:
            if _unsupported_format(exc) and mode_i < len(MODES) - 1:
                log.info("%s rejected %s output; retrying with %s", cfg.provider.id, MODES[mode_i], MODES[mode_i + 1])
                mode_i += 1
                continue
            raise
        from app.core import usage

        u = getattr(resp, "usage", None)
        await usage.record(getattr(u, "total_tokens", 0) or 0)
        choice = resp.choices[0]
        if getattr(choice.message, "refusal", None):
            raise LLMRefusal(choice.message.refusal)
        if choice.finish_reason == "content_filter":
            raise LLMRefusal("The provider's content filter stopped the reply")
        if choice.finish_reason == "length":
            raise RuntimeError("Incomplete structured output (the reply hit the model's length limit)")
        content = choice.message.content or ""
        try:
            return schema.model_validate_json(extract_json(content))
        except ValidationError as exc:
            if repaired:
                raise RuntimeError(f"{cfg.provider.name} returned JSON that doesn't match the schema: {exc}") from exc
            repaired = True
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": "That reply is not valid for the schema:\n"
                          f"{exc}\nReply again with the corrected JSON object only."}]


async def list_models(provider_id: str | None = None) -> list[str]:
    """Model IDs the provider offers this key (for the model dropdown and the connection test)."""
    cfg = current_ai(provider_id)
    if cfg.provider.id == "anthropic":
        page = await anthropic.AsyncAnthropic(api_key=cfg.api_key, max_retries=0).models.list(limit=100)
        return [m.id for m in page.data]
    import openai

    client = openai.AsyncOpenAI(api_key=cfg.api_key or "not-needed", base_url=cfg.base_url, max_retries=0, timeout=20)
    ids = [m.id async for m in client.models.list()]
    # Gemini lists "models/gemini-…"; its chat endpoint accepts the bare name
    return sorted({i.removeprefix("models/") for i in ids})
