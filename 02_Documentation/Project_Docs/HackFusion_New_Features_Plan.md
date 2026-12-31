# HackFusion — New Feature Implementation Plan

> **Historical document.** Plan for the district hierarchy, written before it was built. For the current state, read the [README](../README.md) and the [judging guide](../JUDGING_GUIDE.md).

## Administrative hierarchy, jurisdiction-aware routing, fair officer assignment, role-based operations, citizen feedback, and nearby civic issues

> **Purpose:** Implement the additional capabilities described in `HACKFUSION_CONTEXT.md` in the existing HackFusion/TakrarSetu repository.
>
> **Implementation approach:** This is an extension of the current application, not a rebuild. Inspect the repository first, reuse existing code, and implement only the features and integration points specified in this plan.
>
> **Functional requirement:** All features must work with persisted data and real backend behaviour. Do not use fabricated operational values, hardcoded dashboard metrics, fake officers, invented government mappings, dummy map markers, or placeholder actions.
>
> **Prototype constraint:** Do not build staff/department login or production authentication. Use a clearly labelled prototype persona/context selector, with backend-enforced scope checks. This selector is for demonstration only and must not be presented as production authentication.

- Repository: https://github.com/krushnasaruk/HackFusion
- Product context: `HACKFUSION_CONTEXT.md`
- Keep the current project branding and technology stack unless the repository audit establishes a specific reason to change them.

---

# 1. Scope

Implement these new capabilities:

1. Configurable administrative geography for rural and urban areas.
2. Government offices represented separately from geographic administrative units.
3. Correct jurisdiction and responsible-office resolution using both location and service/category responsibility.
4. Officer eligibility and deterministic workload-aware assignment.
5. Six prototype personas with backend-enforced role, jurisdiction, and action scopes.
6. Role-specific officer, supervisor, authority-head, Collector, and system-admin workspaces.
7. Fair workload and service-performance analytics.
8. Citizen feedback and ratings after eligible resolution.
9. Privacy-protected nearby civic issue discovery through a map or aggregated list.
10. Integration of these features with the existing grievance lifecycle.

## 1.1 Existing functionality to preserve

The repository is expected to contain the core grievance-processing foundation from the earlier implementation: citizen intake, Telegram/web channels, multilingual handling, complaint confirmation and tracking, category/department master data, deterministic sensitive-case policy, RAG, duplicate/incident handling, SLA workflows, case updates and resolution, notifications/work orders, audit records, and observability.

**Do not rebuild these capabilities.** Inspect the actual repository and reuse the existing implementations. Modify them only where a new feature in this plan requires a specific integration or correction.

Do not create parallel complaint services, lifecycle state machines, notification systems, policy engines, RAG pipelines, dashboards, or AI orchestrators.

---

# 2. Mandatory coding-agent instructions

## 2.1 Audit before implementation

Before changing code:

1. Inspect the current branch, commit, and working-tree state.
2. Locate existing models, migrations, services, API routes, frontend components, background jobs, and tests related to each feature in this plan.
3. Classify each requirement as `EXISTS`, `EXTEND`, `REPAIR`, `MISSING`, or `BLOCKED_BY_DATA`.
4. Identify existing components that can be reused unchanged.
5. Identify the actual source data available for geography, offices, responsibility mappings, and officer rosters.
6. List missing authoritative data rather than inventing it.
7. Return a concise implementation inventory and dependency order before coding.

## 2.2 Reuse-first rules

- Extend existing models and services wherever possible.
- Add a new table, route, service, or component only when the current implementation cannot safely support the requirement.
- Do not introduce microservices, another frontend, ORM, queue, AI framework, mapping provider, or analytics platform without a demonstrated need.
- Preserve existing API contracts where possible. Update every dependent caller and test when a change is unavoidable.
- Use new Alembic migrations for schema changes; do not rewrite applied migrations.
- Do not refactor unrelated modules.
- Keep the existing working tests and add tests for new behaviour.
- Update the project's existing progress documentation with changed files, migrations, actual commands/results, and blockers.

## 2.3 No dummy-value policy

