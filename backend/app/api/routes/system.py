"""System health (is everything running?) and the content calendar."""
import shutil
import time
from datetime import UTC, datetime, timedelta

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text

from app.api.deps import Principal, current_principal
from app.core import notify, usage
from app.core.ai_providers import AINotConfigured, current_ai
from app.core.config import get_settings
from app.core.integrations import setting
from app.db.models import AgentRun, ChannelBriefRow, ClipJob, ContentItem, PublishJob, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api", tags=["system"])

# A queue's heartbeat older than this means its worker (or the scheduler) is not running.
STALE_S = {"sync": 300, "agents": 600, "publish": 300, "beat": 300}


def _check(id_: str, label: str, status: str, detail: str, fix: str | None = None) -> dict:
    return {"id": id_, "label": label, "status": status, "detail": detail, "fix": fix}


def _ago(seconds: float) -> str:
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return f"{round(seconds / 60)} min ago"
    return f"{round(seconds / 3600)} h ago"


async def _redis_checks() -> list[dict]:
    out = []
    try:
        r = aioredis.from_url(get_settings().redis_url, decode_responses=True)
        try:
            await r.ping()
            beats = dict(zip(("sync", "agents", "publish", "beat"),
                             await r.mget("health:sync", "health:agents", "health:publish", "health:beat"), strict=True))
            queues = {q: await r.llen(q) for q in ("agents", "publish", "sync")}
        finally:
            await r.aclose()
    except Exception as exc:
        return [_check("redis", "Task queue (Redis)", "error", f"Can't reach Redis: {exc}"[:300],
                       "Run ./start.sh again, or docker compose up -d redis")]
    out.append(_check("redis", "Task queue (Redis)", "ok", "Reachable"))
    now = time.time()
    labels = {"beat": "Scheduler (timed jobs)", "sync": "Background worker", "agents": "AI agents worker",
              "publish": "Posting worker"}
    for name in ("beat", "sync", "agents", "publish"):
        seen = beats.get(name)
        if not seen:
            out.append(_check(f"worker_{name}", labels[name], "warn", "No sign of life yet (it reports every few "
                              "minutes after starting)", "Wait 5 minutes; if it stays, run: docker compose ps"))
            continue
        age = now - int(seen)
        ok = age <= STALE_S[name]
        out.append(_check(f"worker_{name}", labels[name], "ok" if ok else "error", f"Last seen {_ago(age)}",
                          None if ok else "It stopped: run docker compose up -d, then check docker compose logs"))
    backlog = sum(queues.values())
    out.append(_check("queues", "Waiting tasks", "ok" if backlog < 50 else "warn",
                      ", ".join(f"{q}: {n}" for q, n in queues.items()),
                      None if backlog < 50 else "Workers are behind; give the server more CPU or wait"))
    return out


