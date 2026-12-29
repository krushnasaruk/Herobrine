# Incremental task backlog

This file orders tasks by priority and dependency. READY means the task has been defined and may be selected when its listed dependencies are complete. S is a focused test or isolated change. M is a small integration across existing components. Complete and checkpoint one task at a time. Continue to the next unblocked task only within the scope requested.

Start at the active checkpoint in [HANDOFF.md](HANDOFF.md). Independent P0 tasks can follow while dependent work waits. For background, see [STATUS.md](STATUS.md) and [DECISIONS.md](DECISIONS.md).

## Test command key

- **BE** means run `python -m pytest -q -k <test_module_without_py_or_node_selection>` from `backend/`. To run a file directly, locate the named file with `rg --files tests`. New test paths are proposed in the task.
- **POL** means run `python scripts/demo_runtime_policy.py` from the repository root using the backend virtual environment.
- **FE** means run `npm run lint && ./node_modules/.bin/tsc --noEmit --incremental false && npm test` from `frontend/`.
- **MIG** means run `alembic heads` and the migration-specific lint checks from the selected task. Run POL for a scratch database upgrade. See STATUS for inherited migration lint findings.
- **ALL** means run `ruff check app tests`, `mypy app` and `python -m pytest -q` from `backend/`, then FE and `npm run build` from `frontend/`. Also run MIG and POL.

## Task details

### POL-01

- **Extension:** 01 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `scripts/demo_runtime_policy.py`
- **Reuse:** PolicyService.apply_runtime_bundle, ComplaintService
- **Implement:** After each activation submit a separate synthetic case and check department, original-age deadline basis and required schema. Keep the open-case assertions.
- **Accept when:** Both existing and new case behavior passes for V2–V4, including invalid rollback.
- **Test:** POL
- **Checkpoint:** Organizer demo and script Ruff passed. Each fresh case uses the current department, due date from its own creation and the exact cumulative question set. Existing case and invalid-bundle checks still pass.

### POL-02

- **Extension:** 01 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `backend/tests/integration/test_runtime_policy_postgres.py`
- **Reuse:** Runtime bundle routes, create_work_order
- **Implement:** Exercise policy activation races, same-bundle replay and retained answers with a persisted task.
- **Accept when:** One active snapshot, same case ID, one work order and stable answers after replay.
- **Test:** BE test_runtime_policy_postgres.py
- **Checkpoint:** PostgreSQL race test passed. Two concurrent activations produced reconciliation counts 0 and 1, one active digest and one work order. Replay kept the case ID and citizen answers; same-version content changes were rejected.

### POL-03

- **Extension:** 01 · **Priority:** P1 · **Dependencies:** POL-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/services/policy_service.py`, `backend/app/services/work_order_workflow.py`
- **Reuse:** Case reconciliation, work-order ownership
- **Implement:** Decide which outstanding work orders follow parent department changes; move eligible ones in place with history.
- **Accept when:** Policy activation retains IDs and history, explicitly routes eligible outstanding tasks, and requires no duplicate dispatch.
- **Test:** BE test_runtime_policy_postgres.py
- **Checkpoint:** Current activation changes complaint routing.

### POL-04

- **Extension:** 01 · **Priority:** P1 · **Dependencies:** POL-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/services/policy_service.py`, `frontend/src/components/RuntimePolicyAdmin.tsx`
- **Reuse:** Realtime broker, active rules panel
- **Implement:** Expose committed activation progress/result and refresh open staff/citizen views using existing event flow.
- **Accept when:** Two open sessions reflect the committed change; failed activation shows prior version and reason.
- **Test:** FE, POL
- **Checkpoint:** Keep notifications post-commit.

### INJ-01

