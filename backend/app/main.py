from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    accounts,
    analytics,
    auth,
    automation,
    briefs,
    clips,
    goals,
    media,
    music,
    platforms,
    runs,
    settings,
    system,
    webhooks,
    workspaces,
)
from app.core.config import get_settings


def create_app() -> FastAPI:
    app = FastAPI(title="Social Studio API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[get_settings().frontend_url],
        allow_credentials=False,  # bearer tokens, no cookies cross-origin
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Workspace-Id"],
    )
    app.include_router(auth.router)
    app.include_router(automation.router)
    app.include_router(clips.router)
    app.include_router(media.router)
    app.include_router(accounts.router)
    app.include_router(runs.router)
    app.include_router(briefs.router)
    app.include_router(goals.router)
    app.include_router(settings.router)
    app.include_router(music.router)
    app.include_router(platforms.router)
    app.include_router(analytics.router)
    app.include_router(workspaces.router)
    app.include_router(webhooks.router)
    app.include_router(system.router)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    return app


app = create_app()
