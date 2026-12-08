# Architecture: Autonomous Social Media Studio

A dashboard where one operator connects Facebook Pages, Instagram professional
accounts and YouTube channels, defines a **channel brief** (niche, tone,
cadence), and lets a team of AI agents plan, produce and publish faceless
vertical videos. A human approval step sits between creation and publishing by
default and can be turned off per channel.

---

## 1. System diagram

```mermaid
flowchart LR
    subgraph Client["Frontend - Next.js 15 (App Router)"]
        UI[Dashboard<br/>accounts · calendar · approvals · analytics]
    end

    subgraph API["Backend API - FastAPI"]
        REST[REST + SSE endpoints]
        OAUTH[OAuth callbacks<br/>Meta · Google]
        AUTHZ[Auth / RBAC]
    end

    subgraph Orchestration["Agent orchestration - LangGraph"]
        STRAT[Strategist agent<br/>content plan]
        CREATE[Creator agent<br/>script · scenes · visual prompts · SEO]
        REVIEW{{Human approval<br/>interrupt}}
        PUB[Publisher agent<br/>platform formatting + scheduling]
        CKPT[(Postgres checkpointer)]
    end

    subgraph Media["Media pipeline - Celery workers"]
        TTS[Voiceover TTS<br/>ElevenLabs / Piper fallback]
        VID[Visuals<br/>text-to-video provider or<br/>Pexels stock footage]
        MUS[Music picker<br/>licensed royalty-free library]
        CAP[Word-level captions]
        FF[FFmpeg composer<br/>1080x1920 · 9:16]
    end

    subgraph Data["Data layer"]
        PG[(PostgreSQL 16<br/>+ TimescaleDB for metrics)]
        RD[(Redis<br/>broker · cache · rate limits)]
        S3[(S3 / R2 object storage<br/>media assets)]
        KMS[KMS / Vault<br/>token encryption keys]
    end

    subgraph External["External APIs"]
        CLAUDE[Claude API]
        META[Meta Graph API<br/>FB Page Reels · IG Reels]
        YT[YouTube Data API v3<br/>+ Analytics API]
    end

    UI <--> REST
    UI --> OAUTH
    REST --> AUTHZ
    REST --> STRAT
    STRAT --> CREATE --> REVIEW --> PUB
    STRAT & CREATE & PUB <--> CKPT
    STRAT & CREATE & PUB --> CLAUDE
    CREATE -- enqueue render --> RD
    RD --> TTS & VID & MUS
    TTS --> CAP --> FF
    VID --> FF
    MUS --> FF
    FF --> S3
    PUB --> META
    PUB --> YT
    OAUTH --> KMS
    OAUTH --> PG
    REST <--> PG
    BEAT[Celery beat<br/>scheduler + metrics sync] --> PUB
    BEAT --> META & YT
    META & YT -- insights --> PG
    S3 -. presigned URL .-> META
```

### Request lifecycle (one video)

```mermaid
sequenceDiagram
    autonumber
    participant U as Operator
    participant API as FastAPI
    participant G as LangGraph run
    participant W as Render worker
    participant S3
    participant P as Platforms

    U->>API: POST /campaigns/{id}/runs
    API->>G: start thread (channel brief + analytics summary)
    G->>G: Strategist -> ContentPlan (N ideas)
    G->>G: Creator -> VideoScript per idea
    G->>W: render job (script)
    W->>W: TTS -> captions -> visuals -> music -> ffmpeg
    W->>S3: final.mp4 + thumbnail
    W-->>G: resume with asset URLs
    G-->>U: interrupt(): approval card in dashboard
    U->>API: approve / edit / reject
    API->>G: Command(resume=decision)
    G->>P: Publisher: upload + schedule per platform
    P-->>API: post IDs, status
    Note over API,P: Celery beat pulls insights every few hours,<br/>fed back to the Strategist on the next run
```

---

## 2. Multi-agent orchestration (LangGraph)

