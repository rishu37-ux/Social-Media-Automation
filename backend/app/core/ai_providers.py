"""The AI model behind the agents: Claude, ChatGPT, Gemini, or any OpenAI-compatible API.

The admin picks a provider on the "AI & Voice" page, pastes that provider's key and
picks (or types) a model. Every provider except Anthropic is reached through the
OpenAI-compatible Chat Completions API, which Google, Groq, OpenRouter, DeepSeek,
Mistral and Ollama all offer, so a new one only needs a row here (or "custom").
"""
from dataclasses import dataclass
from typing import Literal

from app.core.config import get_settings
from app.core.integrations import setting

JsonMode = Literal["json_schema", "json_object"]


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    key_field: str | None  # None: no key needed (local Ollama)
    base_url: str | None  # OpenAI-compatible endpoint; None for Anthropic and "custom"
    default_model: str
    json_mode: JsonMode  # how to ask for JSON; the reply is always validated against the schema
    free: str  # short note on free use, "" when there is none
    keys_url: str


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider("anthropic", "Claude (Anthropic)", "anthropic_api_key", None, "", "json_schema", "",
             "https://console.anthropic.com/settings/keys"),
    Provider("openai", "ChatGPT (OpenAI)", "openai_api_key", "https://api.openai.com/v1", "gpt-4.1",
             "json_schema", "", "https://platform.openai.com/api-keys"),
    Provider("gemini", "Gemini (Google)", "gemini_api_key", "https://generativelanguage.googleapis.com/v1beta/openai/",
             "gemini-2.5-flash", "json_schema", "Free tier with daily limits", "https://aistudio.google.com/apikey"),
    Provider("groq", "Groq (Llama, Qwen and more)", "groq_api_key", "https://api.groq.com/openai/v1",
             "llama-3.3-70b-versatile", "json_object", "Free tier with rate limits", "https://console.groq.com/keys"),
    Provider("openrouter", "OpenRouter (hundreds of models)", "openrouter_api_key", "https://openrouter.ai/api/v1",
             "openrouter/auto", "json_schema", "Models ending in :free cost nothing",
             "https://openrouter.ai/settings/keys"),
    Provider("deepseek", "DeepSeek", "deepseek_api_key", "https://api.deepseek.com", "deepseek-chat",
             "json_object", "", "https://platform.deepseek.com/api_keys"),
    Provider("mistral", "Mistral", "mistral_api_key", "https://api.mistral.ai/v1", "mistral-large-latest",
             "json_object", "Free experiment plan", "https://console.mistral.ai/api-keys"),
    Provider("ollama", "Ollama (free, runs on your own server)", None, "http://localhost:11434/v1", "llama3.1",
             "json_schema", "Completely free; runs on your hardware", "https://ollama.com/download"),
    Provider("custom", "Any other OpenAI-compatible API", "custom_ai_api_key", None, "", "json_object", "",
             ""),
]}


@dataclass(frozen=True)
class AIConfig:
    provider: Provider
    model: str
    api_key: str | None
    base_url: str | None


class AINotConfigured(RuntimeError):
    pass


def current_ai(provider_id: str | None = None) -> AIConfig:
    """The configured provider (or `provider_id`), its model, key and endpoint. Raises AINotConfigured."""
    pid = provider_id or setting("ai_provider") or "anthropic"
    provider = PROVIDERS.get(pid)
    if provider is None:
        raise AINotConfigured(f"Unknown AI provider {pid!r}")
    chosen = pid == (setting("ai_provider") or "anthropic")
    model = (setting("ai_model") if chosen else None) or provider.default_model
    if pid == "anthropic":
        model = model or get_settings().llm_model
    base_url = provider.base_url
    if pid in ("ollama", "custom"):
        base_url = setting("ai_base_url") or base_url
    if pid == "custom" and not base_url:
        raise AINotConfigured("Add the API's base URL (for example https://api.example.com/v1)")
    if not model:
        raise AINotConfigured("Choose a model")
    key = setting(provider.key_field) if provider.key_field else None
    if provider.key_field and not key and pid not in ("anthropic", "custom"):
        # Anthropic's SDK has its own credential chain; custom endpoints may not need a key
        raise AINotConfigured(f"Add your {provider.name} API key")
    return AIConfig(provider, model, key, base_url)


def ai_ready() -> bool:
    try:
        cfg = current_ai()
    except AINotConfigured:
        return False
    return cfg.provider.id != "anthropic" or bool(cfg.api_key)
