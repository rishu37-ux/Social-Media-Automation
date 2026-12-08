"""Agents & workflow page, Autopilot settings and the Share kit."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import func, select

from app.api.deps import Principal, current_principal, require_editor
from app.automation.common import settings_for
from app.db.models import (
    AgentEvent,
    AgentRun,
    ChannelBriefRow,
    ContentItem,
    CrossPost,
    PostEvent,
    PublishJob,
    ShareDraft,
    ShareTarget,
    SocialAccount,
)
from app.db.session import SessionLocal

router = APIRouter(prefix="/api", tags=["automation"])


def _settings_out(st) -> dict:
    return {"enabled": st.enabled, "min_queue": st.min_queue, "retry_failed": st.retry_failed,
            "cross_post": st.cross_post, "insights": st.insights,
            "last_tick_at": st.last_tick_at.isoformat() if st.last_tick_at else None}


@router.get("/autopilot")
async def get_autopilot(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        st = await settings_for(db, p.workspace_id)
        await db.commit()
        return _settings_out(st)


class AutopilotIn(BaseModel):
    enabled: bool | None = None
    min_queue: int | None = Field(default=None, ge=1, le=60)
    retry_failed: bool | None = None
    cross_post: bool | None = None


@router.put("/autopilot")
async def update_autopilot(body: AutopilotIn, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        st = await settings_for(db, p.workspace_id)
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(st, k, v)
        await db.commit()
        return _settings_out(st)


@router.post("/autopilot/run-now", status_code=202)
async def run_now(p: Principal = Depends(current_principal)):
    require_editor(p)
    from app.workers.tasks import automation_now

    automation_now.delay(str(p.workspace_id))
    return {"ok": True}


@router.get("/agents/overview")
async def agents_overview(p: Principal = Depends(current_principal)):
    """Live numbers for each agent on the workflow diagram, plus a merged activity feed."""
    ws, now = p.workspace_id, datetime.now(UTC)
    week = now - timedelta(days=7)
    async with SessionLocal() as db:
        st = await settings_for(db, ws)
        await db.commit()
        briefs = select(ChannelBriefRow.id).where(ChannelBriefRow.workspace_id == ws)
        items = dict((await db.execute(
            select(ContentItem.status, func.count()).join(AgentRun).where(AgentRun.brief_id.in_(briefs))
            .group_by(ContentItem.status))).all())
        flagged = (await db.execute(
            select(func.count()).select_from(ContentItem).join(AgentRun)
            .where(AgentRun.brief_id.in_(briefs), ContentItem.status == "awaiting_approval",
                   ContentItem.compliance["ok"].astext == "false"))).scalar_one()
        planning = (await db.execute(select(func.count()).select_from(AgentRun)
                                     .where(AgentRun.brief_id.in_(briefs), AgentRun.status == "planning"))).scalar_one()
        jobs = dict((await db.execute(
            select(PublishJob.status, func.count()).join(SocialAccount)
            .where(SocialAccount.workspace_id == ws).group_by(PublishJob.status))).all())
        published_week = dict((await db.execute(
            select(PublishJob.platform, func.count()).join(SocialAccount)
            .where(SocialAccount.workspace_id == ws, PublishJob.status == "published",
                   PublishJob.scheduled_for >= week).group_by(PublishJob.platform))).all())
        cross_week = (await db.execute(select(func.count()).select_from(CrossPost).join(SocialAccount)
                                       .where(SocialAccount.workspace_id == ws, CrossPost.created_at >= week))).scalar_one()
        targets = select(ShareTarget.id).where(ShareTarget.workspace_id == ws)
        shares = dict((await db.execute(
            select(ShareDraft.shared_at.is_not(None), func.count()).where(ShareDraft.target_id.in_(targets))
            .group_by(ShareDraft.shared_at.is_not(None)))).all())
        from app.db.models import ClipJob

        clip_running = (await db.execute(select(func.count()).select_from(ClipJob).where(
            ClipJob.workspace_id == ws, ClipJob.status.notin_(("done", "failed"))))).scalar_one()
        clip_jobs_week = (await db.execute(select(ClipJob.clips).where(
            ClipJob.workspace_id == ws, ClipJob.created_at >= week, ClipJob.status == "done"))).scalars().all()
        agent_events = (await db.execute(select(AgentEvent).where(AgentEvent.workspace_id == ws)
                                         .order_by(AgentEvent.created_at.desc()).limit(25))).scalars().all()
        post_events = (await db.execute(
            select(PostEvent, ContentItem.idea["working_title"].astext).join(ContentItem)
            .join(AgentRun).where(AgentRun.brief_id.in_(briefs))
            .order_by(PostEvent.created_at.desc()).limit(25))).all()

    feed = [{"at": e.created_at.isoformat(), "agent": e.agent, "kind": e.kind, "message": e.message,
             "item_id": (e.data or {}).get("item_id")} for e in agent_events]
    feed += [{"at": e.created_at.isoformat(), "agent": e.actor, "kind": e.kind, "message": e.message,
              "item_id": str(e.content_item_id), "post": title} for e, title in post_events]
    feed.sort(key=lambda x: x["at"], reverse=True)
    return {
        "agents": {
            "clipper": {"running": clip_running,
                        "clips_7d": sum(len((c or {}).get("items", [])) for c in clip_jobs_week)},
            "autopilot": {"enabled": st.enabled, "last_run_at": st.last_tick_at.isoformat() if st.last_tick_at else None},
            "strategist": {"planning": planning},
            "creator": {"writing": items.get("drafting", 0)},
            "rules": {"flagged": flagged},
            "renderer": {"rendering": items.get("rendering", 0)},
            "reviewer": {"waiting": items.get("awaiting_approval", 0)},
            "publisher": {"queued": jobs.get("queued", 0) + jobs.get("pending", 0) + jobs.get("publishing", 0),
                          "scheduled": jobs.get("scheduled", 0), "failed": jobs.get("error", 0)},
            "platforms": {"published_7d": published_week},
            "analyst": {"insights": st.insights},
            "distributor": {"cross_posts_7d": cross_week, "share_drafts_open": shares.get(False, 0),
                            "shared": shares.get(True, 0), "cross_post_on": st.cross_post},
        },
        "feed": feed[:40],
    }


# ---------- Share kit ----------

class TargetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    kind: str = Field(default="group", pattern="^(group|page|other)$")
    notes: str | None = Field(default=None, max_length=1000)


def _target_out(t: ShareTarget) -> dict:
    return {"id": str(t.id), "name": t.name, "url": t.url, "kind": t.kind, "notes": t.notes}


@router.get("/share-targets")
async def list_targets(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(ShareTarget).where(ShareTarget.workspace_id == p.workspace_id)
                                 .order_by(ShareTarget.created_at))).scalars().all()
    return [_target_out(t) for t in rows]


@router.post("/share-targets", status_code=201)
async def add_target(body: TargetIn, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        t = ShareTarget(workspace_id=p.workspace_id, name=body.name.strip(), url=str(body.url), kind=body.kind,
                        notes=(body.notes or "").strip() or None)
        db.add(t)
        await db.commit()
        return _target_out(t)


@router.delete("/share-targets/{target_id}", status_code=204)
async def delete_target(target_id: uuid.UUID, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        t = await db.get(ShareTarget, target_id)
        if not t or t.workspace_id != p.workspace_id:
            raise HTTPException(404, "not found")
        await db.delete(t)
        await db.commit()


async def _job_in_workspace(db, job_id: uuid.UUID, ws: uuid.UUID):
    row = (await db.execute(select(PublishJob, ContentItem).join(SocialAccount)
                            .join(ContentItem, ContentItem.id == PublishJob.content_item_id)
                            .where(PublishJob.id == job_id, SocialAccount.workspace_id == ws))).first()
    if not row:
        raise HTTPException(404, "post not found")
    return row


@router.get("/share-kit")
async def share_kit(days: int = 14, p: Principal = Depends(current_principal)):
    """Recently published posts with a link, and the intro written for each share target."""
    since = datetime.now(UTC) - timedelta(days=min(max(days, 1), 60))
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(PublishJob, ContentItem).join(SocialAccount).join(ContentItem, ContentItem.id == PublishJob.content_item_id)
            .where(SocialAccount.workspace_id == p.workspace_id, PublishJob.status == "published",
                   PublishJob.permalink.is_not(None), PublishJob.scheduled_for >= since)
            .order_by(PublishJob.scheduled_for.desc()).limit(30))).all()
        drafts = (await db.execute(select(ShareDraft).where(
            ShareDraft.publish_job_id.in_([j.id for j, _ in rows])))).scalars().all() if rows else []
    by_job: dict = {}
    for d in drafts:
        by_job.setdefault(d.publish_job_id, []).append(
            {"id": str(d.id), "target_id": str(d.target_id), "text": d.text,
             "shared_at": d.shared_at.isoformat() if d.shared_at else None})
    return [{"job_id": str(j.id), "platform": j.platform, "permalink": j.permalink, "format": item.format,
             "title": (item.script or {}).get("title") or item.idea.get("working_title"),
             "published_at": j.scheduled_for.isoformat() if j.scheduled_for else None,
             "drafts": by_job.get(j.id, [])} for j, item in rows]


@router.post("/share-kit/{job_id}/drafts")
async def write_drafts(job_id: uuid.UUID, p: Principal = Depends(current_principal)):
    """The AI writes an intro for each share target that doesn't have one for this post yet."""
    require_editor(p)
    from app.automation.distributor import write_share_texts

    async with SessionLocal() as db:
        job, item = await _job_in_workspace(db, job_id, p.workspace_id)
        targets = (await db.execute(select(ShareTarget).where(ShareTarget.workspace_id == p.workspace_id)
                                    .order_by(ShareTarget.created_at))).scalars().all()
        have = set((await db.execute(select(ShareDraft.target_id).where(ShareDraft.publish_job_id == job_id))).scalars())
    todo = [t for t in targets if t.id not in have]
    if not targets:
        raise HTTPException(400, "Add the groups or places you share to first")
    if todo:
        script = item.script or {}
        post = {"title": script.get("title") or item.idea.get("working_title"), "platform": job.platform,
                "caption": script.get("caption") or script.get("description"), "hook": item.idea.get("hook")}
        try:
            texts = await write_share_texts(post, [{"name": t.name, "kind": t.kind, "notes": t.notes} for t in todo])
        except Exception as exc:
            raise HTTPException(502, f"The AI couldn't write the intros: {exc}"[:300]) from exc
        async with SessionLocal() as db:
            for i, text in texts.items():
                db.add(ShareDraft(publish_job_id=job_id, target_id=todo[i].id, text=text))
            await db.commit()
    return {"written": len(todo)}


