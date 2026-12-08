"""Data-access helpers used by agents and workers."""
import logging
import uuid
from datetime import datetime

from sqlalchemy import Select, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.agents.schemas import RenderedAsset
from app.connectors.base import PublishResult
from app.db.models import (
    AgentRun,
    ChannelBriefRow,
    ContentItem,
    MediaAsset,
    Membership,
    PostEvent,
    PublishJob,
    SocialAccount,
    User,
    Workspace,
)
from app.db.session import SessionLocal


async def set_item_status(item_id: str, status: str) -> None:
    async with SessionLocal() as db:
        item = await db.get(ContentItem, uuid.UUID(item_id))
        item.status = status
        await db.commit()


async def get_or_create_user_with_role(clerk_user_id: str) -> tuple[uuid.UUID, bool]:
    """(user id, is_admin). The first user of a fresh installation becomes its admin."""
    async with SessionLocal() as db:
        await db.execute(insert(User).values(clerk_user_id=clerk_user_id)
                         .on_conflict_do_nothing(index_elements=["clerk_user_id"]))
        user_id = (await db.execute(select(User.id).where(User.clerk_user_id == clerk_user_id))).scalar_one()
        await db.execute(text(
            "UPDATE users SET is_admin = true WHERE id = :id AND NOT EXISTS (SELECT 1 FROM users WHERE is_admin)"
        ), {"id": user_id})
        is_admin = (await db.execute(select(User.is_admin).where(User.id == user_id))).scalar_one()
        await db.commit()
        return user_id, is_admin


async def get_local_user(subject: str) -> dict | None:
    async with SessionLocal() as db:
        row = (await db.execute(select(User.id, User.is_admin, User.email)
                                .where(User.clerk_user_id == subject, User.password_hash.is_not(None)))).first()
    return {"id": row.id, "is_admin": row.is_admin, "email": row.email} if row else None


async def find_login(email: str) -> dict | None:
    async with SessionLocal() as db:
        row = (await db.execute(select(User.clerk_user_id, User.password_hash, User.is_admin)
                                .where(User.email == email))).first()
    return {"subject": row.clerk_user_id, "password_hash": row.password_hash, "is_admin": row.is_admin} if row else None


async def create_local_user(email: str, password_hash: str, *, first_admin: bool,
                            workspace_name: str | None = None) -> dict | None:
    """New local account. first_admin=True only succeeds on an installation with no users yet
    (returns None otherwise); that account becomes the admin and owner of `workspace_name`."""
    subject = f"local:{uuid.uuid4()}"
    async with SessionLocal() as db:
        if first_admin:
            await db.execute(text("SELECT pg_advisory_xact_lock(4242001)"))  # one first-run signup at a time
            if (await db.execute(select(User.id).limit(1))).first():
                return None
        if (await db.execute(select(User.id).where(User.email == email))).first():
            raise ValueError("An account with this email already exists")
        user_id = (await db.execute(insert(User).values(
            clerk_user_id=subject, email=email, password_hash=password_hash, is_admin=first_admin)
            .returning(User.id))).scalar_one()
        workspace_id = None
        if workspace_name:
            workspace_id = (await db.execute(insert(Workspace).values(name=workspace_name)
                                             .returning(Workspace.id))).scalar_one()
            await db.execute(insert(Membership).values(user_id=user_id, workspace_id=workspace_id, role="owner"))
        await db.commit()
    return {"id": user_id, "subject": subject, "workspace_id": workspace_id}


async def list_local_users() -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.execute(select(User.id, User.email, User.is_admin, User.created_at)
                                 .where(User.email.is_not(None)).order_by(User.created_at))).all()
    return [{"id": str(r.id), "email": r.email, "is_admin": r.is_admin, "created_at": r.created_at.isoformat()}
            for r in rows]


async def set_password(user_id: uuid.UUID, password_hash: str) -> None:
    async with SessionLocal() as db:
        await db.execute(update(User).where(User.id == user_id).values(password_hash=password_hash))
        await db.commit()


async def password_hash_of(user_id: uuid.UUID) -> str | None:
    async with SessionLocal() as db:
        return (await db.execute(select(User.password_hash).where(User.id == user_id))).scalar()


async def add_member(workspace_id: uuid.UUID, user_id: uuid.UUID, role: str) -> None:
    async with SessionLocal() as db:
        await db.execute(insert(Membership).values(user_id=user_id, workspace_id=workspace_id, role=role)
                         .on_conflict_do_update(index_elements=["user_id", "workspace_id"], set_={"role": role}))
        await db.commit()