- Do not hardcode office names, staff names, administrative locations, jurisdiction mappings, category responsibility, SLA values, staff workloads, ratings, chart values, map markers, or operational statistics.
- Do not invent official Nanded or Maharashtra administrative relationships.
- Do not create random officers to make assignment or dashboards appear populated.
- Do not report a successful assignment unless an eligible officer was actually selected and the assignment was persisted.
- Do not report a successful notification or work-order dispatch unless the configured integration or functioning mock receiver confirms it.
- Do not automatically insert synthetic operational records.
- Synthetic fixtures may be used only in isolated tests or a clearly labelled demo-seed environment/command.
- Never silently substitute test fixtures for operational data.
- If verified source data is missing, show an honest empty or configuration-required state and record the blocker.
- Every metric must be calculated from persisted records and have a documented definition, time period, scope, and sample size.

## 2.4 Prototype persona selection — no login

Support the following personas:

- `CITIZEN`
- `LOCAL_OFFICER`
- `LOCAL_SUPERVISOR`
- `AUTHORITY_HEAD`
- `COLLECTOR`
- `SYSTEM_ADMIN`

Do not implement login screens, passwords, password reset, staff registration, OAuth, or a production identity provider.

Use the current prototype context mechanism if one exists. Extend it only as needed to select a configured demo persona and its assigned scope. The backend must resolve the demo principal and enforce every read and write. Do not trust arbitrary role names, office IDs, department IDs, or scope arrays supplied by the browser.

Display a clear notice: `DEMO MODE — NOT PRODUCTION AUTHENTICATION`.

Keep the demo-principal source separate from authorization rules so production authentication can be added later without rewriting business services.

---

# 3. Phase 0 — Repository and source-data audit

**Goal:** Establish what already exists and what must actually be added.

### Tasks

- Inspect existing models and migrations for locations, offices, jurisdiction, staff, assignments, feedback, and public issue data.
- Inspect APIs and frontend screens for geography, assignment, role context, dashboards, feedback, and maps/lists.
- Identify hardcoded dashboard values, mock API responses, placeholder map items, and nonfunctional controls.
- Inventory relevant datasets: file, schema, source, date/version, row counts, and whether the data is authoritative or synthetic.
- Identify the currently implemented demo persona/scope logic.
- Identify which existing services can be reused.
- List missing official datasets and configuration required by the remaining phases.
- Produce a feature-to-code matrix and minimal implementation task list.

### Acceptance criteria

- Every requirement in this plan has a verified status.
- Existing implementation points and reusable components are identified.
- Missing official data is listed explicitly.
- No unrelated rebuild or refactor is proposed.
- No feature implementation begins until this audit is complete.

---

# 4. Phase 1 — Administrative geography and office model

**Goal:** Represent geographic areas and operational service offices as separate concepts.

Extend the current location model if it can support the required hierarchy. Create new models only where genuinely necessary.

## 4.1 Administrative units

Support configurable parent-child relationships and, where verified data provides them:

- Stable official code/identifier.
- Name and display name.
- Unit type, such as district, taluka, Gram Panchayat, village, municipal body, zone, ward, or locality.
- Parent administrative unit.
- Rural/urban classification or structure.
- Optional verified boundary/geometry reference.
- Effective dates and active status.
- Data source, source version, and verification status.

Do not assume every area uses the same hierarchy. Rural and urban structures may differ.

## 4.2 Offices

An office is an operational unit responsible for service delivery, not automatically a geographic unit.

Represent only the fields supported by verified data, such as:

- Stable office code and name.
- Department/authority relationship.
- Office type.
- Parent office/authority if the source defines one.
- Active status and effective dates.
- Source and verification status.

An office may serve multiple administrative units. An administrative unit may have multiple responsible offices for different services.

## 4.3 Responsibility mappings

Represent the relationships explicitly:

- Office to administrative-unit/jurisdiction mapping.
- Office to department/authority.
- Office to category/subcategory/service responsibility.
- Effective dates and source/version.
- Primary/secondary responsibility only where supported by approved data.

Reuse the existing category and department master data. Do not create duplicate masters.

## 4.4 Import and validation

Reuse the existing import framework. Add only missing validation:

- Dry-run import report.
- Idempotent import.
- Source/version/checksum and import timestamp.
- Row counts and rejected-row details.
- Foreign-key and duplicate checks.
- Orphan and parent-cycle detection.
- Conflicting jurisdiction/responsibility detection.

