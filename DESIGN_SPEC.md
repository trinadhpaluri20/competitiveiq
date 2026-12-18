# CompetitorIQ — Final UI/UX Design Specification (`DESIGN_SPEC.md`)

> **Status**: Stage 5A Approved Design Specification (Single Source of Truth for Stages 5B–5G)  
> **Project**: CompetitorIQ — *"Don't Just Track Competitors. Understand Their Next Move."*  
> **Scope**: Frontend architecture, design system, layout, Hindsight memory identity, 9-page UI specifications, backend API mappings, dependencies, and Stage 5B–5G rollout sequence.

---

## 1. Governance & Non-Negotiable Rules

This document is the **single source of truth** for all frontend development across Stages 5B through 5G.

1. **No Deviations from Approved Choices**: Do not introduce dark mode toggles, dark sidebars, dense terminal themes, or alternative accent palettes.
2. **No Authentication / User Accounts**: Do not add login, signup, user profile menus, avatars, or role-management screens.
3. **Preserve Stages 1–4 Backend & Data**: All frontend features must integrate with the existing FastAPI backend (`backend/main.py`), MySQL 8 schema (`competitoriq`), Stage 2 collector (`OpenAI`, `Google / Google DeepMind`, `Anthropic`), and Stage 3 Groq + Hindsight Cloud pipeline (`competitoriq-intel`).
4. **No Fabricated Data or Secrets in Frontend**: Never hardcode fake analytics, fake competitor announcements, or API keys/passwords in client code. Empty states must render cleanly when database counts are zero.
5. **Distinguish Facts from AI Interpretation**: UI components displaying Groq or Hindsight outputs must visually separate **Verified Facts & Source Quotes** (anchored to `source_url` and `published_at`) from **AI Strategic Interpretation / Hypotheses**.
6. **Sub-Stage Gating**: Implement one sub-stage at a time (`5B` → `5C` → `5D` → `5E` → `5F` → `5G`) and stop for project owner approval between stages.

---

## 2. Final Approved Design Direction

| Attribute | Approved Decision |
|---|---|
| **Design Personality** | Premium Enterprise Intelligence (SaaS / modern BI platform) |
| **Theme** | **LIGHT** |
| **Sidebar** | **LIGHT SIDEBAR** |
| **Dashboard Density** | **BALANCED** |
| **Typography** | **Inter** |
| **Responsiveness** | Desktop (`>= 1280px`), Tablet (`768px–1279px`), Mobile (`< 768px`) |
| **Target Users** | Startup founders, business owners, product managers, and strategy teams |

### Visual Personality Principles
- Clean, minimal, sophisticated, and data-focused visual hierarchy.
- High readability with generous whitespace inside balanced cards (`#FFFFFF`) over a soft neutral canvas (`#F5F7FA`).
- Distinctive AI + **Hindsight Persistent Memory** indicators that convey longitudinal memory retention, recall, and strategic pattern synthesis—never resembling a generic chat widget or plain RSS reader.

---

## 3. Approved Color Palette & Design Tokens

All UI tokens must derive strictly from the approved palette below. Avoid introducing unrelated accent colors.

| Token Name | CSS Variable | Hex Value | Usage |
|---|---|---|---|
| **Workspace background** | `--bg-workspace` | `#F5F7FA` | Main application canvas behind cards |
| **Card background** | `--bg-card` | `#FFFFFF` | Sidebar, top navbar, cards, tables, modals, drawers |
| **Primary text** | `--text-primary` | `#172033` | Page titles, headings, KPI values, primary table text |
| **Secondary text** | `--text-secondary` | `#667085` | Subtitles, metadata, timestamps, helper labels, inactive nav text |
| **Primary accent** | `--accent-primary` | `#4F46E5` | Primary CTA buttons, active sidebar item, focus rings, key chart series |
| **Success** | `--status-success` | `#16A37A` | Healthy services, Hindsight `retained`, active monitoring OK, positive indicators |
| **Warning** | `--status-warning` | `#D99525` | Medium-importance badges, degraded/pending states, partial errors, stale alerts |
| **Border** | `--border-subtle` | `#E6EAF0` | Card borders, sidebar divider, navbar divider, table row lines, inputs |

