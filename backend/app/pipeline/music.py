"""Pick a background track from the music library (music_tracks table, managed on the Music page).

Only tracks with a licence on record are used. With an empty library, videos are
rendered with the voiceover alone, which is fine on every platform.
"""
import random
from dataclasses import dataclass


@dataclass
class Track:
    file: str  # S3 key
    mood: str
    duration_s: float
    license: str
    attribution: str | None


def has_licence(text: str | None) -> bool:
    text = (text or "").strip()
    return bool(text) and not text.lower().startswith("replace with")


def _load_tracks() -> list[dict]:
    """Synchronous read: the renderer calls this from a worker thread."""
    import psycopg
    from psycopg.rows import dict_row

    from app.core.integrations import _sync_dsn

    with psycopg.connect(_sync_dsn(), connect_timeout=5, row_factory=dict_row) as conn:
        return conn.execute("SELECT s3_key AS file, mood, duration_s, license, attribution FROM music_tracks").fetchall()


def pick_track(mood: str, min_duration_s: float, recently_used: set[str] = frozenset()) -> Track | None:
    entries = [e for e in _load_tracks() if has_licence(e["license"])]
    if not entries:
        return None
    pool = [e for e in entries if e["mood"] == mood and e["duration_s"] >= min_duration_s] or entries
    fresh = [e for e in pool if e["file"] not in recently_used] or pool
    e = random.choice(fresh)
    return Track(e["file"], e["mood"], e["duration_s"], e["license"], e.get("attribution"))
