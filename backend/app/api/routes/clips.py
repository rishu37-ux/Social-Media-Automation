"""Clipper: reels cut from your own long videos and live streams (pipeline/clipper.py)."""
import asyncio
import shutil
import tempfile
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select

from app.api.deps import Principal, current_principal, require_editor
from app.db.models import ChannelBriefRow, ClipJob
from app.db.session import SessionLocal

router = APIRouter(prefix="/api/clips", tags=["clipper"])
MAX_UPLOAD_BYTES = 4 * 1024**3
RIGHTS = "Confirm that you own this video or have the rights to post clips of it"


def _out(j: ClipJob) -> dict:
    return {"id": str(j.id), "brief_id": str(j.brief_id), "run_id": str(j.run_id) if j.run_id else None,
            "source_url": j.source_url, "source_title": j.source_title, "uploaded": bool(j.source_key),
            "max_clips": j.max_clips, "max_minutes": j.max_minutes, "status": j.status, "progress": j.progress,
            "error": j.error, "clips": (j.clips or {}).get("items", []), "created_at": j.created_at.isoformat()}


async def _brief(db, brief_id: uuid.UUID, p: Principal) -> ChannelBriefRow:
    row = await db.get(ChannelBriefRow, brief_id)
    if not row or row.workspace_id != p.workspace_id or row.deleted_at is not None:
        raise HTTPException(404, "brief not found")
    return row


async def _start(db, job: ClipJob) -> dict:
    db.add(job)
    await db.commit()
    from app.workers.tasks import make_clips

    make_clips.delay(str(job.id))
    return _out(job)


class ClipFromLink(BaseModel):
    brief_id: uuid.UUID
    url: HttpUrl
    max_clips: int = Field(5, ge=1, le=10)
    max_minutes: int = Field(60, ge=2, le=180)
    rights_confirmed: bool


@router.post("", status_code=202)
async def clip_link(body: ClipFromLink, p: Principal = Depends(current_principal)):
    require_editor(p)
    if not body.rights_confirmed:
        raise HTTPException(400, RIGHTS)
    async with SessionLocal() as db:
        await _brief(db, body.brief_id, p)
        return await _start(db, ClipJob(workspace_id=p.workspace_id, brief_id=body.brief_id, source_url=str(body.url),
                                        max_clips=body.max_clips, max_minutes=body.max_minutes,
                                        rights_confirmed_by=p.user_id))


@router.post("/upload", status_code=202)
async def clip_upload(
    file: UploadFile = File(...),
    brief_id: uuid.UUID = Form(...),
    max_clips: int = Form(5, ge=1, le=10),
    max_minutes: int = Form(60, ge=2, le=180),
    rights_confirmed: bool = Form(...),
    p: Principal = Depends(current_principal),
):
    """For videos on your computer, or when a site blocks downloads from the server."""
    require_editor(p)
    if not rights_confirmed:
        raise HTTPException(400, RIGHTS)
    if not (file.content_type or "").startswith("video/"):
        raise HTTPException(400, "Upload a video file (MP4, MOV, MKV...)")
    from app.pipeline.storage import upload_file

    key = f"clip-sources/{uuid.uuid4()}"
    with tempfile.NamedTemporaryFile(suffix=".video") as tmp:
        await asyncio.to_thread(shutil.copyfileobj, file.file, tmp, 16 * 1024 * 1024)
        tmp.flush()
        if tmp.tell() > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "The file is larger than 4 GB")
        await asyncio.to_thread(upload_file, tmp.name, key, file.content_type)
    async with SessionLocal() as db:
        await _brief(db, brief_id, p)
        return await _start(db, ClipJob(workspace_id=p.workspace_id, brief_id=brief_id, source_key=key,
                                        source_title=(file.filename or "your video")[:300], max_clips=max_clips,
                                        max_minutes=max_minutes, rights_confirmed_by=p.user_id))


@router.get("")
async def list_jobs(p: Principal = Depends(current_principal)):
    async with SessionLocal() as db:
        rows = (await db.execute(select(ClipJob).where(ClipJob.workspace_id == p.workspace_id)
                                 .order_by(ClipJob.created_at.desc()).limit(30))).scalars().all()
    return [_out(j) for j in rows]