### Semantic Tints & Derived Neutrals (Strict Palette Derivatives Only)
- **Active Nav / Accent Surface**: `rgba(79, 70, 229, 0.08)` with `#4F46E5` text/icon and left accent bar (`3px`).
- **Accent Hover**: `#4338CA` (darker shade of `#4F46E5` for button hover only).
- **Success Surface**: `rgba(22, 163, 122, 0.10)` with `#16A37A` text/dot.
- **Warning / Attention Surface**: `rgba(217, 149, 37, 0.10)` with `#D99525` text/dot.
- **Error / High-Risk Text**: Use `#172033` or restrained alert styling with `#D99525` / semantic high-contrast `#B42318` (surface `rgba(180, 35, 24, 0.08)`) strictly for API failure/error banners and critical risk flags so error states remain distinguishable from warnings without introducing bright off-palette brand accents.
- **Subtle Row / Skeleton Neutral**: `#EEF2F6` / `#F8FAFC` (direct neutral step between `#F5F7FA` and `#FFFFFF`).

---

## 4. Typography & Spacing Scale

- **Font Family**: `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif` (loaded cleanly in Stage 5B via `@fontsource/inter` or Google Fonts Inter `<link>`).
- **Numeric Alignment**: Enable `font-variant-numeric: tabular-nums` on all KPI numbers, dates, timestamps, and comparison metrics.

| Role | Size / Line-Height | Weight | Color |
|---|---|---|---|
| Page Title (`h1`) | `24px / 32px` (`1.5rem`) | `600` (SemiBold) | `#172033` |
| Page Subtitle | `14px / 20px` | `400` | `#667085` |
| Section Heading (`h2`) | `16px / 24px` (`1rem`) | `600` | `#172033` |
| Card Title (`h3`) | `14px / 20px` | `600` | `#172033` |
| KPI Figure | `28px / 34px` (`1.75rem`) | `700` | `#172033` |
| Body Copy | `14px / 22px` | `400` | `#172033` |
| Meta / Caption / Timestamp | `12px / 16px` | `500` | `#667085` |

### Balanced Spacing & Geometry
- **Border Radius**: `8px` (`rounded-lg`) for buttons, inputs, and badges; `10px–12px` (`rounded-xl`) for cards, panels, and modals. Avoid oversized pill shapes on content cards.
- **Elevation**: `1px solid #E6EAF0` border on `#FFFFFF` cards paired with ultra-subtle shadow (`0 1px 2px rgba(23, 32, 51, 0.04)`). Hover states gently shift border/shadow without abrupt bounce or scale animations.
- **Layout Padding**: `24px` (`p-6`) workspace padding on desktop, `20px` on tablet, `16px` on mobile; `16px–20px` grid gap (`gap-4` / `gap-5`) between cards.

---

## 5. Custom Logo Requirement (Strictly Enforced)

The project owner will supply the official CompetitorIQ logo asset separately.

**Mandatory Rules for All Stages (5A–5G):**
1. **Do NOT generate a logo** (no SVG emblems, AI-drawn marks, or custom vector icons).
2. **Do NOT create an alternative logo**.
3. **Do NOT select a default logo**.
4. **Do NOT use generic AI icons** (no sparkles, brains, bots, or lightning bolts) in the logo slot.
5. **Do NOT use temporary text-based branding** (no stylized "CompetitorIQ" wordmark standing in as a logo replacement).
6. **Do NOT modify, recolor, or recreate** the owner's supplied asset once provided.
7. **Placeholder Rule**: Until the actual logo asset is delivered, keep the sidebar header logo slot as a **neutral empty placeholder** (a clean fixed-proportion container with `#F5F7FA` / `#FFFFFF` fill and `1px dashed #E6EAF0` border, zero text, zero icons, e.g. `height: 36px`, `width: 100%` or `160px`, `aria-label="Logo placeholder"`).
8. **Integration Rule**: Once supplied, render the exact original asset preserving its native colors, proportions, and aspect ratio (`object-contain`).

---

## 6. Global Layout Specification

### 6.1 Light Vertical Sidebar (`256px` Desktop)
- **Background**: `#FFFFFF` with right border `1px solid #E6EAF0`.
- **Top Brand / Logo Area**: Fixed header (`64px` height, `border-b border-[#E6EAF0]`) containing **strictly the neutral empty logo placeholder** until the owner supplies the custom logo asset.
- **Nine Navigation Destinations** (using consistent `18px` Lucide icons, `1.75` stroke width):

