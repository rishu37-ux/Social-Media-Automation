import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    # Deterministic constraint names so Alembic migrations stay stable.
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })
    type_annotation_map = {dict: JSONB}


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                         server_default=text("gen_random_uuid()"))


def _fk(target: str, ondelete: str = "CASCADE", **kw) -> Mapped:
    return mapped_column(ForeignKey(target, ondelete=ondelete), **kw)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(200))


class User(Base):
    """A person who signs in: a Clerk user (mirrored on first request) or a local account."""
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    clerk_user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Installation admin: manages keys on the Setup page. The first user to sign in gets it.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Local sign-in only (AUTH_MODE=local); Clerk users have neither.
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(10), default="viewer", server_default="viewer")  # owner | editor | viewer


class SocialAccount(Base):
    __tablename__ = "social_accounts"
    __table_args__ = (UniqueConstraint("workspace_id", "platform", "external_id"),)
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id", index=True)
    platform: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(200))
    encrypted_token: Mapped[str] = mapped_column(Text)  # AES-GCM, see core/security.py
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")  # active | reauth_required


class ChannelBriefRow(Base):
    __tablename__ = "channel_briefs"
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id", index=True)
    brief: Mapped[dict]  # ChannelBrief JSON
    account_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)))
    auto_publish: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Earned autopilot: approvals in a row without changes; auto_publish only acts from AUTOPILOT_UNLOCK on,
    # and any change request, rejection or rules block resets it to 0 (back to asking first).
    approval_streak: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # This page's brain: lessons from your feedback, used by the Strategist and the Creator.
    # {"lessons": [{"id", "text", "source": "feedback" | "you", "at"}]}
    brain: Mapped[dict | None]
    # Soft delete: hidden and can't start runs, but its runs, videos and analytics are kept.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[uuid.UUID] = _id()
    brief_id: Mapped[uuid.UUID] = _fk("channel_briefs.id", index=True)
    status: Mapped[str] = mapped_column(String(30), default="planning", server_default="planning")
    plan: Mapped[dict | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContentItem(Base):
    """LangGraph thread_id for the item graph == str(ContentItem.id)."""
    __tablename__ = "content_items"
    __table_args__ = (Index("ix_content_items_status", "status"),)  # approval queue
    id: Mapped[uuid.UUID] = _id()
    run_id: Mapped[uuid.UUID] = _fk("agent_runs.id", index=True)
    idea: Mapped[dict]
    format: Mapped[str] = mapped_column(String(10), default="reel", server_default="reel")  # PostFormat
    script: Mapped[dict | None]
    status: Mapped[str] = mapped_column(String(30), default="drafting", server_default="drafting")
    compliance: Mapped[dict | None]  # latest rules-check report: {"ok": bool, "issues": [...]}
    # drafting | rendering | awaiting_approval | approved | rejected | publishing | done | failed
    approved_by: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[uuid.UUID] = _id()
    content_item_id: Mapped[uuid.UUID] = _fk("content_items.id", index=True)
    kind: Mapped[str] = mapped_column(String(20))  # video | thumbnail | voice | music | broll
    s3_key: Mapped[str] = mapped_column(String(500))
    duration_s: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(String(100))
    license: Mapped[str | None] = mapped_column(String(200))
    attribution: Mapped[str | None] = mapped_column(String(300))


class PublishJob(Base):
    __tablename__ = "publish_jobs"
    __table_args__ = (Index("ix_publish_jobs_due", "status", "scheduled_for"),)  # scheduler's due-job scan
    id: Mapped[uuid.UUID] = _id()
    content_item_id: Mapped[uuid.UUID] = _fk("content_items.id", index=True)
    # Deleting an account row purges its publish history; to disconnect an
    # account while keeping analytics, set SocialAccount.status instead.
    social_account_id: Mapped[uuid.UUID] = _fk("social_accounts.id", index=True)
    platform: Mapped[str] = mapped_column(String(20))
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remote_post_id: Mapped[str | None] = mapped_column(String(100))
    permalink: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    # pending | queued (waiting for our scheduler) | publishing | scheduled | published | error
    error: Mapped[str | None] = mapped_column(Text)
    # The PublishRequest to send when our scheduler (not the platform) publishes at scheduled_for.
    request: Mapped[dict | None]


class AppSetting(Base):
    """Outside-service keys and settings saved from the Setup page (see core/integrations.py)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    encrypted_value: Mapped[str] = mapped_column(Text)  # AES-GCM, core/security.py
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())
    updated_by: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")


class MusicTrack(Base):
    """Background music the renderer may use. Every track carries its licence."""
    __tablename__ = "music_tracks"
    id: Mapped[uuid.UUID] = _id()
    s3_key: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    artist: Mapped[str | None] = mapped_column(String(200))
    mood: Mapped[str] = mapped_column(String(20), index=True)
    duration_s: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(200))           # e.g. "Wikimedia Commons", "Epidemic Sound"
    source_page: Mapped[str | None] = mapped_column(String(500))
    license: Mapped[str] = mapped_column(Text)
    attribution: Mapped[str | None] = mapped_column(Text)      # credit added to captions, if the licence needs one
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")


class PostEvent(Base):
    """Activity log: one row per thing that happened to a post (who, what, details)."""
    __tablename__ = "post_events"
    __table_args__ = (Index("ix_post_events_item_time", "content_item_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    content_item_id: Mapped[uuid.UUID] = _fk("content_items.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(String(20))   # strategist | creator | rules | renderer | reviewer | publisher | platform | system
    kind: Mapped[str] = mapped_column(String(40))    # e.g. planned, drafted, rules_blocked, rendered, decision, published
    message: Mapped[str] = mapped_column(Text)       # English sentence; the dashboard can render `kind` + `data` in other languages
    data: Mapped[dict | None]
    user_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")


class Goal(Base):
    """A views target for one social account over a window of days (e.g. 1,000,000 in 30 days)."""
    __tablename__ = "goals"
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id", index=True)
    social_account_id: Mapped[uuid.UUID] = _fk("social_accounts.id")
    metric: Mapped[str] = mapped_column(String(20), default="views", server_default="views")
    target: Mapped[int] = mapped_column(BigInteger)
    starts_on: Mapped[date] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")  # IANA name
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PostMetric(Base):
    """TimescaleDB hypertable (migration 0002) when the extension is available."""
    __tablename__ = "post_metrics"
    # latest-snapshot-per-post lookups (DISTINCT ON publish_job_id ORDER BY time DESC)
    __table_args__ = (Index("ix_post_metrics_job_time", "publish_job_id", text("time DESC")),)
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    publish_job_id: Mapped[uuid.UUID] = _fk("publish_jobs.id", primary_key=True)
    metrics: Mapped[dict]  # views, likes, comments, shares, watch_time...


# ---------- Automation: Autopilot, Analyst and Distributor agents ----------

class AutopilotSettings(Base):
    """Per-workspace switches for the agents that run the studio on their own (app/automation/)."""
    __tablename__ = "autopilot_settings"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Keep at least this many posts in the pipeline (being made, waiting for review or scheduled)
    min_queue: Mapped[int] = mapped_column(Integer, default=6, server_default="6")
    retry_failed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Share strong posts to the workspace's other connected Facebook Pages
    cross_post: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # What the Analyst learned: {"best_hours_utc": [..], "top_formats": [..], "updated_at": ...}
    insights: Mapped[dict | None]
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AgentEvent(Base):
    """What the workspace-level agents decided and did (the per-post log is PostEvent)."""
    __tablename__ = "agent_events"
    __table_args__ = (Index("ix_agent_events_ws_time", "workspace_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    agent: Mapped[str] = mapped_column(String(20))  # autopilot | analyst | distributor
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None]


class ShareTarget(Base):
    """A Facebook group (or other place) where the team shares posts by hand with the Share kit."""
    __tablename__ = "share_targets"
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id", index=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(10), default="group", server_default="group")  # group | page | other
    notes: Mapped[str | None] = mapped_column(Text)  # group rules, audience, etc. (given to the writer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ShareDraft(Base):
    __tablename__ = "share_drafts"
    __table_args__ = (UniqueConstraint("publish_job_id", "target_id"),)
    id: Mapped[uuid.UUID] = _id()
    publish_job_id: Mapped[uuid.UUID] = _fk("publish_jobs.id")
    target_id: Mapped[uuid.UUID] = _fk("share_targets.id")
    text: Mapped[str] = mapped_column(Text)
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shared_by: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CrossPost(Base):
    """A post the Distributor shared to another of the workspace's own Facebook Pages."""
    __tablename__ = "cross_posts"
    __table_args__ = (UniqueConstraint("publish_job_id", "social_account_id"),)
    id: Mapped[uuid.UUID] = _id()
    publish_job_id: Mapped[uuid.UUID] = _fk("publish_jobs.id")
    social_account_id: Mapped[uuid.UUID] = _fk("social_accounts.id")
    remote_post_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClipJob(Base):
    """One Clipper job: a long video or live stream turned into reels (pipeline/clipper.py)."""
    __tablename__ = "clip_jobs"
    __table_args__ = (Index("ix_clip_jobs_ws_time", "workspace_id", "created_at"),)
    id: Mapped[uuid.UUID] = _id()
    workspace_id: Mapped[uuid.UUID] = _fk("workspaces.id")
    brief_id: Mapped[uuid.UUID] = _fk("channel_briefs.id")
    run_id: Mapped[uuid.UUID | None] = _fk("agent_runs.id", ondelete="SET NULL")
    source_url: Mapped[str | None] = mapped_column(String(1000))
    source_key: Mapped[str | None] = mapped_column(String(300))  # uploaded file in media storage
    source_title: Mapped[str | None] = mapped_column(String(300))
    max_clips: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    max_minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    # queued | fetching | transcribing | picking | rendering | done | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    progress: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    clips: Mapped[dict | None]  # {"items": [{"item_id", "title", "start", "end", "score"}]}
    rights_confirmed_by: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

