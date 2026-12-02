import uuid
from dataclasses import dataclass

import redis.asyncio as aioredis
from fastapi import Header, HTTPException

from app.core.config import get_settings

redis = aioredis.from_url(get_settings().redis_url, decode_responses=True)


@dataclass
class Principal:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    role: str  # owner | editor | viewer


async def current_principal(authorization: str = Header(...), x_workspace_id: str = Header(...)) -> Principal:
    """Verify the frontend's JWT (Auth.js / Clerk) and the user's membership.

    Replace this stub with real verification: decode the JWT with the issuer's
    JWKS, then load the membership row for (user, workspace).
    """
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    raise HTTPException(501, "wire up JWT verification in app/api/deps.py")


def require_editor(p: Principal) -> Principal:
    if p.role not in ("owner", "editor"):
        raise HTTPException(403, "editor role required")
    return p
