# TakrarSetu (`HackFusion 2.0`) — Repository Architecture Reference (`ARCH.md`)

**Scope:** Verified read-only architectural documentation of the actual `HackFusion 2.0` / TakrarSetu codebase as implemented on disk and observed at runtime.  
**Status Labels Used:** `IMPLEMENTED` | `IMPLEMENTED BUT NOT ACTIVE` | `MOCK` | `PARTIALLY IMPLEMENTED` | `UNVERIFIED` | `UNUSED/DEPRECATED`

---

## 1. Project Overview

TakrarSetu is an AI-assisted citizen grievance redressal platform for Nanded district (`01_Source_Code/Backend/` + `01_Source_Code/Frontend/` + `01_Source_Code/Database/datasets/official/` + `01_Source_Code/Other_Files/scripts/`). Citizens submit civic grievances in English (`en`), Hindi (`hi`), or Marathi (`mr`) via a Next.js 15 web portal (conversational chat, structured form, or voice upload), Telegram bot long-polling/webhook, or WhatsApp Cloud API webhook.

Core architectural invariant enforced across all intake and staff flows:  
**AI recommends -> `DeterministicPolicyEngine` evaluates against master data -> authorized backend service persists and executes.**

---

## 2. Architecture at a Glance

* **Backend (`01_Source_Code/Backend/app/`):** FastAPI (`>=0.115.0`) + Pydantic v2 (`>=2.9.0`) + async SQLAlchemy 2.0 (`asyncpg`) + LangGraph (`>=1.2.0`), wired via a central `ServiceContainer` (`01_Source_Code/Backend/app/api/container.py`). Exposes **97 OpenAPI routes** (`95` under `/api/v1`, plus `/health` and `/health/ready`).
* **Frontend (`01_Source_Code/Frontend/src/`):** Next.js `15.5.0` App Router + React 19 + TypeScript `5.8.0` + Tailwind CSS `4.1.0` + `lucide-react` (`15` pages). Communicates with FastAPI via `apiFetch` (`01_Source_Code/Frontend/src/lib/api.ts`) and receives real-time updates over authenticated SSE (`/api/v1/events/stream`).
* **Database (`01_Source_Code/Backend/alembic/versions/`):** PostgreSQL 16 + `pgvector` (`0.3.6+`), `50` SQLAlchemy tables managed via `33` Alembic migrations (one head, `0029_google_citizen_accounts`), drawn in [ER-DIAGRAM.md](ER-DIAGRAM.md), with an in-memory fallback (`persistence_backend="memory"`) for credential-free unit tests.
* **Background & Channels:** Standalone background worker (`python -m app.worker`), standalone Telegram long-polling process (`python -m app.channels.telegram.polling`), plus FastAPI webhook routes for Telegram and WhatsApp. Cross-process events synchronize via PostgreSQL `realtime_events` polled by `RealtimeEventBroker`.
* **Current Runtime Mode (Active Local Configuration):** Persistence runs against remote Supabase PostgreSQL (`persistence_backend="postgres"`), Telegram polling runs live (`telegram_bot_token` configured), while LLM triage (`ai_provider="mock"`), embeddings (`embedding_provider="mock"`), STT (`stt_provider="mock"`), WhatsApp (`whatsapp_provider="mock"`), and external Langfuse (`langfuse_enabled=False`, `observability_enabled=False`) run in local/mock modes.

---

## 3. Technology Stack

| Layer | Technology & Version | Where Configured / Used |
|---|---|---|
| **Backend Runtime** | Python `>=3.11`, FastAPI `>=0.115.0`, Uvicorn | [`01_Source_Code/Backend/pyproject.toml`](../../01_Source_Code/Backend/pyproject.toml), [`01_Source_Code/Backend/app/main.py`](../../01_Source_Code/Backend/app/main.py) |
| **Orchestration** | LangGraph `>=1.2.0` (`StateGraph`) | [`01_Source_Code/Backend/app/ai/orchestration/graph.py`](../../01_Source_Code/Backend/app/ai/orchestration/graph.py) |
| **Validation & Config** | Pydantic `>=2.9.0`, `pydantic-settings >=2.5.0` | [`01_Source_Code/Backend/app/core/config.py`](../../01_Source_Code/Backend/app/core/config.py), [`01_Source_Code/Backend/app/schemas/`](../../01_Source_Code/Backend/app/schemas/) |
| **Database & Vector** | PostgreSQL 16 + `pgvector >=0.3.6`, SQLAlchemy `>=2.0.0` async, `asyncpg`, Alembic `>=1.13.0` | [`01_Source_Code/Backend/app/database/engine.py`](../../01_Source_Code/Backend/app/database/engine.py), [`01_Source_Code/Backend/app/database/tables.py`](../../01_Source_Code/Backend/app/database/tables.py), [`01_Source_Code/Backend/alembic/versions/`](../../01_Source_Code/Backend/alembic/versions/) |
| **ML / Predictive** | `xgboost >=2.1.0`, `scikit-learn >=1.5.0`, `numpy >=2.0.0`, `joblib` | [`01_Source_Code/Backend/app/prediction/`](../../01_Source_Code/Backend/app/prediction/), [`01_Source_Code/Backend/app/prediction/artifacts/sla-model-1.0.0/`](../../01_Source_Code/Backend/app/prediction/artifacts/sla-model-1.0.0/manifest.json) |
| **Messaging SDKs** | `python-telegram-bot >=22.0`, `httpx >=0.27.0` | [`01_Source_Code/Backend/app/channels/telegram/`](../../01_Source_Code/Backend/app/channels/telegram/), [`01_Source_Code/Backend/app/channels/whatsapp/`](../../01_Source_Code/Backend/app/channels/whatsapp/) |
| **Frontend** | Next.js `^15.5.0`, React `^19.0.0`, TypeScript `^5.8.0`, Tailwind CSS `^4.1.0`, `lucide-react ^0.511.0` | [`01_Source_Code/Frontend/package.json`](../../01_Source_Code/Frontend/package.json), [`01_Source_Code/Frontend/src/`](../../01_Source_Code/Frontend/src/) |
| **Quality & Testing** | `ruff`, `mypy` (strict + `pydantic.mypy`), `pytest`, `pytest-asyncio`, `pgserver`, ESLint, `tsc`, `node --test` | [`01_Source_Code/Backend/pyproject.toml`](../../01_Source_Code/Backend/pyproject.toml), [`01_Source_Code/Backend/tests/`](../../01_Source_Code/Backend/tests/), [`01_Source_Code/Frontend/tests/`](../../01_Source_Code/Frontend/tests/) |
| **Containers & Infra** | Docker, Docker Compose (`pgvector/pgvector:pg16`, `python:3.11-slim`, `node:22-alpine`) | [`docker-compose.yml`](../../01_Source_Code/docker-compose.yml), [`01_Source_Code/Backend/Dockerfile`](../../01_Source_Code/Backend/Dockerfile), [`01_Source_Code/Frontend/Dockerfile`](../../01_Source_Code/Frontend/Dockerfile) |

---

## 4. Repository Structure

