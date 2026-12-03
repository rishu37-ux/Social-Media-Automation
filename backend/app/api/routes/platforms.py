"""Per-platform funnel: how far each post planned for Facebook / Instagram / YouTube got, and how it did.

Funnel stages are cumulative ("reached at least"), so each count is <= the one before:
  planned    the Strategist planned it for this platform
  created    script and media are ready (it reached review)
  approved   approved (by a person or auto-publish) and handed to the Publisher
  scheduled  the platform (or our scheduler) has it with a time slot
  published  live on the platform
Items still on their way, and the ones that dropped out (rejected, failed), are counted separately.
"""
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, text

from app.api.deps import Principal, current_principal
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, PublishJob, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/platforms", tags=["platforms"])
PlatformName = Literal["facebook", "instagram", "youtube"]
STAGES = [("planned", "Planned"), ("created", "Created"), ("approved", "Approved"),
          ("scheduled", "Scheduled"), ("published", "Published")]
CREATED_STATUSES = {"awaiting_approval", "deciding", "publishing", "done", "rejected"}
APPROVED_STATUSES = {"publishing", "done"}

LATEST_METRICS_SQL = text("""
    SELECT DISTINCT ON (pm.publish_job_id) pm.publish_job_id, pm.metrics
    FROM post_metrics pm WHERE pm.publish_job_id = ANY(:job_ids)
    ORDER BY pm.publish_job_id, pm.time DESC
""")

DAILY_SQL = text("""
    WITH daily AS (
      SELECT pm.publish_job_id, (pm.time AT TIME ZONE 'UTC')::date AS day,
             max((pm.metrics->>'views')::float) AS views
      FROM post_metrics pm
      JOIN publish_jobs pj ON pj.id = pm.publish_job_id
      JOIN social_accounts sa ON sa.id = pj.social_account_id
      WHERE sa.workspace_id = :ws AND pj.platform = :platform AND pm.metrics->>'views' IS NOT NULL
      GROUP BY 1, 2
    ), gained AS (
      SELECT day, views - coalesce(lag(views) OVER (PARTITION BY publish_job_id ORDER BY day), 0) AS gained
      FROM daily
    )
    SELECT day, sum(greatest(gained, 0)) AS views FROM gained WHERE day >= :since GROUP BY day ORDER BY day
""")


def item_stage(status: str, job: PublishJob | None, now: datetime) -> tuple[int, str]:
    """(furthest funnel stage reached as an index into STAGES, where the item is now)."""
    if job is not None:
        live = job.status == "published" or (job.status == "scheduled" and job.scheduled_for and job.scheduled_for <= now)
        if live:
            return 4, "published"
        if job.status in ("scheduled", "queued") or job.remote_post_id:
            return 3, "scheduled"
        if job.status == "error":
            return 2, "failed"
        return 2, "publishing"
    if status in APPROVED_STATUSES:
        return 2, "publishing" if status == "publishing" else "not_sent"  # e.g. platform skipped by the rules check
    if status == "rejected":
        return 1, "rejected"
    if status in CREATED_STATUSES:
        return 1, "review"
    if status == "failed":
        return 0, "failed"
    return 0, "creating"


@router.get("/{platform}")
async def platform_overview(platform: PlatformName, days: int = Query(30, ge=1, le=180),
                            p: Principal = Depends(current_principal)):
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    async with SessionLocal() as db:
        accounts = (await db.execute(select(SocialAccount).where(
            SocialAccount.workspace_id == p.workspace_id, SocialAccount.platform == platform))).scalars().all()
        rows = (await db.execute(
            select(ContentItem, AgentRun.created_at)
            .join(AgentRun, AgentRun.id == ContentItem.run_id)
            .join(ChannelBriefRow, ChannelBriefRow.id == AgentRun.brief_id)
            .where(ChannelBriefRow.workspace_id == p.workspace_id, AgentRun.created_at >= since)
            .order_by(AgentRun.created_at.desc())
        )).all()
        items = [(i, created) for i, created in rows if platform in (i.idea.get("target_platforms") or [])]
        jobs = {j.content_item_id: j for j in (await db.execute(select(PublishJob).where(
            PublishJob.content_item_id.in_([i.id for i, _ in items] or [None]), PublishJob.platform == platform
        ))).scalars()}
        metrics = {r.publish_job_id: r.metrics for r in (await db.execute(
            LATEST_METRICS_SQL, {"job_ids": [j.id for j in jobs.values()]})).all()} if jobs else {}
        daily = (await db.execute(DAILY_SQL, {"ws": p.workspace_id, "platform": platform,
                                             "since": since.date()})).all()

    reached = [0] * len(STAGES)
    now_counts: dict[str, int] = {}
    formats: dict[str, int] = {}
    posts = []
    totals = {"views": 0.0, "likes": 0.0, "comments": 0.0, "shares": 0.0}
    for item, created in items:
        job = jobs.get(item.id)
        stage, state = item_stage(item.status, job, now)
        for s in range(stage + 1):
            reached[s] += 1
        now_counts[state] = now_counts.get(state, 0) + 1
        formats[item.format] = formats.get(item.format, 0) + 1
        m = metrics.get(job.id, {}) if job else {}
        for k in totals:
            totals[k] += float(m.get(k, 0) or 0)
        posts.append({
            "id": str(item.id), "title": (item.script or {}).get("title") or item.idea.get("working_title"),
            "format": item.format, "stage": STAGES[stage][0], "state": state, "planned_at": created.isoformat(),
            "scheduled_for": job.scheduled_for.isoformat() if job and job.scheduled_for else None,
            "permalink": job.permalink if job else None, "error": job.error if job else None,
            "views": float(m.get("views", 0) or 0), "likes": float(m.get("likes", 0) or 0),
        })

    funnel = []
    for i, (key, label) in enumerate(STAGES):
        prev = reached[i - 1] if i else None
        funnel.append({"stage": key, "label": label, "count": reached[i],
                       "rate_from_previous": round(reached[i] / prev, 3) if prev else None})
    return {
        "platform": platform,
        "days": days,
        "accounts": [{"id": str(a.id), "display_name": a.display_name, "status": a.status} for a in accounts],
        "funnel": funnel,
        "now": {  # where items are at the moment
            "creating": now_counts.get("creating", 0), "review": now_counts.get("review", 0),
            "waiting_to_publish": now_counts.get("publishing", 0) + now_counts.get("scheduled", 0),
            "rejected": now_counts.get("rejected", 0),
            "failed": now_counts.get("failed", 0) + now_counts.get("not_sent", 0),
        },
        "totals": {k: int(v) for k, v in totals.items()} | {"published_posts": reached[4]},
        "formats": formats,
        "daily": [{"day": r.day.isoformat(), "views": int(r.views)} for r in daily],
        "top_posts": sorted((x for x in posts if x["views"] > 0), key=lambda x: -x["views"])[:5],
        "posts": posts[:100],
    }
