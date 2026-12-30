# TakrarSetu grievance hierarchy implementation

## Objective

Complete the citizen grievance lifecycle across backend and frontend using the intended hierarchy:

**Citizen → AI triage and jurisdiction routing → Local Officer → Local Supervisor → Authority Head → Collector**

Keep **System Admin** separate from grievance decisions. System Admin manages platform access, configuration and technical operations. AI may recommend category, department and routing; only deterministic policy and authorized backend services may make or execute decisions.

This is an implementation brief for the existing TakrarSetu architecture. Start by reading `AGENTS.md`, `docs/implementation/START_HERE.md`, `HANDOFF.md`, `STATUS.md`, `TASKS.md` and `DECISIONS.md`. Recheck the current branch, commit and worktree before coding. Treat the audit notes below as hypotheses to verify against the current checkout, not as permission to overwrite newer work.

## Existing implementation to reuse

- `ComplaintService`, `ComplaintWorkflowService` and `UnifiedChannelIntakeService` own the complaint lifecycle.
- `DeterministicPolicyEngine` evaluates authoritative policy; AI triage provides recommendations.
- `JurisdictionRoutingService` maps confirmed administrative units and department recommendations to active offices.
- `HierarchicalAuthorizationService` validates canonical roles, active assignments, office and jurisdiction scopes.
- `ComplaintExecutionService` stores action evidence and supervisorial reviews.
- `ComplaintEscalation` persists deadline and urgent-silence escalation events.
- Citizen resolution confirmation and dispute endpoints preserve the final citizen decision and reopening path.
- Existing Next.js complaint detail, supervisor queue and citizen tracking pages should be extended. Do not create a parallel complaint lifecycle.

## Audit findings to verify

The last read-only audit found these integration gaps. Confirm each in code and tests before changing it:

1. Intake routes to a department and office, while individual officer assignment is a separate operation and may not happen automatically or remain scoped to the confirmed local jurisdiction.
2. Canonical role and hierarchy models exist, but complaint routes still use legacy role and department checks in places. Canonical authorization is not consistently applied to complaint reads and mutations.
3. Evidence review exists, but some complaints can reach resolution proposal without a supervisor-approved action report when policy does not mandate evidence and no evidence was uploaded.
4. Authority Head and Collector have backend role/scope foundations but lack complete role-specific oversight queues and frontend experiences.
5. System Admin is currently admitted to some evidence-review decisions, conflicting with the separation of technical administration from grievance decisions.
6. Frontend session/navigation still centers on legacy `student`, `officer`, `supervisor`, and `admin` roles and does not provide the full canonical hierarchy experience.

## Implementation work

### HIER-01 — Canonical staff identity, assignments and authorization

Inspect canonical roles, JWT/session parsing, `user_assignments`, hierarchy repository, `require_canonical_roles`, existing staff login and prototype context behavior.

- Provide a secure, auditable path to provision and revoke Local Officer, Local Supervisor, Authority Head and Collector assignments. Do not let a user self-assign or elevate their role.
- Make the verified assignment, office and jurisdiction authoritative for staff permissions. Department codes and client-supplied unit IDs are not proof of access.
- Apply centralized hierarchical authorization to complaint lists, detail reads, reassignment, status changes, evidence, resolution proposal/review, work-order actions, escalation history and relevant analytics.
- Preserve legitimate legacy support only through an explicit compatibility adapter with tests; do not let legacy broad department scope bypass canonical jurisdiction scope.
- Keep System Admin access to technical administration. Do not treat it as a grievance reviewer or decision-maker.

**Accept when:** inactive, expired, structurally inconsistent and out-of-jurisdiction assignments fail closed; an officer cannot act outside their scope; a supervisor can review only within their assigned scope; Authority Head and Collector receive only their intended oversight access; System Admin cannot approve or decide grievance outcomes.

### HIER-02 — Intake triage, jurisdiction and officer assignment

- Preserve channel-agnostic intake. Record complaint location and confirmed administrative unit; validate the unit against the active hierarchy.
- Keep category identification and department selection as AI/policy recommendations and show their source to authorized staff.
- Resolve the correct rural Gram Panchayat/taluka or urban municipal office without crossing rural/urban boundaries.
- Assign a responsible Local Officer using active jurisdiction, department, availability and workload. If no eligible officer exists, retain the complaint in a visible unassigned queue with a reason; never silently mark it assigned.
- Let an authorized officer or authority correct department/owner routing with a required reason, history entry and notification. Recheck scope and prerequisites server-side.
- Preserve complaint ID, submission time, channel history, prior routing and audit trail during reassignment and live policy changes.

**Accept when:** an in-scope complaint routes to an eligible officer or a clear unassigned queue; wrong-area officers cannot see or take it; authorized corrections are auditable; recommendation and final assignment are distinguishable; replaying a request does not create duplicate assignments or work orders.

### HIER-03 — Mandatory Action-Taken Report and Local Supervisor review

- Require the Local Officer to submit an Action-Taken Report before any resolution proposal. It must include work performed, remarks and date/time; support documents and before/after photos when relevant to the work or active policy.
- Tie evidence to the complaint, submitter, upload time, evidence role and effective policy version. Keep raw evidence private to authorized reviewers.
- Require a different, authorized Local Supervisor to approve, reject, or return the report with a reason. Prevent self-review and stale-review approval after the complaint, evidence or policy changes.
- Only an approved report may be sent to the citizen as a proposed resolution. Apply this rule in the shared backend workflow so direct API calls and alternate channels cannot bypass the UI.
- Keep AI/photo comparison advisory; it cannot approve the report.

