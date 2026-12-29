# Progress

This file records the earlier rebuild milestones. The active extension checkpoint is in [HANDOFF.md](docs/implementation/HANDOFF.md), with verification in [STATUS.md](docs/implementation/STATUS.md) and remaining work in [TASKS.md](docs/implementation/TASKS.md).

Updated: 2026-12-29

## Objective

Complete the TakrarSetu rebuild (`PLAN (1).md`) and the new feature extensions (`HackFusion_New_Features_Plan.md`) for Nanded district.

## Completed

- **Phase 0 & 1 (Audit, Geography, Offices & Dataset)**:
  - Audited repository and documented [new_features_phase0_audit.md](docs/audit/new_features_phase0_audit.md).
  - Reconciled Alembic migrations `0010`–`0012` and added `0013_admin_hierarchy_offices.py` and `0014_complaint_feedback.py` (`alembic current`: `0014_complaint_feedback (head)`).
  - Loaded official Nanded dataset: 20 departments, 30 categories, 30 mappings, and 800 historical cases with embeddings.
  - Ported `models/hierarchy.py`, `interfaces/hierarchy.py`, `infrastructure/hierarchy_repository.py`, `infrastructure/postgres_hierarchy_repository.py`, and `scripts/seed_nanded_hierarchy.py`.
- **Phase 2 (Jurisdiction Routing, Web Chat & Voice Intake)**:
  - Ported `services/routing_service.py` and `api/v1/hierarchy.py` and wired `administrative_unit_id` / `assigned_office_id` into `ComplaintService`.
  - Added `backend/app/ai/stt.py`, `POST /api/v1/intake/voice/transcribe`, `POST /api/v1/intake/web/chat`, `GET /api/v1/intake/web/session/{session_id}`, and Telegram voice transcription.
  - Built Guided Chat & Voice upload UI in `frontend/src/app/track/new/page.tsx`.
- **Phase 3 (Officer Eligibility & Deterministic Assignment)**:
  - Added `GET /api/v1/staff/officers/eligible` and `POST /api/v1/staff/complaints/{complaint_id}/auto-assign` in `backend/app/api/v1/new_features.py` with persisted workload filtering, capacity checks, assignment history, and unassigned supervisor alert fallback.
  - Added Deterministic Auto-Assign button on `frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`.
- **Phase 4 & 5 (Six Personas, Scope Enforcement & Workspaces)**:
  - Ported `services/authorization_service.py` and `require_canonical_roles`.
  - Added `POST /api/v1/auth/prototype-context` (dev-only) and `DEMO MODE — NOT PRODUCTION AUTHENTICATION` banner + prototype switcher in `AppShell.tsx`.
- **Phase 6 (Sentiment, Priority & Fair Workload Analytics)**:
  - Added `backend/app/ai/sentiment.py` (`SentimentAnalyzer`, `compute_priority_breakdown`) and `GET /api/v1/complaints/{id}/priority`.
  - Added `GET /api/v1/analytics/fair-workload` with persisted counts, sample sizes, and methodology disclosures.
- **Phase 7 & 8 (Work Orders, Mock Webhooks, AI Resolution Draft, Feedback, Public Trace & Nearby Issues)**:
  - Added `backend/app/api/v1/work_orders_webhooks.py` (`work-orders`, `webhooks/mock-sink`, `webhooks/deliveries`, `ai-resolution-draft`).
  - Added `POST/GET /api/v1/citizen/complaints/{id}/feedback` and citizen rating UI on `frontend/src/app/track/[complaintId]/page.tsx`.
  - Added `GET /api/v1/observability/public/complaints/{id}` and `/track/[complaintId]/trace/page.tsx`.
  - Added `GET /api/v1/public/nearby-issues` (min threshold >= 3, sensitive excluded, no coordinates/PII) and `/track/explore/page.tsx`.

## Verified

- Backend: `ruff` clean, `mypy` clean (`191` source files), `pytest -q` (`325 passed`).
- Frontend: `eslint --max-warnings=0`, `tsc --noEmit`, `12` unit tests, and `next build` (`15` routes) passed.

## HackFusion 4.0 extensions

- Security foundation verified on 30 December 2026. Public trace uses explicit
  public fields. Nearby aggregates require verified channel identity, confirmed
  administrative geography and a non-protected policy record. Case policy
  lookup checks stored facts. Work-order creation binds retry keys to complaint
  and request data. The resolution helper returns a deterministic checklist.
- Phase 1 checks passed. Ruff, mypy, 327 backend tests with PostgreSQL integration,
  frontend lint and typecheck, 13 frontend tests and the production build.