async def any_users() -> bool:
    async with SessionLocal() as db:
        return (await db.execute(select(User.id).limit(1))).first() is not None


async def get_or_create_user(clerk_user_id: str) -> uuid.UUID:
    return (await get_or_create_user_with_role(clerk_user_id))[0]


async def get_role(user_id: uuid.UUID, workspace_id: uuid.UUID) -> str | None:
    async with SessionLocal() as db:
        return (await db.execute(select(Membership.role).where(
            Membership.user_id == user_id, Membership.workspace_id == workspace_id))).scalar()


async def list_workspaces(user_id: uuid.UUID) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.execute(select(Workspace.id, Workspace.name, Membership.role)
                                 .join(Membership, Membership.workspace_id == Workspace.id)
                                 .where(Membership.user_id == user_id).order_by(Workspace.name))).all()
    return [{"id": str(r.id), "name": r.name, "role": r.role} for r in rows]


async def create_workspace(user_id: uuid.UUID, name: str) -> dict:
    async with SessionLocal() as db:
        ws = Workspace(name=name)
        db.add(ws)
        await db.flush()
        db.add(Membership(user_id=user_id, workspace_id=ws.id, role="owner"))
        await db.commit()
        return {"id": str(ws.id), "name": ws.name, "role": "owner"}


async def delete_user_by_clerk_id(clerk_user_id: str) -> dict:
    """Remove a user deleted in Clerk. Idempotent (webhooks are retried).

    Memberships cascade away and approved_by is set NULL. Workspaces left with
    no members are deleted too: nobody could sign in to them any more, and they
    hold OAuth tokens for the user's social accounts. Workspaces that still have
    other members are kept.
    """
    async with SessionLocal() as db, db.begin():
        user_id = (await db.execute(
            select(User.id).where(User.clerk_user_id == clerk_user_id).with_for_update()
        )).scalar()
        if user_id is None:
            return {"user_deleted": False, "workspaces_deleted": 0}

        other = Membership.__table__.alias("other")
        sole_member_ws = (
            select(Membership.workspace_id)
            .where(Membership.user_id == user_id)
            .where(~select(other.c.user_id)
                   .where(other.c.workspace_id == Membership.workspace_id, other.c.user_id != user_id)
                   .exists())
        )
        ws_ids = list((await db.execute(sole_member_ws)).scalars())
        if ws_ids:
            await db.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
        await db.execute(delete(User).where(User.id == user_id))
    return {"user_deleted": True, "workspaces_deleted": len(ws_ids)}


async def save_script(item_id: str, script: dict) -> None:
    async with SessionLocal() as db:
        item = await db.get(ContentItem, uuid.UUID(item_id))
        item.script = script
        await db.commit()


async def log_event(item_id: str | uuid.UUID, actor: str, kind: str, message: str, data: dict | None = None,
                    user_id: uuid.UUID | None = None) -> None:
    """Append to a post's activity log. Never raises: the log must not break publishing."""
    try:
        async with SessionLocal() as db:
            db.add(PostEvent(content_item_id=uuid.UUID(str(item_id)), actor=actor, kind=kind, message=message[:2000],
                             data=data, user_id=user_id))
            await db.commit()
    except Exception:
        logging.getLogger(__name__).warning("activity log write failed for %s/%s", item_id, kind, exc_info=True)


async def save_compliance(item_id: str, report: dict) -> None:
    async with SessionLocal() as db:
        item = await db.get(ContentItem, uuid.UUID(item_id))
        item.compliance = report
        await db.commit()


async def previous_post_texts(item_id: str, limit: int = 500) -> list[str]:
    """Titles and captions of the workspace's other recent posts, for the duplicate check."""
    sql = text("""
        SELECT ci.script->>'title' AS title, coalesce(ci.script->>'caption', ci.script->>'description') AS body
        FROM content_items ci
        JOIN agent_runs ar ON ar.id = ci.run_id
        JOIN channel_briefs cb ON cb.id = ar.brief_id
        WHERE cb.workspace_id = (
            SELECT cb2.workspace_id FROM content_items c2
            JOIN agent_runs a2 ON a2.id = c2.run_id JOIN channel_briefs cb2 ON cb2.id = a2.brief_id
            WHERE c2.id = :item_id)
          AND ci.id <> :item_id AND ci.script IS NOT NULL AND ci.status <> 'rejected'
        ORDER BY ar.created_at DESC
        LIMIT :limit
    """)
    async with SessionLocal() as db:
        rows = (await db.execute(sql, {"item_id": uuid.UUID(item_id), "limit": limit})).all()
    return [t for r in rows for t in (r.title, r.body) if t]


