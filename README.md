# Social-Media-Automation

Dashboard + autonomous agent team that plans, produces and publishes faceless
vertical videos to **YouTube Shorts, Instagram Reels and Facebook Reels**.

* **Architecture, diagrams, API details, stack:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
* **Agents (LangGraph):** Strategist → Creator → render → human approval → Publisher (`backend/app/agents/`)
* **Media pipeline:** TTS voiceover, stock / text-to-video b-roll, licensed music, burned-in captions, FFmpeg 1080×1920 (`backend/app/pipeline/`)
* **Platform connectors:** Meta Graph API (FB Page Reels, IG Reels) and YouTube Data API v3 (`backend/app/connectors/`)
* **Dashboard:** Next.js (`frontend/`)

## Quick start (local)

```bash
cp .env.example .env    # fill in API keys; generate TOKEN_ENCRYPTION_KEY below
python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"
docker compose up --build
```

Tests (need `ffmpeg` on PATH):

```bash
cd backend && pip install -e ".[dev]"
DATABASE_URL=postgresql+asyncpg://x:x@localhost/x CHECKPOINT_DB_URL=x TOKEN_ENCRYPTION_KEY=x pytest -q
```

## Auth (Clerk)

1. Create a Clerk application; copy the keys into `frontend/.env.local` (see `frontend/.env.local.example`).
2. Set `CLERK_ISSUER` in `.env` to the app's Frontend API URL (Clerk Dashboard → API keys).
3. In production, set `CLERK_AUTHORIZED_PARTIES` to your dashboard's origin(s).

The API verifies Clerk session tokens itself (JWKS, issuer, expiry, `azp`), creates a local
user on first request, and authorizes each call against the `X-Workspace-Id` membership.
New users are prompted to create a workspace and become its owner.

## What still needs wiring before production

* Alembic migrations for `backend/app/db/models.py`, plus `create_hypertable('post_metrics', 'time')`.
* Fill `assets/music/catalog.json` with tracks you actually hold licences for, and upload them to S3.
* A generative text-to-video adapter (subclass `AsyncTextToVideo` in `pipeline/visuals.py`); Pexels stock footage works out of the box.
* Meta App Review + Business Verification; Google OAuth verification + YouTube API audit (uploads stay private until approved).
