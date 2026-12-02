"""Publisher: LLM adapts metadata per platform; plain code performs uploads."""
import asyncio
from datetime import UTC, datetime, timedelta

from app.agents.prompts import PUBLISHER_SYSTEM
from app.agents.schemas import Platform, PublishPlan, VideoScript
from app.agents.state import ItemState
from app.compliance import check_platform_post
from app.connectors.base import PublishRequest, get_connector
from app.core.llm import structured_call
from app.db import repo


async def plan_publish_node(state: ItemState) -> dict:
    script, idea = state["script"], state["idea"]
    fields = {"title", "description", "hashtags", "youtube_tags"} if isinstance(script, VideoScript) \
        else {"title", "caption", "overlay_text", "hashtags"}
    user = (
        f"Post format: {idea.format.value}\n"
        f"Metadata:\n{script.model_dump_json(include=fields, indent=2)}\n"
        f"Platforms: {[p.value for p in idea.target_platforms]}\n"
        f"Requested publish time (UTC): {idea.suggested_publish_at.isoformat()}\n"
        f"Current time (UTC): {datetime.now(UTC).isoformat()}\n"
        f"Attributions that must appear in every caption: {state['asset'].attributions}"
    )
    banned = state["brief"].banned_topics
    plan = await structured_call(system=PUBLISHER_SYSTEM, user=user, schema=PublishPlan, effort="low")
    problems = _check_plan(plan, banned)
    if problems:  # one retry with the exact problems spelled out
        notes = "\n".join(f"{platform}: {r.notes_for_writer()}" for platform, r in problems.items())
        plan = await structured_call(system=PUBLISHER_SYSTEM, user=user + "\n\nYour previous captions broke these "
                                     f"rules; rewrite them:\n{notes}", schema=PublishPlan, effort="low")
        problems = _check_plan(plan, banned)
    for platform, report in problems.items():  # still failing: skip that platform, say why
        await repo.record_publish_error(state["content_item_id"], platform,
                                        "Blocked by the rules check: " + report.notes_for_writer())
    plan.posts = [p for p in plan.posts if p.platform not in problems]

    floor = datetime.now(UTC) + timedelta(minutes=20)
    for post in plan.posts:
        post.publish_at = max(post.publish_at, floor)
    return {"publish_plan": plan}


def _check_plan(plan: PublishPlan, banned_topics: list[str]) -> dict:
    """{platform: Report} for every post with a blocking issue."""
    out = {}
    for post in plan.posts:
        report = check_platform_post(post.platform.value, post.caption, post.title, post.tags, banned_topics)
        if not report.ok:
            out[post.platform] = report
    return out


async def publish_node(state: ItemState) -> dict:
    """Idempotent: platforms with a stored remote_post_id are skipped on retry."""
    item_id = state["content_item_id"]
    asset = state["asset"]
    script = state["script"]

    async def _one(post):
        existing = await repo.get_publish_job(item_id, post.platform)
        if existing and existing.remote_post_id:
            return {"platform": post.platform, "status": "already_published", "id": existing.remote_post_id}
        account = await repo.get_account_for_item(item_id, post.platform)
        connector = get_connector(post.platform, account)
        req = PublishRequest(
            idempotency_key=f"{item_id}:{post.platform}",
            format=state["idea"].format,
            media_s3_key=asset.media_s3_key,
            thumbnail_s3_key=asset.thumbnail_s3_key,
            title=post.title or script.title,
            caption=post.caption,
            tags=post.tags,
            publish_at=post.publish_at,
            contains_synthetic_media=script.uses_realistic_synthetic_media,
        )
        if req.format not in connector.formats:
            await repo.record_publish_error(item_id, post.platform, f"{post.platform} doesn't take {req.format} posts")
            return {"platform": post.platform, "status": "error", "error": f"unsupported format {req.format}"}
        if not connector.schedules_natively(req.format, req.publish_at) and req.publish_at > datetime.now(UTC) + timedelta(minutes=5):
            # e.g. Instagram, Facebook photos and stories: our scheduler
            # (workers.tasks.dispatch_due_posts) does the whole upload at the slot.
            await repo.record_publish_queued(item_id, post.platform, req.publish_at, req.model_dump(mode="json"))
            return {"platform": post.platform, "status": "queued", "eta": req.publish_at.isoformat()}
        try:
            result = await connector.publish(req)
            await repo.record_publish(item_id, post.platform, result, scheduled_for=req.publish_at)
            return {"platform": post.platform, "status": result.status, "id": result.remote_id}
        except Exception as exc:  # surface per-platform failure, don't fail siblings
            await repo.record_publish_error(item_id, post.platform, str(exc))
            return {"platform": post.platform, "status": "error", "error": str(exc)}

    results = await asyncio.gather(*(_one(p) for p in state["publish_plan"].posts))
    return {"results": list(results)}


__all__ = ["plan_publish_node", "publish_node", "Platform"]
