"""Rendered media: S3 / Cloudflare R2 when its keys are saved in the portal, else this server's disk.

Local files live under MEDIA_DIR (a volume shared by the API and the workers) and are
served by the API at /media/<key> with a signed, expiring link, the same way a
presigned S3 URL works. Facebook and Instagram fetch media from that link, so for
publishing the server must be reachable at PUBLIC_BASE_URL over the internet.
"""
import hashlib
import hmac
import os
import shutil
import time
from pathlib import Path
from urllib.parse import quote

import boto3

from app.core.config import get_settings
from app.core.integrations import setting


def backend() -> str:
    mode = get_settings().storage_backend
    if mode != "auto":
        return mode
    return "s3" if setting("aws_access_key_id") and setting("aws_secret_access_key") else "local"


def _bucket() -> str:
    return setting("s3_bucket") or "social-studio-media"


def _s3():
    # Keys from the Setup page if set; otherwise boto3's usual chain (env vars, instance role).
    return boto3.client(
        "s3",
        region_name=setting("s3_region"),
        endpoint_url=setting("s3_endpoint_url"),
        aws_access_key_id=setting("aws_access_key_id"),
        aws_secret_access_key=setting("aws_secret_access_key"),
    )


def local_path(key: str) -> Path:
    """The file for `key` under MEDIA_DIR; refuses keys that would escape it."""
    root = Path(get_settings().media_dir).resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise ValueError("invalid media key")
    return path


def upload_file(path: str, key: str, content_type: str) -> str:
    if backend() == "local":
        dst = local_path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
        return key
    _s3().upload_file(path, _bucket(), key, ExtraArgs={"ContentType": content_type})
    return key


def download_to(key: str, path: str) -> str:
    if backend() == "local":
        shutil.copyfile(local_path(key), path)
        return path
    _s3().download_file(_bucket(), key, path)
    return path


def _signature(key: str, exp: int) -> str:
    from app.core.local_auth import _secret

    return hmac.new(_secret(), f"media:{key}:{exp}".encode(), hashlib.sha256).hexdigest()


def verify_media_link(key: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(_signature(key, exp), sig)


def presigned_get_url(key: str, expires_s: int = 3600) -> str:
    """Meta pulls videos from this URL; keep the bucket itself private."""
    if backend() == "local":
        exp = int(time.time()) + expires_s
        base = get_settings().public_base_url.rstrip("/")
        return f"{base}/media/{quote(key)}?exp={exp}&sig={_signature(key, exp)}"
    return _s3().generate_presigned_url(
        "get_object", Params={"Bucket": _bucket(), "Key": key}, ExpiresIn=expires_s
    )


def delete_object(key: str) -> None:
    if backend() == "local":
        try:
            os.remove(local_path(key))
        except FileNotFoundError:
            pass
        return
    _s3().delete_object(Bucket=_bucket(), Key=key)


def publicly_reachable() -> bool:
    """Whether platforms can fetch local media: PUBLIC_BASE_URL isn't a local address."""
    host = get_settings().public_base_url.split("://", 1)[-1].split("/", 1)[0].split(":")[0]
    return host not in ("localhost", "127.0.0.1", "0.0.0.0", "api") and not host.endswith(".local")
