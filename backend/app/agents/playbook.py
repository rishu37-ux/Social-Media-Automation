"""Platform playbook: when each platform's audience is most active and what they watch.

A research-based starting point (sources below, reviewed December 2026) that the Strategist
plans with and the scheduler times posts by. Studies disagree on exact hours, so windows are
weighted by how many sources agree; times are in the AUDIENCE'S LOCAL TIME (each brief has a
timezone, India by default). Once the Analyst has measured enough of your own posts, its best
hours take priority, because your own audience beats any published average.
"""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.agents.schemas import Platform

ALL_DAYS = range(7)  # Monday = 0
WEEKDAYS = range(5)
OWN_DATA_MIN_POSTS = 10  # Analyst hours take over after this many measured posts
MIN_LEAD = timedelta(hours=3)  # time for writing, rendering and your review
SAME_PLATFORM_GAP = timedelta(hours=3)


@dataclass(frozen=True)
class Window:
    days: tuple[int, ...]
    start: int  # hour, inclusive
    end: int  # hour, exclusive
    weight: float  # 0-1: how strongly the sources agree
    label: str
    sources: tuple[str, ...]


SOURCES = {
    "buffer": ("Buffer, Best time to post on social media in 2026 (52M+ posts)",
               "https://buffer.com/resources/best-time-to-post-social-media/"),
    "sprout": ("Sprout Social, Best times to post on social media 2026",
               "https://sproutsocial.com/insights/best-times-to-post-on-social-media/"),
    "postfa": ("Postfa, 61,008 posts scored against each account's own normal (2026)",
               "https://postfa.st/blog/best-time-to-post-social-media-data-report"),
    "emplifi": ("Emplifi, Best times to post on social media in 2026 (399M posts)",
                "https://emplifi.io/resources/blog/best-times-to-post-on-social-media/"),
    "india": ("India-focused 2026 guides: evening peak 7-11 PM IST, lunch and commute windows",
              "https://vividdigisolution.com/blog/best-time-to-post-on-social-media-in-india-2026-data-guide/"),
    "meta_india": ("Meta / IPSOS, Reels is shaping India's video-first future (June 2026)",
                   "https://about.fb.com/news/2026/06/reels-is-shaping-indias-video-first-future-across-gen-z-women-bharat/"),
    "ficci": ("Mint on FICCI-EY: over 70% of short videos watched in India are under 30 s (2024)",
              "https://www.pressreader.com/india/mint-hyderabad/20240502/281878713448803"),
    "hooks": ("Kapwing and Emplifi on the first 3 seconds and Reels retention (2026)",
              "https://www.kapwing.com/resources/short-form-video-statistics-tiktok-reels-and-shorts-by-the-numbers-in-2026/"),
}

WINDOWS: dict[Platform, tuple[Window, ...]] = {
    Platform.FACEBOOK: (
        Window(tuple(WEEKDAYS), 9, 12, 0.75, "Weekday mornings", ("buffer", "sprout", "india")),
        Window(tuple(ALL_DAYS), 12, 14, 0.7, "Lunch break", ("sprout", "india")),
        Window(tuple(ALL_DAYS), 15, 17, 0.85, "Mid-afternoon", ("postfa",)),
        Window(tuple(ALL_DAYS), 19, 22, 0.95, "Evening peak", ("india", "emplifi")),
        Window((4, 5, 6), 21, 23, 0.85, "Weekend late evening", ("emplifi",)),
    ),
    Platform.INSTAGRAM: (
        Window(tuple(WEEKDAYS), 8, 10, 0.55, "Morning commute", ("buffer", "india")),
        Window(tuple(ALL_DAYS), 12, 14, 0.7, "Lunch break", ("india",)),
        Window(tuple(WEEKDAYS), 14, 16, 0.8, "Afternoon", ("sprout", "postfa")),
        Window(tuple(ALL_DAYS), 19, 23, 1.0, "Evening peak", ("india",)),
    ),
    Platform.YOUTUBE: (
        Window(tuple(ALL_DAYS), 13, 14, 0.6, "Early afternoon", ("postfa",)),
        Window((4, 5), 16, 19, 0.9, "Friday-Saturday late afternoon (Shorts)", ("buffer",)),
        Window(tuple(ALL_DAYS), 19, 22, 1.0, "Evening watch-time peak", ("india",)),
        Window((6,), 8, 11, 0.7, "Sunday morning", ("buffer",)),
    ),
}
MIDWEEK_BOOST = {Platform.INSTAGRAM: (1, 2, 3), Platform.FACEBOOK: (1, 2)}  # Tue-Thu strongest (several guides)