| # | Route | Label | Lucide Icon |
|---|---|---|---|
| 1 | `/` | Dashboard | `LayoutDashboard` |
| 2 | `/competitors` | Competitors | `Building2` |
| 3 | `/intelligence` | Intelligence Feed | `Radar` |
| 4 | `/insights` | AI Insights | `Lightbulb` |
| 5 | `/comparison` | Competitor Comparison | `GitCompareArrows` |
| 6 | `/timeline` | Historical Timeline | `History` |
| 7 | `/chat` | AI Intelligence Chat | `MessageSquareText` |
| 8 | `/reports` | Reports | `FileText` |
| 9 | `/settings` | Settings | `Settings` |

- **Active State**: Background `rgba(79, 70, 229, 0.08)`, text/icon `#4F46E5`, font-weight `600`, `3px` vertical `#4F46E5` indicator bar on left edge.
- **Footer Status Strip (Sidebar Bottom)**: Compact non-intrusive **Hindsight Memory Bank** indicator showing active bank ID (`competitoriq-intel`) and last sync status dot (`#16A37A` / `#D99525`).
- **Responsive Behavior**:
  - Desktop (`>= 1280px`): Persistent expanded `256px` sidebar.
  - Tablet (`768px–1279px`): Collapsible rail (`72px` icon-only with tooltips) + expand toggle.
  - Mobile (`< 768px`): Slide-over drawer triggered from top navbar hamburger button (`Menu` icon).

### 6.2 Top Navigation Bar (`64px` Height)
- **Background**: `#FFFFFF` with bottom border `1px solid #E6EAF0`, sticky at top of workspace.
- **Controls (Left to Right)**:
  1. Mobile drawer toggle (`< 768px` only).
  2. **Global Search Input**: Searches across intelligence events (`GET /api/intelligence/events?search=...`) and competitors, supporting quick navigation or filtering.
  3. **Date Filter Selector**: Compact preset selector (`Last 7 days`, `Last 30 days`, `Last 90 days`, `All time`, or custom range) synced via shared query/filter context where applicable.
  4. **Refresh / Run Monitoring Action**: Secondary/primary action button (`RefreshCw`) to refresh current view data and quick-trigger `POST /api/monitoring/run` with clear spinner/progress state.
  5. **Notifications Bell**: `Bell` icon button opening a clean dropdown listing unread high-importance intelligence alerts (backed by MySQL `notifications`).
  6. **Settings Shortcut**: `Settings` icon link navigating directly to `/settings`.
- **Excluded**: No user profile avatar, no login/logout button, no account switcher.

### 6.3 Main Workspace
- Background `#F5F7FA`, scrollable independent of fixed/sticky sidebar and navbar.
- Consistent page header block at top of every view: Page Title (`h1`), concise 1-line description (`#667085`), and right-aligned page-level action buttons (e.g., `+ Add Competitor`, `Run Monitoring`, `Export PDF`).
- Responsive 12-column CSS Grid (`1 col` mobile, `2 cols` tablet, `3–4 cols` desktop for KPIs; `2 cols` or `8/4` split for primary analytics + feeds).

---

## 7. Hindsight Persistent Memory Visual Identity

Because **Hindsight Cloud** (`Retain` · `Recall` · `Reflect`) is CompetitorIQ's core differentiator, memory-backed data must carry a clear, restrained visual language across pages:

1. **Memory Lifecycle Badges**:
   - `Retained in Hindsight`: `#16A37A` indicator dot + `Database` / `CheckCircle2` icon + monospace/muted document ID (`ciq-...`).
   - `Deduplicated (Already in Memory)`: Subtle neutral `#667085` badge indicating duplicate protection prevented redundant memory writes.
   - `Retention Failed`: `#D99525` / error indicator with visible error tooltip and MySQL preservation assurance (*"Saved in MySQL; Hindsight retry pending"*).
