"""Migrations + repository SQL against a real PostgreSQL (needs TEST_DATABASE_URL).

The database is reset to an empty schema at the start of the module.
"""
import asyncio
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
BACKEND = Path(__file__).resolve().parents[1]


def alembic(*args: str) -> str:
    out = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, capture_output=True, text=True,
                         env={**os.environ, "DATABASE_URL": os.environ["TEST_DATABASE_URL"]})
    assert out.returncode == 0, out.stderr
    return out.stdout + out.stderr


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def fresh_schema():
    alembic("downgrade", "base")
    alembic("upgrade", "head")
    yield


def test_round_trip_and_no_drift():
    alembic("downgrade", "base")
    alembic("upgrade", "head")
    assert "No new upgrade operations detected" in alembic("check")


def test_users_workspaces_roles():
    from app.db import repo

    uid = run(repo.get_or_create_user("user_1"))
    assert run(repo.get_or_create_user("user_1")) == uid  # idempotent
    ws = run(repo.create_workspace(uid, "Space Facts"))
    assert run(repo.get_role(uid, uuid.UUID(ws["id"]))) == "owner"
    assert run(repo.get_role(uid, uuid.uuid4())) is None
    other = run(repo.get_or_create_user("user_2"))
    assert run(repo.get_role(other, uuid.UUID(ws["id"]))) is None
    assert [w["name"] for w in run(repo.list_workspaces(uid))] == ["Space Facts"]


async def _seed():
    """workspace -> brief -> run -> item -> publish job -> 2 metric snapshots."""
    from app.core.security import encrypt_secret
    from app.db import models as m
    from app.db.session import SessionLocal

    async with SessionLocal() as db:
        ws = m.Workspace(name="Seed")
        db.add(ws)
        await db.flush()
        acct = m.SocialAccount(workspace_id=ws.id, platform="youtube", external_id="UC1", display_name="Ch",
                               encrypted_token=encrypt_secret({"refresh_token": "r"}))
        db.add(acct)
        await db.flush()
        brief = m.ChannelBriefRow(workspace_id=ws.id, brief={"niche": "space"}, account_ids=[acct.id])
        db.add(brief)
        await db.flush()
        ar = m.AgentRun(brief_id=brief.id)
        db.add(ar)
        await db.flush()
        item = m.ContentItem(run_id=ar.id, idea={"working_title": "Black holes"},
                             script={"title": "Black holes in 30s"}, status="awaiting_approval")
        db.add(item)
        await db.flush()
        db.add(m.MediaAsset(content_item_id=item.id, kind="video", s3_key="renders/x/final.mp4"))
        await db.commit()
        return ws.id, acct.id, brief.id, item.id


def test_publish_flow_metrics_and_cascade(monkeypatch):
    from sqlalchemy import func, select, text

    from app.agents.schemas import Platform
    from app.connectors.base import PublishResult
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    ws_id, acct_id, brief_id, item_id = run(_seed())
    iid = str(item_id)

    # account lookup through brief.account_ids (ARRAY ANY join)
    assert run(repo.get_account_for_item(iid, Platform.YOUTUBE)).id == acct_id
    with pytest.raises(LookupError):
        run(repo.get_account_for_item(iid, Platform.INSTAGRAM))

    # publish job upsert keyed on idempotency key
    run(repo.record_publish_error(iid, Platform.YOUTUBE, "quota"))
    run(repo.record_publish(iid, Platform.YOUTUBE, PublishResult(remote_id="vid1", status="scheduled")))
    job = run(repo.get_publish_job(iid, Platform.YOUTUBE))
    assert (job.remote_post_id, job.status, job.error) == ("vid1", "scheduled", None)

    async def add_metrics():
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            db.add(m.PostMetric(time=now - timedelta(hours=2), publish_job_id=job.id, metrics={"views": 10}))
            db.add(m.PostMetric(time=now, publish_job_id=job.id, metrics={"views": 25, "likes": 3}))
            await db.commit()
    run(add_metrics())

    summary = run(repo.recent_performance_summary(str(brief_id)))
    assert "Black holes in 30s | youtube | 25 | 3" in summary

    # analytics route SQL (portable, no Timescale functions)
    from app.api.deps import Principal
    from app.api.routes import analytics
    p = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="viewer")
    rows = run(analytics.daily(days=30, platform=None, p=p))
    assert rows[-1]["platform"] == "youtube" and rows[-1]["views"] == 25

    # approvals route query
    from app.api.routes import runs
    # presigning needs AWS credentials, which CI doesn't have; the URL itself isn't under test
    monkeypatch.setattr(runs, "presigned_get_url", lambda key, expires_s: f"https://s3.test/{key}")
    pending = run(runs.pending_approvals(p))
    assert [x["id"] for x in pending] == [iid]
    assert pending[0]["preview_url"] == "https://s3.test/renders/x/final.mp4"

    # deleting the workspace removes everything under it
    async def delete_ws():
        async with SessionLocal() as db:
            await db.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws_id})
            await db.commit()
            return (await db.execute(select(func.count()).select_from(m.PostMetric))).scalar()
    assert run(delete_ws()) == 0


def test_oauth_account_upsert_reconnects():
    from sqlalchemy import select

    from app.api.routes.accounts import _save_accounts
    from app.core.security import decrypt_secret
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_upsert"))
    ws = run(repo.create_workspace(uid, "Upsert"))["id"]
    acct = {"platform": "facebook", "external_id": "page1", "display_name": "Old", "token": {"access_token": "a"}}
    run(_save_accounts(ws, [acct]))
    run(_save_accounts(ws, [acct | {"display_name": "New", "token": {"access_token": "b"}}]))

    async def load():
        async with SessionLocal() as db:
            return (await db.execute(select(m.SocialAccount).where(
                m.SocialAccount.workspace_id == uuid.UUID(ws)))).scalars().all()
    rows = run(load())
    assert len(rows) == 1 and rows[0].display_name == "New"
    assert decrypt_secret(rows[0].encrypted_token) == {"access_token": "b"}

    from app.api.deps import Principal
    from app.api.routes.accounts import list_accounts
    p = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=uuid.UUID(ws), role="viewer")
    listed = run(list_accounts(p))
    assert listed == [{"id": str(rows[0].id), "platform": "facebook", "display_name": "New", "status": "active"}]
    assert "encrypted_token" not in listed[0]


