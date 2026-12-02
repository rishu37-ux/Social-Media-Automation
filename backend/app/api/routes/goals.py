"""Views goals, e.g. "1,000,000 views on our Facebook Page in 30 days", with daily progress.

Views are counted from our own per-post metric snapshots (synced every few hours):
the views a post gained on each day = its latest lifetime views that day minus its
latest lifetime views on an earlier day. Only posts published through Social Studio
are counted; posts made directly on Facebook don't appear in our snapshots.
"""
import math
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text

from app.api.deps import Principal, current_principal, require_editor
from app.db.models import Goal, SocialAccount
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/goals", tags=["goals"])

DAILY_VIEWS_SQL = text("""
    WITH daily AS (
      SELECT pm.publish_job_id,
             (pm.time AT TIME ZONE :tz)::date AS day,
             max((pm.metrics->>'views')::float) AS views
      FROM post_metrics pm
      JOIN publish_jobs pj ON pj.id = pm.publish_job_id
      WHERE pj.social_account_id = :account_id
        AND pm.metrics->>'views' IS NOT NULL
        AND (pm.time AT TIME ZONE :tz)::date < :end_day
      GROUP BY 1, 2
    ), gained AS (
      SELECT day, views - coalesce(lag(views) OVER (PARTITION BY publish_job_id ORDER BY day), 0) AS gained
      FROM daily
    )
    SELECT day, sum(greatest(gained, 0)) AS views
    FROM gained WHERE day >= :start_day
    GROUP BY day ORDER BY day
""")


class GoalIn(BaseModel):
    social_account_id: uuid.UUID
    target: int = Field(1_000_000, ge=1_000, le=10_000_000_000)
    starts_on: date
    days: int = Field(30, ge=7, le=90)
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def valid_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone {v!r}") from exc
        return v


def progress(goal: Goal, daily: dict[date, float], today: date) -> dict:
    """Pure pace maths, separated from the SQL so it can be tested on its own."""
    ends_on = goal.starts_on + timedelta(days=goal.days - 1)
    last = min(today, ends_on)
    series = []
    d = goal.starts_on
    while d <= last:
        series.append({"day": d.isoformat(), "views": int(daily.get(d, 0))})
        d += timedelta(days=1)
    views = sum(p["views"] for p in series)
    elapsed = max(0, min(goal.days, (today - goal.starts_on).days + 1))  # days started, today included
    days_left = max(0, (ends_on - today).days + 1) if today >= goal.starts_on else goal.days
    remaining = max(0, goal.target - views)

    if views >= goal.target:
        status = "reached"
    elif today < goal.starts_on:
        status = "not_started"
    elif today > ends_on:
        status = "missed"
    else:
        status = "on_track" if views / max(elapsed, 1) * goal.days >= goal.target else "behind"
    return {
        "starts_on": goal.starts_on.isoformat(),
        "ends_on": ends_on.isoformat(),
        "views": views,
        "remaining": remaining,
        "days_elapsed": elapsed,
        "days_left": days_left,
        # what each remaining day (today included) needs to average to hit the target
        "required_per_day": math.ceil(remaining / days_left) if days_left and remaining else 0,
        "target_per_day": math.ceil(goal.target / goal.days),
        "projected": round(views / elapsed * goal.days) if elapsed else 0,
        "status": status,
        "daily": series,
    }


async def _goal_out(db, goal: Goal, account: SocialAccount) -> dict:
    tz = ZoneInfo(goal.timezone)
    today = datetime.now(tz).date()
    rows = (await db.execute(DAILY_VIEWS_SQL, {
        "tz": goal.timezone, "account_id": goal.social_account_id, "start_day": goal.starts_on,
        "end_day": goal.starts_on + timedelta(days=goal.days),
    })).all()
    return {
        "id": str(goal.id), "metric": goal.metric, "target": goal.target, "days": goal.days,
        "timezone": goal.timezone,
        "account": {"id": str(account.id), "platform": account.platform, "display_name": account.display_name},
        **progress(goal, {r.day: r.views for r in rows}, today),
    }


@router.get("")
async def list_goals(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(Goal, SocialAccount).join(SocialAccount, SocialAccount.id == Goal.social_account_id)
            .where(Goal.workspace_id == p.workspace_id).order_by(Goal.created_at.desc())
        )).all()
        return [await _goal_out(db, g, a) for g, a in rows]


@router.post("", status_code=201)
async def create_goal(body: GoalIn, p: Principal = Depends(current_principal)):
    require_editor(p)
    async with SessionLocal() as db:
        account = await db.get(SocialAccount, body.social_account_id)
        if account is None or account.workspace_id != p.workspace_id:
            raise HTTPException(400, "That account isn't connected to this workspace.")
        if body.starts_on < datetime.now(ZoneInfo(body.timezone)).date() - timedelta(days=body.days):
            raise HTTPException(400, "That goal would already be over; pick a later start date.")
        goal = Goal(workspace_id=p.workspace_id, social_account_id=account.id, target=body.target,
                    starts_on=body.starts_on, days=body.days, timezone=body.timezone)
        db.add(goal)
        await db.commit()
        return await _goal_out(db, goal, account)


@router.delete("/{goal_id}", status_code=204)
async def delete_goal(goal_id: uuid.UUID, p: Principal = Depends(current_principal)) -> None:
    require_editor(p)
    async with SessionLocal() as db:
        goal = await db.get(Goal, goal_id)
        if goal is None or goal.workspace_id != p.workspace_id:
            raise HTTPException(404, "goal not found")
        await db.delete(goal)
        await db.commit()