2. **Evidence-Grounded Fact vs. Interpretation Split**:
   - Every extracted intelligence panel uses two clearly labeled visual zones:
     - **Verified Facts & Evidence** (left border `#16A37A` or neutral `#E6EAF0` card section + clickable `source_url` + exact `published_at` date + verbatim `evidence_quotes`).
     - **AI Strategic Interpretation** (subtle `rgba(79, 70, 229, 0.04)` surface + `#4F46E5` label + confidence badge, explicitly framed as hypothesis/significance rather than confirmed fact).
3. **Recall & Reflect Attribution**:
   - On AI Insights, Historical Timeline, and AI Intelligence Chat, surface `based_on_count` memories, recalled `document_id` links, and event dates (`occurred_start` / `published_at`) so users see *why* Hindsight surfaced a strategic pattern.

---

## 8. Detailed Page Specifications & Backend Mapping (9 Pages)

> **Backend Compatibility Note**: Existing Stage 4 endpoints cover Pages 1, 2, 3, and 9 core needs immediately. Any additive endpoints noted below for Pages 4–8 (Insights, Chat, Reports, Notification reads) will be introduced cleanly in Stages 5C–5F without modifying existing Stage 1–4 endpoints or schemas.

### Page 1: Dashboard (`/`)
- **Purpose**: Executive overview of competitive velocity, extracted intelligence, and Hindsight memory health.
- **Layout & Components**:
  - **Row 1 — 4 Balanced KPI Cards**:
    1. *Tracked Competitors* (`total_competitors`, active badge)
    2. *Collected Announcements* (`total_collected_announcements`)
    3. *Extracted Intelligence Events* (`total_extracted_events`, `+ new_events` badge)
    4. *High-Importance Changes* (`high_importance_events`, `#D99525` / `#4F46E5` highlight)
  - **Row 2 — Analytics & Memory Split (`7/5` or `8/4` Grid)**:
    - *Competitor Activity Analytics*: Clean Recharts grouped bar chart (`collected_count` vs `event_count` vs `high_importance_count` per competitor) using `#4F46E5`, `#16A37A`, `#D99525`.
    - *Category Distribution + Hindsight Memory Panel*: Recharts horizontal bar / clean donut breakdown of `category_distribution` alongside **Hindsight Memory Statistics** (`hindsight_retained_events`, `hindsight_failed_events`, bank `competitoriq-intel`, latest monitoring status & timestamp).
  - **Row 3 — Recent Intelligence Feed & Important Changes**:
    - Compact list of `recent_intelligence_events` with competitor badge, category, importance indicator, publication date, Hindsight status pill, and external source link, plus a highlighted strip for high-importance moves & AI summary highlights.
- **Backend APIs**: `GET /api/dashboard`, `GET /api/monitoring/status`, `POST /api/monitoring/run`.

### Page 2: Competitors (`/competitors` and `/competitors/:id`)
- **Purpose**: Manage tracked AI companies, inspect their official RSS/webpage sources, and review per-company activity.
- **Layout & Components**:
  - Header with `+ Add Competitor` primary CTA (`#4F46E5`) and status filter (`All` / `Active` / `Archived`).
  - **Competitor Profile Cards Grid** (`3 cols` desktop, `2` tablet, `1` mobile):
    - Company name, industry tag, website external link, active/archived status pill (`#16A37A` / `#667085`).
    - Source count, event count, and latest monitoring status indicator.
    - Action links: `View Details` (`/competitors/:id`), `Edit`, and safe `Archive / Delete` modal (explaining preservation of historical intelligence when events exist).
  - **Competitor Detail View (`/competitors/:id`)**:
    - Company summary + inline edit modal.
    - Configured Sources table (`source_name`, `source_type` RSS/Webpage, `url`, `last_collected_at`, `last_status`, `last_items_collected`, `last_error`).
    - Recent Competitor Events list with links to original announcements.
  - **Add Competitor Modal**: Name, website URL, industry, description, plus dynamic initial RSS/Webpage source rows.
- **Backend APIs**: `GET /api/competitors`, `POST /api/competitors`, `GET /api/competitors/{id}`, `PUT /api/competitors/{id}`, `DELETE /api/competitors/{id}`, `GET /api/monitoring/status`. *(Stage 5D may add source management endpoints if needed for adding/toggling sources on existing competitors.)*

