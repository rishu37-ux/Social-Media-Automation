"""Thin wrapper around the Anthropic SDK used by every agent.

* Structured outputs: responses are parsed straight into Pydantic models.
* Server-side refusal fallbacks are enabled ("default" routing).
* The stable system prompt (channel brief + style guide) carries a cache
  breakpoint so batches of scripts reuse it.
"""
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.integrations import setting

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]

_clients: dict[str | None, anthropic.AsyncAnthropic] = {}


def client() -> anthropic.AsyncAnthropic:
    """One client per API key, so a key changed on the Setup page takes effect without a restart."""
    key = setting("anthropic_api_key")
    if key not in _clients:
        # api_key=None lets the SDK use its own credential chain (ANTHROPIC_API_KEY, profiles)
        _clients[key] = anthropic.AsyncAnthropic(api_key=key, max_retries=4)
    return _clients[key]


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
    response = await client().beta.messages.parse(
        model=get_settings().llm_model,
        max_tokens=max_tokens,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": effort},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    )
    if response.stop_reason == "refusal":
        raise LLMRefusal(str(response.stop_details))
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise RuntimeError(f"Incomplete structured output (stop_reason={response.stop_reason})")
    return response.parsed_output