```text
HackFusion 2.0/
├── .env.example                      # Master env template (placeholders only)
├── AGENTS.md                         # OpenCode multi-agent development governance
├── OPENCODE_SETUP_README.md          # OpenCode bootstrap documentation
├── setup-hackfusion.ps1              # PowerShell script generating .opencode/agent/*.md
├── docker-compose.yml                # 4-service stack: postgres, backend, worker, frontend
├── .opencode/agent/                  # 6 dev-time OpenCode subagent specs (NOT runtime AI)
├── 01_Source_Code/Database/datasets/official/                # 3 official synthetic CSVs (30 cats, 20 depts, 800 hist) + PDF guide
├── 01_Source_Code/Other_Files/scripts/                          # Data loaders, hierarchy seed, SLA trainer, channel simulator
├── 01_Source_Code/Backend/
│   ├── alembic/versions/             # 15 sequential Alembic migrations (0001..0015)
│   ├── app/
│   │   ├── main.py                   # FastAPI factory, lifespan, middleware stack
│   │   ├── worker.py                 # Standalone async background sweep worker
│   │   ├── agents/                   # Empty __init__.py only (UNUSED/DEPRECATED placeholder)
│   │   ├── ai/                       # LangGraph DAG, providers (mock, openai_compatible), STT, sentiment
│   │   ├── api/                      # ServiceContainer DI, dependencies, error_handlers, v1/ routers
│   │   ├── channels/                 # UnifiedChannelIntakeService + telegram/ + whatsapp/
│   │   ├── core/                     # Settings, logging, RequestContextMiddleware, RateLimitMiddleware, security
│   │   ├── database/                 # DatabaseManager, TransactionManager (session & read_session), 35 Table defs
│   │   ├── embeddings/               # EmbeddingService + providers (mock, openai_compatible)
│   │   ├── historical/               # CSV importer, pgvector RAG retrieval, multi-signal duplicate detection, incidents
│   │   ├── infrastructure/           # PostgreSQL & in-memory repos, observability tracer, telemetry repo
│   │   ├── interfaces/               # Protocol/ABC contracts for repos, clock, audit, tracer
│   │   ├── master_data/              # CSV parser + official_dataset.py format converters
│   │   ├── models/                   # Domain dataclasses/Pydantic models & enums
│   │   ├── notifications/            # UnifiedNotificationService, templates, channel dispatchers
│   │   ├── ops/                      # In-process operational error/webhook metrics tracker
│   │   ├── policy/                   # DeterministicPolicyEngine + PolicyDecision models
│   │   ├── prediction/               # Feature extractor, XGBoost training pipeline, SLA/recurrence/priority services
│   │   ├── realtime/                 # RealtimeEventBroker (in-memory + PostgreSQL cross-process relay)
│   │   ├── schemas/                  # HTTP request/response Pydantic DTOs
│   │   └── services/                 # ComplaintService, ComplaintWorkflowService, AuthorizationService, etc.
│   └── tests/                        # unit/ and integration/ (ephemeral pgserver PostgreSQL tests)
└── 01_Source_Code/Frontend/
    ├── src/app/                      # 15 App Router pages (/, /login, /track/**, /dashboard/**)
    ├── src/components/               # AppShell, MasterSelect, Progress, ui primitives
    ├── src/lib/                      # api.ts, auth.tsx (SSE + session), masterLists.ts (cache), types.ts, format.ts
    └── tests/                        # node --test TypeScript contract tests
```

---

## 5. System Context Diagram

```mermaid
flowchart LR
  Citizen["Citizen (Web Browser / Telegram)"]
  Staff["Staff / Supervisor / Admin (Browser)"]
  Next["Next.js 15 Frontend (:3000)"]
  API["FastAPI Backend (:8000)"]
  Bot["Telegram Polling Process"]
  Worker["Background Worker Process"]
  PG["PostgreSQL 16 + pgvector"]
  TG["Telegram Bot API (External)"]
  LLM["OpenAI-Compatible LLM / Whisper / Langfuse (Optional; currently Mock/Disabled)"]

  Citizen -->|"HTTP/SSE"| Next
  Citizen -->|"Bot Chat / Voice"| TG
  Staff -->|"HTTP/SSE"| Next
  Next -->|"REST + SSE (/api/v1)"| API
  TG <-->|"Long Polling / Webhook"| Bot
  Bot -->|"Shared Services"| PG
  API -->|"Async SQLAlchemy Pool"| PG
  Worker -->|"Periodic Sweeps + Heartbeat"| PG
  API -.->|"Optional when configured"| LLM
  Worker -.->|"Optional flush_async"| LLM
```

---

## 6. Backend Architecture

* **Entry Point & Lifespan ([`01_Source_Code/Backend/app/main.py`](../../01_Source_Code/Backend/app/main.py)):** `create_app()` builds a `ServiceContainer`, configures structured JSON/console logging, registers middleware, exception handlers (`register_exception_handlers`), and routers (`build_api_router`). `_lifespan` initializes `DatabaseManager`, calls `realtime_broker.initialize_cursor()`, and on shutdown closes `realtime_broker`, flushes `LangfuseCompatibleTracer` (if configured), and disposes DB pools.
* **Middleware Stack (execution order outermost -> innermost):**
  1. `RequestContextMiddleware` ([`01_Source_Code/Backend/app/core/middleware.py`](../../01_Source_Code/Backend/app/core/middleware.py)): assigns `X-Request-ID`, adds security headers (`X-Content-Type-Options`, `X-Frame-Options`, optional HSTS).
  2. `CORSMiddleware`: allowlisted origins (`CORS_ALLOWED_ORIGINS`), `allow_credentials=False`.
  3. `RateLimitMiddleware` ([`01_Source_Code/Backend/app/core/rate_limit.py`](../../01_Source_Code/Backend/app/core/rate_limit.py)): sliding-window per-IP throttling (`120 req/min` default, `30 req/min` on auth routes).
* **Dependency Injection ([`01_Source_Code/Backend/app/api/container.py`](../../01_Source_Code/Backend/app/api/container.py), [`01_Source_Code/Backend/app/api/dependencies.py`](../../01_Source_Code/Backend/app/api/dependencies.py)):** `build_default_container(settings)` wires all repositories (`postgres` or `memory`), `TransactionManager`, `DeterministicPolicyEngine`, `AITriageService`, `EmbeddingService`, `HistoricalRetrievalService`, `DuplicateDetectionService`, `SLAPredictionService`, `ComplaintService`, `ComplaintWorkflowService`, `UnifiedChannelIntakeService`, `UnifiedNotificationService`, `ObservabilityService`, and `RealtimeEventBroker`.
* **Session & Transaction Lifecycle ([`01_Source_Code/Backend/app/database/engine.py`](../../01_Source_Code/Backend/app/database/engine.py)):**
  * `TransactionManager.transaction()` binds a ContextVar-scoped write session with `after_commit` async hooks (used so `realtime_broker.publish` only fires after PostgreSQL commit).
  * `TransactionManager.read_session()` shares a single pooled SQLAlchemy session (`session.begin()`) across multi-read endpoints (`list_staff_complaints`, `get_staff_complaint_detail`, `get_dashboard_summary`, `SLAPredictionService`, `/ops/status`) to avoid opening dozens of sequential WAN roundtrips.

---

## 7. Frontend Architecture

* **Routing (`01_Source_Code/Frontend/src/app/` — 15 pages):**
  * Public / Landing & Auth: `/` ([`page.tsx`](../../01_Source_Code/Frontend/src/app/page.tsx)), `/login` ([`login/page.tsx`](../../01_Source_Code/Frontend/src/app/login/page.tsx))
  * Citizen Portal: `/track` (my complaints), `/track/new` (chat + form + EN/HI/MR + voice upload + AI draft/confirm), `/track/[complaintId]` (timeline, clarification reply, resolution confirm/dispute, feedback rating), `/track/[complaintId]/trace` (public PII-redacted trace), `/track/explore` (privacy-safe nearby issues list; GIS map intentionally disabled due to missing ward polygons).
  * Staff / Admin Workspaces: `/dashboard` (overview KPIs + progressive `Promise.allSettled` panels), `/dashboard/complaints` (filterable queue), `/dashboard/complaints/[complaintId]` (detail, policy gate, RAG evidence, duplicate check, priority, work orders, webhook deliveries, status/assignment actions), `/dashboard/incidents` (incident clustering), `/dashboard/supervisor` (SLA/recurrence/proactive recommendations & bottleneck analytics), `/dashboard/observatory` (SVG topology graph + execution span inspector), `/dashboard/admin` (master-data/historical CSV import, policy versions, ops status, hierarchy).