### Page 3: Intelligence Feed (`/intelligence`)
- **Purpose**: Filterable editorial intelligence stream of all extracted competitor announcements.
- **Layout & Components**:
  - **Filter Toolbar Card**: Search box (`search`), Competitor dropdown (`competitor_id`), Category dropdown (`category` — all 8 categories), Importance filter (`importance`: `high`/`medium`/`low`), Date range (`start_date`/`end_date`), and Clear Filters control.
  - **Editorial Intelligence Cards**:
    - Header row: Competitor pill, Event Category tag, Importance indicator (`high`/`medium`/`low`), `New` dot, and Hindsight retention badge (`retained` / `skipped_duplicate` / `failed`).
    - Body: Event title, factual summary, expandable/structured **Verified Facts & Evidence Quotes**, and clearly separated **AI Business Significance & Potential Competitive Impact** panel.
    - Footer metadata: `published_at` vs `collected_at`, confidence level, Groq model tag, and external `Original Source` link (`target="_blank" rel="noopener noreferrer"`).
  - **Pagination Controls**: Server-backed `limit`/`offset` pagination showing `total` count and page navigation.
- **Backend APIs**: `GET /api/intelligence/events`, `GET /api/competitors`.

### Page 4: AI Insights (`/insights`)
- **Purpose**: Strategic synthesis surfacing cross-competitor patterns, market trends, opportunities, and risks grounded in Hindsight memory.
- **Layout & Components**:
  - Competitor / Category / Focus Query selector with `Synthesize via Hindsight Reflect` trigger.
  - **4 Structured Insight Panels** (`2x2` grid on desktop):
    1. *Strategic Patterns* (cross-company moves synthesized across time)
    2. *Market & Technology Trends* (model releases, agentic tooling, enterprise shifts)
    3. *Business Opportunities* (differentiation/positioning openings, labeled as AI interpretation)
    4. *Competitive Risks* (threats requiring monitoring, labeled as AI interpretation)
  - **Verified Source Evidence Drawer / Citation List**: Links every synthesized insight back to specific `competitor_events` records, `source_url`s, and `hindsight_document_id`s.
  - Clear visual separation between **Observed Evidence** and **AI Strategic Assessment**.
- **Backend APIs**: `GET /api/intelligence/events` + additive `POST /api/insights/reflect` (or `GET /api/insights`) backed by `HindsightService.reflect_competitor_strategy()` in Stage 5E.

### Page 5: Competitor Comparison (`/comparison`)
- **Purpose**: Side-by-side structured comparison across tracked competitors (OpenAI, Google / Google DeepMind, Anthropic, and user-added companies).
- **Layout & Components**:
  - Multi-select competitor picker (2–4 competitors) + Date window selector.
  - **Comparison Matrix Table**: Side-by-side columns per competitor comparing:
    - Total Events & High-Importance Share
    - Product Development (`product_launch` + `feature_update`)
    - Pricing & Business Strategy (`pricing_change` + `business_strategy`)
    - Partnerships (`partnership`)
    - Research Developments (`research_development`)
    - Latest Strategic Positioning Summary & Most Recent Key Move (with source link)
  - **Historical Activity Visualizations** (Recharts):
    - Category mix stacked/grouped bar chart per competitor.
    - Activity trend line/area chart over time by competitor.
- **Backend APIs**: `GET /api/competitors`, `GET /api/dashboard`, `GET /api/intelligence/events` (and optional aggregated comparison helper in Stage 5E).

### Page 6: Historical Timeline (`/timeline`)
- **Purpose**: Chronological longitudinal view of competitor history and Hindsight memory connections.
- **Layout & Components**:
  - Filter bar: Competitor (`competitor_id`), Date range (`start_date`/`end_date`), Category (`category`), Importance (`importance`).
  - **Vertical Chronological Timeline**:
    - Grouped cleanly by date (`published_at`, falling back to `collected_at` with explicit label).
    - Timeline nodes colored by importance/competitor, showing title, category, verified summary, source link, and a **Hindsight Memory Connection** chip (`hindsight_document_id`, bank `competitoriq-intel`, retention timestamp, and related recalled context).
    - Side/inline **Memory Context Drawer**: Clicking an item surfaces related historical memories via Hindsight Recall (`arecall`) to show evolution over time.
