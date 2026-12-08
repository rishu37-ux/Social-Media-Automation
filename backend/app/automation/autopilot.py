"""Autopilot: keeps a workspace's content pipeline full and healthy without anyone clicking."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.automation.common import log, logged_since, settings_for
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, Goal, PublishJob, SocialAccount
from app.db.session import SessionLocal

IN_PIPELINE = ("drafting", "rendering", "awaiting_approval", "approved", "publishing")
RUN_COOLDOWN = timedelta(hours=6)  # at most one new run per workspace in this window
MAX_RETRIES_PER_TICK = 5


async def pipeline_counts(db, workspace_id: uuid.UUID, now: datetime) -> dict:
    briefs = select(ChannelBriefRow.id).where(ChannelBriefRow.workspace_id == workspace_id)
    items = (await db.execute(select(func.count()).select_from(ContentItem).join(AgentRun)
                              .where(AgentRun.brief_id.in_(briefs), ContentItem.status.in_(IN_PIPELINE)))).scalar_one()
    planning = (await db.execute(select(func.count()).select_from(AgentRun)
                                 .where(AgentRun.brief_id.in_(briefs), AgentRun.status == "planning"))).scalar_one()
    upcoming = (await db.execute(select(func.count()).select_from(PublishJob).join(SocialAccount)
                                 .where(SocialAccount.workspace_id == workspace_id,
                                        PublishJob.status.in_(("queued", "scheduled")),
                                        PublishJob.scheduled_for > now))).scalar_one()
    return {"in_progress": items, "planning": planning, "upcoming": upcoming}


async def _goal_behind(db, workspace_id: uuid.UUID) -> bool:
    from app.api.routes.goals import _goal_out

    rows = (await db.execute(select(Goal, SocialAccount).join(SocialAccount, SocialAccount.id == Goal.social_account_id)
                             .where(Goal.workspace_id == workspace_id))).all()
    for goal, account in rows:
        if (await _goal_out(db, goal, account))["status"] == "behind":
            return True
    return False


async def _next_brief(db, workspace_id: uuid.UUID) -> ChannelBriefRow | None:
    """The active brief whose last run is oldest (never-run briefs first)."""
    last_run = (select(AgentRun.brief_id, func.max(AgentRun.created_at).label("last"))
                .group_by(AgentRun.brief_id).subquery())
    return (await db.execute(
        select(ChannelBriefRow).outerjoin(last_run, last_run.c.brief_id == ChannelBriefRow.id)
        .where(ChannelBriefRow.workspace_id == workspace_id, ChannelBriefRow.deleted_at.is_(None))
        .order_by(last_run.c.last.asc().nulls_first(), ChannelBriefRow.id).limit(1)
    )).scalar_one_or_none()


async def tick(workspace_id: uuid.UUID, start_run=None) -> list[str]:
    """One Autopilot pass. Returns short notes of what it did (also logged as agent events)."""
    if start_run is None:
        from app.workers.tasks import start_run as task

        def start_run(run_id: str):
            task.delay(run_id)
    now = datetime.now(UTC)
    done: list[str] = []
    async with SessionLocal() as db:
        st = await settings_for(db, workspace_id)
        counts = await pipeline_counts(db, workspace_id, now)
        behind = await _goal_behind(db, workspace_id)
        target = round(st.min_queue * (1.5 if behind else 1))
        queued = counts["in_progress"] + counts["upcoming"]
        new_run = None
        from app.core import usage

        over_budget = await usage.near_budget()
        if over_budget and counts["planning"] == 0 and queued < target:
            if not await logged_since(db, workspace_id, "budget", now - timedelta(hours=20)):
                u = await usage.today()
                done.append(("budget", f"Held back new runs: {u['calls']} of today's {u['limit']} AI calls are used. "
                             "Raise the daily limit on the AI page, or it resets at midnight UTC.",
                             {"key": u["day"], **u}))
        elif counts["planning"] == 0 and queued < target:
            briefs = select(ChannelBriefRow.id).where(ChannelBriefRow.workspace_id == workspace_id)
            last = (await db.execute(select(func.max(AgentRun.created_at)).where(AgentRun.brief_id.in_(briefs)))).scalar()
            if last is None or now - last >= RUN_COOLDOWN:
                brief = await _next_brief(db, workspace_id)
                if brief is None:
                    if not await logged_since(db, workspace_id, "no_brief", now - timedelta(days=1)):
                        done.append(("no_brief", "Wanted to start new posts but there is no channel brief yet.", {}))
                else:
                    new_run = AgentRun(brief_id=brief.id)
                    db.add(new_run)
                    await db.flush()
                    why = f"{queued} posts in the pipeline, target {target}" + (" (raised: the views goal is behind)" if behind else "")
                    done.append(("started_run", f"Started a run for “{brief.brief.get('niche', 'a brief')}”: {why}.",
                                 {"run_id": str(new_run.id), "brief_id": str(brief.id), "queued": queued, "target": target}))

        if st.retry_failed:
            failed = (await db.execute(
                select(PublishJob).join(SocialAccount)
                .where(SocialAccount.workspace_id == workspace_id, PublishJob.status == "error",
                       PublishJob.request.is_not(None), SocialAccount.status == "active")
                .limit(20))).scalars().all()
            retried = 0
            for job in failed:
                if retried >= MAX_RETRIES_PER_TICK:
                    break
                if (job.error or "").startswith("Blocked by the rules check"):
                    continue  # a content problem: retrying won't help
                if await logged_since(db, workspace_id, "retried", key=str(job.id)):
                    continue  # one automatic retry per post
                job.status, job.error = "queued", None
                job.scheduled_for = now + timedelta(minutes=10)
                retried += 1
                done.append(("retried", f"Retrying a failed {job.platform} post in 10 minutes.",
                             {"key": str(job.id), "platform": job.platform, "item_id": str(job.content_item_id)}))

        for account in (await db.execute(select(SocialAccount).where(
                SocialAccount.workspace_id == workspace_id, SocialAccount.status == "reauth_required"))).scalars():
            if not await logged_since(db, workspace_id, "needs_reconnect", now - timedelta(days=1), key=str(account.id)):
                done.append(("needs_reconnect", f"{account.display_name} ({account.platform}) needs to be reconnected "
                             "on the Accounts page; nothing can be posted there until then.",
                             {"key": str(account.id), "platform": account.platform}))
        st.last_tick_at = now
        await db.commit()

    if new_run is not None:
        start_run(str(new_run.id))
    for kind, message, data in done:
        await log(workspace_id, "autopilot", kind, message, data)
    return [m for _, m, _ in done]


async def enabled_workspaces() -> list[uuid.UUID]:
    from app.db.models import AutopilotSettings

    async with SessionLocal() as db:
        return list((await db.execute(select(AutopilotSettings.workspace_id)
                                      .where(AutopilotSettings.enabled))).scalars())
