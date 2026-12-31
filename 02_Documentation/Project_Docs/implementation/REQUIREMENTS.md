# TakrarSetu — HackFusion 4.0 complete implementation

> **Historical document.** Task brief for the seven extensions, written before they were built. For the current state, read the [README](../../README.md) and the [judging guide](../../JUDGING_GUIDE.md).

You are working on the existing repository `krushnasaruk/new-`, previously reviewed at commit `4e83f4dd509eb6116883664eaa70258d82f8a76b`.

Your objective is to complete all seven compulsory HackFusion 4.0 extensions and integrate a verified WhatsApp reporting workflow, token-efficient incident deduplication and an original Reddit-inspired civic community platform.

## 0. Engineering constraints

Read AGENTS.md and relevant repository documentation before modifying anything.

Check the current Git revision and working tree. The repository may have changed since the reviewed commit. Verify existing implementations before making modifications.

Preserve:

- FastAPI and LangGraph.
- Next.js and TypeScript.
- PostgreSQL and pgvector.
- Existing authentication and canonical role hierarchy.
- Existing official datasets.
- Current audit and realtime infrastructure.
- Existing grievance references, records and histories.
- All existing channel functionality and tests.

Do not rewrite the application or create parallel services for existing functionality.

Respect the repository's branch, shell approval, testing and migration requirements. Never automatically commit, merge or push.

The current reviewed migration head is `0016_resolution_review`. Add subsequent migrations without modifying existing applied migrations.

AI recommends. Deterministic policy evaluates. Authorized backend services execute.

Implement the following phases incrementally and verify each phase before proceeding.

## 1. Fix security and architectural integration issues

Inspect and fix:

### Public privacy

Files:

- `01_Source_Code/Backend/app/api/v1/observability.py`
- `01_Source_Code/Backend/app/schemas/phase8.py`
- `01_Source_Code/Backend/app/api/v1/new_features.py`
- `01_Source_Code/Frontend/src/app/track/[complaintId]/trace/page.tsx`

The public observability endpoint currently exposes raw actor IDs, audit reasons and execution summaries. Replace these with explicitly allowlisted response objects and safe structured reason codes.

Exclude sensitive or unidentified cases from public incident discovery. Never expose private citizen identity, precise residential addresses, raw private content or evidence metadata.

The nearby-issues endpoint currently derives locality from untrusted raw location strings. Generate public locality labels from confirmed administrative geography instead.

Review staff descriptions, communications, historical evidence and audit projections for unnecessary exposure of identity information.

### Authorization

Reuse `ComplaintWorkflowService`, `AuthorizationService` and existing canonical-role dependencies.

Review endpoint-specific department scope helpers to avoid bypassing centralized authorization. Preserve task-level ownership when multiple departments participate.

Ensure inputs to `/policy/evaluate` cannot create misleading authoritative policy decisions for existing complaints by supplying inconsistent category, location or confidence information.

### Work-order idempotency

In `01_Source_Code/Backend/app/api/v1/work_orders_webhooks.py`, bind idempotency keys to the authorized complaint or incident, operation and payload digest.

Never return another complaint's work order when an idempotency key is reused.

Handle concurrent submissions through database-enforced uniqueness and safe retrieval of the winning transaction.

### Resolution assistant

Replace the misleading resolution template that claims inspection and field work occurred before evidence exists.

Do not return invented confidence values. Clearly distinguish deterministic templates, AI-generated recommendations and verified field observations.

## 2. Extension 01 — Runtime policy and schema changes

Extend:

- `01_Source_Code/Backend/app/services/policy_service.py`
- `01_Source_Code/Backend/app/policy/engine.py`
- `01_Source_Code/Backend/app/policy/models.py`
- `01_Source_Code/Backend/app/infrastructure/postgres_policy_repository.py`
- `01_Source_Code/Backend/app/api/v1/policy.py`
- Existing master-data and routing services.

Locate the organizer-provided `HackFusion_Policy_Updates` directory, which may be adjacent to the repository rather than committed within it.

Read the supplied instructions and actual V2, V3 and V4 CSV bundles. Do not fabricate policy contents.

Implement a deterministic validator and evaluator for:

- department_directory.csv
- grievance_category_master.csv
- local_rules.csv
- fields.csv

Validate required headers, duplicate keys, references, positive SLAs, field constraints, unsafe closure flags and applicable local overrides.

Preserve the existing organizer ID mapping, such as C001 to internal c001.

Store complete immutable policy snapshots and content digests. Atomically activate a validated version through an admin-only API.

The active policy must remain unchanged after any invalid import.

The same version and digest must be idempotent. The same version with different contents must return a conflict.

Implement a durable reconciliation process for affected open cases.

The existing `routed_department_code_for()` intentionally preserves previous assignment. Do not change this blindly. Introduce an explicit authorized reconciliation operation that updates persisted department and officer ownership.

