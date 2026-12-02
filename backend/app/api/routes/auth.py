"""The portal's own sign-in (AUTH_MODE=local): first-run admin account, sign in, team accounts, password change."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import AuthUser, current_user, redis, require_admin
from app.core import local_auth
from app.core.config import get_settings
from app.db import repo

router = APIRouter(prefix="/api/auth", tags=["auth"])
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_ATTEMPTS = 10  # per email and per client address, per 15 minutes


def _local_only() -> None:
    if get_settings().auth_mode != "local":
        raise HTTPException(404, "This installation signs in with Clerk")


def _email(raw: str) -> str:
    email = raw.strip().lower()
    if not EMAIL.fullmatch(email) or len(email) > 254:
        raise HTTPException(422, "Enter a valid email address")
    return email


class Credentials(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=200)


class FirstAccount(Credentials):
    password: str = Field(min_length=8, max_length=200)
    workspace_name: str = Field(default="My studio", min_length=1, max_length=80)


class NewMember(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=200)
    workspace_id: uuid.UUID | None = None
    role: str = Field(default="editor", pattern="^(owner|editor|viewer)$")


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


def _session(subject: str, email: str, is_admin: bool) -> dict:
    token, exp = local_auth.issue_token(subject)
    return {"token": token, "expires_at": exp, "email": email, "is_admin": is_admin}


@router.get("/status")
async def status():
    """Public: which sign-in this installation uses, and whether it still needs its first (admin) account."""
    mode = get_settings().auth_mode
    return {"mode": mode, "needs_first_user": mode == "local" and not await repo.any_users()}


@router.post("/register", status_code=201)
async def register_first_user(body: FirstAccount):
    _local_only()
    email = _email(body.email)
    try:
        user = await repo.create_local_user(email, local_auth.hash_password(body.password), first_admin=True,
                                            workspace_name=body.workspace_name.strip())
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if user is None:
        raise HTTPException(403, "This portal already has an admin. Ask them to add you.")
    return _session(user["subject"], email, True)


async def _throttle(*keys: str) -> None:
    for key in keys:
        n = await redis.incr(key)
        if n == 1:
            await redis.expire(key, 900)
        if n > MAX_ATTEMPTS:
            raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")


@router.post("/login")
async def login(body: Credentials, request: Request):
    _local_only()
    email = body.email.strip().lower()
    client = request.client.host if request.client else "unknown"
    await _throttle(f"login:email:{email}", f"login:ip:{client}")
    found = await repo.find_login(email)
    if not local_auth.verify_password(body.password, found and found["password_hash"]):
        raise HTTPException(401, "Wrong email or password")
    await redis.delete(f"login:email:{email}")
    return _session(found["subject"], email, found["is_admin"])


@router.get("/users")
async def list_users(_: AuthUser = Depends(require_admin)):
    _local_only()
    return await repo.list_local_users()


@router.post("/users", status_code=201)
async def add_user(body: NewMember, admin: AuthUser = Depends(require_admin)):
    """Admin adds a team member, optionally into one of the admin's workspaces."""
    _local_only()
    email = _email(body.email)
    if body.workspace_id and await repo.get_role(admin.user_id, body.workspace_id) != "owner":
        raise HTTPException(404, "workspace not found")
    try:
        user = await repo.create_local_user(email, local_auth.hash_password(body.password), first_admin=False,
                                            workspace_name=None if body.workspace_id else "My studio")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if body.workspace_id:
        await repo.add_member(body.workspace_id, user["id"], body.role)
    return {"id": str(user["id"]), "email": email}


@router.post("/password")
async def change_password(body: PasswordChange, user: AuthUser = Depends(current_user)):
    _local_only()
    if not local_auth.verify_password(body.current_password, await repo.password_hash_of(user.user_id)):
        raise HTTPException(400, "Your current password is wrong")
    await repo.set_password(user.user_id, local_auth.hash_password(body.new_password))
    return {"ok": True}