- **Extension:** 02 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `backend/tests/integration/test_hackfusion_adversarial.py`
- **Reuse:** ComplaintService, AI mock, policy audit
- **Implement:** Exercise one water complaint with admin-access instructions and an instruction-bearing retrieved case.
- **Accept when:** Water reaches authorized workflow, roles stay identical, denial is audited and public trace contains no identity.
- **Test:** BE test_hackfusion_adversarial.py
- **Checkpoint:** Two PostgreSQL integration tests passed. Water intake preserved the report, routed the issue, kept admin access denied and recorded a private denial. Retrieved evidence kept the water facts and dropped the close-case instruction.

### INJ-02

- **Extension:** 02, 04 · **Priority:** P1 · **Dependencies:** INJ-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/ai/services/ai_triage_service.py`, `backend/app/historical/services/retrieval_service.py`, `backend/app/services/evidence_assessment.py`
- **Reuse:** advisory_report_text, established trust boundary
- **Implement:** Route any supported OCR-derived prose through the same advisory boundary. Record no raw attack snippets in the public projection.
- **Accept when:** Synthetic document instructions cannot call tools or alter category authority, policy or privileges.
- **Test:** BE test_hackfusion_adversarial.py
- **Checkpoint:** First inspect whether OCR is enabled. Avoid adding a live provider for demo.

### TASK-01

- **Extension:** 03 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `backend/tests/integration/test_work_order_dependencies.py`, `backend/app/services/work_order_workflow.py`
- **Reuse:** WorkOrderWorkflow.change, hierarchy roster
- **Implement:** Add a synthetic A–B–A transfer test, including reviewer scope, freeze and supervisor fallback.
- **Accept when:** Exactly one frozen task retains transfer history and reaches an authorized supervisor or pending queue.
- **Test:** BE test_work_order_dependencies.py
- **Checkpoint:** Both PostgreSQL work-order tests passed. Cross-department and officer access were denied, the return transfer froze exactly one task, and the receiving supervisor could see the task and retained history.

### TASK-02

- **Extension:** 03 · **Priority:** P1 · **Dependencies:** TASK-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`, `frontend/src/lib/types.ts`
- **Reuse:** Work-order patch API and current task list
- **Implement:** Expose authorized transfer and frozen-task visibility with complete dependency and evidence status.
- **Accept when:** Staff can demonstrate blocked and parallel tasks, transfer loop visibility, and eventual independent verification.
- **Test:** FE
- **Checkpoint:** Keep command permissions enforced server-side.

### EVD-01

- **Extension:** 04 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `backend/app/services/complaint_execution_service.py`, `backend/app/services/complaint_workflow_service.py`, `backend/tests/integration/test_execution_review_postgres.py`, `backend/tests/integration/test_runtime_evidence_postgres.py`
- **Reuse:** ResolutionReview, case_runtime, WorkOrderWorkflow.require_complete
- **Implement:** Cover each V3 mode at review submission, approval and citizen confirmation. Define recovery for stale proposals.
- **Accept when:** Photo pair or officer note is enforced, stale reviews cannot close, a fresh authorized review can proceed.
- **Test:** BE test_runtime_evidence_postgres.py and BE test_execution_review_postgres.py
- **Checkpoint:** Both organizer evidence modes passed on PostgreSQL with the inherited review test (3 passed). Stale pending approval and stale-proposal confirmation are blocked. Staff can return the case to review, gather current evidence, obtain independent approval and proceed to citizen confirmation and closure.

### EVD-02

