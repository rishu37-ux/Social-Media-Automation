"""Add background-music tracks to the catalog from Wikimedia Commons, with their licence.

Commons stores machine-readable licence data for every file, so the licence in
our catalog comes from the source, not from someone typing it in. Only licences
that are safe for commercial videos on Facebook, Instagram and YouTube are
accepted:

  accepted: public domain, CC0, CC BY (any version)  -> credit added to captions for CC BY
  rejected: NC (non-commercial), ND (no derivatives: syncing to video is a derivative),
            SA (share-alike: the whole video would have to be CC BY-SA), anything else

Usage (from backend/):
  python -m app.pipeline.music_sync add "File:Some track.ogg" --mood calm
  python -m app.pipeline.music_sync upload          # push the MP3s to S3

`add` downloads the file, converts it to a loudness-normalized 192 kbps MP3 in
assets/music/tracks/ (not committed: see .gitignore), measures its duration and
appends a catalog entry. `upload` copies those MP3s to S3 at each entry's "file" key.
YouTube Content ID can still wrongly claim free music; the catalog keeps the
source page so a claim can be disputed with proof.
"""
import argparse
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

import httpx

from app.pipeline.music import CATALOG

API = "https://commons.wikimedia.org/w/api.php"
# Generic client name: no project or personal details in requests to outside services.
HEADERS = {"User-Agent": "social-studio-music-sync/0.1"}
TRACK_DIR = CATALOG.parent / "tracks"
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


def _plain(value: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()


def fetch_metadata(title: str, client: httpx.Client) -> dict:
    r = client.get(API, params={
        "action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|mime|extmetadata",
        "format": "json", "formatversion": "2",
    }, headers=HEADERS, timeout=30)
    r.raise_for_status()
    page = r.json()["query"]["pages"][0]
    if page.get("missing") or not page.get("imageinfo"):
        raise LookupError(f"{title} not found on Wikimedia Commons")
    info = page["imageinfo"][0]
    meta = {k: _plain(v.get("value")) for k, v in info.get("extmetadata", {}).items()}
    if not info.get("mime", "").startswith(("audio/", "application/ogg", "video/ogg")):
        raise ValueError(f"{title} is not an audio file ({info.get('mime')})")
    return {"url": info["url"], "mime": info["mime"], "page": page["title"], **meta}


def catalog_entry(title: str, meta: dict, mood: str, duration_s: float) -> dict:
    kind = classify_licence(meta.get("LicenseShortName", ""))
    name = meta.get("ObjectName") or title.removeprefix("File:").rsplit(".", 1)[0]
    artist = meta.get("Artist") or "Unknown artist"
    licence = meta["LicenseShortName"]
    licence_url = meta.get("LicenseUrl", "")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]
    source_page = "https://commons.wikimedia.org/wiki/" + meta["page"].replace(" ", "_")
    return {
        "file": f"music/{slug}.mp3",
        "title": name,
        "artist": artist,
        "mood": mood,
        "duration_s": round(duration_s, 1),
        "source": "Wikimedia Commons",
        "source_page": source_page,
        "license": f"{licence} ({licence_url})" if licence_url else licence,
        # CC BY needs a credit; the Publisher puts it in every caption.
        "attribution": (f'Music: "{name}" by {artist}, {licence}' + (f" {licence_url}" if licence_url else ""))
                       if kind == "attribution" else None,
    }


def to_mp3(src: Path, dst: Path) -> float:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-af", "loudnorm=I=-16:TP=-1.5",
                    "-ar", "44100", "-b:a", "192k", str(dst)], check=True)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)],
                         capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def add(title: str, mood: str, client: httpx.Client | None = None, catalog: Path = CATALOG,
        track_dir: Path = TRACK_DIR) -> dict:
    if mood not in MOODS:
        raise ValueError(f"mood must be one of {MOODS}")
    title = title if title.startswith("File:") else f"File:{title}"
    own = client is None
    client = client or httpx.Client(follow_redirects=True)
    try:
        meta = fetch_metadata(title, client)
        classify_licence(meta.get("LicenseShortName", ""))  # reject before downloading anything
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "source"
            with client.stream("GET", meta["url"], headers=HEADERS, timeout=120) as r:
                r.raise_for_status()
                with open(raw, "wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
            entry = catalog_entry(title, meta, mood, 0)
            entry["duration_s"] = round(to_mp3(raw, track_dir / Path(entry["file"]).name), 1)
    finally:
        if own:
            client.close()

    entries = [e for e in json.loads(catalog.read_text()) if e.get("file") != entry["file"]
               and not str(e.get("license", "")).lower().startswith("replace with")]  # drop the placeholder
    catalog.write_text(json.dumps(entries + [entry], indent=2, ensure_ascii=False) + "\n")
    return entry


def upload(catalog: Path = CATALOG, track_dir: Path = TRACK_DIR) -> list[str]:
    from app.pipeline.storage import upload_file

    done = []
    for e in json.loads(catalog.read_text()):
        local = track_dir / Path(e["file"]).name
        if local.exists():
            upload_file(str(local), e["file"], "audio/mpeg")
            done.append(e["file"])
    return done


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add a Commons audio file to the catalog")
    a.add_argument("title", help='e.g. "File:Some track.ogg"')
    a.add_argument("--mood", required=True, choices=MOODS)
    sub.add_parser("upload", help="upload catalogued MP3s to S3")
    args = p.parse_args()
    if args.cmd == "add":
        try:
            print(json.dumps(add(args.title, args.mood), indent=2, ensure_ascii=False))
        except LicenceRejected as exc:
            raise SystemExit(f"Not added: {exc}")
    else:
        print("\n".join(upload()) or "nothing to upload")


if __name__ == "__main__":
    main()