**Why LangGraph over CrewAI:** this workflow is a mostly-deterministic pipeline
with one human checkpoint, retries, and long waits (rendering, scheduled
publishes). LangGraph gives an explicit state machine, durable Postgres
checkpoints (a run survives worker restarts), and first-class `interrupt()` for
human-in-the-loop. CrewAI's role/goal abstraction is nicer for open-ended
collaboration but harder to make durable and auditable.

| Agent | Input | Output (validated Pydantic schema) | Model / effort |
|---|---|---|---|
| **Strategist** | Channel brief, last 30 days of per-post metrics, recent topics (dedupe) | `ContentPlan` – ideas with hook, angle, target platforms, publish slot | `claude-opus-5-5`, effort `high` |
| **Creator** | One `ContentIdea` | `VideoScript` – voiceover text, 5–10 scenes each with on-screen text + visual prompt + stock-search keywords, title, description, hashtags, music mood | `claude-opus-5-5`, effort `medium` |
| **Publisher** | Approved script + rendered asset | Per-platform `PublishJob`s (caption length rules, hashtags, YouTube category/tags, schedule time) then calls connectors | `claude-opus-5-5`, effort `low` for formatting; the upload itself is plain code |

Design rules:

* **LLM decides content, code does side effects.** Agents emit structured
  output; deterministic code calls TTS, FFmpeg and the platform APIs. No agent
  gets free-form tool access to a publish endpoint.
* **Structured outputs** (`client.beta.messages.parse` with Pydantic) so every
  hand-off between agents is schema-validated.
* **Refusal handling:** server-side fallbacks (`fallbacks="default"`) are
  enabled and `stop_reason == "refusal"` is checked before use.
* **Prompt caching:** the channel brief + style guide is a stable system prompt
  with a cache breakpoint, so a batch of 10 scripts pays for it once.
