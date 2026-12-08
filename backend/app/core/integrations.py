"""Keys and settings for outside services that admins manage from the portal (Setup page).

Lookup order for every value: the portal (app_settings table, AES-GCM encrypted
with TOKEN_ENCRYPTION_KEY), then the server's environment / .env. Values are
cached per process for CACHE_TTL_S, so a change made in the portal reaches the
workers within that time without a restart.

Secrets never leave the server: the API returns only whether a value is set,
where it comes from, and its last 4 characters.

Bootstrap settings (database, Redis, TOKEN_ENCRYPTION_KEY, Clerk) stay in the
environment: the portal can't run without them.
"""
import logging
import os
import threading
import time
from dataclasses import dataclass

from app.core.config import get_settings

log = logging.getLogger(__name__)
CACHE_TTL_S = 30


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    group: str
    secret: bool
    env: str  # Settings attribute or environment variable used as the fallback
    placeholder: str = ""
    options: tuple[str, ...] = ()  # a fixed choice (shown as a dropdown); empty: free text


GROUPS: dict[str, str] = {
    "ai": "AI model (the agents)",
    "voice": "Voice (voiceover for videos)",
    "storage": "Media storage (S3 or Cloudflare R2)",
    "pexels": "Pexels (free stock photos and video)",
    "pixabay": "Pixabay (free stock photos and video)",
    "meta": "Meta app (Facebook and Instagram)",
    "google": "Google (YouTube)",
    "alerts": "Alerts on your phone (Telegram, free)",
}

# Must match app.core.ai_providers.PROVIDERS (checked by a test); kept here to avoid an import cycle.
AI_PROVIDER_IDS = ("anthropic", "openai", "gemini", "groq", "openrouter", "deepseek", "mistral", "ollama", "custom")
VOICE_PROVIDER_IDS = ("auto", "edge", "piper", "elevenlabs", "openai")

FIELDS: list[Field] = [
    Field("ai_provider", "Provider", "ai", False, "AI_PROVIDER", "anthropic", AI_PROVIDER_IDS),
    Field("ai_model", "Model", "ai", False, "AI_MODEL", "Blank: the provider's default"),
    Field("ai_base_url", "Base URL (Ollama or custom)", "ai", False, "AI_BASE_URL", "https://…/v1"),
    Field("ai_daily_call_limit", "Daily AI call limit", "ai", False, "AI_DAILY_CALL_LIMIT", "Blank: no limit"),
    Field("anthropic_api_key", "Claude (Anthropic) key", "ai", True, "anthropic_api_key", "sk-ant-…"),
    Field("openai_api_key", "OpenAI key", "ai", True, "OPENAI_API_KEY", "sk-…"),
    Field("gemini_api_key", "Gemini key", "ai", True, "GEMINI_API_KEY", "AIza…"),
    Field("groq_api_key", "Groq key", "ai", True, "GROQ_API_KEY", "gsk_…"),
    Field("openrouter_api_key", "OpenRouter key", "ai", True, "OPENROUTER_API_KEY", "sk-or-…"),
    Field("deepseek_api_key", "DeepSeek key", "ai", True, "DEEPSEEK_API_KEY", "sk-…"),
    Field("mistral_api_key", "Mistral key", "ai", True, "MISTRAL_API_KEY"),
    Field("custom_ai_api_key", "Custom API key", "ai", True, "CUSTOM_AI_API_KEY"),
    Field("voice_provider", "Voice", "voice", False, "VOICE_PROVIDER", "auto", VOICE_PROVIDER_IDS),
    Field("voice_name", "Voice name", "voice", False, "VOICE_NAME", "Blank: a default voice for the post's language"),
    Field("elevenlabs_api_key", "ElevenLabs key", "voice", True, "elevenlabs_api_key"),
    Field("elevenlabs_default_voice_id", "ElevenLabs voice ID", "voice", False, "elevenlabs_default_voice_id"),
    Field("s3_bucket", "Bucket name", "storage", False, "s3_bucket", "social-studio-media"),
    Field("s3_region", "Region", "storage", False, "s3_region", "us-east-1 (R2: auto)"),
    Field("s3_endpoint_url", "Endpoint URL", "storage", False, "s3_endpoint_url",
          "Blank for AWS; R2: https://<account>.r2.cloudflarestorage.com"),
    Field("aws_access_key_id", "Access key ID", "storage", True, "AWS_ACCESS_KEY_ID"),
    Field("aws_secret_access_key", "Secret access key", "storage", True, "AWS_SECRET_ACCESS_KEY"),
    Field("pexels_api_key", "API key", "pexels", True, "pexels_api_key"),
    Field("pixabay_api_key", "API key", "pixabay", True, "PIXABAY_API_KEY"),
    Field("meta_app_id", "App ID", "meta", False, "meta_app_id"),
    Field("meta_app_secret", "App secret", "meta", True, "meta_app_secret"),
    Field("google_client_id", "OAuth client ID", "google", False, "google_client_id", "….apps.googleusercontent.com"),
    Field("google_client_secret", "OAuth client secret", "google", True, "google_client_secret"),
    Field("telegram_bot_token", "Telegram bot token", "alerts", True, "TELEGRAM_BOT_TOKEN", "123456:ABC…"),
    Field("telegram_chat_id", "Your chat id", "alerts", False, "TELEGRAM_CHAT_ID", "e.g. 123456789"),
    Field("alert_digest_time", "Daily summary time", "alerts", False, "ALERT_DIGEST_TIME", "09:00 (blank: off)"),
    Field("alert_timezone", "Time zone for the summary", "alerts", False, "ALERT_TIMEZONE", "Asia/Kolkata"),
]
BY_KEY = {f.key: f for f in FIELDS}

_lock = threading.Lock()
_cache: tuple[float, dict[str, str]] | None = None


def _sync_dsn() -> str:
    return get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


def _load_portal_values() -> dict[str, str]:
    """All portal-saved values, decrypted. Synchronous: callers include render threads."""
    import psycopg

    from app.core.security import decrypt_secret

    with psycopg.connect(_sync_dsn(), connect_timeout=3) as conn:
        rows = conn.execute("SELECT key, encrypted_value FROM app_settings").fetchall()
    return {k: decrypt_secret(v)["v"] for k, v in rows}


def portal_values() -> dict[str, str]:
    global _cache
    with _lock:
        if _cache and time.monotonic() - _cache[0] < CACHE_TTL_S:
            return _cache[1]
        try:
            values = _load_portal_values()
        except Exception as exc:  # DB not reachable yet (first boot, tests): fall back to env only
            log.debug("portal settings unavailable: %s", exc)
            values = {}
        _cache = (time.monotonic(), values)
        return values


def invalidate_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def env_value(field: Field) -> str | None:
    value = getattr(get_settings(), field.env, None) if hasattr(get_settings(), field.env) else os.getenv(field.env)
    return value or None


def setting(key: str) -> str | None:
    """Portal value, else environment, else None."""
    field = BY_KEY[key]
    return portal_values().get(key) or env_value(field)


def source(key: str) -> str:
    if portal_values().get(key):
        return "portal"
    return "server" if env_value(BY_KEY[key]) else "none"