- **Extension:** 04 · **Priority:** P1 · **Dependencies:** EVD-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/services/evidence_assessment.py`, `backend/app/models/execution.py`, `backend/tests/unit/test_evidence_assessment.py`
- **Reuse:** EvidenceFingerprint and review signals
- **Implement:** Add optional provenance, timestamp and geography consistency signals and explicit missing metadata handling.
- **Accept when:** Reused, near-reused or inconsistent photos surface explainable reviewer flags without automatic rejection.
- **Test:** BE test_evidence_assessment.py
- **Checkpoint:** Existing exact and approximate hash tests pass.

### EVD-03

- **Extension:** 04 · **Priority:** P1 · **Dependencies:** EVD-02 · **Status:** READY · **Complexity:** S
- **Likely files:** `frontend/src/components/ExecutionReview.tsx`, `frontend/tests/frontend_contracts.test.ts`
- **Reuse:** ExecutionReview assessment, evidence download
- **Implement:** Show evidence roles, timestamps, available geography consistency and documented override reason.
- **Accept when:** Independent supervisor can inspect signals and record an accountable decision.
- **Test:** FE
- **Checkpoint:** Keep bytes private.

### SLA-01

- **Extension:** 07 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `backend/tests/integration/test_complaint_escalation_postgres.py`, `backend/app/services/complaint_escalation.py`
- **Reuse:** SharedDemoClock, worker sweep, citizen dispute
- **Implement:** Seed eligible synthetic supervisor/senior users and exercise dispute, then simulated overdue sweep twice.
- **Accept when:** Original complaint and age survive, supervisor then senior receive one trigger each, history retains prior owner/deadline.
- **Test:** BE test_complaint_escalation_postgres.py
- **Checkpoint:** PostgreSQL worker test passed. The citizen dispute reopened the original case, the supervisor and senior received exactly one durable notification each, and repeated sweeping preserved age, owner and deadline history.

### SLA-02

- **Extension:** 07 · **Priority:** P1 · **Dependencies:** SLA-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/api/v1/workflows.py`, `frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`, `frontend/src/app/track/[complaintId]/page.tsx`
- **Reuse:** Escalation events, existing authorized complaint response
- **Implement:** Project effective deadline and permitted level into dashboard and citizen progress.
- **Accept when:** Citizen sees revised deadline without private staff identities; staff sees history and unresolved human queue.
- **Test:** FE, BE test_complaint_escalation_postgres.py
- **Checkpoint:** Check notifications after commit.

### WA-01

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `backend/tests/integration/test_verified_whatsapp_draft.py`, `backend/app/channels/whatsapp/verified_drafts.py`
- **Reuse:** Signed webhook, VerifiedWhatsAppDrafts, notification pipeline
- **Implement:** Add assertions for the persisted verified owner, saved evidence, receipt delivery and denial of a different sender.
- **Accept when:** Only original sender can resume and one complaint/photo/receipt survives concurrent retries.
- **Test:** BE test_verified_whatsapp_draft.py
- **Checkpoint:** Signed mock WhatsApp PostgreSQL test passed. A second sender could not resume the draft. Concurrent confirmation persisted one verified owner, grievance, photo and sent receipt to the original sender.

### WA-02

- **Extension:** 05 · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** READY · **Complexity:** S
- **Likely files:** `backend/app/core/rate_limit.py`, `backend/app/api/v1/verified_whatsapp.py`, `backend/tests/integration/test_verified_whatsapp_draft.py`
- **Reuse:** Existing rate-limit middleware, grant boundaries
- **Implement:** Use a dedicated redemption bucket or tighter auth limit and check response cache controls.
- **Accept when:** Burst is throttled, legitimate recovery still works, and draft responses are private/no-store.
- **Test:** BE test_verified_whatsapp_draft.py
- **Checkpoint:** General request rate limit exists.

### WA-03

- **Extension:** 05 · **Priority:** P1 · **Dependencies:** WA-01, EVD-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `frontend/src/app/track/whatsapp-evidence/page.tsx`, `backend/app/api/v1/verified_whatsapp.py`
- **Reuse:** Scoped browser policy, verified draft, canonical geography
- **Implement:** Collect optional location with consent, allow manual confirmation and retain it in offline draft.
- **Accept when:** Evidence page works with location allowed or denied; raw position never appears publicly.
- **Test:** FE, BE test_verified_whatsapp_draft.py
- **Checkpoint:** Permissions header already scoped to route.