* **State, Caching & Sync:**
  * [`01_Source_Code/Frontend/src/lib/auth.tsx`](../../01_Source_Code/Frontend/src/lib/auth.tsx): holds `session` in React state + `sessionStorage`, issues short-lived SSE ticket (`POST /api/v1/realtime/ticket`), connects `EventSource` to `/api/v1/events/stream`, maintains monotonic `eventSeq` + `seenEventIds` deduplication + `visibilitychange` catch-up.
  * [`01_Source_Code/Frontend/src/lib/masterLists.ts`](../../01_Source_Code/Frontend/src/lib/masterLists.ts): 5-minute TTL + single-flight deduplication cache for `/departments` and `/categories` (`invalidateMasterListsCache()` called after admin CSV import).
  * [`01_Source_Code/Frontend/src/lib/api.ts`](../../01_Source_Code/Frontend/src/lib/api.ts): typed `apiFetch` supporting `AbortSignal`, Bearer tokens, and structured FastAPI `ApiError` parsing.
  * **Visualizations:** Custom SVG topology in [`observatory/page.tsx`](../../01_Source_Code/Frontend/src/app/dashboard/observatory/page.tsx) and CSS progress/metric cards (`recharts`/external charting libraries are not used).

---

## 8. Database Architecture and ER Diagram

PostgreSQL 16 + `pgvector` (`50` tables defined in [`01_Source_Code/Backend/app/database/tables.py`](../../01_Source_Code/Backend/app/database/tables.py); `31` Alembic revisions in [`01_Source_Code/Backend/alembic/versions/`](../../01_Source_Code/Backend/alembic/versions/)). Migrations `0001`–`0009` are immutable governance baselines; later ones are additive. Three lines start from `0015` (voice and citizen app, resolution review and task plans, agent runtime); `0024` and `0025` join them without changing a table.

### Tables by Domain
1. **Grievance Management:** `complaints` (`PK id`, `FK categories.code, administrative_units.id, offices.id`, `ix_complaints_created_id_desc`), `categories` (`PK code`), `grievance_categories` (`PK id`), `departments` (`PK id`), `category_department_mappings` (`PK id`, `FK grievance_categories.id, departments.id`), `department_officers` (`PK id`, `FK departments.department_code`), `complaint_assignments` (`PK assignment_id`, `FK complaints.complaint_id`), `complaint_communications` (`PK id`, `FK complaints.complaint_id`), `work_orders` (`PK work_order_id`, `FK complaints.complaint_id`), `work_order_dependencies` and `work_order_events` (task plans), `complaint_execution_evidence`, `complaint_resolution_reviews`, `complaint_escalations`, `complaint_runtime_policies`, `incidents` (`PK incident_id`), `incident_complaints` (`PK id`, `FK incidents.incident_id, complaints.complaint_id`), `duplicate_candidates` (`PK id`, `FK complaints.complaint_id, incidents.incident_id`).
2. **Identity & Administrative Structure:** `conversation_sessions` (`PK id`), `citizen_verification_challenges` (`PK challenge_id`, `FK complaints.complaint_id`), `administrative_units` (`PK id`, self-FK `administrative_units.id`), `offices` (`PK id`, `FK administrative_units.id, departments.id`), `user_assignments` (`PK id`, `FK administrative_units.id, offices.id`).
3. **AI, Policy & Retrieval:** `policy_versions` (`PK id`), `policy_decisions` (`PK decision_id`, `FK policy_versions.version`), `historical_imports` (`PK id`), `historical_cases` (`PK id`), `historical_case_embeddings` (`PK id`, `FK historical_cases.historical_case_id`, HNSW index `ix_historical_case_embeddings_hnsw`), `complaint_embeddings` (`PK id`, `FK complaints.complaint_id`, HNSW index `ix_complaint_embeddings_hnsw`), `ai_execution_traces` (`PK event_id`), `audit_logs` (`PK id`).
4. **Operations & Analytics:** `notifications` (`PK notification_id`, `FK complaints.complaint_id`), `notification_preferences` (`PK id`), `webhook_events` (`PK id`, `FK complaints.complaint_id`), `department_webhook_deliveries` (`PK delivery_id`), `worker_heartbeats` (`PK worker_name`), `realtime_events` (`PK seq`, `ix_realtime_events_created_at`), `predictive_model_runs` (`PK id`), `complaint_sla_predictions` (`PK id`, `FK complaints.complaint_id`), `proactive_recommendations` (`PK recommendation_id`, `FK complaints.complaint_id, incidents.incident_id`), `complaint_feedback` (`PK feedback_id`, `FK complaints.complaint_id`), `agent_jobs`, `embedding_staging`.
5. **Community:** `citizen_accounts`, `complaint_votes`, `complaint_photos`, `complaint_photo_flags`, `complaint_incident_proofs` (citizen photo, video and voice proofs), `incident_community_interactions`, `verified_whatsapp_drafts`.

```mermaid
erDiagram
  categories ||--o{ complaints : "category_code"
  administrative_units ||--o{ administrative_units : "parent_id"
  administrative_units ||--o{ offices : "admin_unit_id"
  departments ||--o{ offices : "department_id"
  grievance_categories ||--o{ category_department_mappings : "category_id"
  departments ||--o{ category_department_mappings : "department_id"
  administrative_units ||--o{ complaints : "admin_unit_id"
  offices ||--o{ complaints : "assigned_office_id"
  policy_versions ||--o{ policy_decisions : "policy_version"
  complaints ||--o{ complaint_assignments : "complaint_id"
  complaints ||--o{ work_orders : "complaint_id"
  complaints ||--o{ complaint_communications : "complaint_id"
  complaints ||--o{ complaint_embeddings : "complaint_id"
  complaints ||--o{ complaint_sla_predictions : "complaint_id"
  complaints ||--o{ proactive_recommendations : "complaint_id"
  complaints ||--o{ notifications : "complaint_id"
  complaints ||--o{ complaint_feedback : "complaint_id"
  incidents ||--o{ incident_complaints : "incident_id"
  complaints ||--o{ incident_complaints : "complaint_id"
  historical_cases ||--o{ historical_case_embeddings : "historical_case_id"
```

---

## 9. Runtime AI and Agent Architecture

*Distinction:* `.opencode/agent/*.md` files are **development-time** coding subagents, **not** runtime complaint-processing agents. `01_Source_Code/Backend/app/agents/` is an empty placeholder (`UNUSED/DEPRECATED`).

### Six logical agents

They are roles in one backend, not six models. Three use the one shared LLM; the others are deterministic or use the embedding model. Contracts (trigger, schemas, tools, limits, failure policy, audit events, tests) live in [`agent_contracts.py`](../../01_Source_Code/Backend/app/ai/agent_contracts.py).

| # | Agent | Runs | Shared LLM | May call action tools |
|---|---|---|---|---|
| 1 | Conversational intake | Each citizen message; post-submission job, only for a complaint saved without an AI score | Yes | None |
| 2 | Safety and policy | Draft, save, and before any action | No | None |
| 3 | Case memory (RAG) | Post-submission job; staff evidence view | Only for officer drafts | None |
| 4 | Duplicate detection | Post-submission job | No | None |
| 5 | Predictive intelligence | Post-submission job; background sweep | No | None |
| 6 | Real-world action | After the policy gate permits it | Wording only | `create_work_order`, `request_human_review` |

### Components

