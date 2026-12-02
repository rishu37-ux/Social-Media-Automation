
from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import Principal, current_principal
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/daily")
async def daily(days: int = 30, platform: str | None = None, p: Principal = Depends(current_principal)):
    """Daily views per platform (TimescaleDB time_bucket over the latest snapshot per post per day)."""
    sql = text("""
        WITH latest AS (
          SELECT time_bucket('1 day', pm.time) AS day, pm.publish_job_id,
                 last((pm.metrics->>'views')::float, pm.time) AS views
          FROM post_metrics pm
          JOIN publish_jobs pj ON pj.id = pm.publish_job_id
          JOIN social_accounts sa ON sa.id = pj.social_account_id
          WHERE sa.workspace_id = :ws AND pm.time > now() - make_interval(days => :days)
            AND (CAST(:platform AS text) IS NULL OR pj.platform = :platform)
          GROUP BY 1, 2
        )
        SELECT l.day, pj.platform, sum(l.views) AS views
        FROM latest l JOIN publish_jobs pj ON pj.id = l.publish_job_id
        GROUP BY 1, 2 ORDER BY 1
    """)
    async with SessionLocal() as db:
        rows = (await db.execute(sql, {"ws": p.workspace_id, "days": days, "platform": platform})).all()
    return [{"day": r.day.date().isoformat(), "platform": r.platform, "views": r.views} for r in rows]
