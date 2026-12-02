"""Serves media stored on this server's disk through signed, expiring links (see pipeline/storage.py)."""
import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.pipeline import storage

router = APIRouter(tags=["media"])


@router.get("/media/{key:path}")
async def media(key: str, exp: int, sig: str):
    if not storage.verify_media_link(key, exp, sig):
        raise HTTPException(403, "This link has expired or is invalid")
    try:
        path = storage.local_path(key)
    except ValueError as exc:
        raise HTTPException(404, "not found") from exc
    if not path.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")