def test_delete_clerk_user():
    from sqlalchemy import select

    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    alice = run(repo.get_or_create_user("user_alice"))
    bob = run(repo.get_or_create_user("user_bob"))
    solo = uuid.UUID(run(repo.create_workspace(alice, "Alice solo"))["id"])
    shared = uuid.UUID(run(repo.create_workspace(alice, "Shared"))["id"])
    bobs = uuid.UUID(run(repo.create_workspace(bob, "Bob only"))["id"])

    async def setup():
        async with SessionLocal() as db:
            db.add(m.Membership(user_id=bob, workspace_id=shared, role="editor"))
            db.add(m.SocialAccount(workspace_id=solo, platform="facebook", external_id="p", display_name="P",
                                   encrypted_token="x"))
            await db.commit()
    run(setup())

    assert run(repo.delete_user_by_clerk_id("user_alice")) == {"user_deleted": True, "workspaces_deleted": 1}
    assert run(repo.delete_user_by_clerk_id("user_alice")) == {"user_deleted": False, "workspaces_deleted": 0}

    async def state():
        async with SessionLocal() as db:
            ws = set((await db.execute(select(m.Workspace.id))).scalars())
            users = set((await db.execute(select(m.User.clerk_user_id))).scalars())
            accts = (await db.execute(select(m.SocialAccount).where(m.SocialAccount.workspace_id == solo))).all()
            return ws, users, accts
    ws, users, accts = run(state())
    assert solo not in ws and shared in ws and bobs in ws   # only the sole-member workspace goes
    assert "user_alice" not in users and "user_bob" in users
    assert accts == []                                       # its OAuth tokens are gone too
    assert run(repo.get_role(bob, shared)) == "editor"


@pytest.mark.skipif(os.getenv("REQUIRE_TIMESCALE") != "1", reason="TimescaleDB not required in this run")
def test_post_metrics_is_hypertable():
    from sqlalchemy import text

    from app.db.session import SessionLocal

    async def check():
        async with SessionLocal() as db:
            return (await db.execute(text(
                "SELECT count(*) FROM timescaledb_information.hypertables WHERE hypertable_name = 'post_metrics'"
            ))).scalar()
    assert run(check()) == 1


def test_list_runs_and_briefs():
    from app.agents.schemas import Platform
    from app.api.deps import Principal
    from app.api.routes import runs
    from app.connectors.base import PublishResult
    from app.db import repo

    ws_id, _, brief_id, item_id = run(_seed())
    run(repo.record_publish(str(item_id), Platform.YOUTUBE, PublishResult(remote_id="v9", status="scheduled")))
    p = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="viewer")

    listed = run(runs.list_runs(limit=20, p=p))
    assert len(listed) == 1 and listed[0]["niche"] == "space"
    item = listed[0]["items"][0]
    assert (item["id"], item["title"], item["status"]) == (str(item_id), "Black holes in 30s", "awaiting_approval")
    assert item["publish"][0]["platform"] == "youtube" and item["publish"][0]["status"] == "scheduled"
    from app.api.routes import briefs
    assert [b["id"] for b in run(briefs.list_briefs(p))] == [str(brief_id)]

    other = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=uuid.uuid4(), role="viewer")
    assert run(runs.list_runs(limit=20, p=other)) == []  # scoped to the workspace


def test_create_brief():
    from fastapi import HTTPException
    from pydantic import ValidationError

    from app.api.deps import Principal
    from app.api.routes import briefs
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_briefs"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Briefs"))["id"])
    other_ws = uuid.UUID(run(repo.create_workspace(uid, "Other"))["id"])

    async def add(workspace, platform, ext, status="active"):
        async with SessionLocal() as db:
            a = m.SocialAccount(workspace_id=workspace, platform=platform, external_id=ext, display_name=ext,
                                encrypted_token="x", status=status)
            db.add(a)
            await db.commit()
            return a.id
    yt, ig, ig2 = run(add(ws, "youtube", "yt")), run(add(ws, "instagram", "ig")), run(add(ws, "instagram", "ig2"))
    foreign, stale = run(add(other_ws, "facebook", "fb")), run(add(ws, "facebook", "fb2", status="reauth_required"))

    editor = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="editor")
    body = dict(niche="  Deep-sea creatures ", audience="Curious adults 18-34", tone="Calm, awed",
                banned_topics=["gore", " Gore ", ""], account_ids=[str(yt), str(ig)])
    created = run(briefs.create_brief(briefs.BriefIn(**body), editor))
    assert created["niche"] == "Deep-sea creatures"
    assert created["platforms"] == ["instagram", "youtube"]          # derived from the accounts
    assert created["banned_topics"] == ["gore"]                     # trimmed and de-duplicated
    assert [b["id"] for b in run(briefs.list_briefs(editor))] == [created["id"]]

    def rejected(status, **overrides):
        with pytest.raises(HTTPException) as e:
            run(briefs.create_brief(briefs.BriefIn(**(body | overrides)), editor))
        assert e.value.status_code == status
    rejected(400, account_ids=[str(yt), str(foreign)])   # account from another workspace
    rejected(400, account_ids=[str(ig), str(ig2)])       # two accounts on one platform
    rejected(400, account_ids=[str(stale)])              # needs reconnecting
    rejected(400, formats=["reel", "photo"])             # photo posts need a Facebook Page
    assert created["formats"] == ["reel"]                # default
    viewer = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="viewer")
    with pytest.raises(HTTPException) as e:
        run(briefs.create_brief(briefs.BriefIn(**body), viewer))
    assert e.value.status_code == 403
    for bad in ({"account_ids": []}, {"videos_per_run": 0}, {"niche": "x"}, {"language": "english"}):
        with pytest.raises(ValidationError):
            briefs.BriefIn(**(body | bad))


def test_update_and_delete_brief():
    from fastapi import HTTPException

    from app.api.deps import Principal
    from app.api.routes import briefs, runs
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_edit"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Edit"))["id"])

    async def add(platform, ext):
        async with SessionLocal() as db:
            a = m.SocialAccount(workspace_id=ws, platform=platform, external_id=ext, display_name=ext,
                                encrypted_token="x")
            db.add(a)
            await db.commit()
            return a.id
    yt, fb = run(add("youtube", "yt-e")), run(add("facebook", "fb-e"))
    editor = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="editor")
    body = dict(niche="Bridges", audience="Engineers", tone="Dry", account_ids=[str(yt)])
    created = run(briefs.create_brief(briefs.BriefIn(**body), editor))
    bid = uuid.UUID(created["id"])

    updated = run(briefs.update_brief(bid, briefs.BriefIn(**(body | {
        "niche": "Famous bridges", "account_ids": [str(yt), str(fb)], "auto_publish": True,
        "style_guide": "Metric units only"})), editor))
    assert updated["id"] == created["id"] and updated["niche"] == "Famous bridges"
    assert updated["platforms"] == ["facebook", "youtube"] and updated["auto_publish"] is True
    assert updated["style_guide"] == "Metric units only"

    # a run made from the brief survives its deletion
    async def add_run():
        async with SessionLocal() as db:
            r = m.AgentRun(brief_id=bid)
            db.add(r)
            await db.commit()
            return r.id
    run_id = run(add_run())

    viewer = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="viewer")
    stranger = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=uuid.uuid4(), role="owner")
    for who, status in ((viewer, 403), (stranger, 404)):
        with pytest.raises(HTTPException) as e:
            run(briefs.delete_brief(bid, who))
        assert e.value.status_code == status

    run(briefs.delete_brief(bid, editor))
    assert run(briefs.list_briefs(editor)) == []
    for call in (lambda: briefs.delete_brief(bid, editor),
                 lambda: briefs.update_brief(bid, briefs.BriefIn(**body), editor),
                 lambda: runs.create_run(bid, editor)):
        with pytest.raises(HTTPException) as e:
            run(call())
        assert e.value.status_code == 404

    listed = run(runs.list_runs(limit=20, p=editor))
    assert [r["id"] for r in listed] == [str(run_id)] and listed[0]["niche"] == "Famous bridges"


