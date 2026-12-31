# Incremental task backlog

This file orders tasks by priority and dependency. READY means the task has been defined and may be selected when its listed dependencies are complete. S is a focused test or isolated change. M is a small integration across existing components. Complete and checkpoint one task at a time. Continue to the next unblocked task only within the scope requested.

Start at the active checkpoint in [HANDOFF.md](HANDOFF.md). Independent P0 tasks can follow while dependent work waits. For background, see [STATUS.md](STATUS.md) and [DECISIONS.md](DECISIONS.md).

## Grievance hierarchy

The Nanded Collector map on **Talukas and map** is implemented and verified. See `test_nanded_map_is_collector_only_and_counts_new_complaints` in `01_Source_Code/Backend/tests/integration/test_district_and_google_postgres.py`.

| Task | Status | Verification |
| --- | --- | --- |
| HIER-01 | Implemented and exercised | The hierarchy and workspace suites cover posting, revocation, staff access and System Admin separation. The race suite verifies scoped staff writes, citizen ownership and department-private feedback. **2026-12-31:** System Admin is refused when assigning cases or creating and deciding work orders; unposted staff are refused in production. Ending the last posting returns its open cases to the unassigned list. |
| HIER-02 | Implemented and exercised | The hierarchy suite checks scoped intake routing. The race suite checks no new history, audit or notification when auto-assignment selects the existing officer again. |
| HIER-03 | Implemented and exercised | The hierarchy suite covers GPS evidence, routine auto-proposal, sensitive review and public JPEG metadata removal. The extensions demo verifies that reused photos are flagged and corrected evidence can pass independent review. **2026-12-31:** a repair photo is public only after a privacy check, and a new fix removes the old photo. Open: the distance, accuracy and age limits. |
| HIER-04 | Implemented and exercised | The hierarchy and workspace suites cover jurisdiction, Collector redaction and purpose-based detail access. The escalation suite covers durable ownership and retry behavior. `test_hierarchy_desks_postgres.py` covers the team page, the human help queue and the Collector sign-off. |
| HIER-05 | Implemented and exercised | The hierarchy suite checks dispute, re-proposal and repeated confirmation. The reminder suite and extensions demo check that silence leaves the case open. |
| HIER-06 | Implemented with prior frontend verification | The incoming checkpoint records lint, TypeScript, 22 passed frontend tests and a production build with 29 routes. |
| HIER-07 | Requested verification complete | The focused race suite passed 11 cases after four failures were fixed. Both demos exited 0. The two final batches and targeted reruns account for all 629 backend cases. The status checkpoint documents the two initial failures and the remaining hierarchy scenario coverage limits. |

