"""Celery tasks that drive the LangGraph runs.

Each item graph's thread_id is the ContentItem id, so a run can be resumed
from any worker after an approval or a crash.
"""
import asyncio
import logging
import uuid
from datetime import UTC, datetime

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from sqlalchemy import select

from app.agents.brain import prompt_lessons
from app.agents.graph import CHECKPOINT_SERDE, build_item_graph, build_strategy_graph
from app.agents.schemas import ChannelBrief, PostFormat
from app.connectors.base import PublishRequest, get_connector
from app.core.config import get_settings
from app.db import repo
from app.db.models import AgentRun, ChannelBriefRow, ContentItem, PostMetric, PublishJob, SocialAccount
from app.db.session import SessionLocal
from app.workers.celery_app import celery

log = logging.getLogger(__name__)


async def _with_graph(builder, fn):
    async with AsyncPostgresSaver.from_conn_string(get_settings().checkpoint_db_url, serde=CHECKPOINT_SERDE) as saver:
        graph = builder().compile(checkpointer=saver)
        return await fn(graph)


# ---------- Strategy ----------

@celery.task(bind=True, max_retries=3, default_retry_delay=60)
def start_run(self, run_id: str):
    asyncio.run(_start_run(run_id))


async def _start_run(run_id: str):
    async with SessionLocal() as db:
        run = await db.get(AgentRun, uuid.UUID(run_id))
        brief_row = await db.get(ChannelBriefRow, run.brief_id)
        recent = (await db.execute(
            select(ContentItem.idea["working_title"].astext)
            .join(AgentRun).where(AgentRun.brief_id == run.brief_id).limit(50)
        )).scalars().all()

    brief = ChannelBrief.model_validate(brief_row.brief)
    state = {
        "run_id": run_id,
        "brief": brief,
        "analytics_summary": "\n".join(x for x in (
            await repo.recent_performance_summary(str(run.brief_id)),
            await _analyst_notes(brief_row.workspace_id)) if x),
        "recent_titles": list(recent),
        "insights": await _analyst_insights(brief_row.workspace_id),
        "lessons": prompt_lessons(brief_row.brain),
        "network_topics": await _network_topics(brief_row.workspace_id, brief_row.id),
    }
    result = await _with_graph(build_strategy_graph, lambda g: g.ainvoke(
        state, {"configurable": {"thread_id": f"strategy-{run_id}"}}))

    plan = result["plan"]
    async with SessionLocal() as db:
        run = await db.get(AgentRun, uuid.UUID(run_id))
        run.plan, run.status = plan.model_dump(mode="json"), "producing"
        items = [ContentItem(run_id=run.id, idea=idea.model_dump(mode="json"), format=idea.format.value)
                 for idea in plan.ideas]
        db.add_all(items)
        await db.commit()
    for item, idea in zip(items, plan.ideas):
        await repo.log_event(item.id, "strategist", "planned",
                             f"Planned a {idea.format.value} for {', '.join(p.value for p in idea.target_platforms)}: "
                             f"{idea.why_now}",
                             {"format": idea.format.value, "platforms": [p.value for p in idea.target_platforms],
                              "why_now": idea.why_now, "hook": idea.hook,
                              "publish_at": idea.suggested_publish_at.isoformat()})
    for item in items:
        run_item.delay(str(item.id))


# ---------- Per-video item graph ----------

@celery.task(bind=True, max_retries=2, default_retry_delay=120)
def run_item(self, item_id: str):
    try:
        asyncio.run(_run_item(item_id))
    except Exception as exc:
        async def _fail(error: str, retrying: bool):
            await repo.set_item_status(item_id, "failed")
            await repo.log_event(item_id, "system", "failed", f"Stopped with an error: {error}"[:500],
                                 {"error": error[:500], "retrying": retrying})
        asyncio.run(_fail(str(exc), self.request.retries < self.max_retries))
        raise self.retry(exc=exc)


