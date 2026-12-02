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

## What still needs wiring before production

* JWT verification in `backend/app/api/deps.py` and `frontend/src/lib/session.ts` (Auth.js or Clerk).
* Alembic migrations for `backend/app/db/models.py`, plus `create_hypertable('post_metrics', 'time')`.
* Fill `assets/music/catalog.json` with tracks you actually hold licences for, and upload them to S3.
* A generative text-to-video adapter (subclass `AsyncTextToVideo` in `pipeline/visuals.py`); Pexels stock footage works out of the box.
* Meta App Review + Business Verification; Google OAuth verification + YouTube API audit (uploads stay private until approved).