| Name | Type | Responsibility | Input -> Output | Model / Provider | Status | Source |
|---|---|---|---|---|---|---|
| `TriageWorkflowNodes` / `AITriageService` | LangGraph workflow (`StateGraph`) | Language detect, structured extraction, category classification, clarification | `message` + context -> `AITriageResult` (`StructuredGrievanceExtraction`, `CategoryClassificationSuggestion`, `ClarificationPrompt`) | `ai_provider="mock"` (`mock-grievance-model`); the owner runs `openai_compatible` with Gemini | `MOCK` *(active)* / `IMPLEMENTED` *(hosted adapter)* | [`nodes.py`](../../01_Source_Code/Backend/app/ai/orchestration/nodes.py), [`ai_triage_service.py`](../../01_Source_Code/Backend/app/ai/services/ai_triage_service.py), [`agent_contracts.py`](../../01_Source_Code/Backend/app/ai/agent_contracts.py) |
| `OpenAICompatibleAIProvider` | LLM HTTP adapter | Bounded `/chat/completions` JSON calls. 2 retries; a used-up quota (429) is not retried again by the triage graph | Prompt + JSON schema -> validated Pydantic model | `ai_base_url` / `ai_model` | `IMPLEMENTED BUT NOT ACTIVE` | [`openai_compatible.py`](../../01_Source_Code/Backend/app/ai/providers/openai_compatible.py), [`factory.py`](../../01_Source_Code/Backend/app/ai/providers/factory.py) |
| `SpeechToTextProvider` | STT adapter | Audio validation (10 MB, 180s) & transcription | Audio bytes -> `SpeechTranscriptionResult` | `stt_provider="mock"`; `OpenAIWhisperSTTProvider` (`whisper-1`) available | `MOCK` *(active)* / `IMPLEMENTED` *(cloud)* | [`stt.py`](../../01_Source_Code/Backend/app/ai/stt.py) |
| `SentimentAnalyzer` | Deterministic heuristic | Multilingual distress/urgency scoring + affected-people count | Text + urgency -> `SentimentAnalysisResult` / `PriorityBreakdown` | `heuristic_multilingual` | `IMPLEMENTED` | [`sentiment.py`](../../01_Source_Code/Backend/app/ai/sentiment.py) |
| `DeterministicPolicyEngine` | Deterministic rule engine | Source-of-truth category/department/sensitive/identity-hiding gate | `PolicyEvaluationInput` + master data -> `PolicyDecision` | `internal` (`policy_version="2026.1.0"`) | `IMPLEMENTED` | [`engine.py`](../../01_Source_Code/Backend/app/policy/engine.py) |
| `HistoricalRetrievalService` | RAG retriever | Embeds query, searches `pgvector` HNSW, sanitizes & re-ranks top-k | Complaint -> `HistoricalEvidencePackage` (`top_k=5`) | `embedding_provider="mock"` (`mock-grievance-embedding`); `openai_compatible` available | `MOCK` *(embeddings)* + `IMPLEMENTED` *(pgvector)* | [`retrieval_service.py`](../../01_Source_Code/Backend/app/historical/services/retrieval_service.py) |
| `DuplicateDetectionService` | Deterministic + vector scorer | Multi-signal scoring (`0.45*sem + 0.30*geo + 0.15*time + 0.10*cat`) | Complaint -> `DuplicateCheckResponse` + optional `IncidentRecord` | Uses `EmbeddingService` + `pgvector` | `IMPLEMENTED` | [`duplicate_detection_service.py`](../../01_Source_Code/Backend/app/historical/services/duplicate_detection_service.py) |
| `SLAPredictionService` | ML inference + heuristic fallback | Predicts resolution days & SLA breach risk | Point-in-time features -> `SLAPredictionRecord` | `sla-model-1.0.0` (`xgboost` `joblib` bundle) | `IMPLEMENTED` | [`sla_prediction_service.py`](../../01_Source_Code/Backend/app/prediction/services/sla_prediction_service.py) |
| `RecurrencePredictionService` | Deterministic analytics | Chronic area/category recurrence & backlog spike detection | Historical + active workload -> `ProactiveRecommendationRecord` | `internal` | `IMPLEMENTED` | [`recurrence_prediction_service.py`](../../01_Source_Code/Backend/app/prediction/services/recurrence_prediction_service.py) |

---

## 10. LangGraph Orchestration

Implemented in [`01_Source_Code/Backend/app/ai/orchestration/graph.py`](../../01_Source_Code/Backend/app/ai/orchestration/graph.py) and [`nodes.py`](../../01_Source_Code/Backend/app/ai/orchestration/nodes.py):
- **State (`TriageGraphState`):** tracks `execution_id`, `trace_id`, `message`, `detected_language`, `extraction`, `classification`, `missing_fields`, `clarification`, `clarification_count`, `policy_decision`, `traces` (`AITraceSpan[]`), and `fallback_reason`.
- **Retry & Timeout:** `call_provider_bounded` enforces `asyncio.wait_for(..., timeout=ai_request_timeout_seconds)` and bounded retries (`ai_max_retries=2`), failing closed to structured fallback (`fallback_end` / `policy_failed_end`) without crashing intake.

```mermaid
flowchart TD
  Start([START]) --> detect[detect_language]
  detect --> extract[extract_grievance]
  extract -->|"extraction ok"| classify[classify_category]
  extract -->|"provider failed"| fallback([END: manual_intake])
  classify --> validate[validate_and_check_missing]
  validate -->|"missing fields & count < max"| clarify[clarification]
  validate -->|"complete"| policy[evaluate_policy]
  validate -->|"invalid/disabled"| fallback2([END: manual_intake])
  clarify --> EndClarify([END: needs_clarification])
  policy -->|"policy ok"| human[human_review_check]
  policy -->|"policy unavailable"| policyFail([END: 503 fail-closed])
  human --> EndDone([END: completed])
```

### Post-submission workflow

[`post_submission.py`](../../01_Source_Code/Backend/app/ai/orchestration/post_submission.py) runs from the `agent_jobs` table (migration `0016`). The job row is written in the same transaction as the complaint, so neither exists without the other. Until the job ends, officers do not see a new complaint in their list, for at most 15 minutes (`CHECK_WINDOW` in [`filing_progress.py`](../../01_Source_Code/Backend/app/services/filing_progress.py)). The administrator and the collector follow it on `/dashboard/filing`.

```mermaid
flowchart TD
  Save[(Complaint + job committed)] --> read[read_complaint - Agent 1, only without a score]
  read --> dup[detect_duplicates - Agent 4]
  dup --> sla[predict_sla - Agent 5]
  sla --> ev[find_evidence - Agent 3]
  ev --> gate{policy_gate - Agent 2}
  gate -->|permitted| plan[plan_action - Agent 6]
  gate -->|sensitive, uncertain, unclear duplicate, disabled| person[human_review]
  plan --> act[execute_action - tool registry]
  act -->|delivered| Done([END])
  act -->|rejected or failed| person
  person --> Done
```

- **Late reading:** the web form does not make the citizen wait for the model. The job reads the saved text once. Only when the model agrees with the category the citizen chose does its score count; otherwise, or when the model is down, a person decides. It never changes the category.
- **Resume:** each finished step is saved as a checkpoint. A restarted worker continues after the last one. The policy gate is always evaluated again.
- **Leases:** `FOR UPDATE SKIP LOCKED` and a 10-minute lease give each job one owner. Five attempts with growing waits, then a person gets the case.
- **Tools:** the model only proposes a tool name and text. [`tools.py`](../../01_Source_Code/Backend/app/ai/tools.py) checks the allowlist, arguments, policy, department and status in backend code. There is no SQL, HTTP or shell tool.
- **Grouping:** only strong text matches at the same place are linked automatically; weaker ones go to an officer, and sensitive complaints are never linked. Every complaint keeps its own ID and status. Embeddings cannot tell two similar problems in one locality apart, so an officer confirms before a linked complaint loses its own field visit.
- **Model:** the owner runs Gemini `gemini-3.5-flash-lite` through `AI_PROVIDER=openai_compatible`. Phone numbers and e-mails are removed first.
- **Waiting:** the local model answers one request at a time. Up to four more wait, and that wait has its own limit, so a second citizen's message does not time out.
- **Policy change:** when a new policy moves a complaint to another department, its open work orders move too. Frozen and finished ones stay.
- **Delivery:** webhooks are simulated (`mock://`) and labelled so. The citizen is told about an assignment only after the delivery succeeded.

---

## 11. Complaint Lifecycle and Data Flows