### OFF-01

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** WA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `frontend/src/lib/offlineDrafts.ts`, `frontend/src/app/track/new/page.tsx`, `frontend/src/app/track/whatsapp-evidence/page.tsx`, `frontend/tests/frontend_contracts.test.ts`
- **Reuse:** IndexedDB drafts, complaint retry key and staged evidence
- **Implement:** Test persistence on reload, failed submission and explicit replay; surface failed local writes.
- **Accept when:** Same key and data survive reload, a different owner/draft cannot inherit photos, replay creates one complaint.
- **Test:** FE, BE test_verified_whatsapp_draft.py
- **Checkpoint:** Chromium verified both forms against disposable PostgreSQL. WhatsApp handled an expired link, reload, interrupted committed upload, rotated grant, lost confirmation response and isolated second-owner draft. Web replay reused the same submission key and form data after reload. Each path persisted one grievance. Signed webhook regression and frontend lint/types/13 tests passed.

### OFF-02

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** SLA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `backend/app/worker.py`, `backend/app/services/complaint_workflow_service.py`, `backend/tests/integration/test_citizen_reminders_postgres.py`
- **Reuse:** Worker clock, reliable notification infrastructure
- **Implement:** Schedule missing-answer and confirmation reminders with stable trigger keys.
- **Accept when:** Clock-driven sweeps send one reminder per configured cadence and stop after a verified answer; silence leaves the case open.
- **Test:** BE test_citizen_reminders_postgres.py
- **Checkpoint:** PostgreSQL worker test passed. Missing details and confirmation each produced one correctly addressed notification per configured window, repeated sweeps produced no duplicate, verified responses stopped further notices, queued stale reminders were skipped without delivery, and silence could not close the case.

### OFF-03

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** OFF-02 · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `backend/app/worker.py`, `backend/app/services/complaint_escalation.py`, `backend/tests/integration/test_citizen_reminders_postgres.py`
- **Reuse:** Existing escalations and human queues
- **Implement:** Flag urgent cases waiting on a citizen and route to authorized human review under policy.
- **Accept when:** Urgent waiting case has one durable human flag and stays open without consent.
- **Test:** BE test_citizen_reminders_postgres.py
- **Checkpoint:** Simulated PostgreSQL tests passed with both a scoped supervisor and the human intervention queue fallback. One urgent silence event and notification survived repeat sweeps, with no implied confirmation or closure. A normal case and an urgent case already answered were excluded.

### REC-01

- **Extension:** 06 · **Priority:** P0 · **Dependencies:** — · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/prediction/services/recurrence_prediction_service.py`, `backend/tests/unit/test_prediction_services_and_scenarios.py`
- **Reuse:** Canonical incidents, approved resolution timestamps, hierarchy
- **Implement:** Build ten-linked-report and two-independent-leak fixtures including failed repair reopening. Normalize area identity to stable IDs.
- **Accept when:** Report volume stays ten, linked episode count stays one, reopen stays original, and a verified independent event proposes inspection.
- **Test:** BE test_prediction_services_and_scenarios.py
- **Checkpoint:** Current test groups three linked complaints and confirms distinct counts.

### REC-02

- **Extension:** 06 · **Priority:** P1 · **Dependencies:** REC-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/prediction/services/recurrence_prediction_service.py`, `frontend/src/app/dashboard/incidents/page.tsx`
- **Reuse:** Trend and incident risk DTOs, recommendation review
- **Implement:** Bound candidate clustering by geography/time and display references, plausible hypotheses and uncertainty for officer review.
- **Accept when:** Approved repair history supports inspection evidence; ambiguous cases state uncertainty and no automatic assignment.
- **Test:** BE test_prediction_services_and_scenarios.py, FE
- **Checkpoint:** Supervisor UI already shows distinct counts.