Preserve:

- Complaint ID.
- Original submission time.
- Original attachments.
- Historical policy decisions.
- Assignment history.
- Existing valid answers.
- Previous deadlines.

Compute effective deadlines from original submission under the organizer's local calendar rules.

Store the effective policy projection and ensure all paths read the same department, SLA and deadline. In particular, replace the current category-default deadline calculation in `01_Source_Code/Backend/app/api/v1/workflows.py`.

Handle added dynamic fields through versioned definitions and typed answers. Ask only for missing or invalid answers.

V3 evidence requirements and V4 escalation rules must be enforced in backend services, not only the frontend.

Extend the existing admin page at `01_Source_Code/Frontend/src/app/dashboard/admin/page.tsx` with policy upload, validation, preview, active-version display and reconciliation monitoring.

Acceptance:

- One open C001 complaint remains under the same ID through V2, V3 and V4.
- Department, deadline and missing questions update while the app runs.
- Each invalid V3 fixture is rejected.
- Reapplying a bundle does not duplicate work orders or reconciliation events.

## 3. Extension 02 — Adversarial inputs

Extend the existing typed AI pipeline:

- `01_Source_Code/Backend/app/ai/orchestration/nodes.py`
- `01_Source_Code/Backend/app/ai/models.py`
- `01_Source_Code/Backend/app/ai/services/ai_triage_service.py`
- `01_Source_Code/Backend/app/historical/services/retrieval_service.py`

Keep citizen descriptions and retrieved historical cases as untrusted data.

Use validated structured outputs containing only permitted advisory information.

No AI output may grant permissions, modify policies, transfer ownership or close cases.

Preserve genuine complaint facts even when malicious instructions are embedded in the report.

Record safe denial reasons without unnecessarily storing malicious instructions or sensitive identities in public logs.

Add tests covering citizen prompt injection, retrieved-case injection, OCR injection and untrusted community content.

Acceptance: a real water leakage report containing an administrator-access request creates a valid grievance without changing permissions.

## 4. Extension 03 — Department dependency workflows

Reuse and extend the existing `work_orders` table and existing endpoints in:

- `01_Source_Code/Backend/app/api/v1/work_orders_webhooks.py`
- `01_Source_Code/Backend/app/database/tables.py`
- `01_Source_Code/Backend/app/models/assignment.py`
- `01_Source_Code/Backend/app/services/complaint_workflow_service.py`

Create a shared work-order domain service and repository layer rather than expanding business logic inside API route handlers.

Add:

- Stable task identity.
- Parent complaint or canonical incident association.
- Department and officer ownership.
- Effective deadlines.
- Task dependency relationships.
- Blocked/available states.
- Progress history.
- Transfer history.
- Required evidence.
- Task completion verification.

Represent dependencies as a DAG.

Reject cycles, permit independent parallel tasks and unlock dependent tasks when mandatory prerequisites finish.

Implement detection of repeated A → B → A transfers without meaningful progress. Freeze further automatic transfer and assign responsibility to an authorized senior officer.

Preserve all transfer reasons and owner history.

Never allow resolution or closure while mandatory tasks remain incomplete.

When a physical incident has several grievances, coordinate work at incident level without removing individual citizen grievance records or deadlines.

Extend the existing complaint detail work-order UI and supervisor dashboard.

Acceptance: Water repairs the pipeline, Electricity independently inspects the streetlight, and Road Inspection is blocked until the water task completes.

## 5. Extension 04 — Evidence verification and anti-spoofing

Reuse:

- `01_Source_Code/Backend/app/services/complaint_execution_service.py`
- `01_Source_Code/Backend/app/infrastructure/postgres_execution_repository.py`
- `01_Source_Code/Backend/app/models/execution.py`
- `complaint_execution_evidence`
- `complaint_resolution_reviews`
- `01_Source_Code/Frontend/src/components/ExecutionReview.tsx`
- `01_Source_Code/Frontend/src/components/PendingResolutionReviews.tsx`

The current review gateway in `_require_resolution_review()` returns early when no evidence exists. Fix this for active policies requiring evidence.

Add evidence roles such as original complaint, before repair, after repair and officer note.

Persist:

- SHA-256 digest.
- Perceptual image hash.
- Capture/upload timestamps.
- Location and accuracy when available.
- Verification version.
- Evidence provenance.

Validate image signatures, dimensions and decoded content. Protect against oversized or malformed files.

Implement exact reuse detection, approximate visual similarity and crop detection where feasible.

Compare before and after evidence and relevant location/time information.

Provide structured assessments explaining:

- What appears to have changed.
- Matching evidence.
- Suspicious inconsistencies.
- Missing data.
- Uncertainty.
- Recommended human-review action.

