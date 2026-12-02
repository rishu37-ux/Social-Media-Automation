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