```mermaid
sequenceDiagram
  actor Citizen
  participant Channel as Web / Telegram / WhatsApp
  participant Intake as UnifiedChannelIntakeService
  participant AI as AITriageService (LangGraph)
  participant CS as ComplaintService
  participant Policy as DeterministicPolicyEngine
  participant DB as PostgreSQL
  participant SSE as RealtimeEventBroker

  Citizen->>Channel: Submit complaint (EN/HI/MR text or voice)
  Channel->>Intake: run_channel_ai_triage()
  Intake->>AI: Extract + classify + draft
  AI->>Policy: Preview policy decision
  AI-->>Citizen: Structured draft + confirmation prompt
  Citizen->>Channel: Explicit Confirm
  Channel->>CS: create_complaint(confirmed_by_submitter=True, idempotency_key)
  CS->>DB: BEGIN TX -> Insert complaint + USER audit
  CS->>Policy: evaluate() -> department + sensitivity + human_review
  CS->>DB: Update initial routing + auto-assign/work-order + SYSTEM audit
  CS->>DB: Insert realtime_events row
  DB-->>CS: COMMIT
  CS->>SSE: after_commit -> publish("complaint.created")
  CS->>Channel: Dispatch COMPLAINT_REGISTERED notification
  SSE-->>Citizen: Live UI / staff dashboard update (<=1.5s relay)
```

### Resolution & Dispute Workflow
```mermaid
stateDiagram-v2
  [*] --> awaiting_review : Complaint Registered
  awaiting_review --> under_review : Staff Triage / Assign
  under_review --> in_progress : Investigation / Work Order
  in_progress --> resolution_proposed : Staff propose_resolution()
  resolution_proposed --> resolved : Citizen confirm_resolution()
  resolution_proposed --> reopened : Citizen dispute_resolution()
  reopened --> under_review : Same ID preserved + dispute_count++
```

---

## 12. Telegram and Channel Integration

* **Shared Intake Core:** Both Telegram ([`01_Source_Code/Backend/app/channels/telegram/`](../../01_Source_Code/Backend/app/channels/telegram/)) and WhatsApp ([`01_Source_Code/Backend/app/channels/whatsapp/`](../../01_Source_Code/Backend/app/channels/whatsapp/)) delegate validation, AI triage, and confirmed registration to `UnifiedChannelIntakeService` ([`01_Source_Code/Backend/app/channels/intake_service.py`](../../01_Source_Code/Backend/app/channels/intake_service.py)) -> `ComplaintService`.
* **Telegram Bot ([`polling.py`](../../01_Source_Code/Backend/app/channels/telegram/polling.py), [`handlers.py`](../../01_Source_Code/Backend/app/channels/telegram/handlers.py), [`router.py`](../../01_Source_Code/Backend/app/channels/telegram/router.py)):**
  * Supports commands (`/start`, `/triage`, `/cancel`, `/help`, `/status`, `/language`), inline callback keyboards, EN/HI/MR prompts, draft editing, explicit confirmation, and deterministic idempotency keys (`tg-...`) so retries never duplicate complaints.
  * Conversation state persists in PostgreSQL `conversation_sessions` (`telegram_conversation_ttl_seconds=1800`) surviving bot restarts.
  * Runs via standalone long polling (`python -m app.channels.telegram.polling`) in dev; fail-closed webhook (`POST /api/v1/channels/telegram/webhook`) verifies `X-Telegram-Bot-Api-Secret-Token` and `telegram_webhook_max_bytes`.
* **WhatsApp (`whatsapp_provider="mock"` active):** Webhook `GET/POST /api/v1/channels/whatsapp/webhook` verifies Meta `hub.verify_token` and `X-Hub-Signature-256` HMAC when enabled.

* **Web chat ([`web_intake.py`](../../01_Source_Code/Backend/app/api/v1/web_intake.py)):** the draft and the complaint belong to the signed-in citizen, so nobody else can open them with the session ID, and the citizen can track, confirm and dispute. An expired sign-in is refused. Without a sign-in the API still accepts a chat, but that complaint has no owner who can track it; the web page always signs in.
* **AI summary:** stored in `complaints.ai_summary` (migration `0017`), redacted, shown to staff only and never used for a decision. Changing the description drops the old summary and score. Protected cases show no summary.
* **Work orders ([`work_order_service.py`](../../01_Source_Code/Backend/app/services/work_order_service.py)):** officers and Agent 6 use one service. It scopes the idempotency key to the complaint, refuses the same key with different content, applies the task plan rules ([`work_order_workflow.py`](../../01_Source_Code/Backend/app/services/work_order_workflow.py)) and reports the true delivery state.
* **Repeats in the web chat:** the submission key is made from the text, so sending the same complaint again returns the first number, while a new complaint in the same chat gets its own.

```mermaid
flowchart LR
  TGUser["Telegram Citizen"] -->|"Polling / Webhook"| TGAdapter["TelegramBotAdapter"]
  WAUser["WhatsApp Citizen"] -->|"Signed Webhook"| WAAdapter["WhatsAppWebhookRouter"]
  WebUser["Web Citizen"] -->|"POST /intake/web/chat"| WebAPI["web_intake.py"]
  WebUser -->|"Form: POST /complaints"| Core
  TGAdapter --> Shared["UnifiedChannelIntakeService"]
  WAAdapter --> Shared
  WebAPI --> Shared
  Shared --> Triage["AITriageService"]
  Shared --> Core["ComplaintService"]
  Core --> PG[(PostgreSQL)]
```

---

## 13. Policy, Authorization and Security

* **Deterministic Policy Gate ([`01_Source_Code/Backend/app/policy/engine.py`](../../01_Source_Code/Backend/app/policy/engine.py)):**
  * Reads `grievance_categories` + `category_department_mappings` + active `policy_versions` directly from PostgreSQL (uncached across requests so DB deactivation fails closed immediately with HTTP `503`).
  * `PolicyAction.AUTO_REJECT_COMPLAINT` is unconditionally blocked.
  * `is_sensitive=True` or `requires_identity_hiding=True` forces `requires_human_review=True`, `auto_resolution_allowed=False`, and masks citizen references.
  * Sensitive complaints cannot be auto-closed (`ComplaintWorkflowService` rejects automated closure with `422`/`403`).
* **Authentication & RBAC ([`01_Source_Code/Backend/app/services/authorization_service.py`](../../01_Source_Code/Backend/app/services/authorization_service.py)):**
  * HS256 JWT bearer auth (`auth_signing_secret`); citizen tracking supports OTP verification challenges (`citizen_verification_challenges`).
  * The prototype/dev shortcut (`auth_dev_login_enabled`) is strictly blocked outside `Environment.DEVELOPMENT` (`config.py` model validator fails closed).
  * Six hierarchical roles mapped cleanly to canonical roles (`student`/citizen, `officer`, `supervisor`, `authority_head`, `collector`, `admin`) with department and `administrative_unit_id` scoping.

---

## 14. RAG and Historical Case Retrieval

* **RAG ([`01_Source_Code/Backend/app/historical/services/retrieval_service.py`](../../01_Source_Code/Backend/app/historical/services/retrieval_service.py)):** Historical CSVs (`01_Source_Code/Database/datasets/official/mock_grievance_history.csv`, `800` rows; `1,600` rows in live DB) are embedded (`384`-d vectors) into `historical_case_embeddings` with an HNSW cosine index (`ix_historical_case_embeddings_hnsw`). Retrieval queries top-k (`5`), sanitizes text against prompt injection (`sanitize_untrusted_historical_text`), re-ranks with geography/category signals, and logs an `AI_SYSTEM` audit entry. The default stays `mock-grievance-embedding`. `local_e5` runs `multilingual-e5-small` (384-d, pinned revision) on the machine; `python -m app.historical.reindex` stages new vectors beside the old ones, switches in one transaction, and can restore the earlier model.

---

## 15. Predictive Intelligence

