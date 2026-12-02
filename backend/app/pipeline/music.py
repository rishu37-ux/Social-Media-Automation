"""Pick a background track from a library we hold licences for.

assets/music/catalog.json entries:
  {"file": "s3/key.mp3", "mood": "calm", "bpm": 80, "duration_s": 120,
   "source": "YouTube Audio Library", "license": "YouTube Audio Library - no attribution",
   "attribution": null}
"""
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path

CATALOG = Path(os.getenv("MUSIC_CATALOG", Path(__file__).resolve().parents[3] / "assets" / "music" / "catalog.json"))


@dataclass
class Track:
    file: str
    mood: str
    duration_s: float
    license: str
    attribution: str | None


def has_licence(text: str | None) -> bool:
    text = (text or "").strip()
    return bool(text) and not text.lower().startswith("replace with")


def pick_track(mood: str, min_duration_s: float, recently_used: set[str] = frozenset()) -> Track:
    entries = json.loads(CATALOG.read_text())
    # Prefer tracks with a real licence on record; the pre-publish check blocks the rest.
    licensed = [e for e in entries if has_licence(e.get("license"))]
    entries = licensed or entries
    pool = [e for e in entries if e["mood"] == mood and e["duration_s"] >= min_duration_s] or entries
    fresh = [e for e in pool if e["file"] not in recently_used] or pool
    e = random.choice(fresh)
    return Track(e["file"], e["mood"], e["duration_s"], e["license"], e.get("attribution"))
