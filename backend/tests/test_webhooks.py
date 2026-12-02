"""Clerk webhook endpoint: Svix signature checks and event dispatch."""
import base64
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from svix.webhooks import Webhook

from app.api.routes import webhooks
from app.core.config import get_settings
from app.main import app

SECRET = "whsec_" + base64.b64encode(b"k" * 32).decode()
client = TestClient(app)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "clerk_webhook_signing_secret", SECRET)
    calls = []

    async def fake_delete(clerk_user_id):
        calls.append(clerk_user_id)
        return {"user_deleted": True, "workspaces_deleted": 1}

    monkeypatch.setattr(webhooks.repo, "delete_user_by_clerk_id", fake_delete)
    return calls


def post(event: dict, *, secret=SECRET, when=None, msg_id="msg_1", tamper=False):
    body = json.dumps(event)
    ts = when or datetime.now(UTC)
    sig = Webhook(secret).sign(msg_id, ts, body)
    if tamper:
        body = body.replace("user_123", "user_999")
    return client.post("/api/webhooks/clerk", content=body, headers={
        "svix-id": msg_id, "svix-timestamp": str(int(ts.timestamp())), "svix-signature": sig,
        "content-type": "application/json",
    })


DELETED = {"type": "user.deleted", "object": "event", "data": {"id": "user_123", "deleted": True, "object": "user"}}


def test_user_deleted_removes_user(configured):
    r = post(DELETED)
    assert r.status_code == 200 and r.json() == {"ok": True, "user_deleted": True, "workspaces_deleted": 1}
    assert configured == ["user_123"]


@pytest.mark.parametrize("kwargs", [
    {"secret": "whsec_" + base64.b64encode(b"x" * 32).decode()},  # signed with another secret
    {"tamper": True},                                              # body changed after signing
    {"when": datetime.now(UTC) - timedelta(minutes=10)},           # replayed old delivery
])
def test_bad_signatures_rejected(configured, kwargs):
    assert post(DELETED, **kwargs).status_code == 400
    assert configured == []


def test_missing_headers_rejected(configured):
    r = client.post("/api/webhooks/clerk", json=DELETED)
    assert r.status_code == 400 and configured == []


def test_other_events_acknowledged(configured):
    r = post({"type": "user.updated", "data": {"id": "user_123"}})
    assert r.status_code == 200 and r.json()["ignored"] == "user.updated"
    assert configured == []


def test_unconfigured_secret_fails_closed(configured, monkeypatch):
    monkeypatch.setattr(get_settings(), "clerk_webhook_signing_secret", "")
    assert post(DELETED).status_code == 500
    assert configured == []