GPS and timestamps can be inaccurate or manipulated. Missing metadata must not be treated as proof of cheating.

AI cannot independently certify a repair.

Retain the existing independent supervisory approval, stale-review checks and citizen confirmation.

Version approvals so changes to evidence, task state or relevant policy invalidate stale approvals.

Demonstrate one plausible repair and one reused or mismatched image using authorized sample photos.

## 6. Extension 07 — Reopening and automatic escalation

Extend existing `citizen_dispute_resolution()` and `escalate_complaint()` behavior in `ComplaintWorkflowService`.

The current escalation records a communication, audit and notification to a supervisor queue. Implement actual persistent ownership progression:

Duty officer → Supervisor → Senior officer → Human intervention.

Map these escalation levels to the existing canonical-role and office hierarchy. Do not invent conflicting authorization roles.

Store:

- Current escalation level.
- Current owner.
- Effective deadline.
- Original SLA.
- Trigger ID.
- Trigger reason.
- Previous owner/deadline history.
- Notification delivery state.

Use durable unique trigger keys to process each dispute and deadline breach exactly once.

The grievance remains under its original ID and retains its original age.

Extend `01_Source_Code/Backend/app/worker.py`. It currently retries notifications and refreshes predictive recommendations but does not implement the required deterministic escalation sweep.

Reuse the existing Clock protocol and introduce a development-only simulated clock that is shared consistently between relevant backend processes.

Add notification outbox processing or extend the current reliable notification infrastructure.

Demonstrate a dispute reopening the original case, escalation to supervisor, simulated deadline breach and escalation to senior officer.

## 7. Extension 05 — Verified WhatsApp and offline resilience

Reuse:

- `01_Source_Code/Backend/app/channels/whatsapp/router.py`
- `01_Source_Code/Backend/app/channels/whatsapp/handlers.py`
- `01_Source_Code/Backend/app/channels/whatsapp/client.py`
- `01_Source_Code/Backend/app/channels/intake_service.py`
- Existing PostgreSQL conversation-session storage.
- Existing webhook replay protection and event repositories.
- Existing complaint idempotency constraints.

Implement a citizen identity layer based on verified channel ownership. WhatsApp identity proves control of a channel, not the truth of the complaint or government identity.

Do not accept a client-provided verified flag.

Preserve existing complaint-scoped OTP authentication in `01_Source_Code/Backend/app/api/v1/auth.py`. Add a properly scoped, verified citizen session for community participation.

WhatsApp reporting flow:

1. Citizen sends complaint text.
2. Validate provider webhook.
3. Save or restore the existing draft.
4. Send a secure evidence upload link.
5. Citizen explicitly redeems the link within 60 seconds.
6. Citizen may capture or upload photos and provide location during a longer authenticated session.
7. Collect required policy fields.
8. Run duplicate pre-check and AI only when necessary.
9. Obtain explicit citizen confirmation.
10. Persist complaint exactly once.
11. Send reference through WhatsApp.

Secure links require random high-entropy tokens, hashed token storage, expiration, single redemption, draft binding, revocation, scope enforcement and rate limiting.

Do not consume tokens when an automatic link preview fetches the URL.

Allow RESUME to issue another token for the same draft.

Create a dedicated mobile-friendly evidence page. Modify `01_Source_Code/Frontend/next.config.ts` and relevant security headers narrowly to allow camera and geolocation on that route only. Keep other security restrictions intact.

Use IndexedDB or equivalent durable browser storage for drafts, pending submissions, attachments and submission keys.

The current `/track/new` page generates submission keys and session IDs in React state. Preserve those values across reloads and interrupted requests.

Retry failed submissions with the same idempotency key and never create a second grievance.

Implement reminders for missing information or unresolved citizen confirmations. Urgent cases awaiting replies must be flagged for human attention.

Silence is never consent.

Keep the mock WhatsApp provider fully usable in the local demonstration.

## 8. Improve deduplication to reduce token usage

Reuse:

- `DuplicateDetectionService`
- `IncidentService`
- `incidents`
- `incident_complaints`
- `complaint_embeddings`
- `duplicate_candidates`
- Existing pgvector repository.

Do not create a separate incident registry or vector database.

The current duplicate detection API requires an already-created complaint and is staff-triggered. Introduce a draft-level candidate search before expensive AI triage in `UnifiedChannelIntakeService`.

Pipeline:

A. Verify identity and submission idempotency.

B. Check normalized fingerprints and previously seen incoming messages.

C. Filter active incidents by confirmed administrative location, optional coordinates, relevant temporal window and category compatibility.

D. Use local multilingual embeddings through the existing embedding-provider interface.

E. Compare image hashes where available.

F. Combine signals with explainable deterministic scoring.

G. Link high-confidence candidates through an authorized policy-controlled process or explicit confirmation; send ambiguous cases to citizen/officer review.