Preserve original source files. Never guess missing official rows.

### Acceptance criteria

- Configurable rural and urban hierarchies are supported.
- Offices and geographic units are separate entities.
- Office-to-area and office-to-service relationships support multiple mappings.
- Imported data has traceable provenance.
- Invalid or ambiguous records are reported rather than silently activated.
- Existing complaint and category records remain intact.

---

# 5. Phase 2 — Jurisdiction resolution and responsible-office routing

**Goal:** Select the office responsible for both the complaint's location and its category/service.

Do not use nearest-office selection as the routing authority.

## 5.1 Resolution workflow

For a submitted complaint:

1. Read the reported location and its verification/confidence state.
2. Resolve it to a stored administrative unit using verified codes, approved lookup data, or citizen selection.
3. Resolve the parent administrative chain.
4. Validate category/subcategory against the existing official category master.
5. Resolve the responsible department/authority using existing mappings.
6. Find offices whose service responsibility covers the category and whose jurisdiction covers the resolved area.
7. Apply the existing deterministic policy checks.
8. Return the responsible office candidate(s), mapping source/version, resolution status, and explanation.
9. Continue to officer assignment only when routing is unambiguous and permitted.

## 5.2 Ambiguous or missing location

- Ask the citizen a short clarification in their selected language.
- Preserve the original free-text location.
- Offer verified administrative-unit selection when available.
- If location remains unresolved, use the existing triage flow or extend it minimally.
- If the location is known but service responsibility is unclear, send it to an authorized triage queue.
- Never guess a jurisdiction or dispatch to an unrelated office.

## 5.3 User interface and APIs

Reuse the current citizen draft and complaint detail pages.

Add only the missing information:

- Citizen: location clarification/selection.
- Staff: resolved administrative chain, responsible office, and routing explanation.
- Supervisor: unresolved-routing/triage queue.
- System admin: mapping validation and coverage status.

### Acceptance criteria

- Routing uses official category + service responsibility + geographic jurisdiction.
- Ambiguous/unmapped cases enter clarification or triage.
- The nearest office is not selected merely because it is nearest.
- Routing explanations refer to actual persisted mappings.
- A manipulated API request cannot force assignment to an unrelated office.
- Tests cover rural, urban, missing, ambiguous, and conflicting mappings.

---

# 6. Phase 3 — Officer eligibility and fair workload-aware assignment

**Goal:** Assign complaints to multiple eligible officers fairly using actual staff configuration and persisted workload.

This must be deterministic backend logic, not an LLM choice.

## 6.1 Officer data

Reuse the existing staff/user model if possible. Extend it only to represent missing data:

- Active/inactive status.
- Office and administrative-scope assignment.
- Category/service permissions or expertise, when maintained.
- Availability/shift status, only when supplied by a real source or explicitly configured.
- Capacity/workload limit.
- Existing assignments and weighted open workload.

Do not invent officer identities, skills, availability, or shifts. If the roster is incomplete, the system must report that eligibility cannot be determined.

## 6.2 Eligibility filters

An officer is eligible only when they:

- Are active.
- Are assigned to the responsible office or explicitly permitted scope.
- Are authorized for the category/service.
- Are available under configured rules, if availability is used.
- Have not exceeded configured capacity, unless an authorized override is recorded.

Eligibility is a hard filter. Ranking cannot make an ineligible officer eligible.

## 6.3 Assignment ranking

Use persisted and configured signals where available:

- Open complaint workload.
- Case priority/severity and effort where reliable.
- Case age and SLA risk.
- Capacity and availability.
- Category/service expertise.
- Recent assignment distribution.
- Continuity for an existing incident when appropriate.

Document the formula/rules and make configuration explicit. Prefer a simple explainable algorithm over unnecessary complexity. Use deterministic tie-breaking.

## 6.4 Assignment execution

1. Resolve the responsible office.
2. Build the eligible officer pool.
3. Exclude ineligible officers.
4. Rank eligible officers using configured rules.
5. Select the appropriate officer.
6. Persist assignment and assignment history transactionally.
7. Create the existing audit/status event.
8. Trigger the existing notification flow where appropriate.

