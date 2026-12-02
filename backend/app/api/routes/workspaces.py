"""Workspaces the signed-in user belongs to (no X-Workspace-Id needed)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import AuthUser, current_user
from app.db import repo

router = APIRouter(prefix="/api/me", tags=["me"])


class NewWorkspace(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.get("/workspaces")
async def my_workspaces(user: AuthUser = Depends(current_user)):
    return await repo.list_workspaces(user.user_id)


@router.post("/workspaces", status_code=201)
async def create_workspace(body: NewWorkspace, user: AuthUser = Depends(current_user)):
    return await repo.create_workspace(user.user_id, body.name.strip())