def test_goal_progress_from_snapshots():
    """Views gained per day come from per-post lifetime snapshots, in the goal's time zone."""
    from datetime import date, time
    from zoneinfo import ZoneInfo

    from fastapi import HTTPException

    from app.api.deps import Principal
    from app.api.routes import goals
    from app.db import models as m
    from app.db.session import SessionLocal

    ws_id, acct_id, _, item_id = run(_seed())
    p = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="editor")
    ist = ZoneInfo("Asia/Kolkata")
    today = datetime.now(ist).date()
    start = today - timedelta(days=2)

    async def snapshots():
        async with SessionLocal() as db:
            old = m.PublishJob(content_item_id=item_id, social_account_id=acct_id, platform="youtube",
                               idempotency_key=f"{item_id}:old", remote_post_id="v-old", status="published")
            db.add(old)
            await db.flush()

            def at(d, hh, views, job=old.id):
                db.add(m.PostMetric(time=datetime.combine(d, time(hh), ist), publish_job_id=job,
                                    metrics={"views": views}))
            at(start - timedelta(days=1), 12, 1_000)   # before the goal: baseline only
            at(start, 9, 1_500)                         # +500 on day 1
            at(start, 23, 2_000)                        # day 1 total +1,000 (23:00 IST is still day 1)
            at(start + timedelta(days=1), 10, 2_000)    # +0
            at(today, 8, 5_000)                         # +3,000 today
            await db.commit()
    run(snapshots())

    created = run(goals.create_goal(goals.GoalIn(social_account_id=acct_id, target=10_000, starts_on=start,
                                                 timezone="Asia/Kolkata"), p))
    assert [d["views"] for d in created["daily"]] == [1_000, 0, 3_000]
    assert created["views"] == 4_000 and created["days_elapsed"] == 3 and created["status"] == "on_track"
    assert [g["id"] for g in run(goals.list_goals(p))] == [created["id"]]

    other_ws = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=uuid.uuid4(),
                         role="editor")
    for call, status in ((lambda: goals.create_goal(goals.GoalIn(social_account_id=acct_id, starts_on=start), other_ws), 400),
                         (lambda: goals.delete_goal(uuid.UUID(created["id"]), other_ws), 404),
                         (lambda: goals.create_goal(goals.GoalIn(social_account_id=acct_id, starts_on=date(2020, 1, 1)), p), 400)):
        with pytest.raises(HTTPException) as e:
            run(call())
        assert e.value.status_code == status
    run(goals.delete_goal(uuid.UUID(created["id"]), p))
    assert run(goals.list_goals(p)) == []


def test_scheduler_claims_each_due_job_once():
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    _, acct_id, _, item_id = run(_seed())
    now = datetime.now(UTC)

    async def jobs():
        async with SessionLocal() as db:
            for key, when, status in (("due", now - timedelta(minutes=1), "queued"),
                                      ("later", now + timedelta(hours=2), "queued"),
                                      ("done", now - timedelta(hours=1), "published")):
                db.add(m.PublishJob(content_item_id=item_id, social_account_id=acct_id, platform="facebook",
                                    idempotency_key=f"{item_id}:{key}", scheduled_for=when, status=status,
                                    request={"k": key}))
            await db.commit()
    run(jobs())

    async def claim_twice_concurrently():
        return await asyncio.gather(repo.claim_due_jobs(), repo.claim_due_jobs())
    a, b = run(claim_twice_concurrently())
    assert len(a) + len(b) == 1  # SKIP LOCKED: the due job goes to exactly one dispatcher
    assert run(repo.claim_due_jobs()) == []


def test_text_posts_in_approvals_and_assets_replaced(monkeypatch):
    from app.agents.schemas import RenderedAsset
    from app.api.deps import Principal
    from app.api.routes import runs
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    ws_id, _, _, item_id = run(_seed())  # seed item already has one video asset

    async def add_text_item():
        async with SessionLocal() as db:
            run_row = (await db.execute(m.ContentItem.__table__.select().where(m.ContentItem.id == item_id))).first()
            t = m.ContentItem(run_id=run_row.run_id, idea={"working_title": "Q"}, format="text",
                              script={"title": "Q", "caption": "What would you ask an astronaut?"},
                              status="awaiting_approval")
            db.add(t)
            await db.commit()
            return t.id
    text_id = run(add_text_item())
    # re-rendering the video (a revision) must not duplicate its approval card
    run(repo.save_asset(str(item_id), RenderedAsset(media_type="video", media_s3_key="renders/x/final.mp4",
                                                    thumbnail_s3_key="renders/x/thumb.jpg")))
    monkeypatch.setattr(runs, "presigned_get_url", lambda key, expires_s: f"https://s3.test/{key}")
    p = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="viewer")
    pending = {x["id"]: x for x in run(runs.pending_approvals(p))}
    assert set(pending) == {str(item_id), str(text_id)}
    assert pending[str(text_id)]["media_type"] == "none" and pending[str(text_id)]["preview_url"] is None
    assert pending[str(text_id)]["format"] == "text" and pending[str(item_id)]["media_type"] == "video"


def test_rules_report_blocks_approval_and_duplicates_found():
    from fastapi import HTTPException

    from app.api.deps import Principal
    from app.api.routes import runs
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    ws_id, _, _, item_id = run(_seed())  # seed item: "Black holes in 30s", awaiting approval

    async def add_sibling():
        async with SessionLocal() as db:
            seed = await db.get(m.ContentItem, item_id)
            other = m.ContentItem(run_id=seed.run_id, idea={"working_title": "x"}, format="text",
                                  script={"title": "Old", "caption": "A caption we already used once."})
            db.add(other)
            await db.commit()
            return other.id
    run(add_sibling())
    texts = run(repo.previous_post_texts(str(item_id)))
    assert "A caption we already used once." in texts and "Black holes in 30s" not in texts  # excludes itself

    report = {"ok": False, "issues": [{"code": "engagement_bait_tag", "severity": "block",
                                        "message": "Engagement bait (tag baiting).", "excerpt": "tag a friend"}]}
    run(repo.save_compliance(str(item_id), report))
    editor = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="editor")
    with pytest.raises(HTTPException) as e:
        run(runs.decide(item_id, runs.Decision(decision="approved"), editor))
    assert e.value.status_code == 409 and "tag baiting" in e.value.detail

    async def status():
        async with SessionLocal() as db:
            return (await db.get(m.ContentItem, item_id)).status
    assert run(status()) == "awaiting_approval"  # refused before anything changed


