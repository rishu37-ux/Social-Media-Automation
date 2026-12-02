"""Connect social accounts via OAuth. Tokens are encrypted before storage."""
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import Principal, current_principal, redis, require_editor
from app.connectors import meta_oauth, youtube
from app.core.config import get_settings
from app.core.security import encrypt_secret
from app.db.models import SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/accounts", tags=["accounts"])
STATE_TTL_S = 600


async def _new_state(p: Principal, extra: dict | None = None) -> str:
    state = secrets.token_urlsafe(32)
    await redis.setex(f"oauth:{state}", STATE_TTL_S,
                      json.dumps({"workspace_id": str(p.workspace_id), **(extra or {})}))
    return state


async def _consume_state(state: str) -> dict:
    raw = await redis.getdel(f"oauth:{state}")
    if not raw:
        raise HTTPException(400, "invalid or expired OAuth state")
    return json.loads(raw)


async def _save_accounts(workspace_id: str, accounts: list[dict]) -> None:
    async with SessionLocal() as db:
        for a in accounts:
            stmt = insert(SocialAccount).values(
                workspace_id=workspace_id, platform=a["platform"], external_id=a["external_id"],
                display_name=a["display_name"], encrypted_token=encrypt_secret(a["token"]), status="active",
            ).on_conflict_do_update(
                index_elements=["workspace_id", "platform", "external_id"],
                set_={"encrypted_token": encrypt_secret(a["token"]), "display_name": a["display_name"],
                      "status": "active"},
            )
            await db.execute(stmt)
        await db.commit()


@router.get("")
async def list_accounts(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(SocialAccount).where(SocialAccount.workspace_id == p.workspace_id)
                                 .order_by(SocialAccount.platform, SocialAccount.display_name))).scalars().all()
    return [{"id": str(a.id), "platform": a.platform, "display_name": a.display_name, "status": a.status}
            for a in rows]


@router.get("/meta/connect")
async def meta_connect(p: Principal = Depends(current_principal)):
    require_editor(p)
    return {"url": meta_oauth.authorize_url(await _new_state(p))}


@router.get("/meta/callback")
async def meta_callback(code: str, state: str):
    ctx = await _consume_state(state)
    await _save_accounts(ctx["workspace_id"], await meta_oauth.exchange_code(code))
    return RedirectResponse(f"{get_settings().frontend_url}/accounts?connected=meta")


@router.get("/youtube/connect")
async def youtube_connect(p: Principal = Depends(current_principal)):
    require_editor(p)
    state = secrets.token_urlsafe(32)
    url, verifier = youtube.authorize_url(state)
    await redis.setex(f"oauth:{state}", STATE_TTL_S,
                      json.dumps({"workspace_id": str(p.workspace_id), "code_verifier": verifier}))
    return {"url": url}


@router.get("/youtube/callback")
async def youtube_callback(code: str, state: str):
    ctx = await _consume_state(state)
    account = youtube.exchange_code(code, state, ctx.get("code_verifier"))
    if not account["token"].get("refresh_token"):
        raise HTTPException(400, "Google returned no refresh token; revoke access and reconnect")
    await _save_accounts(ctx["workspace_id"], [account])
    return RedirectResponse(f"{get_settings().frontend_url}/accounts?connected=youtube")
