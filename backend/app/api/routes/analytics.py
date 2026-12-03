
from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import Principal, current_principal
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/daily")
async def daily(days: int = 30, platform: str | None = None, p: Principal = Depends(current_principal)):
    """Total views per platform per day, from each post's last snapshot that day.

    Plain PostgreSQL (DISTINCT ON), so it works with or without TimescaleDB.
    """
    sql = text("""
        WITH latest AS (
          SELECT DISTINCT ON (date_trunc('day', pm.time), pm.publish_job_id)
                 date_trunc('day', pm.time) AS day,
                 pj.platform,
                 (pm.metrics->>'views')::float AS views
          FROM post_metrics pm
          JOIN publish_jobs pj ON pj.id = pm.publish_job_id
          JOIN social_accounts sa ON sa.id = pj.social_account_id
          WHERE sa.workspace_id = :ws AND pm.time > now() - make_interval(days => :days)
            AND (CAST(:platform AS text) IS NULL OR pj.platform = :platform)
          ORDER BY date_trunc('day', pm.time), pm.publish_job_id, pm.time DESC
        )
        SELECT day, platform, sum(views) AS views
        FROM latest GROUP BY day, platform ORDER BY day, platform
    """)
    async with SessionLocal() as db:
        rows = (await db.execute(sql, {"ws": p.workspace_id, "days": days, "platform": platform})).all()
    return [{"day": r.day.date().isoformat(), "platform": r.platform, "views": r.views} for r in rows]