def _brief_of_item(item_id) -> "Select":
    return (select(ChannelBriefRow)
            .join(AgentRun, AgentRun.brief_id == ChannelBriefRow.id)
            .join(ContentItem, ContentItem.run_id == AgentRun.id)
            .where(ContentItem.id == (item_id if isinstance(item_id, uuid.UUID) else uuid.UUID(str(item_id)))))


async def channel_auto_publish(item_id: str) -> bool:
    """Publish without review only when the brief asks for it AND has earned it (see agents/brain.py)."""
    from app.agents.brain import autopilot_active

    async with SessionLocal() as db:
        row = (await db.execute(_brief_of_item(item_id))).scalar_one_or_none()
        return bool(row) and autopilot_active(row.auto_publish, row.approval_streak)


async def page_lessons(item_id: str) -> str:
    """This page's lessons, as prompt text (empty when there are none)."""
    from app.agents.brain import prompt_lessons

    async with SessionLocal() as db:
        row = (await db.execute(_brief_of_item(item_id))).scalar_one_or_none()
        return prompt_lessons(row.brain if row else None)


async def record_decision(item_id, decision: str, notes: str = "") -> dict:
    """Updates the page's approval streak and brain after your decision. Returns what changed."""
    from app.agents import brain as B

    async with SessionLocal() as db:
        row = (await db.execute(_brief_of_item(item_id).with_for_update(of=ChannelBriefRow))).scalar_one()
        was_active = B.autopilot_active(row.auto_publish, row.approval_streak)
        row.approval_streak = row.approval_streak + 1 if decision == "approved" else 0
        lesson = B.lesson_from_decision(decision, notes)
        if lesson:
            row.brain = B.add_lesson(row.brain, lesson, "feedback")
        out = {"brief_id": row.id, "workspace_id": row.workspace_id, "streak": row.approval_streak,
               "unlocked_now": row.auto_publish and row.approval_streak == B.AUTOPILOT_UNLOCK,
               "paused": was_active and decision != "approved", "lesson": lesson,
               "niche": (row.brief or {}).get("niche", "a page")}
        await db.commit()
    return out


async def reset_streak_for_block(item_id: str) -> dict | None:
    """A rules-check block on a page that publishes on its own sends it back to asking first."""
    from app.agents import brain as B

    async with SessionLocal() as db:
        row = (await db.execute(_brief_of_item(item_id).with_for_update(of=ChannelBriefRow))).scalar_one_or_none()
        if row is None or row.approval_streak == 0:
            return None
        was_active = B.autopilot_active(row.auto_publish, row.approval_streak)
        row.approval_streak = 0
        out = {"workspace_id": row.workspace_id, "paused": was_active, "niche": (row.brief or {}).get("niche", "a page")}
        await db.commit()
    return out


async def save_asset(item_id: str, asset: RenderedAsset) -> None:
    async with SessionLocal() as db:
        cid = uuid.UUID(item_id)
        # A revision re-renders to the same S3 keys; replace the rows so each item has one current asset.
        await db.execute(delete(MediaAsset).where(MediaAsset.content_item_id == cid,
                                                  MediaAsset.kind.in_(("video", "image", "thumbnail", "carousel", "slide"))))
        db.add(MediaAsset(content_item_id=cid, kind=asset.media_type, s3_key=asset.media_s3_key,
                          duration_s=asset.duration_s or None, attribution="; ".join(asset.attributions) or None))
        for key in asset.media_s3_keys[1:]:  # carousel: the cover is the row above, the other slides here
            db.add(MediaAsset(content_item_id=cid, kind="slide", s3_key=key))
        if asset.thumbnail_s3_key and asset.thumbnail_s3_key != asset.media_s3_key:
            db.add(MediaAsset(content_item_id=cid, kind="thumbnail", s3_key=asset.thumbnail_s3_key))
        await db.commit()


async def get_account_for_item(item_id: str, platform) -> SocialAccount:
    async with SessionLocal() as db:
        q = (select(SocialAccount)
             .join(ChannelBriefRow, SocialAccount.id == ChannelBriefRow.account_ids.any_())
             .join(AgentRun, AgentRun.brief_id == ChannelBriefRow.id)
             .join(ContentItem, ContentItem.run_id == AgentRun.id)
             .where(ContentItem.id == uuid.UUID(item_id), SocialAccount.platform == str(platform),
                    SocialAccount.status == "active"))
        account = (await db.execute(q)).scalars().first()
        if account is None:
            raise LookupError(f"No active {platform} account linked to this channel")
        return account