Record the selected officer, timestamp, eligible candidate references, rule/configuration version, ranking explanation, automatic/manual indicator, and override actor/reason. Keep staff-only information out of citizen views.

## 6.5 No eligible officer

If no eligible officer exists:

- Keep the complaint in `UNASSIGNED` or the existing equivalent state.
- Keep the responsible office visible.
- Record why assignment failed.
- Notify the responsible supervisor using the existing notification service.
- Display the case in an unassigned queue.
- Permit only a scoped supervisor to assign/reassign with a reason.
- Never assign randomly or bypass eligibility silently.

## 6.6 Reassignment

- Require a permitted actor and reason where configured.
- Preserve the previous assignment in history.
- Keep linked incident grievances individually traceable.
- Do not assign all incident complaints to one officer if that exceeds capacity.

### Acceptance criteria

- Multiple eligible officers can serve one office/area.
- Assignment uses actual persisted workload and configured eligibility.
- Results are deterministic and explainable.
- Ineligible officers are never selected.
- Empty eligible pools create an unassigned case and supervisor alert.
- Overrides are permission-checked and audited.
- Retries do not create duplicate assignments.
- Tests cover capacity, availability, expertise, fairness, tie-breaking, no candidates, and overrides.

---

# 7. Phase 4 — Six prototype personas and backend scope enforcement

**Goal:** Support the six operational personas without building login.

| Persona | Expected view | Allowed scope |
|---|---|---|
| `CITIZEN` | Own complaints, tracking, feedback, nearby public issues | Own complaints and public projection only |
| `LOCAL_OFFICER` | Assigned queue and case workspace | Assigned cases and explicitly permitted office/case scope |
| `LOCAL_SUPERVISOR` | Local queues, team workload, unassigned cases | Configured local office/administrative scope |
| `AUTHORITY_HEAD` | Department/authority queues and performance | Configured authority and assigned jurisdictions |
| `COLLECTOR` | District oversight and aggregates | Configured district; sensitive detail remains restricted |
| `SYSTEM_ADMIN` | Data, configuration, and integration health | Administrative operations with audit |

Reuse the existing prototype department selector where practical. Extend the current context mechanism rather than creating a new authentication system.

Configure allowed demo principals and their scopes in controlled configuration or seed data. Resolve the principal server-side. Do not accept arbitrary role, department, office, or scope IDs from the client.

Create/extend a backend action matrix covering:

- list/read complaint;
- view sensitive content or identity;
- add notes;
- assign/reassign;
- update status;
- create work order;
- propose resolution;
- approve/close;
- reopen;
- escalate;
- view analytics;
- manage administrative data/configuration.

Authorization must consider role, office, department, administrative jurisdiction, assignment, sensitivity, and requested action. A local officer must not gain district-wide access by changing a URL, ID, query parameter, or request body.

### Acceptance criteria

- All six personas work in the prototype.
- Every query and mutation is scope-checked on the backend.
- Unauthorized/out-of-scope access is rejected.
- Sensitive identity remains restricted.
- Admin operations are audited.
- No login or production authentication is added.
- Demo-mode limitations are visible in the UI and documentation.

---

# 8. Phase 5 — Role-specific operational workspaces

**Goal:** Extend the existing Next.js application using shared queues, complaint details, filters, tables, charts, and design components. Do not build separate frontend applications for each role.

## 8.1 Local officer

Show:

- My assigned complaints.
- New assignments and cases requiring action.
- Due-soon, at-risk, and overdue cases.
- Category, priority, jurisdiction, and responsible office.
- Assignment and work-order details.
- Investigation notes and evidence references.
- Permitted status actions and resolution proposal.
- Existing AI summary, confidence, policy outcome, and similar-case evidence where authorized.

## 8.2 Local supervisor

Within the configured local scope, show:

- Received/open/unassigned/in-progress/waiting/escalated/resolved/reopened counts.
- SLA risk and overdue backlog.
- Workload by officer and office.
- Capacity/availability only when actual values are maintained.
- Time to first response and time to resolution.
- Dispute/reopen rates.
- Recurring categories/incidents.
- Cases with no eligible officer.

Allow authorized assignment/reassignment, investigation oversight, and escalation through existing workflows.

