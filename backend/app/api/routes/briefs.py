"""Channel briefs: what a channel is about and which accounts it publishes to."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.agents.schemas import ChannelBrief
from app.api.deps import Principal, current_principal, require_editor
from app.db.models import ChannelBriefRow, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/briefs", tags=["briefs"])


class BriefIn(BaseModel):
    niche: str = Field(min_length=3, max_length=200)
    audience: str = Field(min_length=3, max_length=500)
    tone: str = Field(min_length=2, max_length=200)
    language: str = Field("en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    videos_per_run: int = Field(5, ge=1, le=10)
    style_guide: str = Field("", max_length=4000)
    banned_topics: list[str] = Field(default_factory=list, max_length=50)
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=3)
    auto_publish: bool = False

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
        "account_ids": [str(a) for a in row.account_ids],
        "auto_publish": row.auto_publish,
    }


@router.get("")
async def list_briefs(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(ChannelBriefRow).where(ChannelBriefRow.workspace_id == p.workspace_id)
                                 .order_by(ChannelBriefRow.id))).scalars().all()
    return [_out(r) for r in rows]


@router.post("", status_code=201)
async def create_brief(body: BriefIn, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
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

        brief = ChannelBrief(
            niche=body.niche, audience=body.audience, tone=body.tone, language=body.language,
            platforms=sorted(platforms), videos_per_run=body.videos_per_run,
            style_guide=body.style_guide, banned_topics=body.banned_topics,
        )
        row = ChannelBriefRow(workspace_id=p.workspace_id, brief=brief.model_dump(mode="json"),
                              account_ids=[a.id for a in accounts], auto_publish=body.auto_publish)
        db.add(row)
        await db.commit()
        return _out(row)