async def get_publish_job(item_id: str, platform) -> PublishJob | None:
    async with SessionLocal() as db:
        q = select(PublishJob).where(PublishJob.idempotency_key == f"{item_id}:{platform}")
        return (await db.execute(q)).scalars().first()


async def _upsert_job(item_id: str, platform, **fields) -> None:
    async with SessionLocal() as db:
        key = f"{item_id}:{platform}"
        job = (await db.execute(select(PublishJob).where(PublishJob.idempotency_key == key))).scalars().first()
        if job is None:
            account = await get_account_for_item(item_id, platform)
            job = PublishJob(content_item_id=uuid.UUID(item_id), social_account_id=account.id,
                             platform=str(platform), idempotency_key=key)
            db.add(job)
        for k, v in fields.items():
            setattr(job, k, v)
        await db.commit()


async def record_publish(item_id: str, platform, result: PublishResult, scheduled_for: datetime | None = None) -> None:
    """scheduled_for: when a natively scheduled post goes live, so it can be counted as published then."""
    fields = dict(remote_post_id=result.remote_id, permalink=result.permalink, status=result.status, error=None)
    if scheduled_for is not None:
        fields["scheduled_for"] = scheduled_for
    await _upsert_job(item_id, platform, **fields)


async def mark_due_scheduled_published() -> int:
    """Posts the platform held for later (Facebook/YouTube native scheduling) are live once their time passes."""
    async with SessionLocal() as db:
        rows = (await db.execute(update(PublishJob)
                                 .where(PublishJob.status == "scheduled", PublishJob.scheduled_for <= func.now())
                                 .values(status="published")
                                 .returning(PublishJob.content_item_id, PublishJob.platform, PublishJob.permalink))).all()
        await db.commit()
    for item_id, platform, permalink in rows:
        await log_event(item_id, "platform", "went_live", f"Went live on {platform}.",
                        {"platform": platform, "permalink": permalink})
    return len(rows)


async def record_publish_queued(item_id: str, platform, eta: datetime, request: dict) -> None:
    """Hand the post to our scheduler (dispatch_due_posts), which publishes it at `eta`."""
    await _upsert_job(item_id, platform, status="queued", scheduled_for=eta, request=request, error=None)


async def claim_due_jobs(limit: int = 50) -> list[uuid.UUID]:
    """Atomically move due queued jobs to "publishing". SKIP LOCKED lets several
    dispatchers run at once without two of them claiming the same job."""
    async with SessionLocal() as db, db.begin():
        ids = list((await db.execute(
            select(PublishJob.id)
            .where(PublishJob.status == "queued", PublishJob.scheduled_for <= func.now())
            .order_by(PublishJob.scheduled_for).limit(limit)
            .with_for_update(skip_locked=True)
        )).scalars())
        if ids:
            await db.execute(update(PublishJob).where(PublishJob.id.in_(ids)).values(status="publishing"))
    return ids


async def record_publish_error(item_id: str, platform, error: str) -> None:
    await _upsert_job(item_id, platform, status="error", error=error[:2000])


async def recent_performance_summary(brief_id: str, days: int = 30) -> str:
    """Compact table of latest metrics per post, fed to the Strategist."""
    sql = text("""
        SELECT DISTINCT ON (pj.id)
               ci.script->>'title' AS title, pj.platform, pm.metrics
        FROM publish_jobs pj
        JOIN content_items ci ON ci.id = pj.content_item_id
        JOIN agent_runs ar ON ar.id = ci.run_id
        JOIN post_metrics pm ON pm.publish_job_id = pj.id
        WHERE ar.brief_id = :brief_id AND pm.time > now() - make_interval(days => :days)
        ORDER BY pj.id, pm.time DESC
    """)
    async with SessionLocal() as db:
        rows = (await db.execute(sql, {"brief_id": uuid.UUID(brief_id), "days": days})).all()
    if not rows:
        return ""
    lines = ["title | platform | views | likes | comments | shares | avg_view_pct"]
    for title, platform, m in rows:
        lines.append(f"{title} | {platform} | {m.get('views', 0):.0f} | {m.get('likes', 0):.0f} | "
                     f"{m.get('comments', 0):.0f} | {m.get('shares', 0):.0f} | {m.get('averageViewPercentage', '-')}")
    return "\n".join(lines)