* **Automatic rules check** (`app/compliance/`): before render, the draft is checked for
  engagement bait (Meta's react/comment/share/tag/vote baiting, in English, Hindi and Hinglish),
  the brief's banned topics and copies of earlier posts; after render, for music without a licence
  on record. Blocking problems send the draft back to the Creator automatically (up to 2 times);
  after that a person decides. Blocked posts never auto-publish and the API refuses to approve them.
  The Publisher's per-platform captions are checked again (length and hashtag limits too), rewritten
  once, and a platform that still fails is skipped with the reason recorded. Clickbait, health/money
  claims and hashtag stuffing are warnings only.
* **Idempotency:** each publish job has a unique key; the Publisher skips a
  platform that already has a remote post ID, so graph retries never
  double-post.

---

## 3. Content generation pipeline

Each brief picks its **post formats**; the Strategist plans a daily mix within them:

| Format | Output | Platforms |
|---|---|---|
| reel | 1080×1920 video, 20–60 s | YouTube Shorts, Instagram Reels, Facebook Reels |
| video | 1920×1080 video, 3–6 min, bottom subtitles | Facebook |
| photo | 1080×1350 image: stock photo + the hook drawn on it | Facebook |
| story | 1080×1920 image, visible 24 h | Facebook |
| text | caption only | Facebook |

Videos: **30 fps, H.264 high / AAC 48 kHz**. Images: Pexels Photos API, cover-crop,
darkened centre band, text in Noto Sans (Noto Sans Devanagari for Hindi, shaped with
Pillow's raqm layout). Every agent prompt includes Facebook's monetization rules
(no engagement bait, original content only).

| Stage | Primary | Fallback / notes |
|---|---|---|
| Script | Creator agent | – |
| Voiceover | ElevenLabs TTS (`/v1/text-to-speech/{voice_id}/with-timestamps` gives character timings for captions) | Piper (local, free, offline); OpenAI/Google TTS behind the same `TTSProvider` interface |
| Captions | Timings from TTS → word groups of 2–3 → ASS subtitle file, burned in | `faster-whisper` forced alignment when the TTS has no timestamps |
| Visuals | `VisualProvider` interface. **Stock:** Pexels Videos API (`orientation=portrait`, free commercial use). **Generative:** any text-to-video vendor (Google Veo, Runway, Luma, Kling) via an async submit/poll adapter | Ken-Burns pan over a generated still image when both fail |
| Music | Curated library of tracks you hold a licence for (YouTube Audio Library, Pixabay Music, or a paid library such as Epidemic Sound) tagged by mood/BPM; licence proof stored per track | Generated music only from a vendor whose terms grant commercial rights |
| Composition | FFmpeg: scale/crop each clip to 9:16, concat, burn captions, side-chain duck music under voice, loudness-normalise to −14 LUFS | – |
| Thumbnail | Frame grab + title overlay (Pillow) | – |
| Photo / story image | Pexels Photos + Pillow (`pipeline/images.py`) | – |

**Copyright safety:** never fetch "free" music from arbitrary sites. Every
track and stock clip is recorded in `media_assets` with `source`,
`license`, and `attribution`, and the attribution string is appended to the
description automatically when the licence requires it. Content ID claims are
surfaced in the dashboard from the YouTube API.

---

## 4. Platform integration (official APIs only)

### Meta (Facebook Pages + Instagram)

* **App setup:** Meta developer app, type *Business*, product *Facebook Login
  for Business*. Requires **App Review** + Business Verification before use
  with accounts you don't own.
* **Permissions:** `pages_show_list`, `pages_read_engagement`,
  `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`,
  `instagram_manage_insights`, `read_insights`, `business_management`.
* **Auth flow:** OAuth dialog → short-lived user token →
  `GET /oauth/access_token?grant_type=fb_exchange_token` (long-lived, ~60 days)
  → `GET /me/accounts` returns **Page access tokens** (derived from a
  long-lived user token, these don't expire) and each Page's linked
  `instagram_business_account.id`.
* **Instagram Reels publish (3 steps):**
  1. `POST /{ig-user-id}/media` `media_type=REELS&video_url=<public HTTPS URL>&caption=…&share_to_feed=true` → container id
  2. poll `GET /{container-id}?fields=status_code` until `FINISHED`
  3. `POST /{ig-user-id}/media_publish?creation_id=<container-id>`
  * No native scheduling → our scheduler fires at the slot. Respect the
    rolling-24 h publish cap (`GET /{ig-user-id}/content_publishing_limit`).
* **Facebook Page Reels publish:**
  1. `POST /{page-id}/video_reels upload_phase=start` → `video_id`, `upload_url`
  2. `POST https://rupload.facebook.com/video-upload/{ver}/{video_id}` with
     header `file_url: <S3 presigned URL>` (or binary upload)
  3. `POST /{page-id}/video_reels upload_phase=finish&video_state=SCHEDULED&scheduled_publish_time=<unix>&description=…`
  * Native scheduling is supported here.
* **Other Facebook formats** (`connectors/facebook.py`):
  * long video: `POST graph-video…/{page-id}/videos` with `file_url`, `published=false` + `scheduled_publish_time`
  * text: `POST /{page-id}/feed` with `message` (same scheduling fields)
  * photo: `POST /{page-id}/photos` with `url` + `caption` (our scheduler)
  * story: `POST /{page-id}/photos published=false` → `POST /{page-id}/photo_stories photo_id=…` (our scheduler; no story scheduling API)
  * Facebook holds scheduled posts 10 min to ~1 month ahead; outside that, our scheduler publishes.
* **Our scheduler:** posts the platform can't hold are stored on `publish_jobs` (`status=queued`,
  `scheduled_for`, `request`). Celery beat runs `dispatch_due_posts` every minute, which claims due
  rows with `FOR UPDATE SKIP LOCKED` and publishes each once. (Celery ETA tasks were dropped: on a
  Redis broker a task waiting past the visibility timeout is re-delivered and could post twice.)
* **Insights:** `GET /{ig-media-id}/insights?metric=views,reach,likes,comments,shares,saved`,
  `GET /{video-id}/video_insights` for Page videos, `GET /{post-id}/insights?metric=post_media_view`
  (falling back to `post_impressions`) for photo and text posts. All are normalized to a `views` key.
* **Webhooks:** subscribe to Page/IG webhooks for comments and mentions.

### YouTube

* **Google Cloud project** with *YouTube Data API v3* and *YouTube Analytics
  API* enabled; OAuth consent screen must be verified for the sensitive
  scopes, and uploads from unverified API projects are locked private until an
  **API audit** is passed.
* **Scopes:** `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
* **Auth flow:** OAuth 2.0 web flow with `access_type=offline&prompt=consent`
  to get a refresh token; store refresh token encrypted.
* **Upload:** `videos.insert` (resumable upload) with
  `snippet{title, description, tags, categoryId}` and
  `status{privacyStatus:"private", publishAt:<RFC3339>, selfDeclaredMadeForKids, containsSyntheticMedia}`.
  Setting `privacyStatus=private` + `publishAt` is how YouTube does native
  scheduling. A vertical video ≤ 3 minutes is classified as a Short
  automatically; `#Shorts` in title/description is optional.
* **Quota:** default 10,000 units/day per project; `videos.insert` costs 1,600
  → ~6 uploads/day until a quota increase is approved. The Publisher tracks
  quota in Redis and defers jobs when exhausted.
* **Analytics:** `youtubeAnalytics.reports.query` with
  `dimensions=video&metrics=views,estimatedMinutesWatched,averageViewPercentage,likes,subscribersGained`.
* **AI disclosure:** set `status.containsSyntheticMedia=true` for realistic
  AI-generated visuals (YouTube policy); Meta labels AI content via its own
  "AI info" flow.

---

## 5. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | **Next.js 15** (App Router, TypeScript), Tailwind + shadcn/ui, TanStack Query, FullCalendar for the content calendar, Recharts for analytics | SSR dashboard, typed API client generated from FastAPI's OpenAPI |
| Auth (users) | **Clerk** (`@clerk/nextjs` middleware + `<SignIn/>`); FastAPI verifies the ~60 s RS256 session token against Clerk's JWKS (issuer, expiry, `azp` origin); local `users`/`memberships` tables give RBAC owner / editor / viewer per workspace | Hosted MFA, social login, session management |
| Backend API | **FastAPI** (Python 3.12), Pydantic v2, SQLAlchemy 2 async, Alembic | Same language as the agent + media stack |
| Orchestration | **LangGraph** + `AsyncPostgresSaver` checkpointer | Durable, resumable runs with HITL |
| LLM | **Any provider**: Claude via the `anthropic` SDK (structured outputs, prompt caching); ChatGPT, Gemini, Groq, OpenRouter, DeepSeek, Mistral, Ollama or a custom endpoint via the `openai` SDK (OpenAI-compatible APIs, JSON validated against the same schemas) | Chosen on the portal's AI page |
| Jobs | **Celery** + Redis broker, Celery beat for schedules and metric syncs; separate queues `render` (CPU/FFmpeg), `publish`, `sync` | Rendering isolated and horizontally scaled |
| Database | **PostgreSQL 16** + **TimescaleDB** hypertable for `post_metrics` | Relational core + time-series analytics in one engine |
| Object storage | S3 or Cloudflare R2, private bucket, presigned GET URLs (Meta pulls the video from them), lifecycle rule to archive raw clips after 30 days | – |
| Secrets | OAuth tokens encrypted at rest (AES-GCM envelope encryption, data key from AWS KMS / Vault); API keys in a secrets manager, never in the DB | – |
| Observability | OpenTelemetry → Grafana/Tempo, Sentry, LangSmith (or Langfuse) for agent traces | – |
| Deploy | Docker images; ECS Fargate or Kubernetes; workers with FFmpeg on autoscaled spot instances | – |

Security checklist: least-privilege OAuth scopes; per-workspace row-level
isolation; signed webhook verification (`X-Hub-Signature-256` for Meta);
CSRF `state` parameter on every OAuth flow; rate-limit API; audit log of every
publish with the approving user.

---

## 6. Data model (core tables)

```
workspaces(id, name)
users(id, clerk_user_id UNIQUE) / memberships(user_id, workspace_id, role)
social_accounts(id, workspace_id, platform, external_id, display_name,
                encrypted_token, token_expires_at, scopes, status)
channel_briefs(id, workspace_id, brief jsonb, account_ids[], auto_publish,
               deleted_at)  -- soft delete keeps runs and analytics
campaigns(id, brief_id, starts_on, ends_on)
agent_runs(id, campaign_id, langgraph_thread_id, status, started_at, ...)
content_items(id, run_id, format, idea jsonb, script jsonb, status, approved_by)
media_assets(id, content_item_id, kind, s3_key, duration_s,
             source, license, attribution)
publish_jobs(id, content_item_id, social_account_id, scheduled_for,
             idempotency_key UNIQUE, remote_post_id, status, error,
             request jsonb)  -- for posts our scheduler publishes
app_settings(key, encrypted_value, updated_at, updated_by)  -- Setup page keys
music_tracks(id, s3_key, title, artist, mood, duration_s, source, source_page,
             license, attribution)  -- licensed background music
goals(id, workspace_id, social_account_id, metric, target, starts_on, days,
      timezone)  -- e.g. 1,000,000 views in 30 days; progress from post_metrics
post_metrics(time, publish_job_id, metrics jsonb)  -- Timescale hypertable
post_events(id, content_item_id, created_at, actor, kind, message, data jsonb,
            user_id)  -- per-post activity log, GET /api/items/{id}/activity
autopilot_settings(workspace_id, enabled, min_queue, retry_failed, cross_post, insights jsonb,
                   last_tick_at)  -- Autopilot / Analyst / Distributor switches and learnings
agent_events(id, workspace_id, created_at, agent, kind, message, data jsonb)  -- studio-wide agent log
share_targets(id, workspace_id, name, url, kind, notes)  -- groups the team shares to by hand
share_drafts(id, publish_job_id, target_id, text, shared_at, shared_by)  -- Share kit intros
cross_posts(id, publish_job_id, social_account_id, remote_post_id)  -- Distributor shares to own Pages
users(... email, password_hash)  -- built-in sign-in (AUTH_MODE=local)
channel_briefs(... approval_streak, brain jsonb)  -- earned autopilot and page lessons
clip_jobs(id, workspace_id, brief_id, run_id, source_url | source_key, status, progress, error, clips jsonb)

Deleting a workspace cascades to everything it owns. To disconnect a social
account but keep its analytics, set social_accounts.status rather than deleting.
```

---

## 7. Directory structure

```
Social-Media-Automation/
├── docs/ARCHITECTURE.md
├── docker-compose.yml              # timescale/postgres, redis, api, celery workers, beat
├── .env.example
├── backend/
│   ├── Dockerfile                  # python 3.12 + ffmpeg
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/versions/        # 0001 schema, 0002 Timescale, 0003 brief soft delete, 0004 formats/scheduler/goals, 0005 rules report, 0006 portal settings + music library, 0007 post activity log, 0008 local sign-in, 0009 automation agents, 0010 page brain + earned autopilot, 0011 clip jobs
│   ├── tests/                      # render, HITL graph, auth, Postgres integration
│   └── app/
│       ├── main.py                 # FastAPI app factory
│       ├── core/
│       │   ├── config.py           # pydantic-settings
│       │   ├── security.py         # token encryption (AES-GCM)
│       │   ├── integrations.py     # service keys: portal (encrypted) first, then .env
│       │   └── llm.py              # structured-output call for any provider (ai_providers.py lists them)
│       ├── db/
│       │   ├── session.py
│       │   ├── models.py           # SQLAlchemy models
│       │   ├── repo.py             # data access used by agents/workers
│       │   └── init_checkpoints.py # LangGraph checkpoint tables
│       ├── compliance/rules.py     # pre-publish rules check (block / warn)
│       ├── agents/
│       │   ├── schemas.py          # ContentPlan, VideoScript, PublishPlan...
│       │   ├── state.py            # LangGraph state
│       │   ├── prompts.py
│       │   ├── strategist.py
│       │   ├── creator.py
│       │   ├── publisher.py
│       │   └── graph.py            # StateGraph wiring + HITL interrupt
│       ├── pipeline/
│       │   ├── tts.py              # ElevenLabs / Piper
│       │   ├── visuals.py          # Pexels + generic text-to-video adapter
│       │   ├── music.py            # licensed library picker
│       │   ├── captions.py         # ASS subtitles from timings
│       │   ├── composer.py         # FFmpeg render: 9:16 reels, 16:9 long videos
│       │   ├── images.py           # photo (4:5) and story (9:16) images
│       │   ├── fonts.py            # Noto Sans / Noto Sans Devanagari
│       │   └── storage.py          # S3 upload / presign
│       ├── connectors/
│       │   ├── base.py
│       │   ├── meta_oauth.py
│       │   ├── instagram.py
│       │   ├── facebook.py
│       │   └── youtube.py
│       ├── workers/
│       │   ├── celery_app.py
│       │   └── tasks.py            # render, publish, metrics sync
│       └── api/
│           ├── deps.py             # Clerk JWT verification, workspace RBAC
│           └── routes/
│               ├── workspaces.py   # list / create my workspaces
│               ├── webhooks.py     # Clerk user.deleted (Svix-signed)
│               ├── accounts.py     # OAuth connect/callback
│               ├── briefs.py       # channel briefs: list, create, edit, delete (soft)
│               ├── goals.py        # views goals + daily progress
│               ├── settings.py     # Setup page: keys (encrypted), connection tests, checklist
│               ├── music.py        # music library: Commons import, uploads
│               ├── platforms.py    # per-platform funnel + performance
│               ├── runs.py         # runs + pipeline status, approvals, decisions
│               └── analytics.py    # Timescale daily views
├── frontend/
│   ├── package.json
│   └── src/
│       ├── middleware.ts           # Clerk: protect every route but sign-in/up
│       ├── components/workspace-gate.tsx  # pick / create workspace
│       ├── lib/api.ts              # typed API client (fresh token per request)
│       ├── lib/session.ts          # Clerk token + workspace context hooks
│       ├── lib/demo.ts             # sample data + simulated agents (`npm run demo`)
│       ├── lib/formats.ts          # post format labels
│       ├── components/nav.tsx
│       └── app/
│           ├── layout.tsx          # ClerkProvider + React Query
│           ├── sign-in/, sign-up/  # Clerk hosted components
│           └── (dashboard)/        # layout wraps pages in WorkspaceGate
│               ├── setup/page.tsx      # checklist + service keys + connection tests
│               ├── music/page.tsx      # background music library
│               ├── runs/page.tsx       # agent pipeline per video, start a run
│               ├── funnels/page.tsx    # Facebook / Instagram / YouTube funnels
│               ├── briefs/page.tsx     # channel briefs: list, create, edit, delete
│               ├── accounts/page.tsx   # connected accounts + OAuth connect
│               ├── approvals/page.tsx  # review queue (9:16 preview, approve/revise/reject)
│               └── analytics/page.tsx  # views goal tracker + views by platform
```

---

## 8. Rollout order

1. OAuth + account connection for one platform (YouTube is quickest: no app review to start testing).
2. Creator + render pipeline producing an MP4 you download manually.
3. Approval queue + Publisher to YouTube (private) → then IG/FB after Meta App Review.
4. Strategist with analytics feedback loop.
5. Auto-publish toggle, per-channel quotas, alerting.
