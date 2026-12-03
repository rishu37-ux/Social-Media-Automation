"""Built-in sign-in (AUTH_MODE=local) and media on the server's own disk."""
import asyncio
import time
import uuid

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api import deps
from app.core import local_auth
from app.core.config import get_settings
from app.pipeline import storage


def test_password_hashing():
    h = local_auth.hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct" not in h
    assert local_auth.verify_password("correct horse", h)
    assert not local_auth.verify_password("wrong", h)
    assert not local_auth.verify_password("x", None) and not local_auth.verify_password("x", "garbage")
    assert local_auth.hash_password("same") != local_auth.hash_password("same")  # salted


def test_tokens(monkeypatch):
    token, exp = local_auth.issue_token("local:abc")
    assert local_auth.verify_token(token)["sub"] == "local:abc" and exp > time.time()
    expired, _ = local_auth.issue_token("local:abc", ttl_s=-60)
    forged = jwt.encode({"sub": "local:abc", "iss": local_auth.ISSUER, "aud": local_auth.AUDIENCE,
                         "iat": 0, "exp": 2**31}, "guess", algorithm="HS256")
    for bad in (expired, forged, "nope"):
        with pytest.raises(jwt.PyJWTError):
            local_auth.verify_token(bad)
    monkeypatch.setattr(get_settings(), "auth_secret", "another-secret")  # rotating the secret signs everyone out
    with pytest.raises(jwt.PyJWTError):
        local_auth.verify_token(token)


def test_current_user_local(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_mode", "local")
    uid = uuid.uuid4()

    async def get_local_user(subject):
        return {"id": uid, "is_admin": True, "email": "a@b.co"} if subject == "local:me" else None
    monkeypatch.setattr(deps.repo, "get_local_user", get_local_user)
    creds = lambda t: HTTPAuthorizationCredentials(scheme="Bearer", credentials=t)  # noqa: E731
    user = asyncio.run(deps.current_user(creds(local_auth.issue_token("local:me")[0])))
    assert (user.user_id, user.is_admin) == (uid, True)
    for bad in (local_auth.issue_token("local:deleted")[0], "junk"):
        with pytest.raises(HTTPException) as e:
            asyncio.run(deps.current_user(creds(bad)))
        assert e.value.status_code == 401


def test_local_storage(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "storage_backend", "local")
    monkeypatch.setattr(s, "media_dir", str(tmp_path / "media"))
    monkeypatch.setattr(s, "public_base_url", "https://studio.example.com")
    src = tmp_path / "v.mp4"
    src.write_bytes(b"video")
    storage.upload_file(str(src), "renders/abc/final.mp4", "video/mp4")
    assert (tmp_path / "media/renders/abc/final.mp4").read_bytes() == b"video"
    out = storage.download_to("renders/abc/final.mp4", str(tmp_path / "copy.mp4"))
    assert open(out, "rb").read() == b"video"

    url = storage.presigned_get_url("renders/abc/final.mp4", expires_s=60)
    assert url.startswith("https://studio.example.com/media/renders/abc/final.mp4?exp=")
    exp = int(url.split("exp=")[1].split("&")[0])
    sig = url.split("sig=")[1]
    assert storage.verify_media_link("renders/abc/final.mp4", exp, sig)
    assert not storage.verify_media_link("renders/abc/other.mp4", exp, sig)    # signature is per file
    assert not storage.verify_media_link("renders/abc/final.mp4", exp - 3600, sig)
    with pytest.raises(ValueError):
        storage.local_path("../../etc/passwd")
    assert storage.publicly_reachable()
    monkeypatch.setattr(s, "public_base_url", "http://localhost:8000")
    assert not storage.publicly_reachable()
    storage.delete_object("renders/abc/final.mp4")
    storage.delete_object("renders/abc/final.mp4")  # already gone: no error
    assert not (tmp_path / "media/renders/abc/final.mp4").exists()

    from app.api.routes import media
    with pytest.raises(HTTPException) as e:
        asyncio.run(media.media("renders/abc/final.mp4", exp, "bad"))
    assert e.value.status_code == 403
