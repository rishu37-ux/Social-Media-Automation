"""The portal's own sign-in (AUTH_MODE=local): scrypt password hashes and HS256 session tokens.

The first person to open a fresh installation creates the admin account; the admin
adds everyone else. Tokens are short JWTs signed with AUTH_SECRET (or a key derived
from TOKEN_ENCRYPTION_KEY), checked on every request like Clerk's.
"""
import base64
import hashlib
import hmac
import secrets
import time

import jwt

from app.core.config import get_settings

ISSUER = "social-studio"
AUDIENCE = "social-studio-web"
SESSION_S = 7 * 24 * 3600
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        # Same work as a real check, so timing doesn't reveal which emails exist
        hashlib.scrypt(password.encode(), salt=b"0" * 16, n=_N, r=_R, p=_P, dklen=32)
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(digest)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(digest))


def _secret() -> bytes:
    s = get_settings()
    if s.auth_secret:
        return s.auth_secret.encode()
    return hmac.new(base64.b64decode(s.token_encryption_key), b"social-studio local auth", hashlib.sha256).digest()


def issue_token(subject: str, ttl_s: int = SESSION_S) -> tuple[str, int]:
    now = int(time.time())
    exp = now + ttl_s
    token = jwt.encode({"sub": subject, "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": exp},
                       _secret(), algorithm="HS256")
    return token, exp


def verify_token(token: str) -> dict:
    """Raises jwt.PyJWTError when the token is invalid or expired."""
    return jwt.decode(token, _secret(), algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE, leeway=5,
                      options={"require": ["exp", "iat", "iss", "sub", "aud"]})
