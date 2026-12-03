"""Platform playbook: peak-hour scores, scheduling ideas into peak slots, the Strategist prompt."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.agents import playbook
from app.agents.schemas import Platform

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 7, 2, 30, tzinfo=UTC)  # Monday 08:00 IST


def test_scores():
    assert playbook.score(Platform.INSTAGRAM, 2, 20) == 1.0          # Wednesday evening peak (+ midweek)
    assert playbook.score(Platform.INSTAGRAM, 2, 3) == 0.05           # night
    assert playbook.score(Platform.YOUTUBE, 4, 17) == 0.9             # Friday late afternoon (Shorts)
    assert playbook.score(Platform.FACEBOOK, 0, 10) == 0.75           # weekday morning
    m = playbook.matrix(Platform.FACEBOOK)
    assert len(m) == 7 and all(len(r) == 24 for r in m) and max(map(max, m)) <= 1.0


def test_best_slot_is_peak_and_spread():
    first = playbook.best_slot(Platform.INSTAGRAM, IST, now=NOW)
    assert first.astimezone(IST).hour in range(19, 23) and first.astimezone(IST).minute == 0
    second = playbook.best_slot(Platform.INSTAGRAM, IST, now=NOW, taken=[first])
    assert abs(second - first) >= playbook.SAME_PLATFORM_GAP
    assert first >= NOW + playbook.MIN_LEAD
    # Prefers the intended day when it has a good slot
    friday = datetime(2026, 12, 11, 6, 0, tzinfo=UTC)
    slot = playbook.best_slot(Platform.YOUTUBE, IST, around=friday, now=NOW)
    assert slot.astimezone(IST).date() == friday.astimezone(IST).date() and slot.astimezone(IST).hour >= 16


def test_own_data_takes_priority():
    insights = {"posts_analyzed": 12, "best_hours_utc": [4]}           # 09:30 IST -> local hour 9 or 10
    own = playbook.own_hours_local(insights, IST)
    slot = playbook.best_slot(Platform.INSTAGRAM, IST, now=NOW, insights=insights)
    assert slot.astimezone(IST).hour in own and slot.astimezone(IST).minute == 0
    assert playbook.own_hours_local({"posts_analyzed": 3, "best_hours_utc": [4]}, IST) == set()


def test_schedule_ideas_snaps_naive_and_spreads():
    ideas = [SimpleNamespace(target_platforms=[Platform.INSTAGRAM], suggested_publish_at=datetime(2026, 12, 8, 4, 0))
             for _ in range(3)]
    playbook.schedule_ideas(ideas, "Asia/Kolkata", now=NOW)
    times = sorted(i.suggested_publish_at for i in ideas)
    assert all(t.tzinfo is not None for t in times)
    assert all(b - a >= playbook.SAME_PLATFORM_GAP for a, b in zip(times, times[1:]))
    assert all(playbook.score(Platform.INSTAGRAM, t.astimezone(IST).weekday(), t.astimezone(IST).hour) >= 0.55
               for t in times)


def test_nearest_peak_moves_within_three_hours():
    planned = datetime(2026, 12, 9, 11, 30, tzinfo=UTC)               # Wed 17:00 IST
    t = playbook.nearest_peak(Platform.INSTAGRAM, planned, IST, now=NOW)
    assert abs(t - planned) <= timedelta(hours=3) and t.astimezone(IST).hour >= 19


def test_prompt_and_payload():
    text = playbook.prompt_text([Platform.FACEBOOK, Platform.YOUTUBE], "Asia/Kolkata")
    assert "Audience timezone: Asia/Kolkata" in text and "Facebook peak windows" in text and "Youtube" in text
    assert "under 30 seconds" in text
    data = playbook.payload("Asia/Kolkata", {"posts_analyzed": 20, "best_hours_utc": [14]})
    assert data["own_hours_local"] == [19] and set(data["platforms"]) == {"facebook", "instagram", "youtube"}
    assert all(s in data["sources"] for p in data["platforms"].values() for w in p["windows"] for s in w["sources"])