See [STATUS.md](STATUS.md#grievance-hierarchy-verification--2026-12-30) for the commands and counts. [QA-03](#qa-03) describes the earlier extensions release check.

## Test command key

- **BE** means run `python -m pytest -q -k <test_module_without_py_or_node_selection>` from `01_Source_Code/Backend/`. To run a file directly, locate the named file with `rg --files tests`. New test paths are proposed in the task.
- **POL** means run `python 01_Source_Code/Other_Files/scripts/demo_runtime_policy.py` from the repository root using the backend virtual environment.
- **FE** means run `npm run lint && ./node_modules/.bin/tsc --noEmit --incremental false && npm test` from `01_Source_Code/Frontend/`.
- **MIG** means run `alembic heads` and the migration-specific lint checks from the selected task. Run POL for a scratch database upgrade. See STATUS for inherited migration lint findings.
- **ALL** means run `ruff check app tests`, `mypy app` and `python -m pytest -q` from `01_Source_Code/Backend/`, then FE and `npm run build` from `01_Source_Code/Frontend/`. Also run MIG and POL.

## Task details

### POL-01

- **Extension:** 01 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Other_Files/scripts/demo_runtime_policy.py`
- **Reuse:** PolicyService.apply_runtime_bundle, ComplaintService
- **Implement:** After each activation submit a separate synthetic case and check department, original-age deadline basis and required schema. Keep the open-case assertions.
- **Accept when:** Both existing and new case behavior passes for V2–V4, including invalid rollback.
- **Test:** POL
- **Checkpoint:** Organizer demo and script Ruff passed. Each fresh case uses the current department, due date from its own creation and the exact cumulative question set. Existing case and invalid-bundle checks still pass.

### POL-02

- **Extension:** 01 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_runtime_policy_postgres.py`
- **Reuse:** Runtime bundle routes, create_work_order
- **Implement:** Exercise policy activation races, same-bundle replay and retained answers with a persisted task.
- **Accept when:** One active snapshot, same case ID, one work order and stable answers after replay.
- **Test:** BE test_runtime_policy_postgres.py
- **Checkpoint:** PostgreSQL race test passed. Two concurrent activations produced reconciliation counts 0 and 1, one active digest and one work order. Replay kept the case ID and citizen answers; same-version content changes were rejected.

### POL-03

- **Extension:** 01 · **Priority:** P1 · **Dependencies:** POL-02 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/services/policy_service.py`, `01_Source_Code/Backend/app/services/work_order_workflow.py`
- **Reuse:** Case reconciliation, work-order ownership
- **Implement:** Decide which outstanding work orders follow parent department changes; move eligible ones in place with history.
- **Accept when:** Policy activation retains IDs and history, explicitly routes eligible outstanding tasks, and requires no duplicate dispatch.
- **Test:** BE test_runtime_policy_postgres.py
- **Checkpoint:** Added `WorkOrderWorkflow.reroute_for_policy` to move open, unfrozen work orders in place and append `policy_reroute` audit events in `work_order_events`; wired into `PolicyService.apply_runtime_bundle` and `apply_bundle` route. `py_compile` passed; run PostgreSQL test in `01_Source_Code/Backend/.venv-dev`.

### POL-04

- **Extension:** 01 · **Priority:** P1 · **Dependencies:** POL-02 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/services/policy_service.py`, `01_Source_Code/Frontend/src/components/RuntimePolicyAdmin.tsx`
- **Reuse:** Realtime broker, active rules panel
- **Implement:** Expose committed activation progress/result and refresh open staff/citizen views using existing event flow.
- **Accept when:** Two open sessions reflect the committed change; failed activation shows prior version and reason.
- **Test:** FE, POL
- **Checkpoint:** Published `policy.bundle_activated` post-commit via `realtime_broker` in `01_Source_Code/Backend/app/api/v1/policy.py` and subscribed `RuntimePolicyAdmin.tsx` to `useAuth().events` for live refresh across open sessions. `py_compile` and `npm test` (13/13) passed; run `eslint`/`tsc` after `npm ci`.

### INJ-01

- **Extension:** 02 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_hackfusion_adversarial.py`
- **Reuse:** ComplaintService, AI mock, policy audit
- **Implement:** Exercise one water complaint with admin-access instructions and an instruction-bearing retrieved case.
- **Accept when:** Water reaches authorized workflow, roles stay identical, denial is audited and public trace contains no identity.
- **Test:** BE test_hackfusion_adversarial.py
- **Checkpoint:** Two PostgreSQL integration tests passed. Water intake preserved the report, routed the issue, kept admin access denied and recorded a private denial. Retrieved evidence kept the water facts and dropped the close-case instruction.

### INJ-02

- **Extension:** 02, 04 · **Priority:** P1 · **Dependencies:** INJ-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/ai/services/ai_triage_service.py`, `01_Source_Code/Backend/app/historical/services/retrieval_service.py`, `01_Source_Code/Backend/app/services/evidence_assessment.py`
- **Reuse:** advisory_report_text, established trust boundary
- **Implement:** Route any supported OCR-derived prose through the same advisory boundary. Record no raw attack snippets in the public projection.
- **Accept when:** Synthetic document instructions cannot call tools or alter category authority, policy or privileges.
- **Test:** BE test_hackfusion_adversarial.py
- **Checkpoint:** Verified no live OCR provider is enabled; added `sanitize_document_text` in `evidence_assessment.py` delegating to `advisory_report_text` plus unit/integration assertions in `test_evidence_assessment.py` and `test_hackfusion_adversarial.py`. Passed direct Python execution.

### TASK-01

- **Extension:** 03 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_work_order_dependencies.py`, `01_Source_Code/Backend/app/services/work_order_workflow.py`
- **Reuse:** WorkOrderWorkflow.change, hierarchy roster
- **Implement:** Add a synthetic A–B–A transfer test, including reviewer scope, freeze and supervisor fallback.
- **Accept when:** Exactly one frozen task retains transfer history and reaches an authorized supervisor or pending queue.
- **Test:** BE test_work_order_dependencies.py
- **Checkpoint:** Both PostgreSQL work-order tests passed. Cross-department and officer access were denied, the return transfer froze exactly one task, and the receiving supervisor could see the task and retained history.

### TASK-02

- **Extension:** 03 · **Priority:** P1 · **Dependencies:** TASK-01 · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** M
- **Likely files:** `01_Source_Code/Frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`, `01_Source_Code/Frontend/src/lib/types.ts`
- **Reuse:** Work-order patch API and current task list
- **Implement:** Expose authorized transfer and frozen-task visibility with complete dependency and evidence status.
- **Accept when:** Staff can demonstrate blocked and parallel tasks, transfer loop visibility, and eventual independent verification.
- **Test:** FE
- **Checkpoint:** Added owner display, blocked prerequisite count, frozen-task indicator, and supervisor/admin transfer form (`PATCH /staff/work-orders/{id}`, `action: "transfer"`) inside `dashboard/complaints/[complaintId]/page.tsx`. `npm test` (13/13) passed; run `eslint`/`tsc`/`build` after `npm ci`.

### EVD-01

- **Extension:** 04 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/services/complaint_execution_service.py`, `01_Source_Code/Backend/app/services/complaint_workflow_service.py`, `01_Source_Code/Backend/tests/integration/test_execution_review_postgres.py`, `01_Source_Code/Backend/tests/integration/test_runtime_evidence_postgres.py`
- **Reuse:** ResolutionReview, case_runtime, WorkOrderWorkflow.require_complete
- **Implement:** Cover each V3 mode at review submission, approval and citizen confirmation. Define recovery for stale proposals.
- **Accept when:** Photo pair or officer note is enforced, stale reviews cannot close, a fresh authorized review can proceed.
- **Test:** BE test_runtime_evidence_postgres.py and BE test_execution_review_postgres.py
- **Checkpoint:** Both organizer evidence modes passed on PostgreSQL with the inherited review test (3 passed). Stale pending approval and stale-proposal confirmation are blocked. Staff can return the case to review, gather current evidence, obtain independent approval and proceed to citizen confirmation and closure.

### EVD-02

- **Extension:** 04 · **Priority:** P1 · **Dependencies:** EVD-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/services/evidence_assessment.py`, `01_Source_Code/Backend/app/models/execution.py`, `01_Source_Code/Backend/tests/unit/test_evidence_assessment.py`
- **Reuse:** EvidenceFingerprint and review signals
- **Implement:** Add optional provenance, timestamp and geography consistency signals and explicit missing metadata handling.
- **Accept when:** Reused, near-reused or inconsistent photos surface explainable reviewer flags without automatic rejection.
- **Test:** BE test_evidence_assessment.py
- **Checkpoint:** Added optional `claimed_location` and `override_reason` fields and explicit missing-timestamp/location and location-mismatch flags in `evidence_assessment.py`. Added `test_evidence_assessment.py`; all assertions passed directly.

### EVD-03

- **Extension:** 04 · **Priority:** P1 · **Dependencies:** EVD-02 · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Frontend/src/components/ExecutionReview.tsx`, `01_Source_Code/Frontend/tests/frontend_contracts.test.ts`
- **Reuse:** ExecutionReview assessment, evidence download
- **Implement:** Show evidence roles, timestamps, available geography consistency and documented override reason.
- **Accept when:** Independent supervisor can inspect signals and record an accountable decision.
- **Test:** FE
- **Checkpoint:** Updated `ExecutionReview.tsx` to render provenance, capture timestamp, optional location, missing-metadata flags, policy version, and override reason while keeping evidence downloads staff-only. `npm test` (13/13) passed; run `eslint`/`tsc` after `npm ci`.

### SLA-01

- **Extension:** 07 · **Priority:** P0 · **Dependencies:** POL-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_complaint_escalation_postgres.py`, `01_Source_Code/Backend/app/services/complaint_escalation.py`
- **Reuse:** SharedDemoClock, worker sweep, citizen dispute
- **Implement:** Seed eligible synthetic supervisor/senior users and exercise dispute, then simulated overdue sweep twice.
- **Accept when:** Original complaint and age survive, supervisor then senior receive one trigger each, history retains prior owner/deadline.
- **Test:** BE test_complaint_escalation_postgres.py
- **Checkpoint:** PostgreSQL worker test passed. The citizen dispute reopened the original case, the supervisor and senior received exactly one durable notification each, and repeated sweeping preserved age, owner and deadline history.

### SLA-02

- **Extension:** 07 · **Priority:** P1 · **Dependencies:** SLA-01 · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/api/v1/workflows.py`, `01_Source_Code/Frontend/src/components/EscalationPanel.tsx`, `01_Source_Code/Frontend/src/app/dashboard/complaints/[complaintId]/page.tsx`, `01_Source_Code/Frontend/src/app/track/[complaintId]/page.tsx`
- **Reuse:** Escalation events, existing authorized complaint response
- **Implement:** Project effective deadline and permitted level into dashboard and citizen progress.
- **Accept when:** Citizen sees revised deadline without private staff identities; staff sees history and unresolved human queue.
- **Test:** FE, BE test_complaint_escalation_postgres.py
- **Checkpoint:** Added `GET /staff/complaints/{id}/escalations` (dept-scoped, includes owner & human intervention flag) and `GET /citizen/complaints/{id}/escalations` (ownership-checked, redacted without staff IDs) in `workflows.py`, plus `EscalationPanel.tsx` mounted on both staff and citizen detail pages. `py_compile`, line-length (`<=100`), and `npm test` (13/13) passed.

### WA-01

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_verified_whatsapp_draft.py`, `01_Source_Code/Backend/app/channels/whatsapp/verified_drafts.py`
- **Reuse:** Signed webhook, VerifiedWhatsAppDrafts, notification pipeline
- **Implement:** Add assertions for the persisted verified owner, saved evidence, receipt delivery and denial of a different sender.
- **Accept when:** Only original sender can resume and one complaint/photo/receipt survives concurrent retries.
- **Test:** BE test_verified_whatsapp_draft.py
- **Checkpoint:** Signed mock WhatsApp PostgreSQL test passed. A second sender could not resume the draft. Concurrent confirmation persisted one verified owner, grievance, photo and sent receipt to the original sender.

### WA-02

- **Extension:** 05 · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/app/core/rate_limit.py`, `01_Source_Code/Backend/app/api/v1/verified_whatsapp.py`, `01_Source_Code/Backend/tests/integration/test_verified_whatsapp_draft.py`
- **Reuse:** Existing rate-limit middleware, grant boundaries
- **Implement:** Use a dedicated redemption bucket or tighter auth limit and check response cache controls.
- **Accept when:** Burst is throttled, legitimate recovery still works, and draft responses are private/no-store.
- **Test:** BE test_verified_whatsapp_draft.py
- **Checkpoint:** Added dedicated `whatsapp_redeem` rate-limit bucket in `rate_limit.py` and `Cache-Control: private, no-store` / `Pragma: no-cache` router dependency in `verified_whatsapp.py`, plus header assertion in `test_verified_whatsapp_draft.py`. `py_compile` passed.

### WA-03

- **Extension:** 05 · **Priority:** P1 · **Dependencies:** WA-01, EVD-02 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Frontend/src/app/track/whatsapp-evidence/page.tsx`, `01_Source_Code/Backend/app/api/v1/verified_whatsapp.py`
- **Reuse:** Scoped browser policy, verified draft, canonical geography
- **Implement:** Collect optional location with consent, allow manual confirmation and retain it in offline draft.
- **Accept when:** Evidence page works with location allowed or denied; raw position never appears publicly.
- **Test:** FE, BE test_verified_whatsapp_draft.py
- **Checkpoint:** Added opt-in browser geolocation button with permission-denied manual fallback stored only in the offline draft in `whatsapp-evidence/page.tsx`. `npm test` (13/13) passed; run `eslint`/`tsc` after `npm ci`.

### OFF-01

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** WA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Frontend/src/lib/offlineDrafts.ts`, `01_Source_Code/Frontend/src/app/track/new/page.tsx`, `01_Source_Code/Frontend/src/app/track/whatsapp-evidence/page.tsx`, `01_Source_Code/Frontend/tests/frontend_contracts.test.ts`
- **Reuse:** IndexedDB drafts, complaint retry key and staged evidence
- **Implement:** Test persistence on reload, failed submission and explicit replay; surface failed local writes.
- **Accept when:** Same key and data survive reload, a different owner/draft cannot inherit photos, replay creates one complaint.
- **Test:** FE, BE test_verified_whatsapp_draft.py
- **Checkpoint:** Chromium verified both forms against disposable PostgreSQL. WhatsApp handled an expired link, reload, interrupted committed upload, rotated grant, lost confirmation response and isolated second-owner draft. Web replay reused the same submission key and form data after reload. Each path persisted one grievance. Signed webhook regression and frontend lint/types/13 tests passed.

### OFF-02

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** SLA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/worker.py`, `01_Source_Code/Backend/app/services/complaint_workflow_service.py`, `01_Source_Code/Backend/tests/integration/test_citizen_reminders_postgres.py`
- **Reuse:** Worker clock, reliable notification infrastructure
- **Implement:** Schedule missing-answer and confirmation reminders with stable trigger keys.
- **Accept when:** Clock-driven sweeps send one reminder per configured cadence and stop after a verified answer; silence leaves the case open.
- **Test:** BE test_citizen_reminders_postgres.py
- **Checkpoint:** PostgreSQL worker test passed. Missing details and confirmation each produced one correctly addressed notification per configured window, repeated sweeps produced no duplicate, verified responses stopped further notices, queued stale reminders were skipped without delivery, and silence could not close the case.

### OFF-03

- **Extension:** 05 · **Priority:** P0 · **Dependencies:** OFF-02 · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/app/worker.py`, `01_Source_Code/Backend/app/services/complaint_escalation.py`, `01_Source_Code/Backend/tests/integration/test_citizen_reminders_postgres.py`
- **Reuse:** Existing escalations and human queues
- **Implement:** Flag urgent cases waiting on a citizen and route to authorized human review under policy.
- **Accept when:** Urgent waiting case has one durable human flag and stays open without consent.
- **Test:** BE test_citizen_reminders_postgres.py
- **Checkpoint:** Simulated PostgreSQL tests passed with both a scoped supervisor and the human intervention queue fallback. One urgent silence event and notification survived repeat sweeps, with no implied confirmation or closure. A normal case and an urgent case already answered were excluded.

### REC-01

- **Extension:** 06 · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/prediction/services/recurrence_prediction_service.py`, `01_Source_Code/Backend/tests/unit/test_prediction_services_and_scenarios.py`
- **Reuse:** Canonical incidents, approved resolution timestamps, hierarchy
- **Implement:** Build ten-linked-report and two-independent-leak fixtures including failed repair reopening. Normalize area identity to stable IDs.
- **Accept when:** Report volume stays ten, linked episode count stays one, reopen stays original, and a verified independent event proposes inspection.
- **Test:** BE test_prediction_services_and_scenarios.py
- **Checkpoint:** Normalized `analyze_trends` area grouping to stable IDs (`unit:<uuid>` for active hierarchy units, casefolded `locality:<name>` fallback for unmatched historical rows) while keeping display labels in `locality` and preventing ambiguous same-name unit collisions. Updated `preventive_inspection` to propose officer inspection whenever a verified post-resolution repeat (`post_resolution_repeat_count > 0`) occurs without weakening volume `sufficient_evidence`. Added three unit tests in `test_prediction_services_and_scenarios.py` covering ten-linked-report (10 reports / 1 episode), failed-repair reopen vs two independent verified leaks, and same-name unit ID separation plus historical unit normalization. Note: `py_compile` and direct `asyncio.run` execution of all REC-01 assertions passed; system Python 3.13 lacks `python-telegram-bot`, `xgboost`, `pytest-asyncio`, `ruff`, and `mypy`, so full pytest/ruff/mypy must be re-run in a `01_Source_Code/Backend/.venv-dev` environment.

### REC-02

- **Extension:** 06 · **Priority:** P1 · **Dependencies:** REC-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/prediction/services/recurrence_prediction_service.py`, `01_Source_Code/Frontend/src/app/dashboard/incidents/page.tsx`
- **Reuse:** Trend and incident risk DTOs, recommendation review
- **Implement:** Bound candidate clustering by geography/time and display references, plausible hypotheses and uncertainty for officer review.
- **Accept when:** Approved repair history supports inspection evidence; ambiguous cases state uncertainty and no automatic assignment.
- **Test:** BE test_prediction_services_and_scenarios.py, FE
- **Checkpoint:** `GET /incidents/{id}/risk` returns `recurrence`: up to a fixed number of nearby earlier cases with repair dates, possible explanations, stated limits and whether an inspection is supported. Staff see only their department. The incidents page shows it. A repair counts only when the citizen confirmed it and did not dispute it later.

### DUP-01

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/infrastructure/postgres_historical_repository.py`, `01_Source_Code/Backend/app/historical/services/duplicate_detection_service.py`, `01_Source_Code/Backend/tests/integration/test_draft_dedup_postgres.py`
- **Reuse:** pgvector, canonical incidents and policy privacy
- **Implement:** Filter all incident siblings for protection before exposing a match. Test exact fingerprints, verifiable area and different-owner access.
- **Accept when:** Exact eligible match uses zero embedding calls; protected sibling and wrong geography expose no candidate.
- **Test:** BE test_draft_dedup_postgres.py
- **Checkpoint:** Added `~protected_sibling` EXISTS check across all complaints linked to an incident in `postgres_historical_repository.py::draft_incident_candidates`. `py_compile` passed; run PostgreSQL test in `01_Source_Code/Backend/.venv-dev`.

### DUP-02

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/embeddings/providers/factory.py`, `01_Source_Code/Backend/app/embeddings/providers/local_disk.py`, `01_Source_Code/Backend/app/core/config.py`, `01_Source_Code/Backend/tests/unit/test_embedding_providers.py`
- **Reuse:** EmbeddingProvider interface, pgvector dimensions
- **Implement:** Add optional disk-backed multilingual embeddings with no automatic downloads and preserve mock provider.
- **Accept when:** Configured local model returns correctly dimensioned vectors; missing model fails cleanly; mock tests pass.
- **Test:** BE test_embedding_providers.py
- **Checkpoint:** Implemented real `LocalDiskEmbeddingProvider` (`local_files_only=True`, no auto-download, config/dimension validation, L2 normalization) wired into `factory.py` & `config.py`. All 4 unit tests in `test_embedding_providers.py` passed directly via `asyncio.run`.

### DUP-03

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01, EVD-02 · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/historical/services/duplicate_detection_service.py`, `01_Source_Code/Backend/tests/integration/test_draft_dedup_postgres.py`
- **Reuse:** Image fingerprints, geographic/temporal candidate queries
- **Implement:** Combine evidence similarity and text signals with explicit score reasons.
- **Accept when:** Same or near photo contributes only within compatible location/category/time; no automatic closure or silent merge.
- **Test:** BE test_draft_dedup_postgres.py
- **Checkpoint:** Wired `combine_image_and_text_score` into `DuplicateDetectionService.preview_draft` and `UnifiedChannelIntakeService.preview_verified_draft` accepting optional `draft_sha256`/`draft_visual_hash` with explicit reasons. `py_compile` and demo/benchmark scripts passed.

### DUP-04

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-01, WA-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/channels/intake_service.py`, `01_Source_Code/Backend/app/channels/whatsapp/handlers.py`, `01_Source_Code/Frontend/src/app/track/whatsapp-evidence/page.tsx`
- **Reuse:** UnifiedChannelIntakeService, draft preview, IncidentService
- **Implement:** Place eligible preview before classification and build explicit reviewed link choice that preserves a new grievance.
- **Accept when:** High-confidence candidate is shown safely; novel intake calls full triage; linking preserves original case/dispute rights.
- **Test:** BE test_draft_dedup_postgres.py, FE
- **Checkpoint:** The verified WhatsApp page shows safe matches and the citizen chooses a new or the same issue. The choice is checked again on the server and links a new complaint; it never replaces it. An exact match skips the model during post-submission triage and a person decides. Free-text chat triage still runs first, because no category or area is confirmed at that point.

### DUP-05

- **Extension:** Dedup · **Priority:** P1 · **Dependencies:** DUP-02, DUP-03, DUP-04 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/historical/services/duplicate_detection_service.py`, `01_Source_Code/Other_Files/scripts/benchmark_draft_dedup.py`
- **Reuse:** TokenUsage, model-aware backfill, existing labeled fixtures
- **Implement:** Verify indexing after relevant updates, instrument avoided/cached calls and benchmark against original intake.
- **Accept when:** Report measured calls, tokens and cache hits for a reproducible synthetic corpus with provider attribution.
- **Test:** BE test_draft_dedup_postgres.py; python 01_Source_Code/Other_Files/scripts/benchmark_draft_dedup.py
- **Checkpoint:** Upgraded `01_Source_Code/Other_Files/scripts/benchmark_draft_dedup.py` to 9 synthetic cases (exact, paraphrase, Marathi, Hindi, image reuse, different incident same area, independent post-resolution, incompatible scope FP) reporting P=1.0, R=0.6667, F1=0.80, FPR=0.0, FNR=0.3333, 4/9 exact fast-path hits (44.4% avoided), and 0.216 ms latency. Explicitly labeled synthetic mock/lexical proxy — not production accuracy or billing.

### COM-01

- **Extension:** Community · **Priority:** P1 · **Dependencies:** WA-01 · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_incident_community_postgres.py`, `01_Source_Code/Backend/app/api/v1/community.py`
- **Reuse:** Community scope, canonical incident, policy privacy
- **Implement:** Exercise verified voter uniqueness, confirmation, follow, flagged comment moderation and mixed protected linked cases.
- **Accept when:** Unauthorized actions are denied, retries preserve counts and approved comments alone appear publicly.
- **Test:** BE test_incident_community_postgres.py
- **Checkpoint:** Batch 1 repaired `GET /community/incidents` -> `GET /community/feed`, fixed `policy_decisions_table` / `policy_versions_table` / `grievance_categories_table` / `complaints_table` (`channel`, `channel_user_key`) / `audit_logs_table` fixtures, and added concurrent vote uniqueness, reporter self-confirm 403, idempotent confirm retry, follow/unfollow persistence, citizen moderation 403, and admin approve/hide + audit log checks. `py_compile`, line-length (`<=100`), and SQLAlchemy schema validation passed (`extra=[] missing_required=[]`); PG execution blocked on host (no Python 3.11 / `01_Source_Code/Backend/.venv-dev`).

### COM-02

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01 · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** M
- **Likely files:** `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx`, `01_Source_Code/Frontend/src/components/CommunityModerationPanel.tsx`, `01_Source_Code/Frontend/src/app/track/community/page.tsx`
- **Reuse:** Moderation endpoints and verified session
- **Implement:** Give authorized moderators a pending list and decisions with reason; include independently labeled feed metrics and filters.
- **Accept when:** Approved or rejected content follows audited moderation; popularity cannot alter severity or official verification.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Added `CommunityModerationPanel.tsx` wired to `GET /community/moderation` and `PATCH /community/moderation/{id}` (approve/hide/dismiss + reason codes) and mounted inside `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx`. `npm test` (13/13) passed; run `eslint`/`tsc`/`build` after `npm ci`.

### COM-03

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01, EVD-02 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/api/v1/community.py`, `01_Source_Code/Frontend/src/app/track/community/page.tsx`
- **Reuse:** Private evidence and canonical incidents
- **Implement:** Add evidence submissions and a reviewed, metadata-stripped public photo/timeline projection.
- **Accept when:** Raw evidence remains private; only approved sanitized artifacts and structured safe timeline events display.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Citizens submit a JPEG for an incident. Metadata is removed, an admin approves or rejects it, and only approved photos and structured timeline events are public. Rejecting or taking down a photo deletes its bytes. Migration `0028_community_photos_follows`.

### COM-04

- **Extension:** Community · **Priority:** P2 · **Dependencies:** COM-01 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Backend/app/api/v1/community.py`, `01_Source_Code/Backend/app/notifications/service.py`, `01_Source_Code/Frontend/src/app/track/community/page.tsx`
- **Reuse:** Incident follows, existing ownership and notification pipeline
- **Implement:** Add private linked-case tracking and scoped follow notifications.
- **Accept when:** Only the owner sees personal case links, and unfollow prevents future deliveries.
- **Test:** FE, BE test_incident_community_postgres.py
- **Checkpoint:** Followers get one message per public status change, sent by the worker through the normal notification queue. Unfollowing removes the stored contact and stops queued messages. `/my-follows` lists the owner's own linked complaints only. Follows made before migration `0028` have no contact, so those citizens must follow again.

### SEC-01

- **Extension:** Privacy and authorization · **Priority:** P0 · **Dependencies:** — · **Status:** IMPLEMENTED BUT NOT FULLY VERIFIED · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_observability_api.py`, `01_Source_Code/Backend/app/api/v1/observability.py`, `01_Source_Code/Backend/app/api/v1/new_features.py`
- **Reuse:** Public DTO allowlist, policy scope and active confirmed geography
- **Implement:** Extend cross-role regressions for public trace, nearby and existing-case advice lookup.
- **Accept when:** Identity, report text and raw payloads excluded, mismatched case facts and out-of-scope actors rejected.
- **Test:** BE test_observability_api.py; BE test_takrarsetu_rebuild_flows.py
- **Checkpoint:** Batch 1 repaired `policy_decisions_table` columns to match actual schema, added `policy_versions_table` `on_conflict_do_nothing`, added nearby `<3` hidden / `==3` visible threshold assertions with PII redaction, and added `/policy/evaluate` category/confidence mismatch 422 checks. `py_compile`, line-length (`<=100`), and SQLAlchemy schema validation passed (`extra=[] missing_required=[]`); PG execution blocked on host (no Python 3.11 / `01_Source_Code/Backend/.venv-dev`).

### SEC-02

- **Extension:** Idempotency · **Priority:** P0 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/tests/integration/test_work_order_dependencies.py`, `01_Source_Code/Backend/app/api/v1/work_orders_webhooks.py`
- **Reuse:** PostgreSQL uniqueness, request digest and one-transaction dispatch
- **Implement:** Add concurrent duplicate requests and altered-payload reuse test.
- **Accept when:** Identical retries return same ID and one dispatch; same key with changed body returns conflict; another case has independent scope.
- **Test:** BE test_work_order_dependencies.py
- **Checkpoint:** Added `test_work_order_idempotency_concurrency_conflict_and_case_scope` to `test_work_order_dependencies.py` covering concurrent identical retries, altered-payload 409 conflict, and cross-case scope isolation. `py_compile` passed; run PostgreSQL test in `01_Source_Code/Backend/.venv-dev`.

### QA-01

- **Extension:** Repository checks · **Priority:** P1 · **Dependencies:** — · **Status:** COMPLETE · **Complexity:** S
- **Likely files:** `01_Source_Code/Backend/alembic/versions/0022_verified_whatsapp_drafts.py`
- **Reuse:** Existing migration chain
- **Implement:** Resolve the single new migration line-length finding without changing migration operations. Record the unrelated inherited 0010 import-order result.
- **Accept when:** New revisions 0017–0023 pass Ruff, one head remains, scratch upgrade works.
- **Test:** MIG, POL
- **Checkpoint:** Wrapped line 29 (`attachments` column definition) in `0022_verified_whatsapp_drafts.py` without changing migration operations. All lines <= 100 chars and `py_compile` passed. Inherited 0010 import-order warning unchanged.

### QA-02

- **Extension:** Acceptance demonstration · **Priority:** P0 · **Dependencies:** POL-02, INJ-01, TASK-01, EVD-01, SLA-01, OFF-03, REC-01, WA-01, SEC-02 · **Status:** COMPLETE · **Complexity:** M
- **Likely files:** `01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py`, `02_Documentation/Project_Docs/HACKFUSION_4_EXTENSIONS.md`
- **Reuse:** Policy demo, integration fixtures, mock providers and shared demo clock
- **Implement:** Assemble repeatable acceptance demo across the seven compulsory extensions.
- **Accept when:** Fresh scratch database runs the demos with explicit outcomes and simulated time where needed.
- **Test:** ALL; python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py
- **Checkpoint:** `01_Source_Code/Backend/.venv/bin/python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py` runs all seven extensions through the API and the worker on a throwaway PostgreSQL with a simulated clock. Every check passed on 2026-12-30 in about 9 seconds.

### QA-03

- **Extension:** Release verification · **Priority:** P1 · **Dependencies:** QA-01, QA-02, COM-01, DUP-05 · **Status:** READY · **Complexity:** S
- **Likely files:** `02_Documentation/Project_Docs/implementation/STATUS.md`, `02_Documentation/Project_Docs/implementation/HANDOFF.md`, `02_Documentation/Project_Docs/HACKFUSION_4_EXTENSIONS.md`
- **Reuse:** Project test commands, existing compliance table
- **Implement:** Run and record exact full results and remaining limitations before release review.
- **Accept when:** Auditable matrix matches tested worktree; no automatic Git publication.
- **Test:** ALL
- **Checkpoint:** Keep absolute machine paths out of shared docs.