CONTENT = {
    "all": [
        "Hook in the first 1.5-3 seconds: spoken words and something moving on screen right away; most viewers "
        "who get past 3 seconds keep watching.",
        "Short wins in India: most short videos watched are under 30 seconds; aim for 15-45 s reels, longer only "
        "when every second earns its place.",
        "Vertical 9:16, big burned-in captions (many people watch muted), Hindi or Hinglish on-screen text for "
        "Hindi audiences.",
        "Most-engaged Reels genres in India: beauty and makeup, fashion and trends (52%), lifestyle and fitness "
        "(42%), comedy (39%), sports (38%), travel (37%). Blend your niche with these where it fits naturally.",
        "Regional languages are growing fast after Hindi and English (Tamil, Telugu, Kannada); a regional brief "
        "can reach audiences that Hindi and English posts miss.",
    ],
    Platform.FACEBOOK: [
        "Reels get the most reach to new people; photos get shared; text posts that ask a genuine question start "
        "discussion. Never ask for likes, shares or tags (engagement bait is demoted).",
        "Long videos (3-6 min) build watch time for monetization; post them in the evening peak.",
    ],
    Platform.INSTAGRAM: [
        "Reels reach non-followers; trending formats in India are beauty, fashion, lifestyle, fitness and comedy.",
        "Tuesday to Thursday evenings are the strongest; first line of the caption must stand alone.",
    ],
    Platform.YOUTUBE: [
        "Shorts: 15-45 s, loopable endings help replays; the title is searchable, so name the topic plainly.",
        "Evenings are when India watches; upload a little before the peak so the video is processed in time.",
    ],
}


def score(platform: Platform, weekday: int, hour: int) -> float:
    """How good this local hour is for posting on `platform`, 0-1, from the research windows."""
    best = 0.15 if 7 <= hour < 23 else 0.05  # daytime baseline; nights are quiet
    for w in WINDOWS[platform]:
        if weekday in w.days and w.start <= hour < w.end:
            best = max(best, w.weight)
    if weekday in MIDWEEK_BOOST.get(platform, ()) and best >= 0.6:
        best = min(1.0, best + 0.05)
    return round(best, 2)


def matrix(platform: Platform) -> list[list[float]]:
    """7 x 24 scores (Monday first, local hours) for the heatmap."""
    return [[score(platform, d, h) for h in range(24)] for d in range(7)]


def own_hours_local(insights: dict | None, tz: ZoneInfo) -> set[int]:
    """The Analyst's best hours (stored in UTC) as local hours, once there is enough data."""
    if not insights or insights.get("posts_analyzed", 0) < OWN_DATA_MIN_POSTS:
        return set()
    today = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    return {today.replace(hour=h).astimezone(tz).hour for h in insights.get("best_hours_utc") or []}


def slot_score(platform: Platform, local: datetime, own: set[int]) -> float:
    s = score(platform, local.weekday(), local.hour)
    return max(s, 0.9) + 0.3 if local.hour in own else s  # your measured hours beat published averages


def best_slot(platform: Platform, tz: ZoneInfo, *, around: datetime | None = None, now: datetime | None = None,
              taken: list[datetime] = (), insights: dict | None = None, search: timedelta = timedelta(days=7)) -> datetime:
    """The best upcoming hour for a post on `platform`, in UTC.

    With `around`, prefers slots on the same local day as `around` (the Strategist's intended day),
    falling back to the next 7 days. Keeps SAME_PLATFORM_GAP from posts already `taken`.
    """
    now = now or datetime.now(UTC)
    # Start of the next local hour after the lead time (IST is UTC+5:30, so local and UTC hours differ)
    local = (now + MIN_LEAD).astimezone(tz)
    earliest = (local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).astimezone(UTC)
    own = own_hours_local(insights, tz)

    def candidates(start: datetime, end: datetime):
        t = max(start, earliest)  # both on local hour boundaries
        while t < end:
            if all(abs(t - x) >= SAME_PLATFORM_GAP for x in taken):
                yield t
            t += timedelta(hours=1)

    def pick(start, end):
        best, best_s = None, -1.0
        for t in candidates(start, end):
            s = slot_score(platform, t.astimezone(tz), own)
            if s > best_s + 1e-9:
                best, best_s = t, s
        return best, best_s

    if around is not None:
        local = around.astimezone(tz)
        day_start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
        t, s = pick(day_start, day_start + timedelta(days=1))
        if t is not None and s >= 0.7:
            return t
    t, _ = pick(earliest, earliest + search)
    return t or earliest