**Accept when:** proposal without a valid approved report is rejected for every complaint; required before/after evidence is enforced; reviewer decisions and reasons appear in audit history; stale evidence/policy and same-user review fail; officer can resubmit after changes are requested.

### HIER-04 — Authority Head and Collector oversight

- Provide an Authority Head queue scoped to the assigned rural authority or municipal body, including pending supervisor reviews, overdue/disputed cases, repeated reopenings and unresolved escalations.
- Provide a Collector district view of aggregate performance, major escalations, recurring issues and departmental delays, with access to complaint details only where the role and purpose authorize it.
- Connect durable escalation ownership and notifications to active, correctly scoped assignments. Show escalation level, trigger, owner, deadlines and history.
- Oversight must not silently replace the Local Officer or Local Supervisor decision path. Any permitted intervention must be an explicit, authorized and audited action.

**Accept when:** Authority Heads see only their jurisdiction; Collector oversight is district-bounded; metrics do not leak protected identities or evidence; escalation retries are idempotent; each intervention has actor, reason and audit history.

### HIER-05 — Citizen confirmation and safe closure

- Keep the citizen update tied to the supervisor-approved Action-Taken Report.
- Let the verified complaint owner confirm or dispute. A dispute reopens the same grievance and preserves history.
- Citizen silence, expired reminders or failed notification delivery must never count as agreement or close a complaint.
- Permit final closure only after explicit citizen confirmation and any configured supervisory sign-off; enforce this in backend state transitions.

**Accept when:** another citizen cannot confirm/dispute the case; a dispute reopens it; silence leaves it open; retries are idempotent; closure is rejected without required confirmation and approval.

### HIER-06 — Frontend role journeys

- Use canonical roles and verified assignment scope in frontend session state and route access.
- Build or adapt distinct experiences for Citizen, Local Officer, Local Supervisor, Authority Head, Collector and System Admin.
- Show the AI department recommendation separately from the authoritative assignment.
- Give officers a work/action-report form and evidence checklist; give supervisors a review queue with approve/reject/return and reasons; show higher-role oversight queues and escalation history; keep citizen confirmation/dispute clear and accessible.
- Hide unsupported actions in the UI, while treating backend authorization as authoritative.
- Keep mock/demo role switching unavailable in production and ensure it cannot grant real jurisdiction access.

**Accept when:** each role sees only its actions and data; unauthorized direct URLs/API calls remain denied; status and evidence are refreshed after actions; mobile and desktop layouts support the complete flow.

### HIER-07 — Regression coverage and docs

Add focused backend integration tests and frontend tests for the full lifecycle, permissions and failure paths. Use synthetic data and disposable PostgreSQL per repository rules. Add additive migrations only when needed; do not rewrite applied migrations.

Required end-to-end scenarios:

1. Citizen submits an in-jurisdiction complaint; AI recommends a department; deterministic routing assigns the correct office and an eligible Local Officer.
2. Wrong-jurisdiction officer cannot read, assign, upload evidence, propose resolution or review.
3. Local Officer submits complete evidence/report; another authorized Local Supervisor approves; citizen receives the proposal and confirms; closure succeeds.
4. Supervisor returns/rejects the report; no citizen proposal is sent; officer can revise and resubmit.
5. Missing required photo, stale evidence, changed policy, or self-review blocks approval/proposal.
6. Citizen disputes; the same complaint reopens and retains the report, review and history.
7. Silence and repeated worker runs never confirm or close the case.
8. Authority Head and Collector see correct scoped oversight; System Admin cannot make grievance decisions.
9. Retries and concurrent submissions create one assignment, report/review transition, notification and escalation record per idempotency key.

Run the relevant focused tests after each task. Then run the relevant backend and frontend regression suites, lint/type checks, migrations against a disposable database, and the existing demo where relevant. Record exact commands and results. Update `TASKS.md`, `STATUS.md` and `HANDOFF.md` immediately after each completed task. Do not weaken assertions or claim a task complete when its acceptance criteria have not passed.

## Suggested dependency order

1. HIER-01 canonical identity and authorization.
2. HIER-02 routing and officer assignment.
3. HIER-03 mandatory Action-Taken Report and supervisor review.
4. HIER-04 Authority Head and Collector oversight.
5. HIER-05 citizen confirmation and safe closure regression.
6. HIER-06 frontend role journeys (can proceed in parallel only after API contracts are stable).
7. HIER-07 integrated tests, documentation and release audit.

If existing `TASKS.md` already has equivalent tasks, refine or cross-reference those instead of creating duplicate task tracking. Put these in the repository's established checkpoint format and follow their stated dependencies.

## Out of scope

- Replacing the existing FastAPI, Next.js, PostgreSQL, policy, audit, realtime or notification architecture.
- Adding unverified real government identities or contacting real officials.
- Automatically committing, merging or pushing changes.
- Treating AI output, community votes, citizen silence or an uploaded file alone as proof that work is complete.

## Handoff prompt

> Read `AGENTS.md` and `docs/implementation/START_HERE.md`, `HANDOFF.md`, `STATUS.md`, `TASKS.md`, and `DECISIONS.md`. Inspect the current Git state and verify the audit findings in `docs/implementation/GRIEVANCE_HIERARCHY_IMPLEMENTATION.md` against the current code. Preserve existing work. Select the next unblocked hierarchy task, mark it in progress, implement it using existing services, run its focused acceptance tests, then update `TASKS.md`, `STATUS.md`, and `HANDOFF.md` before continuing. Do not bypass dependencies, weaken tests, or commit/push without authorization.
