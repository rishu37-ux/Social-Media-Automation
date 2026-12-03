"""Goal pace maths (no database)."""
from datetime import date, timedelta
from types import SimpleNamespace

from app.api.routes.goals import progress

GOAL = SimpleNamespace(target=1_000_000, days=30, starts_on=date(2026, 12, 1))


def days(n, per_day):
    return {GOAL.starts_on + timedelta(days=i): per_day for i in range(n)}


def test_on_track_and_required_pace():
    p = progress(GOAL, days(10, 40_000), today=date(2026, 12, 10))
    assert p["views"] == 400_000 and p["days_elapsed"] == 10 and p["days_left"] == 21
    assert p["status"] == "on_track" and p["projected"] == 1_200_000
    assert p["required_per_day"] == 28_572  # ceil(600,000 / 21)
    assert p["target_per_day"] == 33_334 and len(p["daily"]) == 10


def test_behind_and_gaps_filled_with_zero():
    p = progress(GOAL, {date(2026, 12, 3): 50_000}, today=date(2026, 12, 5))
    assert p["status"] == "behind" and [d["views"] for d in p["daily"]] == [0, 0, 50_000, 0, 0]
    assert p["required_per_day"] == 36_539  # ceil(950,000 / 26 days left, Dec 5-30)


def test_reached_missed_not_started():
    assert progress(GOAL, days(20, 60_000), today=date(2026, 12, 20))["status"] == "reached"
    over = progress(GOAL, days(30, 1_000), today=date(2027, 1, 15))
    assert over["status"] == "missed" and over["days_left"] == 0 and over["required_per_day"] == 0
    assert len(over["daily"]) == 30  # series stops at the goal's last day
    early = progress(GOAL, {}, today=date(2026, 11, 28))
    assert early["status"] == "not_started" and early["days_elapsed"] == 0 and early["daily"] == []