def test_portal_settings_admin_and_checklist(monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy import select, text

    from app.api.deps import AuthUser, Principal, require_admin
    from app.api.routes import settings as st
    from app.core import integrations
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    async def reset_admins():
        async with SessionLocal() as db:
            await db.execute(text("UPDATE users SET is_admin = false"))
            await db.execute(text("DELETE FROM app_settings"))
            await db.commit()
    run(reset_admins())
    first, first_admin = run(repo.get_or_create_user_with_role("user_first"))
    second, second_admin = run(repo.get_or_create_user_with_role("user_second"))
    assert first_admin is True and second_admin is False
    assert run(repo.get_or_create_user_with_role("user_first")) == (first, True)  # stays admin

    admin = AuthUser(user_id=first, clerk_user_id="user_first", session_id=None, is_admin=True)
    with pytest.raises(HTTPException) as e:
        run(require_admin(AuthUser(user_id=second, clerk_user_id="user_second", session_id=None)))
    assert e.value.status_code == 403

    monkeypatch.setattr(integrations.get_settings(), "pexels_api_key", "env-pexels-key")
    integrations.invalidate_cache()
    view = run(st.update_settings(st.SettingsUpdate(values={"anthropic_api_key": "sk-ant-secret-1234",
                                                             "s3_bucket": "my-media"}), admin))
    fields = {f["key"]: f for g in view for f in g["fields"]}
    assert fields["anthropic_api_key"] == {**fields["anthropic_api_key"], "source": "portal", "preview": "••••1234"}
    assert fields["s3_bucket"]["preview"] == "my-media"                       # non-secret shown in full
    assert fields["pexels_api_key"]["source"] == "server"                     # .env fallback
    assert integrations.setting("anthropic_api_key") == "sk-ant-secret-1234"

    async def stored():
        async with SessionLocal() as db:
            return (await db.execute(select(m.AppSetting.encrypted_value)
                                     .where(m.AppSetting.key == "anthropic_api_key"))).scalar_one()
    assert "sk-ant" not in run(stored())                                       # encrypted at rest

    run(st.update_settings(st.SettingsUpdate(values={"anthropic_api_key": ""}), admin))  # clear
    assert integrations.source("anthropic_api_key") in ("none", "server")
    with pytest.raises(HTTPException):
        run(st.update_settings(st.SettingsUpdate(values={"not_a_setting": "x"}), admin))

    if integrations.source("anthropic_api_key") == "none":
        assert run(st.test_group("ai", admin))["ok"] is False
    with pytest.raises(HTTPException):  # dropdown settings only take their listed values
        run(st.update_settings(st.SettingsUpdate(values={"ai_provider": "skynet"}), admin))
    with pytest.raises(HTTPException):
        run(st.update_settings(st.SettingsUpdate(values={"ai_base_url": "ftp://x"}), admin))
    run(st.update_settings(st.SettingsUpdate(values={"ai_provider": "gemini"}), admin))
    assert run(st.test_group("ai", admin)) == {"ok": False, "message": "Add your Gemini (Google) API key"}
    assert run(st.ai_models("gemini", admin)) == {"models": [], "message": "Add your Gemini (Google) API key"}
    assert [p["id"] for p in run(st.ai_providers(admin))][:3] == ["anthropic", "openai", "gemini"]
    run(st.update_settings(st.SettingsUpdate(values={"ai_provider": None}), admin))
    assert run(st.test_group("google", admin))["ok"] is False

    ws = uuid.UUID(run(repo.create_workspace(first, "Setup ws"))["id"])
    p = Principal(user_id=first, clerk_user_id="user_first", session_id=None, workspace_id=ws, role="owner",
                  is_admin=True)
    checklist = run(st.setup_checklist(p))
    steps = {s["id"]: s for s in checklist["steps"]}
    assert steps["pexels"]["done"] is True and steps["facebook"]["done"] is False and steps["music"]["optional"]
    assert checklist["redirect_urls"]["meta"].endswith("/api/accounts/meta/callback") and checklist["is_admin"]
    run(reset_admins())
    integrations.invalidate_cache()


def test_music_library(monkeypatch, tmp_path):
    import io
    import shutil
    import subprocess

    from fastapi import HTTPException
    from starlette.datastructures import UploadFile

    from app.api.deps import AuthUser
    from app.api.routes import music as music_api
    from app.pipeline import music, storage

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    uploaded, deleted = [], []
    monkeypatch.setattr(storage, "upload_file", lambda path, key, ct: uploaded.append(key) or key)
    monkeypatch.setattr(storage, "delete_object", lambda key: deleted.append(key))
    from app.db import repo
    admin_id = run(repo.get_or_create_user("user_music_admin"))
    admin = AuthUser(user_id=admin_id, clerk_user_id="user_music_admin", session_id=None, is_admin=True)

    src = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=4",
                    str(src)], check=True)

    def upload(**kw):
        f = UploadFile(file=io.BytesIO(src.read_bytes()), filename="tone.wav")
        args = dict(file=f, title="Night Drive", mood="calm", source="Epidemic Sound",
                    license="Epidemic Sound Personal licence #12345", artist="", attribution="", source_page="",
                    user=admin) | kw
        return run(music_api.upload_track(**args))

    with pytest.raises(HTTPException) as e:
        upload(license="")
    assert e.value.status_code == 400 and uploaded == []
    with pytest.raises(HTTPException):
        upload(mood="sad")

    track = upload()
    assert track["title"] == "Night Drive" and 3.5 < track["duration_s"] < 4.5 and uploaded[0].startswith("music/night-drive-")
    listed = run(music_api.list_tracks(admin))
    assert [t["id"] for t in listed] == [track["id"]]

    picked = music.pick_track("calm", 2)
    assert picked.file == uploaded[0] and picked.license.startswith("Epidemic Sound")

    run(music_api.delete_track(__import__("uuid").UUID(track["id"]), admin))
    assert deleted == uploaded and run(music_api.list_tracks(admin)) == []
    assert music.pick_track("calm", 2) is None  # empty library: voice-only videos