- **Backend APIs**: `GET /api/intelligence/events`, `GET /api/competitors` + additive Hindsight recall endpoint for historical memory links in Stage 5E.

### Page 7: AI Intelligence Chat (`/chat`)
- **Purpose**: Spacious analyst Q&A workspace grounded in Hindsight historical memory (`Recall` + `Reflect`) and MySQL evidence—never ungrounded hallucination.
- **Layout & Components**:
  - Clean two-column layout on desktop: Main spacious conversation panel (`~70%`) + Collapsible **Memory & Citation Context Panel** (`~30%`).
  - Suggested strategic prompt chips (e.g., *"Compare recent Anthropic and OpenAI safety & enterprise moves"*).
  - Clear message hierarchy: Analyst prompt bubbles (`#4F46E5` tint or clean card) vs. Intelligence Response cards with structured sections (**Verified Historical Evidence** vs. **Analytical Synthesis**).
  - Inline numbered **Source Citations** linking to `source_url` and Hindsight `document_id` + `published_at` dates.
- **Backend APIs**: Additive `POST /api/chat` (or `POST /api/intelligence/chat`) connecting to `HindsightService.recall_competitor_intelligence()` and `reflect_competitor_strategy()` (plus Groq formatting if needed) in Stage 5F.

### Page 8: Reports (`/reports`)
- **Purpose**: Generate, preview, persist, and export executive competitive intelligence reports as PDF.
- **Layout & Components**:
  - **Report Generator Panel**: Select report type (`Executive Brief`, `Competitor Deep-Dive`, `Strategic Comparison`, `Monthly Digest`), target competitor (`All` or specific), date range, and custom title.
  - **Saved Reports List** (backed by MySQL `reports` table): Created timestamp, type badge, competitor scope, `based_on_count` Hindsight memories.
  - **Document Preview Canvas**: Clean, printable white document layout (`8.5x11` / A4-proportioned card) showing title, metadata, verified event citations, strategic synthesis, and source URLs.
  - **PDF Export Action**: Generates a clean downloadable `.pdf` directly from the report preview.
- **Backend APIs**: Additive `/api/reports` endpoints (`GET`, `POST /generate`, `GET /{id}`, `DELETE /{id}`) persisting to the existing `reports` MySQL table (`backend/models/report.py`) in Stage 5F.

### Page 9: Settings (`/settings`)
- **Purpose**: System health diagnostics, monitoring & AI visibility, and public source management (without auth or exposed secrets).
- **Layout & Components**:
  - **System Connection Status Grid** (live from `GET /api/system/status`):
    - FastAPI Backend (`ok`/`error`)
    - MySQL 8 Database (`ok`/`error`, database `competitoriq`)
    - Groq AI Engine (`ok`/`error`/`unconfigured`, active model `qwen/qwen3.8-27b`)
    - Hindsight Cloud (`ok`/`error`/`unconfigured`, endpoint `https://api.hindsight.vectorize.io`, bank `competitoriq-intel`)
    - Data Collector (`ok`/`error`, active sources summary)
  - **Monitoring & Source Management Table**: View all configured RSS/Webpage sources across competitors, active status, last run timestamp, and last error, plus manual `Run Monitoring Now` trigger.
  - **AI & Monitoring Configuration Card**: Read-only display of non-secret configuration (`COLLECTION_INTERVAL_MINUTES`, `GROQ_MODEL`, `HINDSIGHT_BANK_ID`, `HINDSIGHT_BASE_URL`—**never** displaying passwords or API keys).
  - **Notification Preferences / Unread Alerts Cleanup**: View/acknowledge system notifications.
- **Backend APIs**: `GET /api/system/status`, `GET /api/health`, `GET /api/monitoring/status`, `POST /api/monitoring/run`, `GET /api/competitors`.

---

## 9. Component & Interaction Standards

