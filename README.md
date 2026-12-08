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

## Start it (ready to use)

**Step-by-step setup guide (Hindi), with free options for every key: [`docs/SETUP.md`](docs/SETUP.md).**

You need [Docker](https://docs.docker.com/get-docker/). On a server with a domain pointing at it:

```bash
./start.sh studio.example.com
```

That serves everything on `https://studio.example.com` (Caddy gets the certificate). On your own computer, run
`./start.sh` without a domain and open http://localhost:3000. Back up with `./backup.sh`; update with
`git pull && ./start.sh`.

The first run creates `.env` with a fresh encryption key (back it up), then builds and starts everything:
database, Redis, API, agent and publishing workers, scheduler and the dashboard. Open
http://localhost:3000:

1. **Create your admin account.** The first person to open the portal becomes its admin. No outside sign-up
   service is needed; the admin adds the rest of the team under **Team & account**.
2. **Get started** walks you through the rest, one platform at a time: choose an AI model and paste its key,
   add a free Pexels or Pixabay key, create the Facebook developer app, connect your Page, describe it, set a
   goal and start the first run.
3. The **Dashboard** shows views, engagement, goals, each platform's funnel, top posts and what the agents are
   doing; every post has an activity log.

**Putting it on the internet.** Facebook and Instagram fetch videos and photos from your server, so to publish,
run it on a server with a domain and https in front (any reverse proxy such as Caddy or nginx), set
`PUBLIC_BASE_URL` (the API) and `FRONTEND_URL` (the dashboard) in `.env` to those addresses, and run
`./start.sh` again. Media is kept on the server's disk by default; add Cloudflare R2 or S3 keys in the portal to
use those instead.

The interface is in English, with a Hindi toggle at the top.

### Sign-in options

`AUTH_MODE=local` (default) uses the portal's own email and password accounts. To use Clerk instead, set
`AUTH_MODE=clerk`, `CLERK_ISSUER`, `CLERK_SECRET_KEY` and `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` in `.env`.

### Demo mode (for development)

Sample data and simulated agents, no backend: `cd frontend && npm install && npm run demo`. It is compiled out
of production builds.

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

## Agents that run the studio

**Agents & workflow** (`/agents`) shows every agent as a live diagram (what each is doing now, what it takes in
and produces), the activity of all agents, and the system architecture. Per-post agents: Strategist, Creator,
Rules check, Renderer, you (review), Publisher. Studio-wide agents (`backend/app/automation/`), switched on with
**Autopilot**:

* **Autopilot** (every 30 min): keeps a set number of posts in the pipeline by starting runs from your briefs
  (more when a views goal is behind), retries a failed post once, flags accounts that need reconnecting.
* **Analyst** (every 6 h): best posting hours and strongest formats from real metrics, top posts; its notes go
  into the Strategist's next plan.
* **Distributor** (every 6 h): optionally shares strong Facebook posts to your other connected Pages, a couple at
  a time and each post once per Page.

**Clipper** (`/clipper`, `backend/app/pipeline/clipper.py`): paste a link to your own long video or live stream (or
upload the file) and it makes vertical reels from the best 15-60 s moments: words from the video's subtitles or
faster-whisper (open source), moments picked by your AI model and checked in code, a 1080x1920 render with captions and
the hook on top. A live stream is recorded from now for the minutes you set. Each clip goes through the rules check and
your approval like any other post. Only for content you own or have the rights to.

**Carousels**: 3-10 swipeable slides (lists, steps, myths vs facts) for Instagram and Facebook, with a free stock
photo or a gradient behind each slide.

**Page brain and earned autopilot** (`backend/app/agents/brain.py`): every note you write when you ask for changes
or reject a post becomes a lesson for that page, which the Strategist and Creator follow from then on (edit them on the
brief). The Strategist also sees what your other pages post this week, so pages don't repeat each other. "Publish
without review" only takes effect after 10 approvals in a row on that page, and pauses itself on a change request,
a rejection or a rules-check block.

**Share kit** (`/share`): list the Facebook groups you belong to; for each new post the AI writes a short,
rules-checked intro per group, and you share it with one click (copy and open the group, or Facebook's share
dialog). Group posting stays a human click on purpose: Facebook's API can't post to groups (removed in 2024), and
automated group posting gets Pages flagged as spam.

**Free music:** Music → **Add free tracks** finds tracks for every mood on Wikimedia Commons and adds only public
domain, CC0 and CC BY files (credits go into captions automatically).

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

## Running it day to day

* **Content calendar** (`/calendar`): the week's scheduled, published, failed and waiting posts by day and time.
* **Bulk approvals**: tick several posts on Approvals and approve or reject them together. Posts the rules check
  blocked can't be picked; each post is still decided (and learned from) on its own (`POST /api/approvals/bulk`).
* **System health** (`/health`, `GET /api/health`): database, Redis, each worker queue and the scheduler (from
  heartbeats they write every minute or two), queue backlog, AI usage, disk space, failed posts and accounts
  that need reconnecting, each with what to do about it.
* **Telegram alerts** (free; set up on the System health page): publish failures, clips ready or failed,
  autopilot paused or unlocked, accounts to reconnect, an AI budget hold, and an optional daily summary at a
  local time you choose. The same problem alerts at most once in 6 hours (`core/notify.py`).
* **Daily AI limit** (AI page): calls are counted per UTC day in Redis (`core/usage.py`). Autopilot stops
  starting runs at 80% of the limit; every AI call stops at 100%. Blank means no limit.
* **Installable on a phone**: the dashboard has a web app manifest and icons, so "Add to Home screen" opens it
  full screen like an app.

## Optional: sign in with Clerk (AUTH_MODE=clerk)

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
