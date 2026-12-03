"""Free music starter pack: finds audio on Wikimedia Commons for each mood and adds the files
whose licence is safe for commercial videos (public domain, CC0, CC BY). Every file is checked
by music_sync.classify_licence before it is downloaded; share-alike, non-commercial and
no-derivatives files are skipped.

Runs on the installation's own server (Celery, sync queue), politely: one Commons request at a
time, honouring Retry-After when Commons asks us to slow down.
"""
import json
import tempfile
import time
import uuid
from pathlib import Path

import httpx

from app.pipeline import music_sync as ms

MOOD_QUERIES = {
    "calm": "calm piano", "uplifting": "uplifting happy", "dramatic": "dramatic orchestral",
    "mysterious": "mysterious ambient", "energetic": "energetic upbeat", "lofi": "chill lounge",
}
STATUS_KEY = "music:starter-pack"
MIN_S, MAX_S = 45, 600
TIME_BUDGET_S = 15 * 60  # stop after this long and report what was added


def _get(client: httpx.Client, params: dict) -> dict:
    for _ in range(4):
        r = client.get(ms.API, params={**params, "format": "json", "formatversion": "2"}, headers=ms.HEADERS, timeout=30)
        if r.status_code == 429:
            wait = int(r.headers.get("retry-after", "30") or 30)
            if wait > 120:
                raise RuntimeError(f"Wikimedia asked us to wait {wait // 60} minutes")
            time.sleep(wait)
            continue
        r.raise_for_status()
        time.sleep(1)  # one request a second at most
        return r.json()
    raise RuntimeError("Wikimedia Commons is busy; try again later")


def find_candidates(client: httpx.Client, query: str, limit: int = 25) -> list[str]:
    """Commons audio files for `query` whose licence we accept and whose length suits background music."""
    data = _get(client, {"action": "query", "generator": "search", "gsrsearch": f"filetype:audio {query}",
                         "gsrnamespace": 6, "gsrlimit": limit, "prop": "imageinfo",
                         "iiprop": "mime|size|extmetadata", "iiextmetadatafilter": "LicenseShortName"})
    out = []
    for page in sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0)):
        info = (page.get("imageinfo") or [{}])[0]
        if not str(info.get("mime", "")).startswith(("audio/", "application/ogg")):
            continue
        duration = info.get("duration")
        if duration is not None and not MIN_S <= float(duration) <= MAX_S:
            continue
        try:
            ms.classify_licence(info.get("extmetadata", {}).get("LicenseShortName", {}).get("value", ""))
        except ms.LicenceRejected:
            continue
        out.append(page["title"])
    return out


async def add_starter_pack(per_mood: int = 2, user_id: uuid.UUID | None = None, status=None) -> dict:
    """Adds up to `per_mood` tracks per mood that aren't in the library yet. Returns {added, skipped}."""
    from sqlalchemy import select

    from app.db.models import MusicTrack
    from app.db.session import SessionLocal

    async with SessionLocal() as db:
        have = set((await db.execute(select(MusicTrack.source_page))).scalars())
    added, skipped = [], []
    deadline = time.monotonic() + TIME_BUDGET_S
    with httpx.Client(follow_redirects=True) as client:
        for mood, query in MOOD_QUERIES.items():
            if time.monotonic() > deadline:
                skipped.append(f"{mood}: stopped, time limit reached")
                continue
            if status:
                status({"state": "running", "mood": mood, "added": len(added)})
            count = 0
            try:
                titles = find_candidates(client, query)
            except Exception as exc:
                skipped.append(f"{mood}: search failed ({exc})")
                continue
            for title in titles:
                if count >= per_mood or time.monotonic() > deadline:
                    break
                if status:
                    status({"state": "running", "mood": mood, "added": len(added), "checking": title.removeprefix("File:")})
                page = "https://commons.wikimedia.org/wiki/" + title.replace(" ", "_")
                if page in have:
                    continue
                try:
                    with tempfile.TemporaryDirectory() as tmp:
                        fields, mp3 = ms.commons_track(title, mood, client, Path(tmp))
                        if not MIN_S <= fields["duration_s"] <= MAX_S:
                            continue
                        track = await ms.save_track(fields, mp3, user_id)
                except Exception as exc:  # licence, format or download problem: try the next file
                    skipped.append(f"{title}: {exc}"[:200])
                    time.sleep(2)
                    continue
                time.sleep(2)  # spread downloads out
                have.add(page)
                added.append({"title": track["title"], "mood": mood, "license": track["license"]})
                count += 1
    return {"added": added, "skipped": skipped}


def encode_status(value: dict) -> str:
    return json.dumps(value)
