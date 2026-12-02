import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Principal, current_principal, require_editor
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, MediaAsset
from app.db.session import SessionLocal
from app.pipeline.storage import presigned_get_url
from app.workers.tasks import resume_item, start_run

router = APIRouter(prefix="/api", tags=["runs"])


@router.post("/briefs/{brief_id}/runs", status_code=202)
async def create_run(brief_id: uuid.UUID, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        brief = await db.get(ChannelBriefRow, brief_id)
        if not brief or brief.workspace_id != p.workspace_id:
            raise HTTPException(404)
        run = AgentRun(brief_id=brief_id)
        db.add(run)
        await db.commit()
    start_run.delay(str(run.id))
    return {"run_id": str(run.id)}


@router.get("/approvals")
async def pending_approvals(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(ContentItem, MediaAsset.s3_key)
            .join(AgentRun).join(ChannelBriefRow)
            .join(MediaAsset, (MediaAsset.content_item_id == ContentItem.id) & (MediaAsset.kind == "video"))
            .where(ChannelBriefRow.workspace_id == p.workspace_id, ContentItem.status == "awaiting_approval")
        )).all()
    return [
        {"id": str(item.id), "idea": item.idea, "script": item.script,
         "preview_url": presigned_get_url(key, expires_s=900)}
        for item, key in rows
    ]


class Decision(BaseModel):
    decision: Literal["approved", "rejected", "revise"]
    notes: str = ""


@router.post("/items/{item_id}/decision", status_code=202)
async def decide(item_id: uuid.UUID, body: Decision, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        item = await db.get(ContentItem, item_id)
        if not item or item.status != "awaiting_approval":
            raise HTTPException(409, "item is not awaiting approval")
        item.status = "deciding"  # guard against double submission
        if body.decision == "approved":
            item.approved_by = p.user_id
        await db.commit()
    resume_item.delay(str(item_id), body.decision, body.notes, str(p.user_id))
    return {"ok": True}
