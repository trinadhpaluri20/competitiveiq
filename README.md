# CompetitorIQ

> *"Don't Just Track Competitors. Understand Their Next Move."*

CompetitorIQ is a full-stack AI-powered Competitive Intelligence Platform built with **FastAPI**, **React + Vite + Tailwind CSS v4**, **MySQL 8**, **Groq AI**, and **Hindsight Cloud** persistent memory (`Retain`, `Recall`, `Reflect`).

---

## Real-World Problem & Solution

Startup founders, product teams, and strategy analysts struggle to track fast-moving competitors without drowning in fragmented blog posts or losing historical context across months of product updates. Generic news feeds lack strategic synthesis, while ordinary chatbots hallucinate pricing or strategy without source proof.

CompetitorIQ solves this by:
1. Automatically collecting official public announcements via RSS/Atom feeds and announcement pages (respecting `robots.txt` and per-domain rate limits).
2. Extracting structured, evidence-grounded intelligence with Groq while strictly separating **Verified Source Facts** from **AI Interpretations**.
3. Maintaining persistent longitudinal competitor memory in **Hindsight Cloud** (`competitoriq-intel`) alongside relational records in **MySQL 8** (`competitoriq`).
4. Powering an interactive 9-page enterprise dashboard for analytics, comparison matrices, longitudinal timelines, conversational Q&A, PDF reporting, and system observability.

---

## Main Features (All 9 Application Pages)

1. **Dashboard (`/`)**: Live KPI cards (`competitors`, `collected announcements`, `high-importance changes`, `extracted events`), Recharts activity timeline, competitor overview grid, recent intelligence & high-impact changes, Hindsight retention summary, and persisted AI Intelligence Highlights.
2. **Competitors (`/competitors`, `/competitors/:id`)**: Manage tracked competitors (`OpenAI`, `Google / Google DeepMind`, `Anthropic`, plus custom additions), inspect per-company metrics, safely delete/archive without erasing history, and add, edit, toggle, or remove RSS/webpage sources.
3. **Intelligence Feed (`/intelligence`)**: Filterable, searchable, paginated stream of extracted competitor developments showing verified facts, evidence quotes, AI significance, publication vs. collection dates, Hindsight retention badges, and external `http(s)` source links.
4. **AI Insights (`/insights`)**: Synthesizes strategic developments across Market Trends, Competitor Strategy, Product Development Trends, Business Opportunities, Competitive Risks, and Emerging Patterns using MySQL + Hindsight Recall/Reflect + Groq, persisted for fast zero-LLM filtering.
5. **Competitor Comparison (`/comparison`)**: Multi-competitor comparison (`>= 2` competitors) across 8 strategic dimensions (`Product Launches`, `Feature Development`, `Research & Innovation`, `Pricing Changes`, `Partnerships`, `Business Strategy`, `Historical Activity`, `Market Positioning`), explicitly displaying `"Insufficient evidence available"` where records do not exist, paired with Recharts visualizations and cross-competitor observations.
6. **Historical Timeline (`/timeline`)**: Chronological event viewer distinguishing `published_at` from `collected_at`, sorting newest or oldest first, optional batch Hindsight memory context, and per-event Hindsight Recall connections.
7. **AI Intelligence Chat (`/chat`)**: Session-based analyst workspace retrieving MySQL events plus Hindsight Recall (and conditional Hindsight Reflect for strategic/comparative/trend questions), returning structured **Answer**, **Source Evidence**, **Historical Context**, **AI Interpretation**, **Suggested Action**, **Limitations**, Copy Answer, and clickable citation cards.
8. **Reports (`/reports`)**: Generate, persist, search, filter, preview, safely delete (protecting `ai_insights_snapshot` records), and export competitive intelligence reports across 9 report types as server-generated **ReportLab PDF** documents with wrapped typography, page numbers, and verified source URLs.
9. **Settings (`/settings`)**: Real subsystem diagnostics (`/api/system/status`), General display preferences (App Name, Date Format, Dashboard Default Range, Timezone applied live across the UI), live APScheduler control (enable/disable, interval minutes, max extractions per run), safe Groq visibility, and Hindsight Cloud bank inventory vs. MySQL retention stats.

