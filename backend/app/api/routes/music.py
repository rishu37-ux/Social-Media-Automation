"""Music page: the background-music library (installation-wide). Admins add and remove tracks."""
import asyncio
import tempfile
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import AuthUser, current_user, require_admin
from app.db.models import MusicTrack
from app.db.session import SessionLocal
from app.pipeline import music_sync as ms
from app.pipeline.music import has_licence

router = APIRouter(prefix="/api/music", tags=["music"])
MAX_UPLOAD_BYTES = 30 * 1024 * 1024


@router.get("")
async def list_tracks(_: AuthUser = Depends(current_user)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(MusicTrack).order_by(MusicTrack.mood, MusicTrack.title))).scalars().all()
    return [ms.track_out(t) for t in rows]


class CommonsIn(BaseModel):
    title: str
    mood: str


@router.post("/commons", status_code=201)
async def add_from_commons(body: CommonsIn, user: AuthUser = Depends(require_admin)):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            def fetch():
                with httpx.Client(follow_redirects=True) as client:
                    return ms.commons_track(body.title, body.mood, client, Path(tmp))
            fields, mp3 = await asyncio.to_thread(fetch)
        except ms.LicenceRejected as exc:
            raise HTTPException(400, f"Not added: {exc}") from exc
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(502, "Couldn't reach Wikimedia Commons") from exc
        return await ms.save_track(fields, mp3, user.user_id)


class StarterIn(BaseModel):
    per_mood: int = Field(default=2, ge=1, le=5)


@router.post("/starter-pack", status_code=202)
async def starter_pack(body: StarterIn, user: AuthUser = Depends(require_admin)):
    """Free tracks for every mood from Wikimedia Commons, licence-checked; runs in the background."""
    import json

    from app.api.deps import redis
    from app.pipeline.music_starter import STATUS_KEY
    from app.workers.tasks import music_starter_pack

    await redis.set(STATUS_KEY, json.dumps({"state": "queued", "added": 0}), ex=3600)
    music_starter_pack.delay(body.per_mood, str(user.user_id))
    return {"state": "queued"}


@router.get("/starter-pack")
async def starter_pack_status(_: AuthUser = Depends(require_admin)):
    import json

    from app.api.deps import redis
    from app.pipeline.music_starter import STATUS_KEY

    raw = await redis.get(STATUS_KEY)
    return json.loads(raw) if raw else {"state": "idle"}


@router.post("/upload", status_code=201)
async def upload_track(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=200),
    mood: str = Form(...),
    source: str = Form(..., min_length=2, max_length=200),
    license: str = Form(..., max_length=2000),
    artist: str = Form("", max_length=200),
    attribution: str = Form("", max_length=500),
    source_page: str = Form("", max_length=500),
    user: AuthUser = Depends(require_admin),
):
    if mood not in ms.MOODS:
        raise HTTPException(400, f"mood must be one of {', '.join(ms.MOODS)}")
    if not has_licence(license):
        raise HTTPException(400, "Describe the licence you hold for this track (e.g. your library's licence name "
                                 "and licence ID). Tracks without one can't be used.")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "upload"
        size = 0
        with open(raw, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Files up to 30 MB")
                f.write(chunk)
        try:
            duration = await asyncio.to_thread(ms.to_mp3, raw, Path(tmp) / "track.mp3")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        fields = {"title": title.strip(), "artist": artist.strip() or None, "mood": mood,
                  "duration_s": round(duration, 1), "source": source.strip(),
                  "source_page": source_page.strip() or None, "license": license.strip(),
                  "attribution": attribution.strip() or None}
        return await ms.save_track(fields, Path(tmp) / "track.mp3", user.user_id)


@router.delete("/{track_id}", status_code=204)
async def delete_track(track_id: uuid.UUID, _: AuthUser = Depends(require_admin)) -> None:
    async with SessionLocal() as db:
        track = await db.get(MusicTrack, track_id)
        if track is None:
            raise HTTPException(404, "track not found")
        key = track.s3_key
        await db.delete(track)
        await db.commit()
    from app.pipeline.storage import delete_object
    try:  # videos already rendered keep their mixed-in copy; this only frees storage
        await asyncio.to_thread(delete_object, key)
    except Exception:
        pass