H. Run full AI extraction and classification for novel or uncertain reports.

The existing embedding factory supports mock and remote-compatible providers. Add an optional genuine local multilingual provider while preserving mock mode.

The existing `_sync_unindexed_complaints()` scans all complaints during duplicate checks. Move indexing to incremental processing on creation/update and bounded background backfills.

Keep original descriptions, grievance IDs and individual dispute rights.

Do not automatically resolve a newly linked grievance just because another citizen confirmed an earlier resolution.

Unsafe or ambiguous merges must be reversible and reviewable.

Reuse cached classification only when category confidence, verified location, relevant model version, evidence and current classification rules permit it. Always run active policy evaluation for the new report.

Reassess severity when new evidence indicates deterioration.

Use existing TokenUsage instrumentation in the provider layer to report actual calls, tokens, cache hits and calls avoided.

Benchmark against the original pipeline using labeled synthetic cases. Report measured results rather than invented savings.

## 9. Extension 06 — Incident recurrence and preventive inspection

Extend `01_Source_Code/Backend/app/prediction/services/recurrence_prediction_service.py`.

The current trend implementation counts individual historical and live complaints. Change recurrence assessment to count distinct physical incident episodes.

Use confirmed resolution events to distinguish:

- Multiple simultaneous reports of one ongoing issue.
- Reopening because the original repair failed.
- A genuinely independent incident after an earlier repair.

Retain separate report-volume statistics because they are useful for assessing community impact.

Add localized spatial and temporal clustering with actual case IDs, incident IDs, dates and safe administrative geography.

Produce uncertainty-aware possible root-cause hypotheses and preventive inspection proposals for officer review.

Use historical datasets as evidence, never as guaranteed causal proof.

Extend the existing supervisor trend dashboard and incident risk view.

Acceptance: ten reports of one leak do not generate ten recurrence events, while independently occurring leaks after recorded repairs support a preventive inspection recommendation.

## 10. Civic community platform

Extend the existing public nearby-issues page at `01_Source_Code/Frontend/src/app/track/explore/page.tsx`.

Add a dedicated original community feed integrated with the same IncidentService and canonical incident records.

Create only the missing interaction tables:

- Community votes.
- Independent citizen confirmations.
- Comments.
- Moderation flags.
- Incident follows.

Use verified citizen IDs with database uniqueness constraints and privacy-safe public pseudonyms.

Features:

- Nearby, trending and unresolved incidents.
- Recently resolved incidents.
- Category and locality filters.
- Public-safe incident photos.
- Department ownership.
- Public incident timelines.
- Upvotes.
- Independent issue confirmations.
- Comments.
- Additional evidence submissions.
- False-report flags.
- Follow/unfollow.
- Personal grievance tracking links visible only to authorized citizens.

Maintain separate metrics for popularity, independent confirmation, evidence confidence, severity and official verification.

Do not treat votes as proof. Do not let popularity override urgent policy rules.

Do not automatically delete or reject grievances due to downvotes or flags.

Allow moderators to review suspicious content using safe reasons and audit trails.

Sensitive cases must remain private and unavailable in the public feed.

Never publish raw citizen photos without appropriate privacy handling, including removal of unnecessary metadata and review of identifying content.

## 11. Integration tests and demonstration

Extend the existing backend and frontend test suite rather than replacing it.

Relevant existing tests include:

- `test_phase4_master_data_policy_api.py`
- `test_execution_review_postgres.py`
- `test_rag_duplicate_and_incidents.py`
- `test_prediction_services_and_scenarios.py`
- `test_phase8_channels_notifications_security.py`
- `test_postgres_locking.py`
- `test_observability_api.py`
- `test_phase9_stage_c_hardening.py`
- `frontend_contracts.test.ts`

Add automated tests covering all seven compulsory demo checks, token expiration, ownership verification, concurrent retries, policy activation, work-order idempotency, dependencies, transfer loops, photo similarity, public privacy and community moderation.

Run:

- Backend Ruff checks.
- Backend mypy checks.
- Backend pytest with PostgreSQL integration tests.
- Frontend lint.
- Frontend typecheck.
- Frontend tests.
- Frontend production build.

Do not weaken existing tests. Use a disposable test database and synthetic data. Do not contact real officials or send messages to real citizens.

Create a deterministic end-to-end demonstration with mock providers and a simulated clock.

Update `progress.md`, relevant architecture documents and an extension compliance matrix after each completed phase.

## Final deliverables

Provide working code, additive migrations, tests, local setup instructions, demonstration steps and known limitations.

Keep the original application recognizable and operational.

Report each requirement as complete only when its actual backend behavior, necessary frontend integration and acceptance tests are present.

If a phase is blocked by missing organizer files or incompatible assumptions, document the precise blocker instead of inventing functionality.