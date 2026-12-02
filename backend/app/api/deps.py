"""Authentication (Clerk session JWTs) and workspace authorization.

The frontend sends `Authorization: Bearer <Clerk session token>` (from
`useAuth().getToken()`) and `X-Workspace-Id`. We verify the token locally
against Clerk's JWKS (networkless after the first key fetch), map the Clerk
user to a local `users` row, and check the membership role for the workspace.
"""
import asyncio
import uuid
from dataclasses import dataclass
from functools import lru_cache

import jwt
import redis.asyncio as aioredis
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.db import repo

redis = aioredis.from_url(get_settings().redis_url, decode_responses=True)
bearer = HTTPBearer(auto_error=False)
LEEWAY_S = 5  # Clerk session tokens live ~60 s; allow small clock skew


@dataclass
class AuthUser:
    user_id: uuid.UUID
    clerk_user_id: str
    session_id: str | None
    is_admin: bool = False


@dataclass(kw_only=True)
class Principal(AuthUser):
    workspace_id: uuid.UUID
    role: str  # owner | editor | viewer


@lru_cache
def _jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(get_settings().clerk_jwks_url, cache_keys=True, lifespan=3600)


async def verify_clerk_token(token: str) -> dict:
    s = get_settings()
    if not s.clerk_issuer:
        raise HTTPException(500, "CLERK_ISSUER is not configured")
    try:
        # PyJWKClient uses blocking urllib on a cache miss (first call, key rotation)
        signing_key = await asyncio.to_thread(_jwks_client().get_signing_key_from_jwt, token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=s.clerk_issuer.rstrip("/"),
            leeway=LEEWAY_S,
            options={"require": ["exp", "iat", "iss", "sub"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503, "could not fetch Clerk signing keys") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "invalid session token", headers={"WWW-Authenticate": "Bearer"}) from exc

    # Clerk recommends checking the authorized party to stop tokens minted for
    # another of your apps (or a malicious origin) from being replayed here.
    azp = claims.get("azp")
    if azp is not None and azp not in s.allowed_azp:
        raise HTTPException(401, "token issued for a different origin")
    # v2 tokens mark sessions with unfinished tasks (e.g. choose an org) as sts="pending".
    if claims.get("sts") == "pending":
        raise HTTPException(401, "session is not fully authenticated")
    return claims


async def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> AuthUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(401, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    if get_settings().auth_mode == "local":
        from app.core import local_auth

        try:
            claims = local_auth.verify_token(creds.credentials)
        except jwt.PyJWTError as exc:
            raise HTTPException(401, "invalid session token", headers={"WWW-Authenticate": "Bearer"}) from exc
        user = await repo.get_local_user(claims["sub"])
        if user is None:  # account removed since the token was issued
            raise HTTPException(401, "account not found", headers={"WWW-Authenticate": "Bearer"})
        return AuthUser(user_id=user["id"], clerk_user_id=claims["sub"], session_id=None, is_admin=user["is_admin"])
    claims = await verify_clerk_token(creds.credentials)
    user_id, is_admin = await repo.get_or_create_user_with_role(claims["sub"])
    return AuthUser(user_id=user_id, clerk_user_id=claims["sub"], session_id=claims.get("sid"), is_admin=is_admin)


async def current_principal(
    user: AuthUser = Depends(current_user),
    x_workspace_id: str = Header(..., description="Workspace the request acts on"),
) -> Principal:
    try:
        workspace_id = uuid.UUID(x_workspace_id)
    except ValueError as exc:
        raise HTTPException(400, "X-Workspace-Id must be a UUID") from exc
    role = await repo.get_role(user.user_id, workspace_id)
    if role is None:
        # 404 rather than 403 so workspace ids can't be probed
        raise HTTPException(404, "workspace not found")
    return Principal(**vars(user), workspace_id=workspace_id, role=role)


async def require_admin(user: AuthUser = Depends(current_user)) -> AuthUser:
    if not user.is_admin:
        raise HTTPException(403, "Only the installation admin can change keys and settings")
    return user


def require_editor(p: Principal) -> Principal:
    if p.role not in ("owner", "editor"):
        raise HTTPException(403, "editor role required")
    return p
