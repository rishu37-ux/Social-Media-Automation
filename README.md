# Social-Media-Automation

Dashboard + autonomous agent team that plans, produces and publishes faceless
vertical videos to **YouTube Shorts, Instagram Reels and Facebook Reels**.

* **Architecture, diagrams, API details, stack:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
* **Agents (LangGraph):** Strategist → Creator → render → human approval → Publisher (`backend/app/agents/`)
* **Post formats:** reels everywhere; long videos, photos, text posts and stories on Facebook
* **Media pipeline:** TTS voiceover, stock / text-to-video b-roll, licensed music, burned-in captions, FFmpeg (9:16 reels, 16:9 long videos), photo and story images with Hindi support (`backend/app/pipeline/`)
* **Platform connectors:** Meta Graph API (Facebook: all formats; Instagram Reels) and YouTube Data API v3 (`backend/app/connectors/`)
* **Automatic rules check:** engagement bait (English and Hindi), banned topics, copied posts and unlicensed music block a post before it can be published (`backend/app/compliance/`)
* **Funnels per platform:** Facebook, Instagram and YouTube each show planned → created → approved → scheduled → published, plus views, likes, comments, shares and top posts
* **Views goal tracker:** e.g. 10,00,000 views in 30 days, with daily progress and the pace still needed (Analytics page)
* **Dashboard:** Next.js (`frontend/`)

## Try the dashboard (demo mode)

No keys, database or backend needed. Sample data, with simulated agents:

```bash
cd frontend && npm install && npm run demo
```

Open http://localhost:3000. It opens on the **Dashboard**: views, engagement, goal, per-platform funnels, top
posts, what the agents are doing now, and a tile for every page. **Start** pick Facebook, Instagram or YouTube and it walks you
through only that platform's steps, one at a time, in Hindi or English (toggle at the top). On **Agent runs**, click **Start run** to watch the Strategist plan
and each video move through Creator → Render → Review. Approve or send videos back on
**Approvals**. **Briefs** lets you create, edit and delete channel briefs (including which post
formats to use), and start a run from one. Every post has an **Activity** timeline: who did what and when
(planned, drafted, rules check, rendered, your decision, queued, published, errors). **Analytics** shows a sample 30-day views goal. Demo mode is
compiled out of production builds.

## Quick start (local)

```bash
cp .env.example .env    # fill in API keys; generate TOKEN_ENCRYPTION_KEY below
python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"
docker compose up --build
```

`docker compose up` runs the `migrate` service first (Alembic, then LangGraph's
checkpoint tables); the API and workers start once it succeeds.

### Database migrations

Run from `backend/` with `DATABASE_URL` set:

```bash
alembic upgrade head
```

```bash
python -m app.db.init_checkpoints
```

After changing `app/db/models.py`, generate a migration and review it before committing:

```bash
alembic revision --autogenerate -m "describe the change"
```

`alembic check` fails if the models and migrations have drifted. Migration `0002` turns
`post_metrics` into a TimescaleDB hypertable when the extension is installed, and is skipped
with a warning on plain Postgres (`REQUIRE_TIMESCALE=1` makes that an error).

### Tests

Unit tests need `ffmpeg` on PATH:

```bash
cd backend && pip install -e ".[dev]" && pytest -q
```

Postgres integration tests (migrations, repository SQL) also run when you point them at a
throwaway database. They reset its schema:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/studio_test pytest -q
```

## Any AI model, free voices, free visuals

On **AI, voice & video** (`/ai`) the admin chooses:

* **AI model** for the agents: Claude (Anthropic), ChatGPT (OpenAI), Gemini, Groq, OpenRouter, DeepSeek, Mistral,
  Ollama (local, free) or any other OpenAI-compatible API (base URL + model typed by hand). The model list comes
  from the provider; any model name can also be typed. Gemini, Groq, OpenRouter (`:free` models), Mistral and
  Ollama have free options. Non-Anthropic replies are validated against the same Pydantic schemas.
* **Voice**: automatic (ElevenLabs if its key is saved, else Edge), free **Edge** voices (Hindi by default, word
  timings for captions; not an official Microsoft API), free offline **Piper** voices (models baked into the
  Docker image), ElevenLabs, or OpenAI voices.
* **Clips and photos**: free Pexels and Pixabay keys; Pixabay is used when Pexels has nothing. AI text-to-video
  (Veo, Runway…) is paid, so it stays an adapter slot in `pipeline/visuals.py`.

## Everything else is set up in the portal

After the first deploy, open the dashboard. **Start** is the easy path: choose a platform and follow the
numbered steps (each has a plain-language "why", the exact clicks, an "Open the website" button, and a
**Save and check** box that tests the key). Steps tick themselves off when done. **Setup**: it lists what's left and is where the
installation admin (the first person to sign in) saves the Claude, storage, Pexels, ElevenLabs, Meta and Google
keys (encrypted; each with a **Test connection** button). The **Music** page manages background music. Only the
bootstrap settings stay in `.env`: `DATABASE_URL`, `CHECKPOINT_DB_URL`, `REDIS_URL`, `TOKEN_ENCRYPTION_KEY`,
`PUBLIC_BASE_URL`, `FRONTEND_URL` and the Clerk keys. Values in `.env` still work as fallbacks.

## Auth (Clerk)

1. Create a Clerk application; copy the keys into `frontend/.env.local` (see `frontend/.env.local.example`).
2. Set `CLERK_ISSUER` in `.env` to the app's Frontend API URL (Clerk Dashboard → API keys).
3. In production, set `CLERK_AUTHORIZED_PARTIES` to your dashboard's origin(s).
4. Clerk Dashboard → Webhooks → add endpoint `https://<api host>/api/webhooks/clerk`, subscribe to
   `user.deleted`, and put its signing secret in `CLERK_WEBHOOK_SIGNING_SECRET`. For local testing,
   expose the API with a tunnel (e.g. ngrok) and use Clerk's "Testing" tab to send a sample event.

When Clerk deletes a user, the API deletes their local user and memberships, plus any workspace
where they were the only member (including its connected-account tokens). Shared workspaces stay.

The API verifies Clerk session tokens itself (JWKS, issuer, expiry, `azp`), creates a local
user on first request, and authorizes each call against the `X-Workspace-Id` membership.
New users are prompted to create a workspace and become its owner.

## What still needs wiring before production

* Add licensed background music on the **Music** page (from Wikimedia Commons, where only public domain,
  CC0 and CC BY are accepted, or your own MP3s with their licence). Until then videos use the voiceover alone.
* A generative text-to-video adapter (subclass `AsyncTextToVideo` in `pipeline/visuals.py`); Pexels stock footage works out of the box.
* Meta App Review + Business Verification; Google OAuth verification + YouTube API audit (uploads stay private until approved).