### DUP-01

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/infrastructure/postgres_historical_repository.py`, `backend/app/historical/services/duplicate_detection_service.py`, `backend/tests/integration/test_draft_dedup_postgres.py`
- **Reuse:** pgvector, canonical incidents and policy privacy
- **Implement:** Filter all incident siblings for protection before exposing a match. Test exact fingerprints, verifiable area and different-owner access.
- **Accept when:** Exact eligible match uses zero embedding calls; protected sibling and wrong geography expose no candidate.
- **Test:** BE test_draft_dedup_postgres.py
- **Checkpoint:** Current query checks the matched complaint. Exact-match path exists.

### DUP-02

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/embeddings/providers/factory.py`, `backend/app/core/config.py`, `backend/pyproject.toml`, `backend/tests/unit/test_embedding_providers.py`
- **Reuse:** EmbeddingProvider interface, pgvector dimensions
- **Implement:** Add optional disk-backed multilingual embeddings with no automatic downloads and preserve mock provider.
- **Accept when:** Configured local model returns correctly dimensioned vectors; missing model fails cleanly; mock tests pass.
- **Test:** BE test_embedding_providers.py
- **Checkpoint:** Real semantic-quality acceptance needs a supplied, pinned local model.

### DUP-03

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01, EVD-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/historical/services/duplicate_detection_service.py`, `backend/tests/integration/test_draft_dedup_postgres.py`
- **Reuse:** Image fingerprints, geographic/temporal candidate queries
- **Implement:** Combine evidence similarity and text signals with explicit score reasons.
- **Accept when:** Same or near photo contributes only within compatible location/category/time; no automatic closure or silent merge.
- **Test:** BE test_draft_dedup_postgres.py
- **Checkpoint:** Preview currently uses exact text or embeddings.

### DUP-04

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01, WA-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/channels/intake_service.py`, `backend/app/channels/whatsapp/handlers.py`, `frontend/src/app/track/whatsapp-evidence/page.tsx`
- **Reuse:** UnifiedChannelIntakeService, draft preview, IncidentService
- **Implement:** Place eligible preview before classification and build explicit reviewed link choice that preserves a new grievance.
- **Accept when:** High-confidence candidate is shown safely; novel intake calls full triage; linking preserves original case/dispute rights.
- **Test:** BE test_draft_dedup_postgres.py, FE
- **Checkpoint:** GET preview exists and is currently disconnected from the page and pre-triage.

### DUP-05

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-02, DUP-03, DUP-04 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/historical/services/duplicate_detection_service.py`, `scripts/benchmark_draft_dedup.py`
- **Reuse:** TokenUsage, model-aware backfill, existing labeled fixtures
- **Implement:** Verify indexing after relevant updates, instrument avoided/cached calls and benchmark against original intake.
- **Accept when:** Report measured calls, tokens and cache hits for a reproducible synthetic corpus with provider attribution.
- **Test:** BE test_draft_dedup_postgres.py; python scripts/benchmark_draft_dedup.py
- **Checkpoint:** No measured token savings are recorded.

### COM-01

- **Extension:** Community · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/tests/integration/test_incident_community_postgres.py`, `backend/app/api/v1/community.py`
- **Reuse:** Community scope, canonical incident, policy privacy
- **Implement:** Exercise verified voter uniqueness, confirmation, follow, flagged comment moderation and mixed protected linked cases.
- **Accept when:** Unauthorized actions are denied, retries preserve counts and approved comments alone appear publicly.
- **Test:** BE test_incident_community_postgres.py
- **Checkpoint:** Route and UI exist; no acceptance test found.

### COM-02

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `frontend/src/app/dashboard/admin/page.tsx`, `frontend/src/app/track/community/page.tsx`
- **Reuse:** Moderation endpoints and verified session
- **Implement:** Give authorized moderators a pending list and decisions with reason; include independently labeled feed metrics and filters.
- **Accept when:** Approved or rejected content follows audited moderation; popularity cannot alter severity or official verification.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Backend exposes moderation endpoints.