async def _run_item(item_id: str):
    async with SessionLocal() as db:
        item = await db.get(ContentItem, uuid.UUID(item_id))
        run = await db.get(AgentRun, item.run_id)
        brief_row = await db.get(ChannelBriefRow, run.brief_id)
    from app.agents.schemas import ContentIdea

    config = {"configurable": {"thread_id": item_id}}

    async def go(graph):
        snapshot = await graph.aget_state(config)
        if snapshot.next:  # resuming after a crash: continue from last checkpoint
            return await graph.ainvoke(None, config)
        state = {
            "run_id": str(run.id),
            "content_item_id": item_id,
            "brief": ChannelBrief.model_validate(brief_row.brief),
            "idea": ContentIdea.model_validate(item.idea),
            "revisions": 0,
            "results": [],
        }
        if _is_clip(item):  # already cut and rendered by the Clipper
            from app.agents.schemas import RenderedAsset, VideoScript

            state |= {"script": VideoScript.model_validate(item.script),
                      "asset": RenderedAsset.model_validate(item.idea["clip"]["asset"])}
        return await graph.ainvoke(state, config)

    await repo.set_item_status(item_id, "drafting")
    await _finish(item_id, await _with_graph(_graph_for(item), go))


def _is_clip(item) -> bool:
    return (item.idea or {}).get("source") == "clip"


def _graph_for(item):
    if _is_clip(item):
        from app.agents.clips import build_clip_graph

        return build_clip_graph
    return build_item_graph


@celery.task
def resume_item(item_id: str, decision: str, notes: str = "", user_id: str | None = None):
    """Called by the API when the operator approves / rejects / requests a revision."""
    async def _go():
        config = {"configurable": {"thread_id": item_id}}
        await repo.set_item_status(item_id, {"approved": "publishing", "revise": "drafting"}.get(decision, "rejected"))
        async with SessionLocal() as db:
            item = await db.get(ContentItem, uuid.UUID(item_id))
        result = await _with_graph(_graph_for(item), lambda g: g.ainvoke(
            Command(resume={"decision": decision, "notes": notes}), config))
        await _finish(item_id, result)
    asyncio.run(_go())


async def _finish(item_id: str, result: dict):
    if "__interrupt__" in result:
        return  # waiting for human approval; status already set by the node
    if result.get("review") == "rejected" or (result.get("review") == "revise" and not result.get("results")):
        await repo.set_item_status(item_id, "rejected")
        return
    errors = [r for r in result.get("results", []) if r["status"] == "error"]
    await repo.set_item_status(item_id, "failed" if errors else "done")


# ---------- Our scheduler (platforms/formats without native scheduling) ----------
# A database queue rather than Celery ETA tasks: with a Redis broker, a task
# waiting longer than the visibility timeout is re-delivered, which could post twice.

@celery.task
def dispatch_due_posts():
    """Runs every minute (beat): claim due jobs and publish each on the publish queue."""
    _beat("publish")
    for job_id in asyncio.run(repo.claim_due_jobs()):
        publish_queued_job.delay(str(job_id))


@celery.task(bind=True, max_retries=3, default_retry_delay=300)
def publish_queued_job(self, job_id: str):
    async def _go():
        async with SessionLocal() as db:
            job = await db.get(PublishJob, uuid.UUID(job_id))
            account = await db.get(SocialAccount, job.social_account_id)
        if job.remote_post_id:  # already published (e.g. a retry after a lost ack)
            return
        req = PublishRequest.model_validate(job.request)
        result = await get_connector(job.platform, account).publish(req)
        await repo.record_publish(str(job.content_item_id), job.platform, result, scheduled_for=req.publish_at)
        await repo.log_event(job.content_item_id, "platform", result.status,
                             f"{result.status.capitalize()} on {job.platform} by our scheduler.",
                             {"platform": job.platform, "permalink": result.permalink})

    try:
        asyncio.run(_go())
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            async def _fail(message: str):
                async with SessionLocal() as db:
                    job = await db.get(PublishJob, uuid.UUID(job_id))
                    await repo.record_publish_error(str(job.content_item_id), job.platform, message)
                    await repo.log_event(job.content_item_id, "platform", "publish_failed",
                                         f"Couldn't publish on {job.platform}: {message}"[:500],
                                         {"platform": job.platform, "error": message[:500]})
            asyncio.run(_fail(str(exc)))
            from app.core.notify import alert

            asyncio.run(alert(f"❌ A scheduled post couldn't be published after 3 tries: {str(exc)[:300]}",
                              key=f"pubfail:{job_id}"))
            raise
        raise self.retry(exc=exc)


# ---------- Analytics sync ----------