def nearest_peak(platform: Platform, when: datetime, tz: ZoneInfo, *, now: datetime | None = None,
                 insights: dict | None = None, within: timedelta = timedelta(hours=3)) -> datetime:
    """For a post planned at `when`, the best hour on this platform within +/- `within` (never before `now`)."""
    now = now or datetime.now(UTC)
    own = own_hours_local(insights, tz)
    base = when.astimezone(tz).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
    options = [base + timedelta(hours=i) for i in range(-int(within.total_seconds() // 3600),
                                                       int(within.total_seconds() // 3600) + 1)]
    options = [t for t in options if t >= now + timedelta(minutes=20)] or [max(when, now + timedelta(minutes=20))]
    return max(options, key=lambda t: (slot_score(platform, t.astimezone(tz), own), -abs((t - when).total_seconds())))


def schedule_ideas(ideas: list, tz_name: str, *, now: datetime | None = None, insights: dict | None = None) -> None:
    """Snap every planned idea to a peak hour for its first platform, spread out across the week (in place)."""
    tz = ZoneInfo(tz_name)
    taken: dict[Platform, list[datetime]] = {}
    for idea in ideas:  # model output may come without a timezone: treat it as UTC, as the prompt asks
        if idea.suggested_publish_at.tzinfo is None:
            idea.suggested_publish_at = idea.suggested_publish_at.replace(tzinfo=UTC)
    for idea in sorted(ideas, key=lambda i: i.suggested_publish_at):
        platform = idea.target_platforms[0] if idea.target_platforms else Platform.FACEBOOK
        slot = best_slot(platform, tz, around=idea.suggested_publish_at, now=now, taken=taken.get(platform, []),
                         insights=insights)
        idea.suggested_publish_at = slot
        taken.setdefault(platform, []).append(slot)


def _hours(start: int, end: int) -> str:
    fmt = lambda h: f"{(h % 12) or 12} {'AM' if h % 24 < 12 else 'PM'}"  # noqa: E731
    return f"{fmt(start)}-{fmt(end)}"


DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _days(days: tuple[int, ...]) -> str:
    if len(days) == 7:
        return "every day"
    if days == tuple(WEEKDAYS):
        return "Mon-Fri"
    return ", ".join(DAY_NAMES[d] for d in days)


def prompt_text(platforms: list[Platform], tz_name: str, insights: dict | None = None) -> str:
    """The playbook as guidance for the Strategist."""
    lines = [f"Audience timezone: {tz_name}. Peak times below are in that local time; the scheduler will "
             "snap each post to the best free peak slot, so pick the day and the idea, not the exact minute."]
    for p in platforms:
        windows = sorted(WINDOWS[p], key=lambda w: -w.weight)
        lines.append(f"{p.value.capitalize()} peak windows: " + "; ".join(
            f"{w.label} {_days(w.days)} {_hours(w.start, w.end)}" for w in windows))
    own = own_hours_local(insights, ZoneInfo(tz_name))
    if own:
        lines.append("Your own measured best hours (local): " + ", ".join(f"{h:02d}:00" for h in sorted(own))
                     + ". These take priority over the published averages.")
    lines.append("What works (research):")
    lines += [f"- {c}" for c in CONTENT["all"]]
    for p in platforms:
        lines += [f"- {p.value.capitalize()}: {c}" for c in CONTENT[p]]
    return "\n".join(lines)


def payload(tz_name: str, insights: dict | None = None) -> dict:
    """Everything the "Best times & what works" page shows."""
    tz = ZoneInfo(tz_name)
    own = sorted(own_hours_local(insights, tz))
    return {
        "timezone": tz_name,
        "own_hours_local": own,
        "own_posts_analyzed": (insights or {}).get("posts_analyzed", 0),
        "own_data_min_posts": OWN_DATA_MIN_POSTS,
        "platforms": {p.value: {
            "matrix": matrix(p),
            "windows": [{"label": w.label, "days": _days(w.days), "hours": _hours(w.start, w.end), "weight": w.weight,
                         "sources": list(w.sources)} for w in sorted(WINDOWS[p], key=lambda w: -w.weight)],
            "content": CONTENT[p],
        } for p in Platform},
        "content": CONTENT["all"],
        "genres_india": [["Beauty & makeup", 52], ["Fashion & trends", 52], ["Lifestyle & fitness", 42],
                         ["Comedy", 39], ["Sports", 38], ["Travel", 37]],
        "sources": {k: {"title": t, "url": u} for k, (t, u) in SOURCES.items()},
        "reviewed": "2026-12",
    }
