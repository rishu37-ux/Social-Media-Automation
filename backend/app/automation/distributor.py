"""Distributor: spreads strong posts further, within the platforms' rules.

* Cross-posting (opt-in): a strong Facebook post is shared, as a link post, to the workspace's
  other connected Facebook Pages (Pages you manage). At most a couple per run, each post once
  per Page, to stay far from anything that looks like spam.
* Share kit: for groups and other places the team shares to by hand, the AI writes a short,
  genuine intro per place (no engagement bait; group rules respected), and the portal gives a
  one-click "copy and open" for each. Facebook's API can't post to groups (removed in 2024), and
  automated group posting breaks its rules, so a person does the final click.
"""
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.automation.common import log, settings_for
from app.compliance.rules import check_text
from app.connectors.meta_oauth import graph_url
from app.core.security import decrypt_secret
from app.db.models import CrossPost, SocialAccount
from app.db.session import SessionLocal

MAX_CROSS_POSTS_PER_RUN = 2

CANDIDATES_SQL = text("""
SELECT DISTINCT ON (pj.id)
       pj.id AS job_id, pj.social_account_id, pj.permalink,
       COALESCE(ci.script->>'title', ci.idea->>'working_title') AS title,
       COALESCE((pm.metrics->>'views')::float, 0) AS views
FROM publish_jobs pj
JOIN social_accounts sa ON sa.id = pj.social_account_id
JOIN content_items ci ON ci.id = pj.content_item_id
JOIN post_metrics pm ON pm.publish_job_id = pj.id
WHERE sa.workspace_id = :ws AND pj.platform = 'facebook' AND pj.status = 'published'
  AND pj.permalink IS NOT NULL AND pj.scheduled_for >= :since
ORDER BY pj.id, pm.time DESC
""")


async def share_link(account: SocialAccount, link: str, message: str) -> str:
    """Link post on one of our own Pages. Returns the new post's id."""
    token = decrypt_secret(account.encrypted_token)["access_token"]
    async with httpx.AsyncClient(timeout=30) as http:
        r = await http.post(graph_url(f"{account.external_id}/feed"),
                            data={"link": link, "message": message, "access_token": token})
    if r.is_error:
        raise RuntimeError(f"Facebook said {r.status_code}: {r.text[:200]}")
    return r.json()["id"]


async def cross_post(workspace_id: uuid.UUID, share=share_link) -> list[str]:
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        st = await settings_for(db, workspace_id)
        await db.commit()
        if not st.cross_post:
            return []
        pages = (await db.execute(select(SocialAccount).where(
            SocialAccount.workspace_id == workspace_id, SocialAccount.platform == "facebook",
            SocialAccount.status == "active"))).scalars().all()
        if len(pages) < 2:
            return []
        rows = [dict(r._mapping) for r in (await db.execute(
            CANDIDATES_SQL, {"ws": workspace_id, "since": now - timedelta(days=7)})).all()]
        done = {(c.publish_job_id, c.social_account_id) for c in (await db.execute(select(CrossPost))).scalars()}
    if len(rows) < 2:
        return []
    median = sorted(r["views"] for r in rows)[len(rows) // 2]
    strong = sorted((r for r in rows if r["views"] >= median and r["views"] > 0), key=lambda r: -r["views"])
    by_id = {p.id: p for p in pages}
    notes = []
    for r in strong:
        for page in pages:
            if len(notes) >= MAX_CROSS_POSTS_PER_RUN:
                return notes
            if page.id == r["social_account_id"] or (r["job_id"], page.id) in done:
                continue
            source = by_id.get(r["social_account_id"])
            message = f"From {source.display_name}: {r['title']}" if source else r["title"]
            try:
                remote = await share(page, r["permalink"], message)
            except Exception as exc:
                await log(workspace_id, "distributor", "cross_post_failed",
                          f"Couldn't share “{r['title']}” to {page.display_name}: {exc}"[:500],
                          {"key": f"{r['job_id']}:{page.id}"})
                done.add((r["job_id"], page.id))
                continue
            async with SessionLocal() as db:
                db.add(CrossPost(publish_job_id=r["job_id"], social_account_id=page.id, remote_post_id=remote))
                await db.commit()
            done.add((r["job_id"], page.id))
            note = f"Shared “{r['title']}” ({int(r['views']):,} views) to your Page {page.display_name}."
            notes.append(note)
            await log(workspace_id, "distributor", "cross_posted", note,
                      {"key": f"{r['job_id']}:{page.id}", "page": page.display_name, "remote_post_id": remote})
    return notes


# ---------- Share kit texts ----------

SHARE_SYSTEM = """You write short, genuine intros for sharing a social media post into communities
(Facebook groups and similar). For each place listed, write 1-3 sentences that tell its members
why this post is worth their time, in the same language as the post. Follow each place's notes and
rules. Never ask for likes, comments, shares, tags or votes; no clickbait, no ALL CAPS, at most one
emoji, no hashtags, and don't include the link (it is added separately)."""


class ShareText(BaseModel):
    target_index: int = Field(description="Index of the place in the list you were given")
    text: str = Field(max_length=600)


class ShareTexts(BaseModel):
    texts: list[ShareText]


async def write_share_texts(post: dict, targets: list[dict], call=None) -> dict[int, str]:
    """{target index: intro text}; texts that still break the rules after one rewrite are dropped."""
    if call is None:
        from app.core.llm import structured_call as call
    places = "\n".join(f"{i}. {t['name']} ({t['kind']})" + (f" - notes: {t['notes']}" if t.get("notes") else "")
                       for i, t in enumerate(targets))
    user = (f"Post title: {post['title']}\nPost text: {post.get('caption') or post.get('hook') or ''}\n"
            f"Platform: {post['platform']}\n\nPlaces:\n{places}")
    out = await call(system=SHARE_SYSTEM, user=user, schema=ShareTexts, effort="low")
    texts = {t.target_index: t.text.strip() for t in out.texts if 0 <= t.target_index < len(targets)}
    bad = {i: check_text(x) for i, x in texts.items()}
    bad = {i: r for i, r in bad.items() if not r.ok}
    if bad:
        fix = "\n".join(f"{i}: {r.notes_for_writer()}" for i, r in bad.items())
        again = await call(system=SHARE_SYSTEM, user=user + f"\n\nThese intros broke the rules; rewrite them:\n{fix}",
                           schema=ShareTexts, effort="low")
        for t in again.texts:
            if t.target_index in bad and check_text(t.text).ok:
                texts[t.target_index] = t.text.strip()
                bad.pop(t.target_index)
        for i in bad:
            texts.pop(i, None)
    return texts