class DraftEdit(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


async def _draft(db, draft_id: uuid.UUID, ws: uuid.UUID) -> ShareDraft:
    d = (await db.execute(select(ShareDraft).join(ShareTarget).where(
        ShareDraft.id == draft_id, ShareTarget.workspace_id == ws))).scalar_one_or_none()
    if d is None:
        raise HTTPException(404, "not found")
    return d


@router.put("/share-kit/drafts/{draft_id}")
async def edit_draft(draft_id: uuid.UUID, body: DraftEdit, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        d = await _draft(db, draft_id, p.workspace_id)
        d.text = body.text.strip()
        await db.commit()
    return {"ok": True}


@router.post("/share-kit/drafts/{draft_id}/shared")
async def mark_shared(draft_id: uuid.UUID, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        d = await _draft(db, draft_id, p.workspace_id)
        d.shared_at, d.shared_by = datetime.now(UTC), p.user_id
        await db.commit()
    return {"ok": True}


# ---------- Platform playbook ----------

@router.get("/playbook")
async def get_playbook(timezone: str = "Asia/Kolkata", p: Principal = Depends(current_principal)):
    """Research-based peak hours and content guidance per platform, plus your own measured best hours."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    from app.agents import playbook

    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(400, "unknown timezone") from None
    async with SessionLocal() as db:
        st = await settings_for(db, p.workspace_id)
        await db.commit()
    return playbook.payload(timezone, st.insights)
