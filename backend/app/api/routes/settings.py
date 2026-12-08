"""Setup page: outside-service keys managed from the portal, connection tests, and a setup checklist."""
import asyncio
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import AuthUser, Principal, current_principal, current_user, require_admin
from app.core.config import get_settings
from app.core.integrations import BY_KEY, FIELDS, GROUPS, invalidate_cache, setting, source
from app.core.security import encrypt_secret
from app.db.models import AppSetting, ChannelBriefRow, Goal, MusicTrack, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/me")
async def me(user: AuthUser = Depends(current_user)):
    return {"user_id": str(user.user_id), "is_admin": user.is_admin}


def _preview(key: str) -> str | None:
    value = setting(key)
    if not value:
        return None
    return f"••••{value[-4:]}" if BY_KEY[key].secret and len(value) > 4 else ("••••" if BY_KEY[key].secret else value)


def _settings_view() -> list[dict]:
    return [{
        "group": g, "title": title,
        "fields": [{"key": f.key, "label": f.label, "secret": f.secret, "placeholder": f.placeholder,
                    "options": list(f.options),
                    "source": source(f.key), "preview": _preview(f.key)} for f in FIELDS if f.group == g],
    } for g, title in GROUPS.items()]


@router.get("/settings")
async def get_settings_view(_: AuthUser = Depends(require_admin)):
    return await asyncio.to_thread(_settings_view)


class SettingsUpdate(BaseModel):
    # key -> new value; "" or null removes the portal value (the server's .env value, if any, applies again)
    values: dict[str, str | None] = Field(min_length=1)


@router.put("/settings")
async def update_settings(body: SettingsUpdate, user: AuthUser = Depends(require_admin)):
    unknown = set(body.values) - set(BY_KEY)
    if unknown:
        raise HTTPException(400, f"Unknown settings: {', '.join(sorted(unknown))}")
    async with SessionLocal() as db:
        for key, raw in body.values.items():
            value = (raw or "").strip()
            if not value:
                await db.execute(delete(AppSetting).where(AppSetting.key == key))
                continue
            if len(value) > 4000 or any(c in value for c in "\r\n"):
                raise HTTPException(400, f"{BY_KEY[key].label}: not a valid value")
            if BY_KEY[key].options and value not in BY_KEY[key].options:
                raise HTTPException(400, f"{BY_KEY[key].label}: choose one of {', '.join(BY_KEY[key].options)}")
            if key == "ai_daily_call_limit" and not value.isdigit():
                raise HTTPException(400, "Daily AI call limit: a whole number (blank for no limit)")
            if key == "alert_digest_time" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
                raise HTTPException(400, "Daily summary time: like 09:00")
            if key == "ai_base_url" and not re.fullmatch(r"https?://\S+", value):
                raise HTTPException(400, "Base URL: start with http:// or https://")
            enc = encrypt_secret({"v": value})
            await db.execute(insert(AppSetting).values(key=key, encrypted_value=enc, updated_by=user.user_id)
                             .on_conflict_do_update(index_elements=["key"],
                                                    set_={"encrypted_value": enc, "updated_by": user.user_id,
                                                          "updated_at": func.now()}))
        await db.commit()
    invalidate_cache()
    return await asyncio.to_thread(_settings_view)


# ---------- connection tests ----------

async def _test_ai() -> str:
    from app.core.ai_providers import current_ai
    from app.core.llm import list_models

    cfg = await asyncio.to_thread(current_ai)
    try:
        models = await list_models()
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status in (401, 403) or (status == 400 and "key" in str(exc).lower()):
            raise ValueError(f"{cfg.provider.name} rejected this API key. Copy it again from the provider's site") from None
        raise ValueError(f"Couldn't reach {cfg.provider.name}: {exc}") from None
    if models and cfg.model not in models and cfg.provider.id not in ("openrouter",):
        return (f"{cfg.provider.name} key works, but it doesn't list the model {cfg.model!r}. "
                "Pick one from the model list")
    return f"{cfg.provider.name} works. The agents will use {cfg.model}"