* **Predictive Intelligence ([`01_Source_Code/Backend/app/prediction/`](../../01_Source_Code/Backend/app/prediction/)):**
  * `train_sla_model.py` trains `xgboost` vs `median_heuristic_baseline`, `ridge_logistic_baseline`, and `hist_gradient_boosting` on chronological splits (`595/198/199`) and saves SHA-256 checksummed `model_bundle.joblib` + `manifest.json` (`sla-model-1.0.0`).
  * `SLAPredictionService` loads the verified bundle (a missing or corrupt bundle gives a prediction marked `unavailable`, never an invented number), computes breach probability & risk bands (`moderate >= 0.35`, `high >= 0.65`, `critical >= 0.85`), and tracks feature drift (`GET /api/v1/analytics/drift`).
  * `RecurrencePredictionService` detects chronic area/category recurrence and backlog spikes during background worker sweeps.

---

## 16. Background Workers and Realtime Events

### Background Worker ([`01_Source_Code/Backend/app/worker.py`](../../01_Source_Code/Backend/app/worker.py))
* Runs an infinite async loop every `75.0s` (default) recording liveness to `worker_heartbeats` (Docker healthcheck + `/api/v1/ops/status` flag stale > `120s`).
* Each sweep: (1) retries due failed notifications (`retry_due_notifications`), (2) refreshes SLA predictions & proactive recurrence/backlog recommendations (`refresh_proactive_recommendations`), and (3) flushes queued Langfuse spans (`flush_async`).
* Beside the sweep, `run_agent_jobs_until` polls the agent queue every 5 seconds.

### Cross-Process Realtime Synchronization
```mermaid
sequenceDiagram
  participant TG as Telegram Polling Process
  participant PG as PostgreSQL (realtime_events)
  participant API as FastAPI Uvicorn (:8000)
  participant UI as Next.js Browser (AuthProvider)

  TG->>PG: COMMIT complaint + INSERT realtime_events(event_id, seq)
  loop Every 1.5s while SSE clients > 0
    API->>PG: SELECT FROM realtime_events WHERE seq > cursor
  end
  PG-->>API: New event rows
  API-->>UI: SSE event (filtered by role, dept, actor_id)
  UI->>UI: seenEventIds dedup + increment eventSeq -> panels refetch
```

---

## 17. Audit and Observability

* **Audit Trail (`audit_logs`):** Distinguishes `ActorType.USER`, `ActorType.SYSTEM`, and `ActorType.AI_SYSTEM` (`72` `ai_system`, `94` `system`, `49` `user` rows verified in live DB).
* **Execution Telemetry (`ai_execution_traces`):** Correlates spans by `execution_id` (`139` live rows) for Observatory UI (`/api/v1/observability/topology`, `/executions`, `/executions/{id}`).
* **Public Redacted Trace:** `GET /api/v1/observability/public/complaints/{complaint_id}` (`IMPLEMENTED`, verified `200 OK`) exposes policy gate reason, `AI_SYSTEM` audits, and span timeline with `redacted_for_privacy=True` and masked identifiers.
* **Langfuse Integration ([`observability.py`](../../01_Source_Code/Backend/app/infrastructure/observability.py)):** `LangfuseCompatibleTracer` (`IMPLEMENTED BUT NOT ACTIVE`) pushes sanitized spans to `/api/public/ingestion` when `langfuse_enabled=True` + host/keys are set; currently disabled (`langfuse_enabled=False`, `observability_enabled=False`).

---

## 18. API Architecture (`145` OpenAPI Endpoints)

| Domain Group | Key Endpoints | Auth / Scope |
|---|---|---|
| **Health & Meta** | `GET /health`, `GET /health/ready`, `GET /api/v1/health`, `GET /api/v1/health/ready`, `GET /api/v1/meta` | Public |
| **Auth & Context** | `POST /api/v1/auth/firebase`, `/auth/staff/password`, `/auth/citizen/challenge`, `/auth/citizen/session`, `/auth/dev-login`, `/auth/prototype-context`, `GET /auth/context` | Public / JWT |
| **Intake & AI** | `POST /api/v1/ai/triage`, `/intake/web/chat`, `GET /intake/web/session/{id}`, `POST /intake/voice/transcribe` | Authenticated |
| **Complaints & Citizen** | `GET/POST /api/v1/complaints`, `GET /complaints/{id}`, `GET /citizen/complaints`, `GET /citizen/complaints/{id}`, `POST .../clarify`, `.../resolution/confirm`, `.../resolution/dispute`, `GET/POST .../feedback`, `GET .../escalations` (no staff names) | Citizen owner / Staff |
| **Staff Workflows** | `GET /api/v1/staff/complaints`, `GET /staff/complaints/{id}`, `GET /staff/dashboard/summary`, `POST /complaints/{id}/assign`, `/status`, `/notes`, `/escalate`, `/request-clarification`, `/propose-resolution` | Officer+ (dept-scoped) |
| **Hierarchy & Auto-Assign** | `GET /api/v1/hierarchy/units`, `/hierarchy/offices`, `/staff/officers/eligible`, `POST /staff/complaints/{id}/auto-assign` | Staff |
| **Work Orders & Webhooks** | `GET/POST /api/v1/staff/complaints/{id}/work-orders`, `PATCH /staff/work-orders/{task_id}`, `POST .../ai-resolution-draft`, `GET .../priority`, `GET /staff/webhooks/deliveries`, `POST .../retry`, `POST /webhooks/mock-sink` | Staff / Local sink |
| **Community & Citizen App** | `GET /community/area-feed`, `PUT /community/posts/{id}/vote`, `GET /community/feed`, `POST /community/incidents/{id}/interactions`, `GET .../timeline`, `GET /community/my-follows` | Citizen / Moderator |
| **Master Data & Policy** | `GET /api/v1/categories`, `/{code}`, `GET /departments`, `/{code}`, `POST /admin/master-data/import`, `/validate`, `GET/POST /policy/versions`, `POST /policy/evaluate`, `GET /policy/decisions/{id}` | Citizen read / Admin write |
| **RAG, Duplicates & Incidents** | `POST /api/v1/complaints/{id}/duplicate-check`, `GET /complaints/{id}/related`, `GET/POST /incidents`, `/{id}/complaints`, `/{id}/risk`, `POST /historical/search`, `/compare`, `GET /historical/cases`, `POST /admin/historical/*`, `/admin/embeddings/*` | Staff / Admin |
| **Analytics & Predictions** | `GET /api/v1/analytics/sla`, `/departments`, `/trends`, `/drift`, `/fair-workload`, `GET /complaints/{id}/prediction`, `GET/POST /recommendations*` | Staff / Supervisor+ |
| **Channels, Realtime, Ops & Observability** | `POST /api/v1/channels/telegram/webhook`, `GET/POST /channels/whatsapp/webhook`, `GET /notifications*`, `PUT /notifications/preferences`, `POST /realtime/ticket`, `GET /events/stream`, `GET /ops/status`, `GET /observability/*`, `GET /public/nearby-issues` | Signed webhook / RBAC / Public redacted |

---

## 19. Deployment and Infrastructure

```mermaid
flowchart TB
  subgraph Local/Docker Host
    FE["frontend (Next.js :3000)"]
    BE["backend (Uvicorn FastAPI :8000)"]
    WK["worker (python -m app.worker)"]
    TG["telegram polling (app.channels.telegram.polling)"]
  end
  DB[("PostgreSQL 16 + pgvector\n(Docker pgvector:pg16 or Remote Supabase Pooler :5432)")]
  TGAPI["api.telegram.org"]

  FE -->|"HTTP/SSE :8000"| BE
  BE -->|"Asyncpg Pool (5+5)"| DB
  WK -->|"Asyncpg Pool (5+5)"| DB
  TG -->|"Asyncpg Pool"| DB
  TG <-->|"HTTPS Long Polling"| TGAPI
```