*(Top navigation bar also includes global intelligence search, workspace date range filter, refresh trigger, and live MySQL notification alerts.)*

---

## Technology Stack

- **Backend**: Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Pydantic v2, APScheduler 3.x, ReportLab
- **Database**: MySQL Server 8.0 (`competitoriq`, PyMySQL driver)
- **AI Extraction & Synthesis**: Groq Python SDK (`GROQ_MODEL`, configured with `qwen/qwen3.8-27b`)
- **Persistent Long-Term Memory**: Hindsight Cloud (`hindsight-client` SDK, `https://api.hindsight.vectorize.io`, bank `competitoriq-intel`)
- **Data Collection**: `requests`, `beautifulsoup4`, `feedparser`, `urllib.robotparser`, SHA-256 deduplication
- **Frontend**: React 19, Vite, Tailwind CSS v4, React Router DOM v7, Axios, Lucide React, Recharts, `@fontsource/inter`

---

## System Architecture

```text
data_collector/                 # Stage 2: Public RSS/Atom & webpage collectors, robots.txt, normalizer
ai_engine/                      # Stage 3: GroqService (rate-limited/retried), HindsightService, Orchestrator
database/init.sql               # MySQL 8 DDL (6 core tables, additive IF NOT EXISTS)
backend/
  main.py                       # FastAPI factory, CORS, lifespan startup/shutdown scheduler, routers
  config.py                     # SecretStr configuration loaded from backend/.env
  database.py                   # SQLAlchemy engine, SessionLocal, get_db(), init_db()
  models/                       # Competitor, Source, CollectedContent, CompetitorEvent, Report, Notification
  schemas/                      # Request/response Pydantic models (Stages 4–5G)
  services/                     # Business logic (Competitor, Dashboard, Monitoring, Scheduler,
                                #   Intelligence, Insights, Comparison, Timeline, Chat, Reports, PDF, Settings)
  routers/                      # FastAPI route handlers under /api/*
frontend/
  src/context/                  # WorkspaceContext (global search, date range, refresh, live settings prefs)
  src/services/api.js           # Centralized Axios client targeting VITE_API_BASE_URL
  src/components/               # Reusable layout, UI primitives, and per-page domain modules
  src/pages/                    # All 9 application pages + CompetitorDetailPage + NotFoundPage
tests/                          # Stage 1–5G automated unit, API, and integration tests
```

---

## Installation Instructions

### Prerequisites
- Python 3.11+
- Node.js 20+ & npm
- MySQL Server 8.0 (`MySQL80` running locally)
- Groq API key & Hindsight Cloud API key

### 1. Python Backend Setup

```powershell
.\venv\Scripts\Activate.ps1
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Frontend Dependencies

```powershell
Set-Location -Path "frontend"
npm install
Set-Location -Path ".."
```

---

## Environment Configuration

Copy the template files and populate real credentials locally (`.env` and `backend/app_settings.json` are excluded via `.gitignore`):

1. **Backend (`backend/.env` from [backend/.env.example](file:///d:/HackWithHyderabdh%204.0/backend/.env.example))**:
```dotenv
APP_NAME=CompetitorIQ
APP_ENV=development
BACKEND_HOST=127.0.0.1
BACKEND_PORT=8000
FRONTEND_ORIGIN=http://localhost:5173

MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=YOUR_MYSQL_PASSWORD_HERE
MYSQL_DATABASE=competitoriq

GROQ_API_KEY=YOUR_GROQ_API_KEY_HERE
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_EXTRACTION_MAX_TOKENS=950
GROQ_MAX_RETRIES=3
GROQ_RETRY_BASE_SECONDS=15
GROQ_RETRY_MAX_SECONDS=75
GROQ_MIN_REQUEST_INTERVAL_SECONDS=45

HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
HINDSIGHT_API_KEY=YOUR_HINDSIGHT_CLOUD_API_KEY_HERE
HINDSIGHT_BANK_ID=competitoriq-intel

MONITORING_ENABLED=true
MONITORING_INTERVAL_MINUTES=60
MONITORING_MAX_ITEMS_TO_EXTRACT=3
```

2. **Frontend (`frontend/.env` from [frontend/.env.example](file:///d:/HackWithHyderabdh%204.0/frontend/.env.example))**:
```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

---

## MySQL Setup

Initialize the database and 6 core tables (`competitors`, `sources`, `collected_content`, `competitor_events`, `reports`, `notifications`):

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p < database/init.sql
```

*(FastAPI startup also runs `init_db()` cleanly and idempotently seeds OpenAI, Google / Google DeepMind, and Anthropic with their 8 verified public sources if `competitors` is empty.)*

---

## Starting the Application

### 1. Start Backend (Single-Worker)

```powershell
$env:PYTHONIOENCODING="utf-8"
.\venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI & Swagger documentation is served at **`http://127.0.0.1:8000/docs`**.

### 2. Start Frontend

```powershell
Set-Location -Path "frontend"
npm run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173`** in your browser. To verify or serve a production build:

```powershell
Set-Location -Path "frontend"
npm run build
```

---

## Groq & Hindsight Cloud Configuration

- **Groq AI**: Uses the configured `GROQ_MODEL` (`qwen/qwen3.8-27b`) via `GroqService`, enforcing a process-wide `GroqRateLimiter` (`GROQ_MIN_REQUEST_INTERVAL_SECONDS=45`), capped completion tokens (`950`), `Retry-After` / reset header parsing, and bounded exponential backoff + jitter on HTTP 429 or transient transport failures.
- **Hindsight Cloud**: Uses official `hindsight-client` async methods (`aget_version`, `aget_bank_config`, `acreate_bank`, `alist_documents`, `alist_memories`, `aretain`, `arecall`, `areflect`) directly against Hindsight Cloud (`https://api.hindsight.vectorize.io`) and persistent bank `competitoriq-intel`. Deterministic document IDs (`ciq-<sha256_prefix>`) prevent duplicate memory retention. No local Docker container is required or used.

---

## Automatic Background Monitoring

- On FastAPI startup, `MonitoringSchedulerService` launches one in-process APScheduler `AsyncIOScheduler` job (`competitoriq_monitoring_job`, `max_instances=1`, `coalesce=True`).
- Each run scans active sources, deduplicates via canonical URL & SHA-256 content hash, processes `pending` and recoverable `failed` announcements in strict oldest-first FIFO order, retains events in Hindsight Cloud, retries prior failed Hindsight retentions, and persists alerts for high-importance events.
- Manual triggering (`POST /api/monitoring/run`) shares an `asyncio.Lock` with scheduled execution (`409 Conflict` if a run is active) so scheduled and manual runs never overlap.
- Interval and enabled state can be configured via `backend/.env` or updated dynamically via `PUT /api/settings` (or the **Settings** UI page), which persists preferences to `backend/app_settings.json` and reschedules the live scheduler safely.

---

## API Endpoints Summary

Interactive request/response schemas are available at `http://127.0.0.1:8000/docs`.

| Group | Endpoints |
| --- | --- |
| **Health & Diagnostics** | `GET /`, `GET /api/health`, `GET /api/system/status` |
| **Dashboard & Notifications** | `GET /api/dashboard`, `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/notifications/read-all` |
| **Competitors & Sources** | `GET /api/competitors`, `POST /api/competitors`, `GET /api/competitors/{id}`, `PUT /api/competitors/{id}`, `DELETE /api/competitors/{id}`, `POST /api/competitors/{id}/sources`, `PUT /api/competitors/{id}/sources/{source_id}`, `DELETE /api/competitors/{id}/sources/{source_id}` |
| **Monitoring** | `POST /api/monitoring/run`, `GET /api/monitoring/status` |
| **Intelligence & Timeline** | `GET /api/intelligence/events`, `GET /api/timeline`, `GET /api/timeline/events/{event_id}/connections` |
| **AI Insights & Comparison** | `GET /api/insights`, `POST /api/insights/analyze`, `POST /api/comparison` |
| **AI Chat & Reports** | `POST /api/chat`, `GET /api/reports`, `POST /api/reports/generate`, `GET /api/reports/{id}`, `DELETE /api/reports/{id}`, `GET /api/reports/{id}/pdf` |
| **Settings** | `GET /api/settings`, `PUT /api/settings` |