def test_platform_funnel_and_scheduled_posts_go_live():
    from app.api.deps import Principal
    from app.api.routes import platforms
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_funnel"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Funnel ws"))["id"])
    now = datetime.now(UTC)

    async def seed():
        async with SessionLocal() as db:
            fb = m.SocialAccount(workspace_id=ws, platform="facebook", external_id="pg", display_name="Page",
                                 encrypted_token="x")
            ig = m.SocialAccount(workspace_id=ws, platform="instagram", external_id="ig", display_name="@ig",
                                 encrypted_token="x")
            db.add_all([fb, ig])
            await db.flush()
            brief = m.ChannelBriefRow(workspace_id=ws, brief={"niche": "n"}, account_ids=[fb.id, ig.id])
            db.add(brief)
            await db.flush()
            ar = m.AgentRun(brief_id=brief.id)
            db.add(ar)
            await db.flush()

            def item(status, platforms_, fmt="reel"):
                it = m.ContentItem(run_id=ar.id, idea={"working_title": status, "target_platforms": platforms_},
                                   format=fmt, status=status, script={"title": f"{status} post"})
                db.add(it)
                return it
            drafting = item("drafting", ["facebook", "instagram"])
            review = item("awaiting_approval", ["facebook"], "photo")
            rejected = item("rejected", ["facebook"])
            live = item("done", ["facebook", "instagram"])
            due = item("done", ["facebook"], "text")
            later = item("done", ["facebook"])
            await db.flush()

            def job(it, acct, platform, status, when=None, remote=None):
                j = m.PublishJob(content_item_id=it.id, social_account_id=acct.id, platform=platform,
                                 idempotency_key=f"{it.id}:{platform}", status=status, scheduled_for=when,
                                 remote_post_id=remote, permalink=f"https://facebook.com/{remote}" if remote else None)
                db.add(j)
                return j
            j_live = job(live, fb, "facebook", "published", now - timedelta(days=1), "p1")
            job(live, ig, "instagram", "error")
            job(due, fb, "facebook", "scheduled", now - timedelta(minutes=5), "p2")    # went live already
            job(later, fb, "facebook", "scheduled", now + timedelta(days=1), "p3")
            await db.flush()
            db.add(m.PostMetric(time=now - timedelta(days=1), publish_job_id=j_live.id, metrics={"views": 100}))
            db.add(m.PostMetric(time=now, publish_job_id=j_live.id,
                                metrics={"views": 350, "likes": 12, "comments": 3, "shares": 2}))
            await db.commit()
            del drafting, review, rejected
    run(seed())
    p = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="viewer")

    fb = run(platforms.platform_overview("facebook", 30, p))
    assert [s["count"] for s in fb["funnel"]] == [6, 5, 3, 3, 2]      # planned, created, approved, scheduled, published
    assert fb["funnel"][1]["rate_from_previous"] == round(5 / 6, 3)
    assert fb["now"] == {"creating": 1, "review": 1, "waiting_to_publish": 1, "rejected": 1, "failed": 0}
    assert fb["totals"] == {"views": 350, "likes": 12, "comments": 3, "shares": 2, "published_posts": 2}
    assert [d["views"] for d in fb["daily"]][-2:] == [100, 250]        # views gained per day
    assert fb["top_posts"][0]["title"] == "done post" and fb["top_posts"][0]["permalink"].endswith("/p1")
    assert fb["formats"] == {"reel": 4, "photo": 1, "text": 1} and fb["accounts"][0]["display_name"] == "Page"

    ig = run(platforms.platform_overview("instagram", 30, p))
    assert [s["count"] for s in ig["funnel"]] == [2, 1, 1, 0, 0] and ig["now"]["failed"] == 1
    assert ig["totals"]["views"] == 0

    assert run(repo.mark_due_scheduled_published()) == 1             # only the one whose time passed

    async def statuses():
        async with SessionLocal() as db:
            rows = (await db.execute(m.PublishJob.__table__.select()
                                     .where(m.PublishJob.remote_post_id.in_(["p2", "p3"])))).all()
            return {r.remote_post_id: r.status for r in rows}
    assert run(statuses()) == {"p2": "published", "p3": "scheduled"}


def test_activity_log(monkeypatch):
    from fastapi import HTTPException

    from app.api.deps import Principal
    from app.api.routes import runs
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    ws_id, acct_id, _, item_id = run(_seed())
    p = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=ws_id, role="editor")

    run(repo.log_event(item_id, "strategist", "planned", "Planned a reel.", {"format": "reel"}))
    run(repo.log_event(item_id, "creator", "drafted", "Wrote draft 1.", {"draft": 1}))
    run(repo.log_event("not-a-uuid", "system", "x", "ignored"))          # never raises

    monkey_resume = []
    monkeypatch.setattr(runs.resume_item, "delay", lambda *a: monkey_resume.append(a))  # no Celery broker in tests
    editor_user = run(repo.get_or_create_user("user_activity"))
    p_user = Principal(user_id=editor_user, clerk_user_id="user_activity", session_id=None, workspace_id=ws_id,
                       role="editor")
    run(runs.decide(item_id, runs.Decision(decision="revise", notes="Shorter hook"), p_user))
    assert monkey_resume and monkey_resume[0][1] == "revise"

    async def scheduled_job():
        async with SessionLocal() as db:
            db.add(m.PublishJob(content_item_id=item_id, social_account_id=acct_id, platform="youtube",
                                idempotency_key=f"{item_id}:act", status="scheduled", remote_post_id="yt1",
                                scheduled_for=datetime.now(UTC) - timedelta(minutes=1)))
            await db.commit()
    run(scheduled_job())
    run(repo.mark_due_scheduled_published())

    events = run(runs.item_activity(item_id, p))
    assert [e["kind"] for e in events] == ["planned", "drafted", "decision", "went_live"]
    decision = events[2]
    assert decision["actor"] == "reviewer" and decision["data"] == {"decision": "revise", "notes": "Shorter hook"}
    assert "Shorter hook" in decision["message"] and events[3]["data"]["platform"] == "youtube"

    other = Principal(user_id=uuid.uuid4(), clerk_user_id="u", session_id=None, workspace_id=uuid.uuid4(), role="owner")
    with pytest.raises(HTTPException) as e:
        run(runs.item_activity(item_id, other))
    assert e.value.status_code == 404