* **Docker Compose ([`docker-compose.yml`](../../01_Source_Code/docker-compose.yml)):** Defines `postgres` (`pgvector/pgvector:pg16`), `backend` (runs `alembic upgrade head && uvicorn ...`), `worker` (`python -m app.worker` with 120s `worker_heartbeats` healthcheck), and `frontend` (`npm run start`). Note: Docker Compose runs backend/worker without a separate `telegram-polling` container (Telegram uses webhook or standalone `python -m app.channels.telegram.polling`).
* **Active Local Setup:** Next.js `:3000`, Uvicorn `:8000`, Telegram polling, and Worker run as 4 local processes connected to remote Supabase PostgreSQL (`aws-0-ap-northeast-1.pooler.supabase.com:5432`).

---

## 20. OpenCode Development Agent Architecture

Defined in [`AGENTS.md`](../../.claude/AGENTS.md), [`.opencode/agent/`](../../.opencode/agent/), [`setup-hackfusion.ps1`](../../01_Source_Code/Other_Files/setup-hackfusion.ps1), and [`OPENCODE_SETUP_README.md`](OPENCODE_SETUP_README.md). These are **development-time engineering governance roles**, completely separate from runtime application execution.

| OpenCode Agent | Edit Scope | Denied Paths / Tools | Role |
|---|---|---|---|
| **Antigravity** *(Coordinator)* | Architecture & cross-boundary coordination | N/A (Lead coordinator) | Approves contracts, migrations, shared services |
| `backend-engineer` | `01_Source_Code/Backend/app/**`, `01_Source_Code/Backend/tests/**` | Denies `01_Source_Code/Backend/app/policy/**`, `01_Source_Code/Backend/alembic/versions/**`, `*.env*`; `bash: ask`, `task: deny` | FastAPI, services, AI, channels |
| `frontend-engineer` | `01_Source_Code/Frontend/src/**`, `01_Source_Code/Frontend/tests/**` | Denies `*.env*`; `bash: ask`, `task: deny` | Next.js App Router UI & tests |
| `database-engineer` | `01_Source_Code/Backend/app/database/**`, `models/**`, new migrations | Denies `0001`–`0009`, `*.env*`; `bash: ask`, `task: deny` | Schema, indexes, additive Alembic |
| `qa-engineer` | `01_Source_Code/Backend/tests/**`, `01_Source_Code/Frontend/tests/**` | Denies `*.env*`; `bash: ask`, `task: deny` | Regression & E2E verification |
| `infrastructure-engineer` | `docker-compose.yml`, `.env.example`, `01_Source_Code/Other_Files/scripts/**` | Denies `*.env*`; `bash: ask`, `task: deny` | Compose, templates, scripts |
| `security-reviewer` | **None** (`edit: deny`, `write: deny`) | Denies `bash`, `task`, `lsp`, `*.env*` reads | Read-only security audits |

```mermaid
flowchart LR
  subgraph Dev["Development Time (OpenCode CLI)"]
    Coord["Antigravity Coordinator"] --> BE["backend-engineer"]
    Coord --> FE["frontend-engineer"]
    Coord --> DB["database-engineer"]
    Coord --> QA["qa-engineer"]
    Coord --> INF["infrastructure-engineer"]
    Coord --> SEC["security-reviewer (Read-Only)"]
  end
  subgraph Runtime["Live Application Runtime"]
    App["FastAPI + LangGraph + DeterministicPolicyEngine + Worker"]
  end
  Dev -.->|"Authors & tests code only"| Runtime
```

---

## 21. External Integrations and Provider Configuration

| Integration | Active Setting | Available Modes | Notes |
|---|---|---|---|
| PostgreSQL + `pgvector` | `postgres` (Supabase pooler) | `postgres`, `memory` | Live DB (`49` tables, `1,600` historical cases) |
| AI LLM Triage | `mock` | `mock`, `disabled`, `openai_compatible` | `OpenAICompatibleAIProvider` (Gemini, `SIX_AGENT_CONTRACTS`) (`IMPLEMENTED BUT NOT ACTIVE`) |
| Embeddings | `mock` | `mock`, `disabled`, `openai_compatible`, `local_e5`, `local_disk` | `LocalE5EmbeddingProvider` and `OpenAICompatibleEmbeddingProvider` (`IMPLEMENTED BUT NOT ACTIVE`) |
| Speech-to-Text | `mock` | `mock`, `openai`, `local_whisper`, `disabled` | Local faster-whisper `small` and `OpenAIWhisperSTTProvider` (`IMPLEMENTED BUT NOT ACTIVE`); Marathi and Hindi speech not yet verified |
| Telegram Bot | Token configured | Long polling + signed webhook | **Active** live bot polling |
| WhatsApp Cloud API | `mock` | `mock`, `disabled`, `cloud_api` | Meta HMAC webhook & client implemented (`MOCK` active) |
| Langfuse Observability | `langfuse_enabled=False` | Local spans + `/api/public/ingestion` | `LangfuseCompatibleTracer` (`IMPLEMENTED BUT NOT ACTIVE`) |
| Department Webhooks | Simulated (`mock://`) | Simulated only; any other address fails with `live_dispatch_not_configured` | Placeholder webhook IDs in `department_directory.csv` are never contacted |

---

## 22. Architectural Gaps and Technical Debt

1. **Mock Providers Active by Default (`High`):** `ai_provider`, `embedding_provider`, `stt_provider`, and `whatsapp_provider` all default to `mock`, and `langfuse_enabled` defaults to `false`. Unseen metaphorical/inflected Marathi complaints fail keyword extraction (`cat=None`).
2. **Unused Placeholder Package (`Low`):** [`01_Source_Code/Backend/app/agents/__init__.py`](../../01_Source_Code/Backend/app/agents/__init__.py) exists as an empty directory while live agents reside in `01_Source_Code/Backend/app/ai/`.
3. **Remote WAN DB Latency (`Medium`):** Current `.env` targets Tokyo Supabase (`aws-0-ap-northeast-1`), adding ~`400–650 ms` WAN RTT per SQL statement on multi-query routes.
4. **Latest Migrations Required (`High`):** complaints can no longer be saved on a database without the tables up to `0026_citizen_incident_proofs`. Run `alembic upgrade head` before starting this version.
5. **Backlog Feature Always Zero (`Medium`):** SLA `active_backlog` maps categories through `SYNTHETIC_CATEGORY_DEPARTMENT`, which does not contain the official codes. Left unchanged because a fix changes predictions.
6. **Master-Data CSV Format Mismatch (`Low`):** Raw `01_Source_Code/Database/datasets/official/*.csv` files require `app/master_data/official_dataset.py` conversion (`01_Source_Code/Other_Files/scripts/load_official_data.py`) before passing `POST /api/v1/admin/master-data/import`.
7. **Docker Compose Missing Telegram Polling Service (`Low`):** `docker-compose.yml` runs `postgres`, `backend`, `worker`, and `frontend`, but omits a `telegram` polling container (relying on webhook mode or manual process).
8. **No Production Sign-In for First-Time Web Citizens (`High`):** one-time codes go only to Telegram and WhatsApp, for an existing complaint. A citizen who starts on the website can sign in only through the developer shortcut. The phone and password accounts are used by the mobile app only.

---

## 23. Important Environment Variables *(Names Only — Never Values)*