---

## Production Deployment Architecture

CompetitorIQ is structured for split production hosting without altering core Stages 1–5G behavior:

| Layer | Target Service | Configuration Notes |
| --- | --- | --- |
| **Frontend** | **Vercel** (`frontend/` root directory) | Built with `npm run build` (`dist/` output), setting `VITE_API_BASE_URL` at build time to the deployed Railway backend HTTPS URL plus SPA fallback rewrite to `index.html`. |
| **Backend + Scheduler** | **Railway** (Python / FastAPI) | Persistent single-instance Uvicorn service (`uvicorn backend.main:app --host 0.0.0.0 --port $PORT` with `--workers 1` and `1` replica) keeping in-process APScheduler active. Never move APScheduler into Vercel serverless functions. |
| **Database** | **Railway MySQL 8** (or managed MySQL 8) | Relational source of truth (`competitors`, `sources`, `collected_content`, `competitor_events`, `reports`, `notifications`) accessed via env variables / private networking. |
| **AI Extraction & Synthesis** | **Groq Cloud API** | Configured via `GROQ_API_KEY` and `GROQ_MODEL=qwen/qwen3.8-27b` with built-in rate limiting and retry handling. |
| **Long-Term Memory** | **Hindsight Cloud API** | Persistent bank `competitoriq-intel` at `https://api.hindsight.vectorize.io` configured via `HINDSIGHT_API_KEY`. |

*Production secret policy:* Configure all database credentials, `GROQ_API_KEY`, and `HINDSIGHT_API_KEY` exclusively via Railway and Vercel encrypted environment variables—never commit `.env` files, database dumps, or secrets to GitHub.

---

## Running Tests

```powershell
# Run complete automated test suite across Stages 1–5G
.\venv\Scripts\python.exe -m pytest -v `
  tests/test_stage1_connectivity.py `
  tests/test_stage2_collector.py `
  tests/test_stage3_ai_engine.py `
  tests/test_stage4_backend.py `
  tests/test_stage45_scheduler.py `
  tests/test_stage45_rate_limit.py `
  tests/test_stage46_recovery.py `
  tests/test_stage5d_api.py `
  tests/test_stage5e_api.py `
  tests/test_stage5f_api.py `
  tests/test_stage5g_integration.py

# Build React production bundle
Set-Location -Path "frontend"; npm run build; Set-Location -Path ".."
```

---

## Known Limitations

1. **Single-Worker Scheduler & In-Memory Rate Limits**: In-process APScheduler, execution locking, rate-limit sliding windows (`PUBLIC_AI_*`, `HINDSIGHT_READ_*`), global hourly AI/Hindsight budgets, and upstream probe caches require a single-worker Uvicorn deployment (`--workers 1` and 1 replica). Counters reset on process restart and do not coordinate across multiple replicas without external shared storage (e.g., Redis).
2. **Groq API Rate Limits**: Free-tier quotas for `qwen/qwen3.8-27b` (`1000` output tokens/minute, `100` requests/day) constrain rapid consecutive extractions and analyses; CompetitorIQ paces requests (`45s` interval) and preserves unextracted items in MySQL for automatic retry on later cycles.
3. **Authentication**: No authentication/user login layer is included by project specification (single workspace deployment).
4. **Custom Logo Slot**: The sidebar brand slot intentionally remains a neutral empty placeholder until the official CompetitorIQ logo asset is integrated.
