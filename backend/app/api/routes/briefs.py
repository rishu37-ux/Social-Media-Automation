"""Channel briefs: what a channel is about and which accounts it publishes to."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.brain import AUTOPILOT_UNLOCK, add_lesson, autopilot_active, lessons, remove_lesson
from app.agents.schemas import FACEBOOK_ONLY_FORMATS, ChannelBrief, PostFormat
from app.api.deps import Principal, current_principal, require_editor
from app.db.models import ChannelBriefRow, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/briefs", tags=["briefs"])


class BriefIn(BaseModel):
    niche: str = Field(min_length=3, max_length=200)
    audience: str = Field(min_length=3, max_length=500)
    tone: str = Field(min_length=2, max_length=200)
    language: str = Field("en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    videos_per_run: int = Field(5, ge=1, le=40)  # posts per run, all formats
    style_guide: str = Field("", max_length=4000)
    banned_topics: list[str] = Field(default_factory=list, max_length=50)
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=3)
    formats: list[PostFormat] = Field(default_factory=lambda: [PostFormat.REEL], min_length=1)
    auto_publish: bool = False
    timezone: str = Field("Asia/Kolkata", max_length=64)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, v: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown timezone") from None
        return v

    @field_validator("formats")
    @classmethod
    def unique_formats(cls, v: list[PostFormat]) -> list[PostFormat]:
        return [f for f in PostFormat if f in v]  # de-duplicated, in a fixed order

    @field_validator("niche", "audience", "tone", "style_guide")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("banned_topics")
    @classmethod
    def clean_topics(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for t in (t.strip() for t in v):
            if t and t.lower() not in (o.lower() for o in out):
                out.append(t[:100])
        return out


def _out(row: ChannelBriefRow) -> dict:
    b = row.brief
    return {
        "id": str(row.id),
        "niche": b.get("niche"),
        "audience": b.get("audience"),
        "tone": b.get("tone"),
        "language": b.get("language", "en"),
        "platforms": b.get("platforms", []),
        "videos_per_run": b.get("videos_per_run", 5),
        "banned_topics": b.get("banned_topics", []),
        "style_guide": b.get("style_guide", ""),
        "formats": b.get("formats", ["reel"]),
        "account_ids": [str(a) for a in row.account_ids],
        "auto_publish": row.auto_publish,
        "timezone": b.get("timezone", "Asia/Kolkata"),
        # Earned autopilot and the page brain (agents/brain.py)
        "approval_streak": row.approval_streak,
        "autopilot_unlock": AUTOPILOT_UNLOCK,
        "autopilot_active": autopilot_active(row.auto_publish, row.approval_streak),
        "lessons": lessons(row.brain),
    }


@router.get("")
async def list_briefs(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(ChannelBriefRow).where(ChannelBriefRow.workspace_id == p.workspace_id,
                                        ChannelBriefRow.deleted_at.is_(None))
                                 .order_by(ChannelBriefRow.id))).scalars().all()
    return [_out(r) for r in rows]


async def _validated(db: AsyncSession, body: BriefIn, p: Principal) -> tuple[ChannelBrief, list[SocialAccount]]:
    accounts = (await db.execute(select(SocialAccount).where(
        SocialAccount.id.in_(body.account_ids), SocialAccount.workspace_id == p.workspace_id,
    ))).scalars().all()
    if len(accounts) != len(set(body.account_ids)):
        raise HTTPException(400, "One or more selected accounts aren't connected to this workspace.")
    platforms = [a.platform for a in accounts]
    if len(platforms) != len(set(platforms)):
        raise HTTPException(400, "Pick at most one account per platform; the Publisher posts to one account each.")
    if any(a.status != "active" for a in accounts):
        raise HTTPException(400, "Reconnect the selected accounts that need it before using them in a brief.")
    if PostFormat.CAROUSEL in body.formats and not set(platforms) & {"facebook", "instagram"}:
        raise HTTPException(400, "Carousels publish to Instagram and Facebook: select one of those accounts.")
    facebook_only = [f.value for f in body.formats if f in FACEBOOK_ONLY_FORMATS]
    if facebook_only and "facebook" not in platforms:
        raise HTTPException(400, f"{', '.join(facebook_only)} posts publish to Facebook: select a Facebook Page.")
    brief = ChannelBrief(
        niche=body.niche, audience=body.audience, tone=body.tone, language=body.language,
        platforms=sorted(platforms), formats=body.formats, videos_per_run=body.videos_per_run,
        style_guide=body.style_guide, banned_topics=body.banned_topics, timezone=body.timezone,
    )
    return brief, list(accounts)


async def _get_live(db: AsyncSession, brief_id: uuid.UUID, p: Principal) -> ChannelBriefRow:
    row = await db.get(ChannelBriefRow, brief_id, with_for_update=True)
    if row is None or row.workspace_id != p.workspace_id or row.deleted_at is not None:
        raise HTTPException(404, "brief not found")
    return row


@router.post("", status_code=201)
async def create_brief(body: BriefIn, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        brief, accounts = await _validated(db, body, p)
        row = ChannelBriefRow(workspace_id=p.workspace_id, brief=brief.model_dump(mode="json"),
                              account_ids=[a.id for a in accounts], auto_publish=body.auto_publish)
        db.add(row)
        await db.commit()
        return _out(row)


@router.put("/{brief_id}")
async def update_brief(brief_id: uuid.UUID, body: BriefIn, p: Principal = Depends(current_principal)):
    """Replace a brief's settings. Applies to new runs; account and auto-publish
    changes also apply to videos from earlier runs that haven't published yet."""
    require_editor(p)
    async with SessionLocal() as db:
        row = await _get_live(db, brief_id, p)
        brief, accounts = await _validated(db, body, p)
        row.brief = brief.model_dump(mode="json")
        row.account_ids = [a.id for a in accounts]
        row.auto_publish = body.auto_publish
        await db.commit()
        return _out(row)


@router.delete("/{brief_id}", status_code=204)
async def delete_brief(brief_id: uuid.UUID, p: Principal = Depends(current_principal)) -> None:
    """Soft delete: the brief disappears and can't start runs; its history stays."""
    require_editor(p)
    async with SessionLocal() as db:
        row = await _get_live(db, brief_id, p)
        row.deleted_at = datetime.now(UTC)
        await db.commit()


class LessonIn(BaseModel):
    text: str = Field(min_length=3, max_length=300)


@router.post("/{brief_id}/lessons", status_code=201)
async def add_page_lesson(brief_id: uuid.UUID, body: LessonIn, p: Principal = Depends(current_principal)):
    """Teach this page's brain a rule yourself (the agents follow it from the next post on)."""
    require_editor(p)
    async with SessionLocal() as db:
        row = await _get_live(db, brief_id, p)
        row.brain = add_lesson(row.brain, body.text, "you")
        await db.commit()
        return _out(row)


@router.delete("/{brief_id}/lessons/{lesson_id}")
async def delete_page_lesson(brief_id: uuid.UUID, lesson_id: str, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        row = await _get_live(db, brief_id, p)
        row.brain = remove_lesson(row.brain, lesson_id)
        await db.commit()
        return _out(row)

