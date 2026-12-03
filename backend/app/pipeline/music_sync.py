"""Add background music to the library (music_tracks table + S3), always with its licence.

Two ways in, both used by the Music page (api/routes/music.py):
- Wikimedia Commons: the licence is read from the file's Commons metadata. Only
  licences safe for commercial videos on Facebook, Instagram and YouTube pass:
    accepted: public domain, CC0, CC BY (any version)  -> CC BY credit goes into captions
    rejected: NC (non-commercial), ND (no derivatives: setting music to video is a
              derivative), SA/copyleft (the whole video would inherit the licence)
- Your own file (e.g. from a paid library): you state the licence; it must not be empty.

Every track is converted to a loudness-normalized 192 kbps MP3 before upload.
YouTube Content ID can still wrongly claim free music; the library keeps the
source page so a claim can be disputed with proof.

Command line (from backend/, with the database configured):
  python -m app.pipeline.music_sync add "File:Some track.ogg" --mood calm
"""
import argparse
import asyncio
import html
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx

API = "https://commons.wikimedia.org/w/api.php"
# Generic client name: no project or personal details in requests to outside services.
HEADERS = {"User-Agent": "social-studio-music-sync/0.1"}
MOODS = ("calm", "uplifting", "dramatic", "mysterious", "energetic", "lofi")


class LicenceRejected(ValueError):
    pass


def classify_licence(short_name: str) -> str:
    """Returns "public_domain" or "attribution"; raises LicenceRejected for anything unsafe."""
    name = (short_name or "").strip()
    lowered = name.lower()
    if not name:
        raise LicenceRejected("no licence information on the file page")
    if any(tag in lowered for tag in ("-nc", " nc", "noncommercial", "non-commercial")):
        raise LicenceRejected(f"{name}: non-commercial only")
    if any(tag in lowered for tag in ("-nd", " nd", "noderiv")):
        raise LicenceRejected(f"{name}: no derivatives (setting music to video is a derivative)")
    if any(tag in lowered for tag in ("-sa", " sa", "sharealike", "share-alike", "gfdl", "gpl")):
        raise LicenceRejected(f"{name}: share-alike/copyleft would apply to the whole video")
    if lowered in ("public domain", "pd") or lowered.startswith(("public domain", "pd-", "cc0", "cc-zero", "cc zero")):
        return "public_domain"
    if re.fullmatch(r"cc[ -]by[ -]\d(\.\d)?", lowered):
        return "attribution"
    raise LicenceRejected(f"{name}: not a licence we accept (need public domain, CC0 or CC BY)")


def _plain(value) -> str:
    # Most metadata values are HTML strings; a few (e.g. dates, sizes) arrive as numbers
    return html.unescape(re.sub(r"<[^>]+>", "", "" if value is None else str(value))).strip()


def _polite_get(client: httpx.Client, url: str, **kw) -> httpx.Response:
    """GET that waits and retries when Wikimedia answers 429 (Retry-After), as its API rules ask."""
    for attempt in range(4):
        r = client.get(url, headers=HEADERS, **kw)
        if r.status_code != 429 or attempt == 3:
            return r
        wait = int(r.headers.get("retry-after", "20") or 20)
        if wait > 120:  # asked to stay away for long: give up on this file rather than stall
            raise RuntimeError(f"Wikimedia asked us to wait {wait // 60} minutes; try again later")
        time.sleep(wait)
    return r


def fetch_metadata(title: str, client: httpx.Client) -> dict:
    r = _polite_get(client, API, params={
        "action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|mime|extmetadata",
        "format": "json", "formatversion": "2",
    }, timeout=30)
    r.raise_for_status()
    page = r.json()["query"]["pages"][0]
    if page.get("missing") or not page.get("imageinfo"):
        raise LookupError(f"{title} not found on Wikimedia Commons")
    info = page["imageinfo"][0]
    meta = {k: _plain(v.get("value")) for k, v in info.get("extmetadata", {}).items()}
    if not info.get("mime", "").startswith(("audio/", "application/ogg", "video/ogg")):
        raise ValueError(f"{title} is not an audio file ({info.get('mime')})")
    return {"url": info["url"], "mime": info["mime"], "page": page["title"], **meta}


def to_mp3(src: Path, dst: Path) -> float:
    """Convert any audio file to MP3 and return its duration. Fails for files that aren't audio."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn",
                             "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100", "-b:a", "192k", str(dst)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise ValueError("That file couldn't be read as audio")
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def commons_track(title: str, mood: str, client: httpx.Client, workdir: Path) -> tuple[dict, Path]:
    """Fetch a Commons audio file, check its licence, convert it. Returns (track fields, local mp3)."""
    if mood not in MOODS:
        raise ValueError(f"mood must be one of {MOODS}")
    title = title.strip()
    title = title if title.startswith("File:") else f"File:{title}"
    meta = fetch_metadata(title, client)
    kind = classify_licence(meta.get("LicenseShortName", ""))  # reject before downloading anything
    raw = workdir / "source"
    r = _polite_get(client, meta["url"], timeout=180)
    r.raise_for_status()
    raw.write_bytes(r.content)
    mp3 = workdir / "track.mp3"
    duration = to_mp3(raw, mp3)

    name = meta.get("ObjectName") or title.removeprefix("File:").rsplit(".", 1)[0]
    artist = meta.get("Artist") or None
    licence, licence_url = meta["LicenseShortName"], meta.get("LicenseUrl", "")
    return {
        "title": name,
        "artist": artist,
        "mood": mood,
        "duration_s": round(duration, 1),
        "source": "Wikimedia Commons",
        "source_page": "https://commons.wikimedia.org/wiki/" + meta["page"].replace(" ", "_"),
        "license": f"{licence} ({licence_url})" if licence_url else licence,
        "attribution": (f'Music: "{name}" by {artist or "unknown artist"}, {licence}'
                        + (f" {licence_url}" if licence_url else "")) if kind == "attribution" else None,
    }, mp3


async def save_track(fields: dict, mp3: Path, user_id: uuid.UUID | None = None) -> dict:
    """Upload the MP3 to S3 and add it to the library."""
    from app.db.models import MusicTrack
    from app.db.session import SessionLocal
    from app.pipeline.storage import upload_file

    slug = re.sub(r"[^a-z0-9]+", "-", fields["title"].lower()).strip("-")[:50] or "track"
    key = f"music/{slug}-{uuid.uuid4().hex[:8]}.mp3"
    await asyncio.to_thread(upload_file, str(mp3), key, "audio/mpeg")
    async with SessionLocal() as db:
        track = MusicTrack(s3_key=key, created_by=user_id, **fields)
        db.add(track)
        await db.commit()
        return track_out(track)


def track_out(t) -> dict:
    return {"id": str(t.id), "title": t.title, "artist": t.artist, "mood": t.mood, "duration_s": t.duration_s,
            "source": t.source, "source_page": t.source_page, "license": t.license, "attribution": t.attribution}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add a Wikimedia Commons audio file to the library")
    a.add_argument("title", help='e.g. "File:Some track.ogg"')
    a.add_argument("--mood", required=True, choices=MOODS)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(follow_redirects=True) as client:
        try:
            fields, mp3 = commons_track(args.title, args.mood, client, Path(tmp))
        except LicenceRejected as exc:
            raise SystemExit(f"Not added: {exc}")
        print(asyncio.run(save_track(fields, mp3)))


if __name__ == "__main__":
    main()