## 8.3 Authority head

Within the configured authority, show:

- Backlog by office and administrative unit.
- Department SLA performance.
- Cases waiting for inter-office action.
- Recurring service issues.
- Workload/capacity imbalance.
- Escalations requiring authority action.
- Trends over time.

## 8.4 Collector

Within the configured district, show:

- Complaint volume by taluka/local body, office, department, category, and period.
- Open, overdue, high-priority, and escalated backlog.
- SLA compliance and resolution-time distributions.
- Department and local-unit bottlenecks.
- Recurring incidents across areas.
- Workload imbalance.
- Feedback trends with sample sizes and limitations.

Sensitive detail must remain restricted. Aggregated oversight does not grant unrestricted access to all personal information.

## 8.5 System admin

Extend the current admin workspace with actual operational state for:

- Geography and office imports.
- Mapping validation and unresolved relationships.
- Officer roster completeness.
- Eligibility/capacity configuration.
- Assignment rule version.
- Public issue visibility settings.
- Feedback settings.
- Worker/job status.
- Notification and webhook delivery failures.
- Observability health.

A green status must reflect a successful real check.

## 8.6 Citizen experience

Reuse the existing citizen portal and tracking workflow. Verify/add only what is missing:

- Clear landing information about supported services/region.
- Report a problem, Track a complaint, and Explore local issues entry points.
- Language selection and privacy explanation.
- Secure access to own complaints.
- Citizen-visible timeline only.
- Safe department/office and SLA information.
- Clarification response flow.
- Post-resolution feedback.

Never expose internal notes, staff-only data, raw audit payloads, sensitive attachments, or unredacted AI traces.

### Acceptance criteria

- Each view shows persisted data from the backend.
- Backend enforces scope for all data and actions.
- Metrics link to authorized filtered records.
- No hardcoded dashboard metrics or fake staff records exist.
- Loading, empty, error, retry, responsive, and data-freshness states work.
- Every visible action is functional or clearly disabled with a reason.

---

# 9. Phase 6 — Fair workload and service-performance analytics

**Goal:** Provide useful operational intelligence without unfair staff rankings. Reuse existing analytics/SLA infrastructure.

Verify or add metrics supported by real records:

- Complaint volume by time and administrative scope.
- Open/unassigned/in-progress/waiting/escalated/resolved/reopened counts.
- Time to first response.
- Average and median resolution time.
- SLA compliance, risk, and breach counts.
- Weighted open workload and assignment distribution.
- Unassigned rate.
- Dispute/reopen rate.
- Recurring incident/category trends.
- Feedback ratings and sample size.

Do not rank staff or locations using only closure totals, raw resolution speed, or star ratings.

Where actual data exists, account for case complexity, severity/urgency, affected population, applicable category-specific SLA, time waiting on external dependencies, reopens, and data completeness. If these inputs are unavailable, disclose the limitation rather than inventing weights.

For every metric document:

- SQL/business definition.
- Included and excluded states.
- Date range/timezone.
- Scope filter.
- Numerator and denominator.
- Reopened/reassigned handling.
- Sample size.
- Data freshness timestamp.

### Acceptance criteria

- Metrics reconcile with database queries for the same scope and period.
- Incomplete data produces an honest insufficient-data state.
- Drill-downs preserve authorization scope.
- Feedback and comparisons show sample sizes and definitions.
- No fabricated chart values, scores, or rankings exist.

---

# 10. Phase 7 — Citizen resolution feedback and ratings

**Goal:** Let citizens rate their service experience after eligible closure without confusing a rating with a complaint dispute.

### Workflow

1. The existing grievance workflow reaches an eligible resolved/closed state.
2. The existing notification service requests feedback.
3. The citizen opens a secure feedback view.
4. They submit a simple rating, optional comment, and optional reason tags.
5. The feedback is linked to the grievance and verified citizen/channel identity.
6. Authorized staff can view the response; dashboards show safe aggregates.
7. A low rating may create a configured review signal, but must not silently change complaint status.
8. Dispute remains a separate action using the existing reopen workflow.

### Safeguards