def test_local_accounts(monkeypatch):
    from fastapi import HTTPException

    from app.api.deps import AuthUser
    from app.api.routes import auth
    from app.core import local_auth
    from app.db import repo

    class FakeRedis:
        def __init__(self):
            self.n = {}

        async def incr(self, k):
            self.n[k] = self.n.get(k, 0) + 1
            return self.n[k]

        async def expire(self, k, s):
            pass

        async def delete(self, k):
            self.n.pop(k, None)
    monkeypatch.setattr(auth, "redis", FakeRedis())
    monkeypatch.setattr(auth.get_settings(), "auth_mode", "local")
    req = type("R", (), {"client": type("C", (), {"host": "1.2.3.4"})()})()
    from sqlalchemy import text

    from app.db.session import SessionLocal

    async def wipe():
        async with SessionLocal() as db:
            await db.execute(text("DELETE FROM users"))
            await db.commit()
    run(wipe())
    assert run(auth.status()) == {"mode": "local", "needs_first_user": True}
    first = run(auth.register_first_user(auth.FirstAccount(email=" Owner@Example.com ", password="s3cret-pass",
                                                            workspace_name="Cosmos")))
    assert first["is_admin"] and first["email"] == "owner@example.com"
    assert run(auth.status())["needs_first_user"] is False
    with pytest.raises(HTTPException) as e:  # only the very first account can sign itself up
        run(auth.register_first_user(auth.FirstAccount(email="x@example.com", password="another-pass")))
    assert e.value.status_code == 403

    session = run(auth.login(auth.Credentials(email="owner@example.com", password="s3cret-pass"), req))
    subject = local_auth.verify_token(session["token"])["sub"]
    owner = run(repo.get_local_user(subject))
    assert owner["is_admin"]
    workspaces = run(repo.list_workspaces(owner["id"]))
    assert [(w["name"], w["role"]) for w in workspaces] == [("Cosmos", "owner")]
    with pytest.raises(HTTPException) as e:
        run(auth.login(auth.Credentials(email="owner@example.com", password="wrong"), req))
    assert e.value.status_code == 401

    admin = AuthUser(user_id=owner["id"], clerk_user_id=subject, session_id=None, is_admin=True)
    run(auth.add_user(auth.NewMember(email="editor@example.com", password="editor-pass",
                                     workspace_id=uuid.UUID(workspaces[0]["id"]), role="editor"), admin))
    with pytest.raises(HTTPException) as e:
        run(auth.add_user(auth.NewMember(email="editor@example.com", password="editor-pass"), admin))
    assert e.value.status_code == 409
    ed = run(auth.login(auth.Credentials(email="editor@example.com", password="editor-pass"), req))
    assert ed["is_admin"] is False
    ed_user = run(repo.get_local_user(local_auth.verify_token(ed["token"])["sub"]))
    assert run(repo.get_role(ed_user["id"], uuid.UUID(workspaces[0]["id"]))) == "editor"
    assert [u["email"] for u in run(auth.list_users(admin))] == ["owner@example.com", "editor@example.com"]

    me = AuthUser(user_id=ed_user["id"], clerk_user_id="x", session_id=None)
    with pytest.raises(HTTPException):
        run(auth.change_password(auth.PasswordChange(current_password="nope", new_password="newer-pass"), me))
    run(auth.change_password(auth.PasswordChange(current_password="editor-pass", new_password="newer-pass"), me))
    assert run(auth.login(auth.Credentials(email="editor@example.com", password="newer-pass"), req))["token"]

    for _ in range(auth.MAX_ATTEMPTS):  # throttled after too many failures
        with pytest.raises(HTTPException):
            run(auth.login(auth.Credentials(email="owner@example.com", password="bad"), req))
    with pytest.raises(HTTPException) as e:
        run(auth.login(auth.Credentials(email="owner@example.com", password="s3cret-pass"), req))
    assert e.value.status_code == 429
    run(wipe())



def test_automation_agents():
    from fastapi import HTTPException

    from app.api.deps import Principal
    from app.api.routes import automation as api
    from app.automation import analyst, autopilot, distributor
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_autopilot"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Autopilot ws"))["id"])
    p = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="owner")
    now = datetime.now(UTC)
    started = []

    # No brief yet: says so once a day, starts nothing
    assert "no channel brief" in run(autopilot.tick(ws, started.append))[0]
    assert run(autopilot.tick(ws, started.append)) == [] and started == []

    async def seed():
        async with SessionLocal() as db:
            pages = [m.SocialAccount(workspace_id=ws, platform="facebook", external_id=f"pg{i}",
                                     display_name=f"Page {i}", encrypted_token="x") for i in range(2)]
            stale = m.SocialAccount(workspace_id=ws, platform="youtube", external_id="yt", display_name="Chan",
                                    encrypted_token="x", status="reauth_required")
            db.add_all([*pages, stale])
            await db.flush()
            brief = m.ChannelBriefRow(workspace_id=ws, brief={"niche": "Space"}, account_ids=[pages[0].id])
            db.add(brief)
            await db.flush()
            old = m.AgentRun(brief_id=brief.id, status="producing", created_at=now - timedelta(days=2))
            db.add(old)
            await db.flush()
            jobs = []
            for i, (views, hour) in enumerate([(900, 18), (700, 18), (100, 9), (50, 9)]):
                it = m.ContentItem(run_id=old.id, idea={"working_title": f"Post {i}"}, format="reel", status="done",
                                   script={"title": f"Post {i}"})
                db.add(it)
                await db.flush()
                j = m.PublishJob(content_item_id=it.id, social_account_id=pages[0].id, platform="facebook",
                                 idempotency_key=f"auto{i}", status="published", remote_post_id=f"r{i}",
                                 permalink=f"https://facebook.com/r{i}",
                                 scheduled_for=(now - timedelta(days=1)).replace(hour=hour))
                db.add(j)
                await db.flush()
                db.add(m.PostMetric(time=now, publish_job_id=j.id, metrics={"views": views}))
                jobs.append(j)
            failing = m.ContentItem(run_id=old.id, idea={"working_title": "F"}, format="photo", status="failed")
            db.add(failing)
            await db.flush()
            bad = m.PublishJob(content_item_id=failing.id, social_account_id=pages[0].id, platform="facebook",
                               idempotency_key="auto-bad", status="error", error="timeout", request={"x": 1})
            blocked = m.PublishJob(content_item_id=failing.id, social_account_id=pages[1].id, platform="facebook",
                                   idempotency_key="auto-blocked", status="error", request={"x": 1},
                                   error="Blocked by the rules check: bait")
            db.add_all([bad, blocked])
            await db.commit()
            return pages, jobs[0].id, bad.id, blocked.id
    pages, top_job, bad_id, blocked_id = run(seed())

    notes = run(autopilot.tick(ws, started.append))
    assert len(started) == 1 and any(n.startswith("Started a run for “Space”") for n in notes)
    assert any("Retrying a failed facebook post" in n for n in notes)
    assert any("Chan (youtube) needs to be reconnected" in n for n in notes)
    assert run(autopilot.tick(ws, started.append)) == [] and len(started) == 1   # planning run counts; retry once

    async def job_status(job_id):
        async with SessionLocal() as db:
            return (await db.get(m.PublishJob, job_id)).status
    assert run(job_status(bad_id)) == "queued" and run(job_status(blocked_id)) == "error"

    insights = run(analyst.analyze(ws))
    assert insights["best_hours_utc"] == [18, 9] and insights["posts_analyzed"] == 4

    shared = []

    async def fake_share(page, link, message):
        shared.append((page.display_name, link, message))
        return f"x{len(shared)}"
    assert run(distributor.cross_post(ws, fake_share)) == []          # off by default
    run(api.update_autopilot(api.AutopilotIn(cross_post=True, enabled=True), p))
    notes = run(distributor.cross_post(ws, fake_share))
    assert shared[0][:2] == ("Page 1", "https://facebook.com/r0") and len(notes) == 2   # top 2 posts to the other Page
    assert run(distributor.cross_post(ws, fake_share)) == [] and len(shared) == 2       # never twice

    ov = run(api.agents_overview(p))
    assert ov["agents"]["autopilot"]["enabled"] and ov["agents"]["strategist"]["planning"] == 1
    assert ov["agents"]["distributor"]["cross_posts_7d"] == 2 and ov["agents"]["platforms"]["published_7d"]["facebook"] == 4
    kinds = {e["kind"] for e in ov["feed"]}
    assert {"started_run", "retried", "needs_reconnect", "insights", "top_post", "cross_posted"} <= kinds

    # Share kit
    with pytest.raises(HTTPException):
        run(api.write_drafts(top_job, p))                                # no targets yet
    t = run(api.add_target(api.TargetIn(name="Space fans", url="https://www.facebook.com/groups/spacefans"), p))

    async def fake_texts(post, targets):
        return {0: f"Thought {targets[0]['name']} would enjoy {post['title']}."}
    import app.automation.distributor as dist
    orig = dist.write_share_texts
    dist.write_share_texts = fake_texts
    try:
        assert run(api.write_drafts(top_job, p)) == {"written": 1}
        assert run(api.write_drafts(top_job, p)) == {"written": 0}       # already written
    finally:
        dist.write_share_texts = orig
    kit = run(api.share_kit(14, p))
    post = next(k for k in kit if k["job_id"] == str(top_job))
    draft = post["drafts"][0]
    assert draft["text"] == "Thought Space fans would enjoy Post 0." and draft["target_id"] == t["id"]
    run(api.edit_draft(uuid.UUID(draft["id"]), api.DraftEdit(text="Edited intro"), p))
    run(api.mark_shared(uuid.UUID(draft["id"]), p))
    post = next(k for k in run(api.share_kit(14, p)) if k["job_id"] == str(top_job))
    assert post["drafts"][0]["text"] == "Edited intro" and post["drafts"][0]["shared_at"]
    viewer = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="viewer")
    with pytest.raises(HTTPException):
        run(api.add_target(api.TargetIn(name="x", url="https://example.com"), viewer))
    run(api.delete_target(uuid.UUID(t["id"]), p))
    assert run(api.list_targets(p)) == []


