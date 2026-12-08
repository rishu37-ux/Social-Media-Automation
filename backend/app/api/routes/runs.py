import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Principal, current_principal, require_editor
from app.db import repo
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, MediaAsset, PostEvent, PublishJob
from app.db.session import SessionLocal
from app.pipeline.storage import presigned_get_url
from app.workers.tasks import resume_item, start_run

router = APIRouter(prefix="/api", tags=["runs"])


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
            "format": i.format,
            "compliance": i.compliance,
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
        if not brief or brief.workspace_id != p.workspace_id or brief.deleted_at is not None:
            raise HTTPException(404, "brief not found")
        run = AgentRun(brief_id=brief_id)
        db.add(run)
        await db.commit()
    start_run.delay(str(run.id))
    return {"run_id": str(run.id)}


@router.get("/approvals")
async def pending_approvals(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(ContentItem, MediaAsset.s3_key, MediaAsset.kind)
            .join(AgentRun).join(ChannelBriefRow)
            # outer join: text posts have no media
            .outerjoin(MediaAsset, (MediaAsset.content_item_id == ContentItem.id)
                       & MediaAsset.kind.in_(("video", "image", "carousel")))
            .where(ChannelBriefRow.workspace_id == p.workspace_id, ContentItem.status == "awaiting_approval")
        )).all()
        slides: dict = {}
        carousel_ids = [item.id for item, _, kind in rows if kind == "carousel"]
        if carousel_ids:
            for cid, skey in (await db.execute(select(MediaAsset.content_item_id, MediaAsset.s3_key).where(
                    MediaAsset.content_item_id.in_(carousel_ids), MediaAsset.kind == "slide"))).all():
                slides.setdefault(cid, []).append(skey)

    def slide_no(key: str) -> int:
        digits = "".join(c for c in key.rsplit("-", 1)[-1] if c.isdigit())
        return int(digits or 0)

    return [
        {"id": str(item.id), "format": item.format, "idea": item.idea, "script": item.script,
         "compliance": item.compliance,
         "media_type": kind or "none",
         "preview_url": presigned_get_url(key, expires_s=900) if key else None,
         "preview_urls": [presigned_get_url(k, expires_s=900)
                          for k in [key, *sorted(slides.get(item.id, []), key=slide_no)]] if kind == "carousel" else []}
        for item, key, kind in rows
    ]


@router.get("/items/{item_id}/activity")
async def item_activity(item_id: uuid.UUID, p: Principal = Depends(current_principal)):
    """The post's activity log, oldest first."""
    async with SessionLocal() as db:
        owner = (await db.execute(
            select(ChannelBriefRow.workspace_id).join(AgentRun, AgentRun.brief_id == ChannelBriefRow.id)
            .join(ContentItem, ContentItem.run_id == AgentRun.id).where(ContentItem.id == item_id)
        )).scalar()
        if owner != p.workspace_id:
            raise HTTPException(404, "post not found")
        events = (await db.execute(select(PostEvent).where(PostEvent.content_item_id == item_id)
                                   .order_by(PostEvent.created_at, PostEvent.id))).scalars().all()
    return [{"id": str(e.id), "at": e.created_at.isoformat(), "actor": e.actor, "kind": e.kind,
             "message": e.message, "data": e.data or {}} for e in events]


class Decision(BaseModel):
    decision: Literal["approved", "rejected", "revise"]
    notes: str = ""
    # Words for the page brain to remember. The dashboard sends only what the person typed (not the
    # rules-check problems it adds to `notes`); API clients that leave it out have `notes` remembered.
    lesson: str | None = None


@router.post("/items/{item_id}/decision", status_code=202)
async def decide(item_id: uuid.UUID, body: Decision, p: Principal = Depends(current_principal)):
    require_editor(p)
    await _decide(item_id, body, p)
    return {"ok": True}


async def _decide(item_id: uuid.UUID, body: Decision, p: Principal) -> None:
    async with SessionLocal() as db:
        item = await db.get(ContentItem, item_id)
        if item is not None:
            run = await db.get(AgentRun, item.run_id)
            brief = await db.get(ChannelBriefRow, run.brief_id) if run else None
            if brief is None or brief.workspace_id != p.workspace_id:
                item = None
        if not item or item.status != "awaiting_approval":
            raise HTTPException(409, "item is not awaiting approval")
        blocking = [i for i in (item.compliance or {}).get("issues", []) if i.get("severity") == "block"]
        if body.decision == "approved" and blocking:
            raise HTTPException(409, "Can't approve: the rules check found problems that would hurt monetization. "
                                     "Request changes or reject. " + " ".join(i["message"] for i in blocking))
        item.status = "deciding"  # guard against double submission
        if body.decision == "approved":
            item.approved_by = p.user_id
        await db.commit()
    await repo.log_event(item_id, "reviewer", "decision",
                         {"approved": "Approved.", "revise": "Asked for changes.", "rejected": "Rejected."}[body.decision]
                         + (f" Notes: {body.notes}" if body.notes else ""),
                         {"decision": body.decision, "notes": body.notes}, user_id=p.user_id)
    await _learn_from_decision(item_id, body.decision, body.notes if body.lesson is None else body.lesson)
    resume_item.delay(str(item_id), body.decision, body.notes, str(p.user_id))


class BulkDecision(BaseModel):
    item_ids: list[uuid.UUID]
    decision: Literal["approved", "rejected"]
    notes: str = ""


@router.post("/approvals/bulk", status_code=202)
async def decide_many(body: BulkDecision, p: Principal = Depends(current_principal)):
    """Approve or reject several posts at once. Each is decided on its own; ones that can't be (blocked by the
    rules check, already decided) are reported back and left as they are."""
    require_editor(p)
    if not body.item_ids or len(body.item_ids) > 100:
        raise HTTPException(422, "Pick between 1 and 100 posts")
    done, skipped = [], []
    for item_id in dict.fromkeys(body.item_ids):
        try:
            await _decide(item_id, Decision(decision=body.decision, notes=body.notes, lesson=body.notes), p)
            done.append(str(item_id))
        except HTTPException as exc:
            skipped.append({"item_id": str(item_id), "reason": str(exc.detail)})
    return {"done": done, "skipped": skipped}


async def _learn_from_decision(item_id: uuid.UUID, decision: str, notes: str) -> None:
    """Earned autopilot and the page brain (agents/brain.py) learn from every decision."""
    from app.agents.brain import AUTOPILOT_UNLOCK
    from app.automation.common import log

    r = await repo.record_decision(item_id, decision, notes)
    if r["lesson"]:
        await log(r["workspace_id"], "brain", "learned", f"“{r['niche']}” learned: {r['lesson']}",
                  {"brief_id": str(r["brief_id"]), "item_id": str(item_id)})
    if r["paused"]:
        await log(r["workspace_id"], "autopilot", "paused",
                  f"Publishing without review is paused for “{r['niche']}”: you asked for changes or rejected a post. "
                  f"It resumes after {AUTOPILOT_UNLOCK} approvals in a row.", {"brief_id": str(r["brief_id"])})
    elif r["unlocked_now"]:
        await log(r["workspace_id"], "autopilot", "unlocked",
                  f"“{r['niche']}” earned autopilot: {AUTOPILOT_UNLOCK} approvals in a row. Its posts now publish "
                  "without waiting for review.", {"brief_id": str(r["brief_id"])})