async def _test_storage() -> str:
    from app.pipeline import storage

    if storage.backend() == "local":
        import os
        import tempfile

        def probe():
            with tempfile.NamedTemporaryFile(delete=False) as f:
                f.write(b"ok")
            try:
                storage.upload_file(f.name, "_check/probe.txt", "text/plain")
                storage.delete_object("_check/probe.txt")
            finally:
                os.remove(f.name)
        await asyncio.to_thread(probe)
        if not storage.publicly_reachable():
            return ("Saving media on this server works. To publish, the server must be on the internet "
                    "(set PUBLIC_BASE_URL to its https address), or add Cloudflare R2 / S3 keys here")
        return "Media is saved on this server and served from " + get_settings().public_base_url
    bucket = setting("s3_bucket")
    if not bucket:
        raise ValueError("No bucket name saved")
    from app.pipeline.storage import _s3

    await asyncio.to_thread(lambda: _s3().head_bucket(Bucket=bucket))
    return f"Bucket {bucket} is reachable with these keys"


async def _http_ok(url: str, **kw) -> httpx.Response:
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.get(url, **kw)
    if r.status_code in (401, 403):
        raise ValueError("The key was rejected")
    r.raise_for_status()
    return r


async def _test_pexels() -> str:
    key = setting("pexels_api_key")
    if not key:
        raise ValueError("No API key saved")
    await _http_ok("https://api.pexels.com/v1/search", params={"query": "space", "per_page": 1},
                   headers={"Authorization": key})
    return "Pexels key works"


async def _test_pixabay() -> str:
    key = setting("pixabay_api_key")
    if not key:
        raise ValueError("No API key saved")
    r = await _http_ok("https://pixabay.com/api/", params={"key": key, "q": "space", "per_page": 3})
    if "hits" not in r.json():
        raise ValueError("Pixabay didn't accept this key")
    return "Pixabay key works"


async def _test_voice() -> str:
    from app.pipeline.tts import voice_plan

    provider, voice = await asyncio.to_thread(voice_plan, "hi")
    if provider == "elevenlabs":
        key = setting("elevenlabs_api_key")
        if not key:
            raise ValueError("Add your ElevenLabs key")
        await _http_ok("https://api.elevenlabs.io/v1/models", headers={"xi-api-key": key})
        return "ElevenLabs key works" + ("" if setting("elevenlabs_default_voice_id") else "; add a voice ID too")
    if provider == "openai":
        if not setting("openai_api_key"):
            raise ValueError("OpenAI voices use your OpenAI key: add it under AI model")
        await _http_ok("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {setting('openai_api_key')}"})
        return f"OpenAI voice works (voice: {voice})"
    if provider == "piper":
        from app.pipeline.tts import piper_model_path

        path = piper_model_path(voice)
        if not await asyncio.to_thread(lambda: __import__("os").path.exists(path)):
            raise ValueError(f"Piper voice file not found on the server: {path}")
        return f"Piper voice {voice} is installed (free, offline)"
    import edge_tts

    try:
        voices = await edge_tts.list_voices()
    except Exception as exc:
        raise ValueError(f"Couldn't reach the free Edge voice service from this server ({exc}). "
                         "Choose Piper (offline) or ElevenLabs instead") from None
    if not any(v["ShortName"] == voice for v in voices):
        raise ValueError(f"Edge has no voice called {voice!r}")
    return f"Free Edge voice works (Hindi posts: {voice})"


async def _test_meta() -> str:
    app_id, secret = setting("meta_app_id"), setting("meta_app_secret")
    if not (app_id and secret):
        raise ValueError("Save both the App ID and the App secret")
    from app.connectors.meta_oauth import graph_url

    r = await _http_ok(graph_url("oauth/access_token"), params={
        "client_id": app_id, "client_secret": secret, "grant_type": "client_credentials"})
    if "access_token" not in r.json():
        raise ValueError("Meta didn't accept this App ID and secret")
    return "Meta app ID and secret work. Next: connect your Facebook Page on the Accounts page"


async def _test_google() -> str:
    client_id = setting("google_client_id") or ""
    if not (client_id and setting("google_client_secret")):
        raise ValueError("Save both the client ID and the client secret")
    if not re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", client_id):
        raise ValueError("The client ID should end in .apps.googleusercontent.com")
    return "Saved. Google checks the secret when you connect a YouTube channel"


async def _test_alerts() -> str:
    from app.core import notify

    await notify.send("✅ Social Studio alerts are working. You'll get failures, things waiting for you and a "
                      "daily summary here.", raise_errors=True)
    return "Test message sent. Check Telegram"


TESTS = {"alerts": _test_alerts, "ai": _test_ai, "voice": _test_voice, "storage": _test_storage, "pexels": _test_pexels,
         "pixabay": _test_pixabay, "meta": _test_meta, "google": _test_google}