* **Core & Server:** `APP_NAME`, `APP_VERSION`, `ENVIRONMENT` (`APP_ENV`), `DEBUG`, `API_V1_PREFIX`, `HOST`, `PORT`, `LOG_LEVEL`, `LOG_FORMAT`, `CORS_ALLOWED_ORIGINS`
* **Database:** `PERSISTENCE_BACKEND`, `DATABASE_URL`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_CONNECT_TIMEOUT`, `DATABASE_SSL_MODE`
* **Auth & Hardening:** `AUTH_SIGNING_SECRET`, `AUTH_TOKEN_TTL_SECONDS`, `AUTH_ISSUER`, `FIREBASE_SERVICE_ACCOUNT`, `SYSTEM_ADMIN_USERNAME`, `AUTH_DEV_LOGIN_ENABLED`, `TRUST_PROXY_HEADERS`, `TRUSTED_PROXY_IPS`, `CITIZEN_CHALLENGE_TTL_SECONDS`, `CITIZEN_CHALLENGE_MAX_ATTEMPTS`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REQUESTS_PER_MINUTE`, `RATE_LIMIT_AUTH_REQUESTS_PER_MINUTE`
* **AI, Embeddings, STT & Sentiment:** `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY`, `AI_BASE_URL`, `AI_REQUEST_TIMEOUT_SECONDS`, `AI_MAX_RETRIES`, `AI_MAX_CLARIFICATIONS`, `AI_MAX_CONCURRENCY`, `AI_MAX_QUEUE`, `AI_MAX_OUTPUT_TOKENS`, `AI_TRIAGE_ENABLED`, `AGENT_ACTIONS_ENABLED`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_REQUEST_TIMEOUT_SECONDS`, `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `STT_PROVIDER`, `STT_LOCAL_MODEL`, `STT_API_KEY`, `STT_BASE_URL`, `STT_MODEL`, `STT_MAX_FILE_BYTES`, `STT_MAX_DURATION_SECONDS`, `SENTIMENT_ENABLED`, `SENTIMENT_PROVIDER`
* **Policy, RAG & Duplicates:** `POLICY_CONFIDENCE_THRESHOLD`, `POLICY_DEFAULT_HUMAN_REVIEW`, `POLICY_VERSION`, `MASTER_DATA_IMPORT_MAX_ROWS`, `MASTER_DATA_IMPORT_MAX_FILE_SIZE`, `MASTER_DATA_SOURCE_VERSION`, `HISTORICAL_RAG_ENABLED`, `HISTORICAL_RAG_TOP_K`, `HISTORICAL_RAG_MIN_SIMILARITY`, `DUPLICATE_DETECTION_ENABLED`, `DUPLICATE_LIKELY_THRESHOLD`, `DUPLICATE_RELATED_THRESHOLD`, `DUPLICATE_AUTO_GROUP_MIN_SEMANTIC`, `DUPLICATE_TEMPORAL_WINDOW_HOURS`, `DUPLICATE_WEIGHT_SEMANTIC`, `DUPLICATE_WEIGHT_GEOGRAPHIC`, `DUPLICATE_WEIGHT_TEMPORAL`, `DUPLICATE_WEIGHT_CATEGORY`, `HISTORICAL_IMPORT_MAX_ROWS`, `HISTORICAL_IMPORT_MAX_FILE_SIZE`
* **Predictive ML:** `PREDICTION_ENABLED`, `SLA_RISK_MODERATE_THRESHOLD`, `SLA_RISK_HIGH_THRESHOLD`, `SLA_RISK_CRITICAL_THRESHOLD`, `PREDICTION_MIN_HISTORICAL_SAMPLES`, `PREDICTION_MIN_DEPARTMENT_SAMPLES`, `PREDICTION_TREND_WINDOW_DAYS`, `PREDICTION_APPROACHING_SLA_HOURS`, `PREDICTION_DEPARTMENT_BACKLOG_ALERT_COUNT`, `PREDICTION_INCIDENT_SPIKE_THRESHOLD`, `PREDICTION_DEFAULT_SLA_DAYS`, `PREDICTION_MODEL_ARTIFACTS_DIR`, `PREDICTION_ACTIVE_MODEL_VERSION`, `PREDICTION_PINNED_MODEL_CHECKSUM`
* **Channels, Notifications & Observability:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_CONVERSATION_TTL_SECONDS`, `TELEGRAM_WEBHOOK_MAX_BYTES`, `WHATSAPP_ENABLED`, `WHATSAPP_PROVIDER`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_API_VERSION`, `WHATSAPP_API_BASE_URL`, `WHATSAPP_REQUEST_TIMEOUT_SECONDS`, `WHATSAPP_MAX_RETRIES`, `WHATSAPP_CONVERSATION_TTL_SECONDS`, `WHATSAPP_WEBHOOK_SIGNATURE_REQUIRED`, `WHATSAPP_WEBHOOK_MAX_AGE_SECONDS`, `NOTIFICATIONS_ENABLED`, `NOTIFICATION_MAX_RETRIES`, `OBSERVABILITY_ENABLED`, `LANGFUSE_ENABLED`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`
* **Frontend:** `NEXT_PUBLIC_API_BASE_URL`

---

## 24. Developer Guide: How to Trace a Complaint Through the Codebase

1. **Entry (`Web` or `Telegram`):**
   * Web chat calls `POST /api/v1/intake/web/chat` ([`web_intake.py`](../../01_Source_Code/Backend/app/api/v1/web_intake.py)), or form calls `POST /api/v1/ai/triage` ([`ai.py`](../../01_Source_Code/Backend/app/api/v1/ai.py)) then `POST /api/v1/complaints` ([`complaints.py`](../../01_Source_Code/Backend/app/api/v1/complaints.py)).
   * Telegram arrives at [`polling.py`](../../01_Source_Code/Backend/app/channels/telegram/polling.py) / [`router.py`](../../01_Source_Code/Backend/app/channels/telegram/router.py) -> [`handlers.py`](../../01_Source_Code/Backend/app/channels/telegram/handlers.py) -> [`intake_service.py`](../../01_Source_Code/Backend/app/channels/intake_service.py).
2. **AI Triage:** [`ai_triage_service.py`](../../01_Source_Code/Backend/app/ai/services/ai_triage_service.py) compiles and invokes [`graph.py`](../../01_Source_Code/Backend/app/ai/orchestration/graph.py) (`TriageWorkflowNodes` in [`nodes.py`](../../01_Source_Code/Backend/app/ai/orchestration/nodes.py)).
3. **Persistence & Policy:** `ComplaintService.create_complaint` ([`complaint_service.py`](../../01_Source_Code/Backend/app/services/complaint_service.py)) writes to `complaints`, runs `PolicyService.evaluate` -> `DeterministicPolicyEngine.evaluate` ([`engine.py`](../../01_Source_Code/Backend/app/policy/engine.py)), resolves office/routing, writes `audit_logs` + `ai_execution_traces` + `realtime_events`, and dispatches notifications via `UnifiedNotificationService`.
4. **Live UI Sync:** `RealtimeEventBroker` ([`broker.py`](../../01_Source_Code/Backend/app/realtime/broker.py)) relays `realtime_events` over `/api/v1/events/stream` ([`realtime.py`](../../01_Source_Code/Backend/app/api/v1/realtime.py)) to [`auth.tsx`](../../01_Source_Code/Frontend/src/lib/auth.tsx), updating [`dashboard/page.tsx`](../../01_Source_Code/Frontend/src/app/dashboard/page.tsx).
5. **Staff Inspection & Lifecycle:** Staff detail (`GET /api/v1/staff/complaints/{id}` in [`workflows.py`](../../01_Source_Code/Backend/app/api/v1/workflows.py)) loads RAG evidence ([`retrieval_service.py`](../../01_Source_Code/Backend/app/historical/services/retrieval_service.py)), SLA prediction ([`sla_prediction_service.py`](../../01_Source_Code/Backend/app/prediction/services/sla_prediction_service.py)), and transitions via `ComplaintWorkflowService` ([`complaint_workflow_service.py`](../../01_Source_Code/Backend/app/services/complaint_workflow_service.py)).

---

## 25. Glossary

* **`DeterministicPolicyEngine`:** Non-AI rule evaluator enforcing `grievance_category_master` safety, sensitivity, identity-hiding, and routing rules.
* **`AI_SYSTEM`:** Reserved `ActorType` in `audit_logs` distinguishing AI-initiated actions from `USER` and `SYSTEM` actions.
* **`realtime_events`:** PostgreSQL append-only event table enabling cross-process SSE delivery from Telegram/worker processes to FastAPI clients.
* **`sla-model-1.0.0`:** Trained `xgboost` artifact bundle (`model_bundle.joblib`) predicting SLA resolution duration and breach probability.
* **OpenCode Subagents:** Development-time engineering personas in `.opencode/agent/` governing code edits; never invoked at runtime.