def test_earned_autopilot_and_page_brain():
    from sqlalchemy import select

    from app.agents.brain import AUTOPILOT_UNLOCK
    from app.api.deps import Principal
    from app.api.routes import briefs as briefs_api
    from app.api.routes import runs as runs_api
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal

    uid = run(repo.get_or_create_user("user_brain"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Brain ws"))["id"])
    p = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="owner")

    async def seed():
        async with SessionLocal() as db:
            brief = m.ChannelBriefRow(workspace_id=ws, brief={"niche": "Space"}, account_ids=[], auto_publish=True)
            db.add(brief)
            await db.flush()
            ar = m.AgentRun(brief_id=brief.id)
            db.add(ar)
            await db.flush()
            it = m.ContentItem(run_id=ar.id, idea={"working_title": "x"}, format="text", status="awaiting_approval")
            db.add(it)
            await db.commit()
            return brief.id, str(it.id)
    brief_id, item = run(seed())

    for _ in range(AUTOPILOT_UNLOCK - 1):
        run(runs_api._learn_from_decision(uuid.UUID(item), "approved", ""))
    assert run(repo.channel_auto_publish(item)) is False             # not earned yet
    run(runs_api._learn_from_decision(uuid.UUID(item), "approved", ""))
    assert run(repo.channel_auto_publish(item)) is True              # 10 in a row: earned

    run(runs_api._learn_from_decision(uuid.UUID(item), "revise", "Write the hook in Hindi"))
    assert run(repo.channel_auto_publish(item)) is False             # change request: back to asking first
    assert "- Write the hook in Hindi" in run(repo.page_lessons(item))

    for _ in range(3):
        run(runs_api._learn_from_decision(uuid.UUID(item), "approved", ""))
    assert run(repo.reset_streak_for_block(item))["paused"] is False  # streak 3: not active, but reset
    out = run(briefs_api.list_briefs(p))[0]
    assert out["approval_streak"] == 0 and out["autopilot_unlock"] == AUTOPILOT_UNLOCK and not out["autopilot_active"]

    added = run(briefs_api.add_page_lesson(brief_id, briefs_api.LessonIn(text="No political topics"), p))
    texts = [x["text"] for x in added["lessons"]]
    assert texts == ["Write the hook in Hindi", "No political topics"] and added["lessons"][1]["source"] == "you"
    left = run(briefs_api.delete_page_lesson(brief_id, added["lessons"][0]["id"], p))
    assert [x["text"] for x in left["lessons"]] == ["No political topics"]

    async def kinds():
        async with SessionLocal() as db:
            return [e.kind for e in (await db.execute(select(m.AgentEvent).where(m.AgentEvent.workspace_id == ws)
                                                      .order_by(m.AgentEvent.created_at))).scalars()]
    assert run(kinds()) == ["unlocked", "learned", "paused"]


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg not installed")
def test_clip_job_from_upload(monkeypatch, tmp_path):
    import subprocess

    from fastapi import HTTPException
    from sqlalchemy import select

    from app.api.deps import Principal
    from app.api.routes import clips as clips_api
    from app.db import models as m
    from app.db import repo
    from app.db.session import SessionLocal
    from app.pipeline import clipper
    from app.pipeline.tts import Word
    from app.workers import tasks

    s = __import__("app.core.config", fromlist=["get_settings"]).get_settings()
    monkeypatch.setattr(s, "storage_backend", "local")
    monkeypatch.setattr(s, "media_dir", str(tmp_path / "media"))
    uid = run(repo.get_or_create_user("user_clips"))
    ws = uuid.UUID(run(repo.create_workspace(uid, "Clips ws"))["id"])
    p = Principal(user_id=uid, clerk_user_id="u", session_id=None, workspace_id=ws, role="owner")

    async def seed():
        async with SessionLocal() as db:
            brief = m.ChannelBriefRow(workspace_id=ws, brief={"niche": "Talks", "audience": "a", "tone": "t",
                                                              "platforms": ["facebook", "instagram"]}, account_ids=[])
            db.add(brief)
            await db.commit()
            return brief.id
    brief_id = run(seed())
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=300", "-t", "70", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", str(src)], check=True)

    queued, started = [], []
    monkeypatch.setattr(tasks.make_clips, "delay", lambda job_id: queued.append(job_id))
    monkeypatch.setattr(tasks.run_item, "delay", lambda item_id: started.append(item_id))

    class Upload:
        filename, content_type = "talk.mp4", "video/mp4"
        file = open(src, "rb")
    with pytest.raises(HTTPException):
        run(clips_api.clip_upload(Upload, brief_id, 2, 10, False, p))   # rights not confirmed
    job = run(clips_api.clip_upload(Upload, brief_id, 2, 10, True, p))
    assert job["status"] == "queued" and job["uploaded"] and queued == [job["id"]]

    words = [Word(f"w{i}", i * 0.5, i * 0.5 + 0.4) for i in range(130)]
    monkeypatch.setattr(clipper, "transcribe", lambda source, model="small": words)

    async def fake_call(*, system, user, schema, effort):
        return clipper.ClipPlan(clips=[
            clipper.ClipPick(start_s=2, end_s=22, title="First moment", hook="Watch this", caption="A clear point.",
                             hashtags=["#talk"], why="Strong start", score=9),
            clipper.ClipPick(start_s=30, end_s=55, title="Second moment", hook="Then this", caption="Another point.",
                             hashtags=["#talk"], why="Payoff", score=7)])
    monkeypatch.setattr(__import__("app.core.llm", fromlist=["x"]), "structured_call", fake_call)
    run(tasks._make_clips(job["id"]))

    done = run(clips_api.list_jobs(p))[0]
    assert done["status"] == "done", done["error"]
    assert [c["title"] for c in done["clips"]] == ["First moment", "Second moment"] and len(started) == 2

    async def items():
        async with SessionLocal() as db:
            return (await db.execute(select(m.ContentItem).where(m.ContentItem.id.in_(
                [uuid.UUID(i) for i in started])))).scalars().all()
    rows = run(items())
    assert all(r.idea["source"] == "clip" and r.script["title"] for r in rows)
    asset = rows[0].idea["clip"]["asset"]
    assert asset["media_type"] == "video" and (tmp_path / "media" / asset["media_s3_key"]).exists()
    assert tasks._is_clip(rows[0])

    with pytest.raises(HTTPException):
        run(clips_api.clip_link(clips_api.ClipFromLink(brief_id=brief_id, url="https://youtube.com/watch?v=x",
                                                       rights_confirmed=False), p))


