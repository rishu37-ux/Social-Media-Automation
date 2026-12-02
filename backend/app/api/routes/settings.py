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
            enc = encrypt_secret({"v": value})
            await db.execute(insert(AppSetting).values(key=key, encrypted_value=enc, updated_by=user.user_id)
                             .on_conflict_do_update(index_elements=["key"],
                                                    set_={"encrypted_value": enc, "updated_by": user.user_id,
                                                          "updated_at": func.now()}))
        await db.commit()
    invalidate_cache()
    return await asyncio.to_thread(_settings_view)


# ---------- connection tests ----------

async def _test_anthropic() -> str:
    import anthropic
    key = setting("anthropic_api_key")
    if not key:
        raise ValueError("No API key saved")
    await anthropic.AsyncAnthropic(api_key=key, max_retries=0).models.list(limit=1)
    return "Claude API key works"


async def _test_storage() -> str:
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


async def _test_elevenlabs() -> str:
    key = setting("elevenlabs_api_key")
    if not key:
        raise ValueError("No API key saved")
    await _http_ok("https://api.elevenlabs.io/v1/models", headers={"xi-api-key": key})
    return "ElevenLabs key works" + ("" if setting("elevenlabs_default_voice_id") else "; add a voice ID too")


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


TESTS = {"anthropic": _test_anthropic, "storage": _test_storage, "pexels": _test_pexels,
         "elevenlabs": _test_elevenlabs, "meta": _test_meta, "google": _test_google}


@router.post("/settings/test/{group}")
async def test_group(group: str, _: AuthUser = Depends(require_admin)):
    if group not in TESTS:
        raise HTTPException(404, "unknown service")
    try:
        return {"ok": True, "message": await TESTS[group]()}
    except Exception as exc:  # report, don't raise: the page shows the reason next to the service
        message = str(exc) or type(exc).__name__
        return {"ok": False, "message": message[:300]}


# ---------- setup checklist ----------

@router.get("/setup")
async def setup_checklist(p: Principal = Depends(current_principal)):
    vals = await asyncio.to_thread(lambda: {k: setting(k) for k in BY_KEY})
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
        ("claude", "Add your Claude API key", bool(vals["anthropic_api_key"]), False, "/setup#anthropic"),
        ("storage", "Connect media storage (S3 or R2)",
         bool(vals["s3_bucket"] and vals["aws_access_key_id"] and vals["aws_secret_access_key"]), False, "/setup#storage"),
        ("pexels", "Add a Pexels key for stock photos and video", bool(vals["pexels_api_key"]), False, "/setup#pexels"),
        ("meta_app", "Add your Meta app ID and secret", bool(vals["meta_app_id"] and vals["meta_app_secret"]), False,
         "/setup#meta"),
        ("facebook", "Connect your Facebook Page", fb_pages > 0, False, "/accounts"),
        ("brief", "Create a channel brief", briefs > 0, False, "/briefs"),
        ("music", "Add licensed background music (needed for videos)", tracks > 0, True, "/music"),
        ("voice", "Add an ElevenLabs key for voiceovers (needed for videos)", bool(vals["elevenlabs_api_key"]), True,
         "/setup#elevenlabs"),
        ("goal", "Set a views goal", goals > 0, True, "/analytics"),
    ]
    return {
        "steps": [{"id": i, "title": t, "done": d, "optional": o, "href": h} for i, t, d, o, h in steps],
        "redirect_urls": {"meta": f"{base}/api/accounts/meta/callback",
                          "google": f"{base}/api/accounts/youtube/callback"},
        "is_admin": p.is_admin,
    }