@celery.task
def sync_metrics():
    async def _go():
        await repo.mark_due_scheduled_published()
        async with SessionLocal() as db:
            rows = (await db.execute(
                select(PublishJob, SocialAccount, ContentItem.format)
                .join(SocialAccount, SocialAccount.id == PublishJob.social_account_id)
                .join(ContentItem, ContentItem.id == PublishJob.content_item_id)
                .where(PublishJob.remote_post_id.is_not(None), PublishJob.status.in_(["published", "scheduled"]))
            )).all()
        now = datetime.now(UTC)
        for job, account, fmt in rows:
            try:
                metrics = await get_connector(job.platform, account).fetch_metrics(job.remote_post_id,
                                                                                   PostFormat(fmt))
            except Exception:
                continue
            if metrics:
                async with SessionLocal() as db:
                    db.add(PostMetric(time=now, publish_job_id=job.id, metrics=metrics))
                    await db.commit()
    asyncio.run(_go())


# ---------- Automation agents ----------

async def _network_topics(workspace_id, brief_id, days: int = 7) -> list[str]:
    """Central brain: titles other pages of this workspace planned in the last week."""
    from datetime import timedelta

    since = datetime.now(UTC) - timedelta(days=days)
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(ContentItem.idea["working_title"].astext).join(AgentRun).join(ChannelBriefRow)
            .where(ChannelBriefRow.workspace_id == workspace_id, ChannelBriefRow.id != brief_id,
                   AgentRun.created_at >= since).limit(40))).scalars().all()
    return list(rows)


async def _analyst_insights(workspace_id) -> dict | None:
    from app.db.models import AutopilotSettings

    async with SessionLocal() as db:
        st = await db.get(AutopilotSettings, workspace_id)
    return st.insights if st else None


async def _analyst_notes(workspace_id) -> str:
    from app.automation.analyst import summary_text
    from app.db.models import AutopilotSettings

    async with SessionLocal() as db:
        st = await db.get(AutopilotSettings, workspace_id)
    return summary_text(st.insights if st else None)


@celery.task
def autopilot_all():
    """Every 30 minutes: an Autopilot pass for each workspace that turned it on."""
    from app.automation import autopilot

    async def _go():
        for ws in await autopilot.enabled_workspaces():
            try:
                await autopilot.tick(ws)
            except Exception:
                log.exception("autopilot failed for workspace %s", ws)
    asyncio.run(_go())


@celery.task
def grow_all():
    """Every 6 hours: the Analyst learns from metrics, then the Distributor shares strong posts."""
    from app.automation import analyst, autopilot, distributor

    async def _go():
        for ws in await autopilot.enabled_workspaces():
            try:
                await analyst.analyze(ws)
                await distributor.cross_post(ws)
            except Exception:
                log.exception("analyst/distributor failed for workspace %s", ws)
    asyncio.run(_go())


@celery.task
def automation_now(workspace_id: str):
    """"Run now" on the Agents page: one pass of every agent for this workspace."""
    from app.automation import analyst, autopilot, distributor

    async def _go():
        ws = uuid.UUID(workspace_id)
        await autopilot.tick(ws)
        await analyst.analyze(ws)
        await distributor.cross_post(ws)
    asyncio.run(_go())


@celery.task
def music_starter_pack(per_mood: int = 2, user_id: str | None = None):
    """Adds free, licence-checked tracks from Wikimedia Commons (Music page button)."""
    import redis as sync_redis

    from app.core.config import get_settings
    from app.pipeline import music_starter

    r = sync_redis.Redis.from_url(get_settings().redis_url)

    def status(value: dict):
        r.set(music_starter.STATUS_KEY, music_starter.encode_status(value), ex=3600)
    try:
        result = asyncio.run(music_starter.add_starter_pack(per_mood, uuid.UUID(user_id) if user_id else None, status))
        status({"state": "done", "added": len(result["added"]), "tracks": result["added"],
                "skipped": len(result["skipped"])})
    except Exception as exc:
        status({"state": "failed", "error": str(exc)[:300]})
        raise


# ---------- Clipper ----------

@celery.task
def make_clips(job_id: str):
    """Cut reels from a long video or live stream (pipeline/clipper.py); each clip waits for approval."""
    asyncio.run(_make_clips(job_id))