### Approved Patterns
- **Border Radius**: `8px` (`rounded-lg`) on buttons/inputs/badges; `12px` (`rounded-xl`) on cards/panels/modals.
- **Icons**: `lucide-react` exclusively across navigation, buttons, and status badges (consistent `16px–20px` sizing).
- **Charts**: `recharts` (`ResponsiveContainer`, subtle `#E6EAF0` gridlines, `#667085` `12px` axis ticks, clean white `#FFFFFF` tooltip cards with `1px solid #E6EAF0`).
- **Tables**: Clean horizontal borders (`#E6EAF0`), subtle `#F8FAFC` header row (`12px` uppercase muted `#667085`), `14px` comfortable row padding, tabular numbers.
- **Loading States**: Calm `#EEF2F6` skeleton blocks matching exact card/table geometry—no jarring layout shift.
- **Empty & Error States**: Actionable inline empty cards (e.g., *"No intelligence events match these filters"*) and non-destructive alert banners when an external service is degraded.
- **Transitions**: Subtle `150ms ease` border/background transitions.

### Explicitly Avoided Patterns
- Excessive color gradients or neon glows.
- Glassmorphism / heavy backdrop blurs.
- Oversized hero cards that starve data density.
- Decorative illustrations or unnecessary bounce/pulse animations.
- Excessively rounded pill shapes on cards or navigation blocks.
- Inconsistent padding, arbitrary font sizes, or off-palette accent colors.

---

## 10. Inspection Findings & Frontend Dependencies (For Later Stages)

### Existing Frontend Inspection
- `frontend/` currently contains only [frontend/.gitkeep](file:///d:/HackWithHyderabdh%204.0/frontend/.gitkeep) (`# Frontend React + Vite application will be scaffolded in Stage 6.`). Preserve `.gitkeep` (or keep `frontend/` clean until Stage 5B scaffolds into `frontend/`).
- Environment check confirmed Node.js `v24.18.0` and npm `11.16.0` are available on the system.

### Identified Frontend Dependencies (To Install in Stage 5B / 5F — NOT During Stage 5A)
- **Core Framework & Build**: `react`, `react-dom`, `vite`, `@vitejs/plugin-react`
- **Routing**: `react-router-dom`
- **Styling & Typography**: `tailwindcss`, `@tailwindcss/vite` (or `postcss` + `autoprefixer`), `@fontsource/inter`
- **Icons & Visualizations**: `lucide-react`, `recharts`
- **API Client / Utilities**: `axios` (or typed `fetch` wrapper), `clsx`, `tailwind-merge`
- **PDF Export (Stage 5F)**: `jspdf` (or `html2canvas` + `jspdf`, paired with clean print stylesheet fallback)

---

## 11. Recommended Implementation Sequence (Stages 5B–5G)

1. **Stage 5B — Frontend Foundation**: Scaffold React + Vite inside `frontend/`, configure Tailwind CSS with `DESIGN_SPEC.md` exact color tokens & Inter font, set up React Router for all 9 routes, build `AppShell` (Light vertical sidebar with neutral empty logo placeholder, responsive tablet/mobile collapse, top navbar with search/date/refresh/notifications/settings), API client layer, and reusable UI primitives (`Card`, `Badge`, `KpiCard`, `EmptyState`, `Skeleton`, `FactVsInterpretation`).
2. **Stage 5C — Dashboard**: Build Page 1 (`/`) connected live to `GET /api/dashboard`, `GET /api/monitoring/status`, and `POST /api/monitoring/run` with Recharts analytics and Hindsight memory stats.
3. **Stage 5D — Competitors & Intelligence Feed**: Build Page 2 (`/competitors`, `/competitors/:id`) and Page 3 (`/intelligence`) connected to `/api/competitors*` and `/api/intelligence/events` (plus additive source-management endpoints if needed).
4. **Stage 5E — AI Insights, Competitor Comparison & Historical Timeline**: Add any required read/reflect backend endpoints safely and implement Pages 4, 5, and 6 (`/insights`, `/comparison`, `/timeline`).
5. **Stage 5F — AI Intelligence Chat, Reports & Settings**: Add `/api/chat` and `/api/reports*` endpoints backed by Hindsight Recall/Reflect and MySQL `reports`, and implement Pages 7, 8 (with PDF export), and 9 (`/chat`, `/reports`, `/settings`).
6. **Stage 5G — Complete Integration & Responsive Testing**: End-to-end verification across all 9 pages, live MySQL/Groq/Hindsight flows, error/degraded states, and responsive layout checks across desktop, tablet, and mobile viewports (plus integrating the owner's custom logo asset once supplied).