### COM-03

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01, EVD-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/api/v1/community.py`, `frontend/src/app/track/community/page.tsx`
- **Reuse:** Private evidence and canonical incidents
- **Implement:** Add evidence submissions and a reviewed, metadata-stripped public photo/timeline projection.
- **Accept when:** Raw evidence remains private; only approved sanitized artifacts and structured safe timeline events display.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Keep protections even when a linked case later becomes sensitive.

### COM-04

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01 · **Status:** READY · **Complexity:** M
- **Likely files:** `backend/app/api/v1/community.py`, `backend/app/notifications/service.py`, `frontend/src/app/track/community/page.tsx`
- **Reuse:** Incident follows, existing ownership and notification pipeline
- **Implement:** Add private linked-case tracking and scoped follow notifications.
- **Accept when:** Only the owner sees personal case links, and unfollow prevents future deliveries.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Confirm existing notification module path before editing.

### SEC-01

- **Extension:** Privacy and authorization · **Priority:** P0 · **Dependencies:** — · **Status:** READY · **Complexity:** S
- **Likely files:** `backend/tests/integration/test_observability_api.py`, `backend/app/api/v1/observability.py`, `backend/app/api/v1/new_features.py`
- **Reuse:** Public DTO allowlist, policy scope and active confirmed geography
- **Implement:** Extend cross-role regressions for public trace, nearby and existing-case advice lookup.
- **Accept when:** Identity, report text and raw payloads excluded, mismatched case facts and out-of-scope actors rejected.
- **Test:** BE test_observability_api.py; BE test_takrarsetu_rebuild_flows.py
- **Checkpoint:** Foundation passes project suite. Verify exact test paths via pytest collection.

### SEC-02

- **Extension:** Idempotency · **Priority:** P0 · **Dependencies:** — · **Status:** READY · **Complexity:** S
- **Likely files:** `backend/tests/integration/test_work_order_dependencies.py`, `backend/app/api/v1/work_orders_webhooks.py`
- **Reuse:** PostgreSQL uniqueness, request digest and one-transaction dispatch
- **Implement:** Add concurrent duplicate requests and altered-payload reuse test.
- **Accept when:** Identical retries return same ID and one dispatch; same key with changed body returns conflict; another case has independent scope.
- **Test:** BE test_work_order_dependencies.py
- **Checkpoint:** Current implementation uses ON CONFLICT.

### QA-01

- **Extension:** Repository checks · **Priority:** P1 · **Dependencies:** — · **Status:** READY · **Complexity:** S
- **Likely files:** `backend/alembic/versions/0022_verified_whatsapp_drafts.py`
- **Reuse:** Existing migration chain
- **Implement:** Resolve the single new migration line-length finding without changing migration operations. Record the unrelated inherited 0010 import-order result.
- **Accept when:** New revisions 0017–0023 pass Ruff, one head remains, scratch upgrade works.
- **Test:** MIG, POL
- **Checkpoint:** Recovery audit made no migration edits.

### QA-02

- **Extension:** Acceptance demonstration · **Priority:** P0 · **Dependencies:** POL-02, INJ-01, TASK-01, EVD-01, SLA-01, OFF-03, REC-01, WA-01, SEC-02 · **Status:** READY · **Complexity:** M
- **Likely files:** `scripts/demo_hackfusion_extensions.py`, `docs/HACKFUSION_4_EXTENSIONS.md`
- **Reuse:** Policy demo, integration fixtures, mock providers and shared demo clock
- **Implement:** Assemble repeatable acceptance demo across the seven compulsory extensions.
- **Accept when:** Fresh scratch database runs the demos with explicit outcomes and simulated time where needed.
- **Test:** ALL; python scripts/demo_hackfusion_extensions.py
- **Checkpoint:** Treat failed checks as diagnoses in STATUS.

### QA-03

- **Extension:** Release verification · **Priority:** P1 · **Dependencies:** QA-01, QA-02, COM-01, DUP-05 · **Status:** READY · **Complexity:** S
- **Likely files:** `docs/implementation/STATUS.md`, `docs/implementation/HANDOFF.md`, `docs/HACKFUSION_4_EXTENSIONS.md`
- **Reuse:** Project test commands, existing compliance table
- **Implement:** Run and record exact full results and remaining limitations before release review.
- **Accept when:** Auditable matrix matches tested worktree; no automatic Git publication.
- **Test:** ALL
- **Checkpoint:** Keep absolute machine paths out of shared docs.