async def _make_clips(job_id: str):
    import os
    import tempfile
    from pathlib import Path

    from app.agents import playbook
    from app.agents.schemas import ContentIdea, RenderedAsset, Scene, VideoScript
    from app.automation.common import log as agent_log
    from app.db.models import ClipJob
    from app.pipeline import clipper
    from app.pipeline.composer import make_thumbnail
    from app.pipeline.storage import download_to, upload_file

    async with SessionLocal() as db:
        job = await db.get(ClipJob, uuid.UUID(job_id))
        brief_row = await db.get(ChannelBriefRow, job.brief_id)
    ws = job.workspace_id

    async def update(**fields):
        async with SessionLocal() as db:
            row = await db.get(ClipJob, uuid.UUID(job_id))
            for k, v in fields.items():
                setattr(row, k, v)
            await db.commit()

    try:
        brief = ChannelBrief.model_validate(brief_row.brief)
        with tempfile.TemporaryDirectory(prefix="clips_") as tmp:
            work = Path(tmp)
            if job.source_key:
                await update(status="fetching", progress="Reading your uploaded video")
                local = await asyncio.to_thread(download_to, job.source_key, str(work / "upload"))
                src = await asyncio.to_thread(clipper.local_source, local, job.source_title or "your video",
                                              job.max_minutes, work)
            else:
                await update(status="fetching", progress=f"Reading the video (up to {job.max_minutes} min; a live "
                                                          f"stream is recorded for {job.max_minutes} min from now)")
                src = await asyncio.to_thread(clipper.fetch_source, job.source_url, work, job.max_minutes)
            await update(source_title=src.title[:300])
            if src.duration_s < 20:
                raise ValueError("The video is shorter than 20 seconds")

            await update(status="transcribing", progress="Getting the words and their timings"
                         + (" from the video's subtitles" if src.words else " with speech recognition"))
            words = await asyncio.to_thread(clipper.transcribe, src, os.getenv("CLIP_WHISPER_MODEL", "small"))
            if not words:
                raise ValueError("No speech found in the video, so there is nothing to cut clips from")

            await update(status="picking", progress="Finding the best moments")
            picks = await clipper.pick_moments(words, src.duration_s, brief.model_dump_json(indent=2),
                                               prompt_lessons(brief_row.brain), job.max_clips)
            if not picks:
                raise ValueError("No 15-60 second moment with a strong start was found")

            async with SessionLocal() as db:
                run = AgentRun(brief_id=brief_row.id, status="producing",
                               plan={"strategy_notes": f"Clips from “{src.title}”", "ideas": []})
                db.add(run)
                await db.commit()
            ideas = [ContentIdea(working_title=p.title, format="reel", hook=p.hook, angle=p.why, why_now=p.why,
                                 target_platforms=brief.platforms, suggested_publish_at=datetime.now(UTC))
                     for p in picks]
            playbook.schedule_ideas(ideas, brief.timezone, insights=await _analyst_insights(ws))

            made = []
            for i, (pick, idea) in enumerate(zip(picks, ideas)):
                await update(status="rendering", run_id=run.id, progress=f"Making clip {i + 1} of {len(picks)}")
                async with SessionLocal() as db:
                    item = ContentItem(run_id=run.id, format="reel", status="rendering",
                                       idea=idea.model_dump(mode="json") | {"source": "clip"})
                    db.add(item)
                    await db.commit()
                out, thumb = work / f"clip_{i}.mp4", work / f"thumb_{i}.jpg"
                duration = await asyncio.to_thread(clipper.render_clip, src.path, pick, words, str(out), work)
                await asyncio.to_thread(make_thumbnail, str(out), pick.hook or pick.title, str(thumb))
                key, thumb_key = f"renders/{item.id}/final.mp4", f"renders/{item.id}/thumb.jpg"
                await asyncio.to_thread(upload_file, str(out), key, "video/mp4")
                await asyncio.to_thread(upload_file, str(thumb), thumb_key, "image/jpeg")
                spoken = " ".join(w.text for w in words if pick.start_s <= w.start < pick.end_s)
                script = VideoScript(
                    idea_title=pick.title, title=pick.title, description=pick.caption, hashtags=pick.hashtags,
                    youtube_tags=[h.lstrip("#") for h in pick.hashtags], music_mood="calm",
                    uses_realistic_synthetic_media=False,
                    scenes=[Scene(voiceover=spoken, on_screen_text=pick.hook, visual_prompt="original footage",
                                  stock_keywords=[], est_seconds=round(duration, 1))])
                asset = RenderedAsset(media_type="video", media_s3_key=key, thumbnail_s3_key=thumb_key,
                                      duration_s=duration)
                async with SessionLocal() as db:
                    row = await db.get(ContentItem, item.id)
                    row.script = script.model_dump(mode="json")
                    row.idea = row.idea | {"clip": {"start": pick.start_s, "end": pick.end_s, "score": pick.score,
                                                    "source_title": src.title, "asset": asset.model_dump(mode="json")}}
                    await db.commit()
                await repo.save_asset(str(item.id), asset)
                mm = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731
                await repo.log_event(item.id, "renderer", "clipped",
                                     f"Cut a {duration:.0f}-second clip ({mm(pick.start_s)}-{mm(pick.end_s)}) from "
                                     f"“{src.title}”: {pick.why}",
                                     {"start": pick.start_s, "end": pick.end_s, "score": pick.score,
                                      "source": src.title, "duration_s": duration})
                run_item.delay(str(item.id))
                made.append({"item_id": str(item.id), "title": pick.title, "start": pick.start_s,
                             "end": pick.end_s, "score": pick.score})
        await update(status="done", progress=f"{len(made)} clips are waiting for your approval",
                     clips={"items": made})
        await agent_log(ws, "clipper", "clips_ready", f"Cut {len(made)} clips from “{src.title}”; they are waiting "
                        "for your approval.", {"job_id": job_id})
    except Exception as exc:
        log.exception("clip job %s failed", job_id)
        message = str(exc) or type(exc).__name__
        if "Sign in to confirm" in message or "not a bot" in message:
            message = ("YouTube blocked the download from this server. Download the video yourself and upload "
                       "the file here instead.")
        await update(status="failed", error=message[:1000], progress=None)
        await agent_log(ws, "clipper", "failed", f"Clipper couldn't finish: {message}"[:500], {"job_id": job_id})


