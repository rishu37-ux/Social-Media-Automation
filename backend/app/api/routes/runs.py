import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Principal, current_principal, require_editor
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, MediaAsset, PublishJob
from app.db.session import SessionLocal
from app.pipeline.storage import presigned_get_url
from app.workers.tasks import resume_item, start_run

router = APIRouter(prefix="/api", tags=["runs"])


@router.get("/briefs")
async def list_briefs(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(ChannelBriefRow).where(ChannelBriefRow.workspace_id == p.workspace_id))
                ).scalars().all()
    return [{"id": str(b.id), "niche": b.brief.get("niche"), "platforms": b.brief.get("platforms", []),
             "auto_publish": b.auto_publish} for b in rows]


@router.get("/runs")
async def list_runs(limit: int = Query(20, ge=1, le=100), p: Principal = Depends(current_principal)):
    """Recent agent runs with every video's pipeline status, for the Runs page."""
    async with SessionLocal() as db:
        runs = (await db.execute(
            select(AgentRun, ChannelBriefRow.brief)
            .join(ChannelBriefRow, ChannelBriefRow.id == AgentRun.brief_id)
            .where(ChannelBriefRow.workspace_id == p.workspace_id)
            .order_by(AgentRun.created_at.desc()).limit(limit)
        )).all()
        run_ids = [r.id for r, _ in runs]
        items = (await db.execute(
            select(ContentItem).where(ContentItem.run_id.in_(run_ids)).order_by(ContentItem.id)
        )).scalars().all() if run_ids else []
        jobs = (await db.execute(
            select(PublishJob).where(PublishJob.content_item_id.in_([i.id for i in items]))
        )).scalars().all() if items else []

    jobs_by_item: dict = {}
    for j in jobs:
        jobs_by_item.setdefault(j.content_item_id, []).append({
            "platform": j.platform, "status": j.status, "permalink": j.permalink,
            "scheduled_for": j.scheduled_for.isoformat() if j.scheduled_for else None, "error": j.error,
        })
    items_by_run: dict = {}
    for i in items:
        items_by_run.setdefault(i.run_id, []).append({
            "id": str(i.id),
            "title": (i.script or {}).get("title") or i.idea.get("working_title"),
            "hook": i.idea.get("hook"),
            "platforms": i.idea.get("target_platforms", []),
            "publish_at": i.idea.get("suggested_publish_at"),
            "status": i.status,
            "publish": jobs_by_item.get(i.id, []),
        })
    return [{
        "id": str(r.id),
        "status": r.status,
        "created_at": r.created_at.isoformat(),
        "niche": brief.get("niche"),
        "strategy_notes": (r.plan or {}).get("strategy_notes"),
        "items": items_by_run.get(r.id, []),
    } for r, brief in runs]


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
