"""Publisher: LLM adapts metadata per platform; plain code performs uploads."""
import asyncio
from datetime import UTC, datetime, timedelta

from app.agents.prompts import PUBLISHER_SYSTEM
from app.agents.schemas import Platform, PublishPlan
from app.agents.state import ItemState
from app.connectors.base import PublishRequest, get_connector
from app.core.llm import structured_call
from app.db import repo


async def plan_publish_node(state: ItemState) -> dict:
    script, idea = state["script"], state["idea"]
    user = (
        f"Video metadata:\n{script.model_dump_json(include={'title', 'description', 'hashtags', 'youtube_tags'}, indent=2)}\n"
        f"Platforms: {[p.value for p in idea.target_platforms]}\n"
        f"Requested publish time (UTC): {idea.suggested_publish_at.isoformat()}\n"
        f"Current time (UTC): {datetime.now(UTC).isoformat()}\n"
        f"Attributions that must appear in every caption: {state['asset'].attributions}"
    )
    plan = await structured_call(system=PUBLISHER_SYSTEM, user=user, schema=PublishPlan, effort="low")
    floor = datetime.now(UTC) + timedelta(minutes=20)
    for post in plan.posts:
        post.publish_at = max(post.publish_at, floor)
    return {"publish_plan": plan}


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
            video_s3_key=asset.video_s3_key,
            thumbnail_s3_key=asset.thumbnail_s3_key,
            title=post.title or script.title,
            caption=post.caption,
            tags=post.tags,
            publish_at=post.publish_at,
            contains_synthetic_media=script.uses_realistic_synthetic_media,
        )
        if not connector.supports_native_scheduling and req.publish_at > datetime.now(UTC) + timedelta(minutes=5):
            # e.g. Instagram: no scheduling API and containers expire after 24 h,
            # so a Celery ETA task does the whole upload at the slot.
            from app.workers.tasks import publish_at_slot

            publish_at_slot.apply_async(args=[item_id, post.platform.value, req.model_dump(mode="json")], eta=req.publish_at)
            await repo.record_publish_queued(item_id, post.platform, req.publish_at)
            return {"platform": post.platform, "status": "queued", "eta": req.publish_at.isoformat()}
        try:
            result = await connector.publish(req)
            await repo.record_publish(item_id, post.platform, result)
            return {"platform": post.platform, "status": result.status, "id": result.remote_id}
        except Exception as exc:  # surface per-platform failure, don't fail siblings
            await repo.record_publish_error(item_id, post.platform, str(exc))
            return {"platform": post.platform, "status": "error", "error": str(exc)}

    results = await asyncio.gather(*(_one(p) for p in state["publish_plan"].posts))
    return {"results": list(results)}


__all__ = ["plan_publish_node", "publish_node", "Platform"]