# ---------- Health and alerts ----------

def _beat(name: str) -> None:
    """Record that this worker queue is alive (read by GET /api/health)."""
    import time

    import redis as sync_redis

    try:
        sync_redis.Redis.from_url(get_settings().redis_url).set(f"health:{name}", int(time.time()), ex=3600)
    except Exception as exc:
        log.warning("heartbeat %s not recorded: %s", name, exc)


@celery.task
def heartbeat(queue: str = "sync"):
    _beat(queue)
    if queue == "sync":
        _beat("beat")  # only the scheduler sends this task, so it proves the scheduler runs too


@celery.task
def daily_digest():
    """Every hour; sends the summary when it's the chosen local time (Alerts settings)."""
    asyncio.run(_daily_digest())


async def _daily_digest(force: bool = False) -> str | None:
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy import func

    from app.core import notify
    from app.core.integrations import setting

    when = setting("alert_digest_time")
    if not notify.configured() or (not when and not force):
        return None
    tz = ZoneInfo(setting("alert_timezone") or "Asia/Kolkata")
    local = datetime.now(tz)
    if not force and local.strftime("%H") != (when or "09:00")[:2]:
        return None
    since = datetime.now(UTC) - timedelta(days=1)
    async with SessionLocal() as db:
        waiting = (await db.execute(select(func.count()).select_from(ContentItem)
                                    .where(ContentItem.status == "awaiting_approval"))).scalar_one()
        published = (await db.execute(select(func.count()).select_from(PublishJob).where(
            PublishJob.status == "published", PublishJob.scheduled_for >= since))).scalar_one()
        failed = (await db.execute(select(func.count()).select_from(PublishJob).where(
            PublishJob.status == "error"))).scalar_one()
        upcoming = (await db.execute(select(func.count()).select_from(PublishJob).where(
            PublishJob.status.in_(("queued", "scheduled")), PublishJob.scheduled_for >= datetime.now(UTC),
            PublishJob.scheduled_for < datetime.now(UTC) + timedelta(days=1)))).scalar_one()
        reconnect = (await db.execute(select(func.count()).select_from(SocialAccount).where(
            SocialAccount.status == "reauth_required"))).scalar_one()
    lines = [f"☀️ Social Studio, {local:%d %b}",
             f"• Published in the last 24 h: {published}",
             f"• Going out in the next 24 h: {upcoming}",
             f"• Waiting for your approval: {waiting}" + (" 👉 open Approvals" if waiting else "")]
    if failed:
        lines.append(f"• Failed posts to look at: {failed}")
    if reconnect:
        lines.append(f"• Accounts to reconnect: {reconnect}")
    text = "\n".join(lines)
    await notify.alert(text, key=None if force else f"digest:{local:%Y-%m-%d}")
    return text

