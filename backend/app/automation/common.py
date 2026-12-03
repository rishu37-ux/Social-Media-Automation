import uuid
from datetime import datetime

from sqlalchemy import select

from app.db.models import AgentEvent, AutopilotSettings
from app.db.session import SessionLocal


async def settings_for(db, workspace_id: uuid.UUID) -> AutopilotSettings:
    st = await db.get(AutopilotSettings, workspace_id)
    if st is None:
        st = AutopilotSettings(workspace_id=workspace_id, enabled=False, min_queue=6, retry_failed=True,
                               cross_post=False)
        db.add(st)
        await db.flush()
    return st


async def log(workspace_id: uuid.UUID, agent: str, kind: str, message: str, data: dict | None = None) -> None:
    async with SessionLocal() as db:
        db.add(AgentEvent(workspace_id=workspace_id, agent=agent, kind=kind, message=message, data=data))
        await db.commit()


async def logged_since(db, workspace_id: uuid.UUID, kind: str, since: datetime | None = None,
                       key: str | None = None) -> bool:
    """Whether this kind of event (for `key`, matched on data->>'key') was logged since `since`."""
    q = select(AgentEvent.id).where(AgentEvent.workspace_id == workspace_id, AgentEvent.kind == kind)
    if since is not None:
        q = q.where(AgentEvent.created_at >= since)
    if key is not None:
        q = q.where(AgentEvent.data["key"].astext == key)
    return (await db.execute(q.limit(1))).first() is not None