- One submission per eligible grievance/citizen, with an explicitly documented edit policy.
- Secure ownership/access validation.
- No rating of arbitrary references by unrelated users.
- Private comments are not published publicly.
- Validate and rate-limit feedback.
- Raw star ratings are not the sole basis for staff performance evaluation.

### Acceptance criteria

- Feedback appears only after eligible closure.
- Citizen ownership is verified.
- Duplicate submissions are prevented.
- Feedback is persisted and visible to authorized roles.
- Low ratings create only the configured review signal.
- Feedback never silently changes case state.
- Dispute still reopens the same grievance through the existing process.

---

# 11. Phase 8 — Nearby civic issues map or aggregated list

**Goal:** Let citizens discover local civic issues without exposing complainant identity or private grievance content.

## 11.1 Data prerequisite

Do not build a map until verified geographic data, approved public categories/statuses, safe location precision, and minimum aggregation rules exist.

If coordinates/boundaries are unavailable, use a safe aggregated list only if it can meet the privacy rules. Otherwise keep the feature disabled and explain why. Never fabricate map markers.

## 11.2 Public data projection

Expose only approved fields, such as:

- Broad civic category.
- Approximate administrative area.
- General public status.
- Approximate reporting period/last public update.
- Safe incident/group association, where appropriate.

Never expose citizen name, phone, Telegram/account ID, exact home address, precise complainant coordinates, private attachments/notes, sensitive allegations, internal IDs, or links to private complaint records.

## 11.3 Privacy rules

- Use approved area-level aggregation or generalized locations.
- Enforce minimum-count thresholds on the backend.
- Suppress groups small enough to identify a complainant.
- Exclude sensitive/identity-hidden categories as required.
- Prevent query parameters and filters from bypassing privacy rules.
- Label entries as citizen-reported/under verification where appropriate.
- Use a separate allowlisted public API/projection rather than exposing raw complaint records.

The product owner must approve location precision and aggregation thresholds. Do not invent these values silently.

## 11.4 UI

Reuse the existing design system. Provide filters for category, public status, period, and supported area. Explain the map legend/counts. Provide a mobile-friendly list fallback. Do not link public items to private complaint details.

### Acceptance criteria

- API returns only allowlisted fields.
- Sensitive and identity-hidden complaints are excluded as required.
- No exact complainant location or identity is exposed.
- Aggregation/location precision is enforced server-side.
- Data comes from persisted records and verified geographic sources.
- Missing data produces an honest empty/disabled state, not sample markers.

---

# 12. Phase 9 — Integrate with the existing grievance lifecycle

**Goal:** Extend the current state machine. Do not create a parallel complaint lifecycle.

Inspect existing statuses and reuse equivalent states. Add only missing concepts needed for:

- Draft and submitted.
- Triage/classification.
- Needs information.
- Human review.
- Unassigned.
- Assigned and in progress.
- Waiting/blocked.
- Escalated.
- Resolution proposed.
- Resolved/closed.
- Disputed/reopened.

Exact names can remain as currently implemented if they have equivalent semantics.

Requirements:

- Enforce valid transitions in backend services.
- Require actor, scope, and action permission.
- Record reasons for reassignment, override, and escalation where configured.
- Preserve assignment and status history.
- Keep incident grouping independent from individual grievance status.
- Separate citizen-visible events from staff-only events.
- Derive feedback eligibility and public visibility through their own policy checks.
- Preserve existing sensitive-case protections on every new path.

### Acceptance criteria

- No second state machine exists.
- Existing lifecycle features continue to work.
- Invalid transitions are rejected.
- Successful transitions persist audit/status events.
- Existing notification behaviour is reused.
- Sensitive-case restrictions cannot be bypassed by new endpoints.

---

# 13. Phase 10 — Admin data quality and operational configuration

Extend the existing system-admin workspace; do not create a second admin application.

Expose actual status for:

- Administrative-unit import and validation.
- Office/service responsibility mappings.
- Unmapped/conflicting jurisdictions.
- Officer roster completeness.
- Office/category eligibility.
- Capacity/availability configuration.
- Assignment rule version.
- Public visibility and aggregation settings.
- Feedback eligibility/edit policy.
- Analytics definitions and data refresh time.

Configuration changes must be persisted and audited. Invalid mappings must not become active. Empty source tables must not be disguised with sample rows.