@router.post("/settings/test/{group}")
async def test_group(group: str, _: AuthUser = Depends(require_admin)):
    if group not in TESTS:
        raise HTTPException(404, "unknown service")
    try:
        return {"ok": True, "message": await TESTS[group]()}
    except Exception as exc:  # report, don't raise: the page shows the reason next to the service
        message = str(exc) or type(exc).__name__
        return {"ok": False, "message": message[:300]}


@router.get("/settings/ai/providers")
async def ai_providers(_: AuthUser = Depends(require_admin)):
    from app.core.ai_providers import PROVIDERS

    return [{"id": p.id, "name": p.name, "key_field": p.key_field, "default_model": p.default_model,
             "needs_base_url": p.id in ("ollama", "custom"), "free": p.free, "keys_url": p.keys_url}
            for p in PROVIDERS.values()]


@router.get("/settings/ai/models")
async def ai_models(provider: str | None = None, _: AuthUser = Depends(require_admin)):
    """Models this provider offers the saved key; an empty list with a message when it can't say."""
    from app.core.ai_providers import AINotConfigured
    from app.core.llm import list_models

    try:
        return {"models": await list_models(provider), "message": None}
    except AINotConfigured as exc:
        return {"models": [], "message": str(exc)}
    except Exception as exc:  # unreachable server, bad key: the page shows why and allows typing a model
        return {"models": [], "message": (str(exc) or type(exc).__name__)[:300]}


# ---------- setup checklist ----------

@router.get("/setup")
async def setup_checklist(p: Principal = Depends(current_principal)):
    from app.core.ai_providers import ai_ready

    vals = await asyncio.to_thread(lambda: {k: setting(k) for k in BY_KEY})
    ai_ok = await asyncio.to_thread(ai_ready)
    from app.pipeline import storage

    storage_ok = bool(vals["s3_bucket"] and vals["aws_access_key_id"] and vals["aws_secret_access_key"]) or (
        await asyncio.to_thread(storage.backend) == "local" and storage.publicly_reachable())
    async with SessionLocal() as db:
        fb_pages = (await db.execute(select(func.count()).select_from(SocialAccount).where(
            SocialAccount.workspace_id == p.workspace_id, SocialAccount.platform == "facebook",
            SocialAccount.status == "active"))).scalar_one()
        briefs = (await db.execute(select(func.count()).select_from(ChannelBriefRow).where(
            ChannelBriefRow.workspace_id == p.workspace_id, ChannelBriefRow.deleted_at.is_(None)))).scalar_one()
        tracks = (await db.execute(select(func.count()).select_from(MusicTrack))).scalar_one()
        goals = (await db.execute(select(func.count()).select_from(Goal).where(
            Goal.workspace_id == p.workspace_id))).scalar_one()
    base = get_settings().public_base_url.rstrip("/")
    steps = [
        ("ai", "Choose an AI model and add its key", ai_ok, False, "/ai"),
        ("storage", "Media storage: this server (when it's on the internet) or S3 / R2", storage_ok, False,
         "/setup#storage"),
        ("pexels", "Add a free Pexels or Pixabay key for stock photos and video",
         bool(vals["pexels_api_key"] or vals["pixabay_api_key"]), False, "/ai#visuals"),
        ("meta_app", "Add your Meta app ID and secret", bool(vals["meta_app_id"] and vals["meta_app_secret"]), False,
         "/setup#meta"),
        ("facebook", "Connect your Facebook Page", fb_pages > 0, False, "/accounts"),
        ("brief", "Create a channel brief", briefs > 0, False, "/briefs"),
        ("music", "Add licensed background music (needed for videos)", tracks > 0, True, "/music"),
        ("voice", "Choose a voice for videos (free voices work without a key)", True, True, "/ai#voice"),
        ("goal", "Set a views goal", goals > 0, True, "/analytics"),
    ]
    return {
        "steps": [{"id": i, "title": t, "done": d, "optional": o, "href": h} for i, t, d, o, h in steps],
        "redirect_urls": {"meta": f"{base}/api/accounts/meta/callback",
                          "google": f"{base}/api/accounts/youtube/callback"},
        "is_admin": p.is_admin,
        "storage": {"backend": await asyncio.to_thread(storage.backend), "public": storage.publicly_reachable(),
                    "public_base_url": base},
    }
