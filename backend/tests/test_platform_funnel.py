"""Funnel stage logic (no database)."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.api.routes.platforms import item_stage

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)


def job(status, scheduled_for=None, remote=None):
    return SimpleNamespace(status=status, scheduled_for=scheduled_for, remote_post_id=remote)


@pytest.mark.parametrize("status,j,expected", [
    ("drafting", None, (0, "creating")),
    ("rendering", None, (0, "creating")),
    ("failed", None, (0, "failed")),                     # broke before review
    ("awaiting_approval", None, (1, "review")),
    ("rejected", None, (1, "rejected")),
    ("publishing", None, (2, "publishing")),
    ("done", None, (2, "not_sent")),                     # approved but this platform was skipped
    ("done", job("error"), (2, "failed")),
    ("done", job("queued", NOW + timedelta(hours=3)), (3, "scheduled")),
    ("done", job("scheduled", NOW + timedelta(hours=3), "v1"), (3, "scheduled")),
    ("done", job("scheduled", NOW - timedelta(minutes=1), "v1"), (4, "published")),  # its time has passed
    ("done", job("published", None, "v1"), (4, "published")),
])
def test_item_stage(status, j, expected):
    assert item_stage(status, j, NOW) == expected