### Acceptance criteria

- Admin can inspect actual data and validation errors.
- Configuration changes are auditable.
- Health indicators are backed by real checks.
- Missing configuration is clearly reported.

---

# 14. Testing requirements

Extend the current test suites.

## Geography and data imports

- Rural and urban hierarchy structures.
- Invalid parent cycles, duplicate codes, orphan units.
- One office serving multiple areas.
- Multiple offices serving one area for different categories.
- Missing/conflicting service mappings.
- Effective-date changes.
- Idempotent import and rejected-row report.

## Jurisdiction resolution

- Correct category + location + office mapping.
- Nearest but responsible-for-nothing office is not selected.
- Ambiguous location asks for clarification.
- Unknown location enters triage.
- Known location with unknown service responsibility enters triage.
- Manipulated API request cannot force an unrelated office.

## Assignment

- Multiple eligible officers.
- Inactive, wrong-scope, and wrong-category officers excluded.
- Capacity/availability handling.
- Workload ranking and deterministic tie-break.
- No eligible officer.
- Authorized manual override with reason.
- Unauthorized reassignment rejected.
- Retry/idempotency.

## Personas and dashboards

For all six personas, verify permitted reads/actions and denied out-of-scope operations. Test sensitive identity access, URL/body/query tampering, data scopes, metric/database reconciliation, empty datasets, and rating sample sizes.

## Feedback and public issues

- Feedback eligibility and ownership.
- Duplicate feedback prevention.
- Feedback does not silently alter status.
- Dispute still reopens the complaint.
- Sensitive/identity-hidden data excluded from public results.
- Aggregation and location generalization.
- No address/coordinates/private notes in public API.
- Filters cannot bypass privacy.
- No map markers when data is missing.

---

# 15. Required end-to-end scenarios

## Scenario A — Correct office and fair officer assignment

A citizen submits and confirms a complaint through an existing channel. Verified location and service data resolve the responsible office. The system finds multiple eligible officers and selects one using actual configured workload/capacity rules. Assignment history and explanation persist. The officer handles the complaint using the existing workspace. The citizen tracks it and confirms or disputes the result.

## Scenario B — Ambiguous location or no eligible officer

The system asks for clarification or uses triage instead of guessing. Once the responsible office is known, if no eligible officer exists, the complaint remains unassigned, the reason is persisted, and the supervisor sees an actionable queue item/alert. An authorized supervisor can override with a reason.

## Scenario C — Sensitive complaint

The existing policy engine sends the complaint to human review. Unauthorized personas cannot access protected identity/content. The public issue view excludes it. No AI/system action can auto-close it.

## Scenario D — Supervisor and district oversight

Use actual complaint records across configured scopes. A local supervisor sees only their scope, an authority head sees their authority, and the Collector sees district aggregates. Metrics match persisted data; no invented officers or workload values are shown.

## Scenario E — Public issue awareness and feedback

Eligible non-sensitive complaints with approved geographic data appear in a privacy-safe aggregate/list/map. A citizen receives a feedback request after eligible closure and submits one response. Feedback appears in authorized analytics. Dispute remains a separate action and reopens the same grievance.

---

# 16. Required source data — do not guess

| Input | Used for | If missing |
|---|---|---|
| Official administrative hierarchy and codes | Geography/routing | Do not invent; keep affected routing incomplete |
| Verified rural/urban relationships | Hierarchy | Do not assume a universal structure |
| Official offices and authority relationships | Responsible office | Do not guess an office |
| Office/category/service responsibility | Routing | Use triage if unresolved |
| Office/jurisdiction mapping | Routing | No nearest-office fallback |
| Officer roster and office assignments | Eligibility | Keep case unassigned without a valid pool |
| Officer category skills | Eligibility | Do not invent skills |
| Capacity and availability | Workload balancing | Do not claim capacity-aware assignment without real configuration |
| Official SLA values | Deadlines and analytics | Reuse verified existing values |
| Geographic boundaries/coordinates | Public map | Use safe list or disable map |
| Approved public categories/statuses | Public projection | No public exposure until approved |
| Aggregation threshold/location precision | Privacy | Obtain approval; do not silently choose |
| Feedback eligibility/edit policy | Feedback | Obtain a product-owner decision |
| Metric definitions | Analytics | Define and test before displaying |