@router.get("/health")
async def health(p: Principal = Depends(current_principal)):
    checks = []
    try:
        async with SessionLocal() as db:
            await db.execute(text("select 1"))
        checks.append(_check("db", "Database", "ok", "Reachable"))
    except Exception as exc:
        checks.append(_check("db", "Database", "error", f"Can't reach the database: {exc}"[:300]))
        return {"status": "error", "checks": checks, "checked_at": datetime.now(UTC).isoformat()}

    checks += await _redis_checks()

    u = await usage.today()
    try:
        cfg = current_ai()
        provider = cfg.provider.id
        problem = "Add your Claude API key" if provider == "anthropic" and not cfg.api_key else None
    except AINotConfigured as exc:
        provider, problem = setting("ai_provider") or "anthropic", str(exc)
    if problem:
        checks.append(_check("ai", "AI", "error", problem, "Set it up on the AI page"))
    else:
        cap = f" of {u['limit']}" if u["limit"] else " (no daily limit)"
        status = "warn" if u["limit"] and u["calls"] >= u["limit"] * 0.8 else "ok"
        checks.append(_check("ai", "AI", status, f"{provider}: {u['calls']}{cap} calls today, "
                             f"{u['tokens']:,} tokens", "Raise the daily limit on the AI page" if status == "warn" else None))

    try:
        disk = shutil.disk_usage("/")
        free_gb, share = disk.free / 1e9, disk.free / disk.total
        status = "error" if free_gb < 2 else "warn" if share < 0.15 else "ok"
        checks.append(_check("disk", "Disk space", status, f"{free_gb:.1f} GB free ({share:.0%})",
                             None if status == "ok" else "Delete old backups or videos, or get a bigger disk"))
    except OSError:
        pass

    since = datetime.now(UTC) - timedelta(days=1)
    async with SessionLocal() as db:
        failed = (await db.execute(select(func.count()).select_from(PublishJob).join(SocialAccount).where(
            SocialAccount.workspace_id == p.workspace_id, PublishJob.status == "error"))).scalar_one()
        reconnect = (await db.execute(select(SocialAccount.display_name, SocialAccount.platform).where(
            SocialAccount.workspace_id == p.workspace_id, SocialAccount.status == "reauth_required"))).all()
        accounts = (await db.execute(select(func.count()).select_from(SocialAccount).where(
            SocialAccount.workspace_id == p.workspace_id))).scalar_one()
        clips_failed = (await db.execute(select(func.count()).select_from(ClipJob).where(
            ClipJob.workspace_id == p.workspace_id, ClipJob.status == "failed", ClipJob.created_at >= since))).scalar_one()
    if not accounts:
        checks.append(_check("accounts", "Connected accounts", "warn", "None yet", "Connect one on the Accounts page"))
    elif reconnect:
        checks.append(_check("accounts", "Connected accounts", "error",
                             "Needs reconnecting: " + ", ".join(f"{n} ({pl})" for n, pl in reconnect),
                             "Reconnect on the Accounts page"))
    else:
        checks.append(_check("accounts", "Connected accounts", "ok", f"{accounts} connected"))
    checks.append(_check("posting", "Posting", "ok" if not failed else "warn",
                         "No failed posts" if not failed else f"{failed} failed post(s)",
                         None if not failed else "See Runs for the reason; Autopilot retries once by itself"))
    if clips_failed:
        checks.append(_check("clipper", "Clipper", "warn", f"{clips_failed} clip job(s) failed today",
                             "See the Clipper page for the reason"))
    checks.append(_check("alerts", "Phone alerts", "ok" if notify.configured() else "warn",
                         "Telegram is set up" if notify.configured() else "Not set up",
                         None if notify.configured() else "Set up free Telegram alerts below"))
    worst = "error" if any(c["status"] == "error" for c in checks) else \
        "warn" if any(c["status"] == "warn" for c in checks) else "ok"
    return {"status": worst, "checks": checks, "checked_at": datetime.now(UTC).isoformat()}


@router.get("/calendar")
async def calendar(start: datetime = Query(...), days: int = Query(7, ge=1, le=42),
                   p: Principal = Depends(current_principal)):
    """Posts in [start, start + days): scheduled, published, failed, and drafts waiting for approval
    (placed at their suggested time)."""
    if start.tzinfo is None:
        raise HTTPException(422, "start needs a time zone, e.g. 2026-12-07T00:00:00+05:30")
    end = start + timedelta(days=days)
    async with SessionLocal() as db:
        jobs = (await db.execute(
            select(PublishJob, ContentItem).join(ContentItem, ContentItem.id == PublishJob.content_item_id)
            .join(SocialAccount, SocialAccount.id == PublishJob.social_account_id)
            .where(SocialAccount.workspace_id == p.workspace_id, PublishJob.scheduled_for >= start,
                   PublishJob.scheduled_for < end)
            .order_by(PublishJob.scheduled_for))).all()
        waiting = (await db.execute(
            select(ContentItem).join(AgentRun).join(ChannelBriefRow)
            .where(ChannelBriefRow.workspace_id == p.workspace_id, ContentItem.status == "awaiting_approval"))
        ).scalars().all()

    def title(item: ContentItem) -> str:
        return ((item.script or {}).get("title") or item.idea.get("working_title") or item.idea.get("title")
                or "Untitled")[:120]

    entries = [{"id": str(job.id), "item_id": str(item.id), "title": title(item), "format": item.format,
                "platform": job.platform, "at": job.scheduled_for.isoformat(), "status": job.status,
                "permalink": job.permalink} for job, item in jobs]
    for item in waiting:
        try:
            at = datetime.fromisoformat(str(item.idea.get("suggested_publish_at")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=UTC)
        if start <= at < end:
            entries.append({"id": f"w-{item.id}", "item_id": str(item.id), "title": title(item),
                            "format": item.format, "platform": None, "at": at.isoformat(),
                            "status": "awaiting_approval", "permalink": None})
    entries.sort(key=lambda e: e["at"])
    return {"start": start.isoformat(), "days": days, "entries": entries}


@router.get("/ai/usage")
async def ai_usage(p: Principal = Depends(current_principal)):
    """Today's AI calls and tokens (UTC day) and the daily limit, for the AI page."""
    return await usage.today()