def test_bulk_decisions_calendar_and_health(monkeypatch):
    from app.api.deps import Principal
    from app.api.routes import runs, system
    from app.db import models as m
    from app.db.session import SessionLocal

    ws_id, acct_id, _, item_id = run(_seed())
    resumed = []
    monkeypatch.setattr(runs.resume_item, "delay", lambda *a: resumed.append(a))
    p = Principal(user_id=run(repo_user("bulk_user")), clerk_user_id="bulk_user", session_id=None,
                  workspace_id=ws_id, role="editor")
    slot = datetime(2026, 12, 9, 13, 30, tzinfo=UTC)

    async def more():
        async with SessionLocal() as db:
            seed = await db.get(m.ContentItem, item_id)
            seed.idea = seed.idea | {"suggested_publish_at": slot.isoformat()}
            blocked = m.ContentItem(run_id=seed.run_id, idea={"working_title": "B"}, status="awaiting_approval",
                                    compliance={"ok": False, "issues": [{"severity": "block", "message": "Bait."}]})
            ok2 = m.ContentItem(run_id=seed.run_id, idea={"working_title": "Second"}, status="awaiting_approval")
            db.add_all([blocked, ok2])
            await db.flush()
            db.add(m.PublishJob(content_item_id=ok2.id, social_account_id=acct_id, platform="instagram",
                                idempotency_key=f"{ok2.id}:ig", status="queued", scheduled_for=slot + timedelta(days=1)))
            db.add(m.PublishJob(content_item_id=ok2.id, social_account_id=acct_id, platform="youtube",
                                idempotency_key=f"{ok2.id}:yt", status="queued", scheduled_for=slot + timedelta(days=30)))
            await db.commit()
            return blocked.id, ok2.id
    blocked_id, ok2_id = run(more())

    week = run(system.calendar(start=datetime(2026, 12, 7, tzinfo=UTC), days=7, p=p))
    got = [(e["title"], e["status"], e["platform"]) for e in week["entries"]]
    assert got == [("Black holes in 30s", "awaiting_approval", None), ("Second", "queued", "instagram")]
    other = Principal(user_id=uuid.uuid4(), clerk_user_id="x", session_id=None, workspace_id=uuid.uuid4(), role="owner")
    assert run(system.calendar(start=datetime(2026, 12, 7, tzinfo=UTC), days=7, p=other))["entries"] == []

    # Another workspace can't decide our posts; blocked ones are skipped; the rest go through.
    out = run(runs.decide_many(runs.BulkDecision(item_ids=[item_id], decision="approved"), other))
    assert out["done"] == [] and out["skipped"][0]["item_id"] == str(item_id)
    out = run(runs.decide_many(runs.BulkDecision(item_ids=[item_id, blocked_id, ok2_id, item_id],
                                                 decision="approved"), p))
    assert out["done"] == [str(item_id), str(ok2_id)]
    assert [s["item_id"] for s in out["skipped"]] == [str(blocked_id)] and "rules check" in out["skipped"][0]["reason"]
    assert sorted(a[0] for a in resumed) == sorted([str(item_id), str(ok2_id)]) and all(a[1] == "approved" for a in resumed)

    h = run(system.health(p))
    ids = {c["id"]: c for c in h["checks"]}
    assert ids["db"]["status"] == "ok" and ids["accounts"]["status"] == "ok"
    assert ids["alerts"]["status"] == "warn" and h["status"] in ("warn", "error")


async def repo_user(name):
    from app.db import repo
    return await repo.get_or_create_user(name)


def test_daily_digest(monkeypatch):
    from app.core import notify
    from app.workers import tasks

    run(_seed())
    sent = []

    async def fake_alert(text, key=None):
        sent.append((text, key))
        return True
    monkeypatch.setattr(notify, "alert", fake_alert)
    monkeypatch.setattr(notify, "configured", lambda: False)
    assert run(tasks._daily_digest(force=True)) is None and sent == []   # Telegram not set up
    monkeypatch.setattr(notify, "configured", lambda: True)
    text = run(tasks._daily_digest(force=True))
    assert "Waiting for your approval: " in text and sent[0][1] is None
    assert run(tasks._daily_digest()) is None                            # no digest time chosen: off