The audit must identify which required files/data already exist and request only missing sources.

---

# 17. Explicitly out of scope

Do not add these as part of this plan:

- Staff/department login, passwords, or production authentication.
- Rebuilding existing intake, Telegram, RAG, policy, duplicate detection, SLA, work orders, notifications, audit, or observability from scratch.
- Replacing the current technology stack.
- New microservices or separate frontend applications for each role.
- A second AI orchestration framework.
- LLM-based officer selection where deterministic assignment is appropriate.
- New live WhatsApp/SMS/email channels.
- Advanced GIS heatmaps before the privacy-safe base projection works.
- Advanced workforce scheduling beyond required eligibility/capacity/fairness.
- Unrelated branding or visual redesign.
- New paid providers/infrastructure without a confirmed requirement.
- Synthetic data in the operational database to make screens look populated.

---

# 18. Definition of done

## Geography and routing

- [ ] Configurable rural/urban administrative hierarchy works.
- [ ] Offices are distinct from administrative units.
- [ ] Responsibility/jurisdiction mappings have verified provenance.
- [ ] Imports validate and are idempotent.
- [ ] Complaints route using category + service responsibility + geography.
- [ ] Ambiguous/unmapped cases use clarification or triage.

## Assignment

- [ ] Officer eligibility uses actual office/scope/category data.
- [ ] Assignment uses persisted workload and configured capacity/availability where available.
- [ ] Assignment is deterministic and explainable.
- [ ] No eligible officer results in an unassigned item and supervisor alert.
- [ ] Manual override is scoped, reasoned, and audited.
- [ ] Retries do not duplicate assignments.

## Personas and dashboards

- [ ] Six demo personas work.
- [ ] No login/authentication system has been added.
- [ ] Backend enforces all persona scopes.
- [ ] Officer, supervisor, authority-head, Collector, and admin workspaces use real data.
- [ ] Citizen tracking remains secure.
- [ ] No hardcoded dashboard metrics, fake officers, or dead controls remain.

## Analytics and feedback

- [ ] Metric definitions are documented and reconciled with database results.
- [ ] Fairness limitations and sample sizes are visible.
- [ ] Eligible citizens can submit feedback securely once.
- [ ] Feedback cannot silently change grievance status.
- [ ] Dispute uses the existing reopen workflow.

## Nearby issues and privacy

- [ ] Public issue data uses a separate allowlisted projection.
- [ ] Sensitive/identity-hidden cases are excluded where required.
- [ ] Exact identity, address, coordinates, and private notes are never exposed.
- [ ] Aggregation/location precision is enforced server-side.
- [ ] Map/list uses persisted data and verified geography.
- [ ] Missing data shows an honest empty/disabled state.

## Quality

- [ ] Existing regression tests still pass.
- [ ] New backend/frontend tests pass.
- [ ] Scope and privacy negative tests pass.
- [ ] All five end-to-end scenarios pass.
- [ ] Progress documentation contains actual commands, results, and blockers.
- [ ] Prototype limitations are disclosed.

---

# 19. First task for the coding agent

**Execute Phase 0 only. Do not start implementation in the audit task.**

Return:

1. Current branch, commit hash, and working-tree status.
2. Requirement-to-code matrix for this plan.
3. Existing components that can be reused unchanged.
4. Components needing a specific extension or repair.
5. Genuinely missing components.
6. Existing geography, office, responsibility, and staff datasets with provenance/status.
7. Exact source data missing for jurisdiction and assignment.
8. Hardcoded/mock values and dead controls found.
9. Minimal migration/API/UI changes in dependency order.
10. Test commands and actual pass/fail output.

After the audit is reviewed, implement Phase 1 only. Verify its acceptance criteria before starting Phase 2. Continue sequentially.

---

## Final instruction

**Extend the existing working application; do not replace it.** Implement only the capabilities in this plan. Reuse current services and UI wherever they can satisfy the requirements. When verified data is missing, report the blocker. When a feature is not ready, show an honest unavailable state. A smaller implementation that performs real jurisdiction resolution and real officer assignment is better than a large dashboard filled with invented offices, staff, maps, ratings, and statistics.
