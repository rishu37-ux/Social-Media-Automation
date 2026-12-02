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


GROUPS: dict[str, str] = {
    "anthropic": "Claude (the agents)",
    "storage": "Media storage (S3 or Cloudflare R2)",
    "pexels": "Pexels (stock photos and video)",
    "elevenlabs": "ElevenLabs (voiceover for videos)",
    "meta": "Meta app (Facebook and Instagram)",
    "google": "Google (YouTube)",
}

FIELDS: list[Field] = [
    Field("anthropic_api_key", "API key", "anthropic", True, "anthropic_api_key", "sk-ant-…"),
    Field("s3_bucket", "Bucket name", "storage", False, "s3_bucket", "social-studio-media"),
    Field("s3_region", "Region", "storage", False, "s3_region", "us-east-1 (R2: auto)"),
    Field("s3_endpoint_url", "Endpoint URL", "storage", False, "s3_endpoint_url",
          "Blank for AWS; R2: https://<account>.r2.cloudflarestorage.com"),
    Field("aws_access_key_id", "Access key ID", "storage", True, "AWS_ACCESS_KEY_ID"),
    Field("aws_secret_access_key", "Secret access key", "storage", True, "AWS_SECRET_ACCESS_KEY"),
    Field("pexels_api_key", "API key", "pexels", True, "pexels_api_key"),
    Field("elevenlabs_api_key", "API key", "elevenlabs", True, "elevenlabs_api_key"),
    Field("elevenlabs_default_voice_id", "Voice ID", "elevenlabs", False, "elevenlabs_default_voice_id"),
    Field("meta_app_id", "App ID", "meta", False, "meta_app_id"),
    Field("meta_app_secret", "App secret", "meta", True, "meta_app_secret"),
    Field("google_client_id", "OAuth client ID", "google", False, "google_client_id", "….apps.googleusercontent.com"),
    Field("google_client_secret", "OAuth client secret", "google", True, "google_client_secret"),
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
