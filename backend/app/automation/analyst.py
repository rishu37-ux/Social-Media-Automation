"""Analyst: learns from post metrics which hours and formats work, and which posts are winning.

Its notes are added to the Strategist's "performance of recent posts" for the next plan, so
new posts are timed and shaped by what actually got views.
"""
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.automation.common import log, logged_since, settings_for
from app.db.session import SessionLocal

# Latest metrics snapshot of each post published in the window, with what the Analyst needs.
LATEST_SQL = text("""
SELECT DISTINCT ON (pj.id)
       pj.id AS job_id, pj.platform, pj.permalink, pj.scheduled_for, ci.format, ci.id AS item_id,
       COALESCE(ci.script->>'title', ci.idea->>'working_title') AS title,
       COALESCE((pm.metrics->>'views')::float, 0) AS views
FROM publish_jobs pj
JOIN social_accounts sa ON sa.id = pj.social_account_id
JOIN content_items ci ON ci.id = pj.content_item_id
JOIN post_metrics pm ON pm.publish_job_id = pj.id
WHERE sa.workspace_id = :ws AND pj.status = 'published' AND pj.scheduled_for >= :since
ORDER BY pj.id, pm.time DESC
""")
MIN_POSTS = 3


def learn(rows: list[dict]) -> dict:
    """Best posting hours (UTC) and formats by average views; pure, so it is easy to test."""
    by_hour, by_format = defaultdict(list), defaultdict(list)
    for r in rows:
        if r["scheduled_for"] is not None:
            by_hour[r["scheduled_for"].astimezone(UTC).hour].append(r["views"])
        by_format[r["format"]].append(r["views"])
    avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
    hours = sorted((h for h, v in by_hour.items() if len(v) >= 2), key=lambda h: -avg(by_hour[h]))[:3]
    formats = sorted(by_format, key=lambda f: -avg(by_format[f]))
    return {
        "posts_analyzed": len(rows),
        "best_hours_utc": hours,
        "top_formats": [{"format": f, "avg_views": round(avg(by_format[f])), "posts": len(by_format[f])}
                        for f in formats],
    }


def summary_text(insights: dict | None) -> str:
    """The Analyst's notes in a sentence or two, for the Strategist's prompt."""
    if not insights or insights.get("posts_analyzed", 0) < MIN_POSTS:
        return ""
    parts = []
    if insights.get("best_hours_utc"):
        parts.append("Best posting hours so far (UTC): " + ", ".join(f"{h:02d}:00" for h in insights["best_hours_utc"])
                     + ". Schedule posts at these hours where possible.")
    if insights.get("top_formats"):
        parts.append("Average views by format: " + ", ".join(
            f"{f['format']} {f['avg_views']:,} ({f['posts']} posts)" for f in insights["top_formats"]) + ".")
    return "Analyst notes: " + " ".join(parts) if parts else ""


async def analyze(workspace_id: uuid.UUID, days: int = 30) -> dict:
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        rows = [dict(r._mapping) for r in (await db.execute(
            LATEST_SQL, {"ws": workspace_id, "since": now - timedelta(days=days)})).all()]
        st = await settings_for(db, workspace_id)
        previous = st.insights or {}
        insights = {**learn(rows), "updated_at": now.isoformat()}
        st.insights = insights
        recent = [r for r in rows if r["scheduled_for"] and r["scheduled_for"] >= now - timedelta(days=7)]
        winners = sorted(recent, key=lambda r: -r["views"])[:3] if len(rows) >= MIN_POSTS else []
        new_winners = [w for w in winners if w["views"] > 0
                       and not await logged_since(db, workspace_id, "top_post", key=str(w["job_id"]))]
        await db.commit()

    if len(rows) >= MIN_POSTS and insights["best_hours_utc"] != previous.get("best_hours_utc"):
        await log(workspace_id, "analyst", "insights", summary_text(insights).removeprefix("Analyst notes: "),
                  {"best_hours_utc": insights["best_hours_utc"], "top_formats": insights["top_formats"]})
    for w in new_winners:
        await log(workspace_id, "analyst", "top_post",
                  f"Top post this week on {w['platform']}: “{w['title']}” with {int(w['views']):,} views.",
                  {"key": str(w["job_id"]), "item_id": str(w["item_id"]), "platform": w["platform"],
                   "views": w["views"], "permalink": w["permalink"]})
    return insights
