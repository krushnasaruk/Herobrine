# HackFusion / TakrarSetu --- Rebuild & Completion Plan

> **Purpose:** Rebuild the HackFusion prototype into a reliable,
> end-to-end agentic grievance redressal system that satisfies every
> capability in the HackFusion 4.0 problem statement, reuses proven
> parts of the existing repository, and replaces weak or unreliable
> dashboard/frontend work.
>
> **Project principle:** **AI recommends. Deterministic policy decides.
> Backend services execute. Humans retain control over sensitive or
> uncertain cases.**

-   Problem statement: https://hackfusion.in/problem-statement
-   Existing repository: https://github.com/krushnasaruk/HackFusion
-   Product name currently used in the repository: **TakrarSetu**
-   Target scenario: grievance redressal for the Nanded district
    prototype
-   Delivery target: a demonstrable prototype using synthetic/local data
    and mock external integrations where real credentials are
    unavailable.

------------------------------------------------------------------------

## 1. Product vision --- what we are building and why

TakrarSetu is an AI-assisted, multilingual grievance redressal platform.
A citizen should be able to describe a civic or institutional problem
naturally, through Telegram or the web, in Marathi, Hindi, or English.
The system should understand the complaint, ask for missing information,
prepare a structured grievance, and ask the citizen to confirm it before
creating a ticket.

After submission, the platform should use official category and
department data, historical cases, policy rules, and predictive signals
to:

1.  classify and route the grievance to the correct department;
2.  retrieve relevant historical cases as evidence;
3.  identify related or duplicate reports without losing individual
    complaints;
4.  determine whether the case can follow an eligible automated workflow
    or requires human review;
5.  estimate SLA breach risk and raise alerts before deadlines are
    missed;
6.  create work orders, dispatch mock webhooks, and send status
    notifications;
7.  let the citizen accept or dispute a proposed resolution; and
8.  preserve an auditable record of every important action and AI
    decision.

### Why this is being built

Traditional grievance portals often stop after accepting a form. They
leave classification, dispatch, follow-up, escalation, and communication
to manual processes. TakrarSetu should demonstrate a complete
operational loop rather than a chatbot that only generates text.

The prototype must prove that an AI-assisted workflow can take a
complaint from intake to a traceable outcome, while preventing unsafe
automation and keeping citizens informed.

### What success looks like

A judge or demonstrator should be able to:

-   submit a complaint through Telegram and the web;
-   speak or type naturally in Marathi, Hindi, or English;
-   see the AI-created draft and confirm or correct it;
-   see the category, department, location, urgency, and missing
    details;
-   inspect the policy decision and its reason;
-   see similar historical cases and duplicate relationships;
-   see an eligible routine case move through the permitted automated
    path;
-   see a sensitive or uncertain case enter a human-review queue;
-   see a department work order / mock webhook event created;
-   see a deadline-risk alert before the SLA expires;
-   dispute a resolution and watch the case reopen;
-   inspect a complete audit timeline and an observability trace.

------------------------------------------------------------------------

## 2. Scope and non-negotiable requirements

### 2.1 Required capabilities from the problem statement

  -----------------------------------------------------------------------
  Capability              What must be            Why it matters
                          implemented             
  ----------------------- ----------------------- -----------------------
  Conversational intake   Text and voice intake;  Makes reporting
                          Marathi, Hindi,         accessible and converts
                          English; structured     informal descriptions
                          draft; follow-up        into usable records
                          questions; citizen      
                          confirmation            

  Safety and policy       Category Master as      Prevents unsafe
  enforcement             source of truth;        routing, exposure, and
                          sensitive and           automated closure
                          identity-hiding flags;  
                          confidence threshold;   
                          deterministic policy    
                          gate                    

  Case memory / RAG       Embeddings, vector      Gives agents and
                          search, top-k           officers relevant
                          historical cases,       precedent instead of
                          evidence summaries      unsupported guesses

  Duplicate detection     Semantic + geographic + Reduces duplicate
                          temporal matching;      workload without losing
                          incident grouping;      a citizen's report
                          unique ticket per       
                          grievance               

  Predictive intelligence SLA breach risk,        Moves the system from
                          recurrence risk,        reactive tracking to
                          proactive alerts,       early intervention
                          bottleneck insights     

  Real-world action /     Assignment, status      Proves that agents can
  tool use                updates, work orders,   safely execute backend
                          mock webhook dispatch,  operations
                          notifications           
  -----------------------------------------------------------------------

### 2.2 Additional mandatory system requirements

-   Every AI-driven action must be recorded with the reserved actor
    `AI_SYSTEM`.
-   Audit records must include model/provider, confidence, timestamp,
    action, input/output references, and a concise decision explanation.
-   Integrate an observability platform such as Langfuse or LangSmith
    and provide a live/public trace view for the demonstration.
-   Officer/admin view must expose AI summary, sentiment, confidence,
    policy-gate reason, duplicate group, SLA/escalation alerts, and
    relevant evidence.
-   Citizens must be able to confirm or dispute a proposed resolution. A
    dispute must reopen the grievance and return it to the responsible
    workflow.
-   Priority must consider severity, urgency, and affected population
    --- not merely the number of duplicate submissions.
-   Never automatically reject a grievance.
-   Never determine legal liability.
-   Never auto-close a sensitive grievance.
-   Never present AI-generated summaries, scores, or image assessments
    as verified facts.
-   Every complaint retains its own reference number, status history,
    and citizen notifications even when grouped into an incident.

### 2.3 Prototype authentication decision

**Department login/authentication is out of scope for this prototype.**

The department dashboard must still behave like a real department
workflow:

-   a user can select a demo department/context from a clearly labelled
    prototype switcher;
-   the selected department sees its own queue by default;
-   a supervisor/demo-wide view can inspect all departments;
-   assignment, review, work-order, status, resolution, and escalation
    actions use real backend APIs;
-   department scope is enforced by backend query/service rules, not
    just by hiding frontend elements;
-   all actions record the selected demo actor and department in the
    audit log.

This is a prototype-only access mode, not production authentication.
Keep the identity/authorization boundary clean so real login can be
added later without rewriting business logic. Do not expose an
unrestricted role switcher on a public production deployment.

Citizen identity should use the Telegram sender identity for
Telegram-originated cases. For web submissions, collect only the minimum
contact/reference information required by the chosen workflow. Do not
block the core complaint submission flow on a complex citizen account
system.

------------------------------------------------------------------------

## 3. Existing repository audit: reuse versus rebuild

The repository already contains meaningful implementation work. We
should not throw it away without inspecting and testing it.

### 3.1 Existing stack and components to evaluate for reuse

The public repository currently documents:

-   **Backend:** FastAPI, Python 3.11+, service modules, AI workflow,
    policy logic, channel adapters.
-   **Database:** PostgreSQL 16+ with pgvector and Alembic migrations.
-   **Frontend:** Next.js 15 portal.
-   **Background processing:** worker process for scheduled/background
    work.
-   **AI orchestration:** LangGraph-oriented multi-agent workflow.
-   **Data:** official category, department, and historical grievance
    datasets under `01_Source_Code/Database/datasets/official/`.
-   **Operational material:** Docker Compose, setup scripts,
    deployment/security/backup documentation, agent instructions, and
    project progress notes.

The README describes support for 30 categories, 20 departments, 800
historical cases, multilingual text intake, sensitive-case policy,
similar-case retrieval, duplicate grouping, deadline/recurrence alerts,
citizen dispute/reopen, and audit history. These are existing claims to
verify against the actual running application and tests before relying
on them.

### 3.2 Reuse

  -------------------------------------------------------------------------
  Existing component      Decision                Required action
  ----------------------- ----------------------- -------------------------
  PostgreSQL schema and   Reuse after audit       Inspect relationships,
  Alembic history                                 constraints, indexes,
                                                  migrations, and data
                                                  integrity. Add new
                                                  migrations; do not
                                                  rewrite applied
                                                  migrations.

  Official CSV datasets   Reuse                   Verify source files,
  and loader                                      column mapping, join
                                                  keys, row counts, and
                                                  idempotent imports.
                                                  Preserve original files
                                                  unchanged.

  FastAPI application and Reuse selectively       Keep sound service/API
  API modules                                     code; simplify duplicated
                                                  or fragile routes. Add
                                                  contract tests before
                                                  frontend integration.

  Telegram bot            Reuse the existing bot  Reconnect it to the
                          identity and            rebuilt backend through a
                          credentials             clean adapter. Audit
                                                  current handlers,
                                                  webhook/polling mode,
                                                  conversation state, error
                                                  handling, and duplicate
                                                  update protection. Never
                                                  commit the bot token.

  RAG / pgvector          Reuse if quality tests  Verify embeddings, model
  implementation          pass                    dimensions, retrieval
                                                  relevance, filters, and
                                                  source references.

  Deterministic policy    Reuse and strengthen    Make it the only
  engine                                          authority for
                                                  sensitive-case
                                                  restrictions and
                                                  automated action
                                                  eligibility.

  Duplicate detection     Reuse after test        Verify semantic, time,
                          coverage                and location factors and
                                                  preservation of each
                                                  ticket.

  SLA / recurrence model  Reuse as an             Validate against
                          experimental signal     historical data; expose
                                                  confidence/limitations;
                                                  do not let an
                                                  uncalibrated model make
                                                  irreversible decisions.

  Worker and scheduled    Reuse selectively       Make jobs idempotent,
  jobs                                            observable, retry-safe,
                                                  and testable.

  Existing tests          Reuse as regression     Keep passing tests,
                          baseline                remove brittle tests only
                                                  with justification, and
                                                  add end-to-end scenario
                                                  coverage.

  Existing Next.js        Reuse                   Audit page by page.
  dashboard               design-independent      Rebuild weak dashboard
                          pieces only             flows and component
                                                  architecture rather than
                                                  polishing broken
                                                  interactions.

  Docker and operational  Reuse after validation  Fix health checks,
  docs                                            environment
                                                  configuration, startup
                                                  ordering, and
                                                  reproducible setup.
  -------------------------------------------------------------------------

### 3.3 Rebuild or substantially redesign

-   Department dashboard information architecture and user experience.
-   Complaint detail view and its event/audit timeline.
-   Queue filters, sorting, department scoping, and action flows.
-   Frontend API client, loading/error/empty states, and real-time
    update handling if current implementation is fragile.
-   Citizen web chat experience, including draft confirmation and
    tracking.
-   Telegram-to-backend conversation state if it is tightly coupled to
    old routes or database internals.
-   AI workflow boundaries if agents can currently bypass deterministic
    policy or directly mutate business state.
-   Notification and webhook dispatch layer if it only stores mock
    configuration and does not execute an observable mock event.
-   Missing features listed in the current repository progress file.

### 3.4 Known gaps recorded by the repository

The repository's progress note dated 28 December 2026 records a passing
baseline of 267 backend tests, frontend lint/type checks, 12 frontend
tests, and a production build. It also records that live Telegram, real
AI/embedding providers, Langfuse, WhatsApp, and Docker images had not
yet been verified.

The README/progress notes also identify incomplete capabilities:

-   voice intake;
-   full web chat;
-   AI-proposed resolutions;
-   actual mock webhook/work-order dispatch;
-   sentiment, severity, and affected-population signals in priority;
-   public complaint trace link;
-   exposing department and SLA information on citizen-facing pages;
-   live integrations and real-model evaluation.

Treat these as audit findings, not assumptions that the current branch
still behaves exactly the same. First run the application and reproduce
each result.

------------------------------------------------------------------------

## 4. Target architecture

Use a modular monolith for the prototype. It is easier to build, test,
and deploy in a hackathon than a collection of independently deployed
microservices, while preserving clear module boundaries.

``` text
                         ┌─────────────────────────┐
                         │       Citizens          │
                         │ Telegram / Web / Voice  │
                         └────────────┬────────────┘
                                      │
                         ┌────────────▼────────────┐
                         │ Channel & Intake Layer  │
                         │ Telegram adapter        │
                         │ Web chat / voice        │
                         └────────────┬────────────┘
                                      │
                         ┌────────────▼────────────┐
                         │   Intake Orchestrator   │
                         │ Language / transcription│
                         │ Extract / ask / confirm │
                         └────────────┬────────────┘
                                      │
               ┌──────────────────────▼──────────────────────┐
               │             Agent Orchestrator              │
               │ Intake · Retrieval · Classification         │
               │ Duplicate · Prediction · Resolution         │
               └──────────────┬──────────────────┬───────────┘
                              │                  │
                    ┌─────────▼────────┐  ┌──────▼────────────┐
                    │ Evidence / RAG   │  │ Deterministic     │
                    │ PostgreSQL       │  │ Policy Engine     │
                    │ pgvector         │  │ Sensitive / Rules │
                    └─────────┬────────┘  └──────┬────────────┘
                              │                  │
                              └─────────┬────────┘
                                        │
                              ┌─────────▼──────────┐
                              │ Workflow Services  │
                              │ Assignment / SLA   │
                              │ Work orders        │
                              │ Status / Disputes  │
                              └─────────┬──────────┘
                                        │
                  ┌─────────────────────┼────────────────────┐
                  │                     │                    │
          ┌───────▼────────┐   ┌────────▼────────┐  ┌────────▼────────┐
          │ PostgreSQL     │   │ Notification / │  │ Mock Webhooks / │
          │ Audit / Vectors│   │ Telegram        │  │ Work-order sink │
          └────────────────┘   └─────────────────┘  └─────────────────┘

           Observability: traces, spans, tool calls, policy outcomes
           Dashboard: citizen tracking + department queues + admin view
```

### 4.1 Suggested repository structure

Adapt the existing structure rather than forcing a full rewrite:

``` text
HackFusion/
├── 01_Source_Code/Backend/
│   ├── app/
│   │   ├── api/                 # Versioned HTTP routes
│   │   ├── core/                # Config, logging, errors
│   │   ├── db/                  # Sessions, models, repositories
│   │   ├── channels/
│   │   │   ├── telegram/        # Telegram adapter and handlers
│   │   │   └── web/             # Web chat/session adapter
│   │   ├── agents/              # Intake, retrieval, policy support, prediction
│   │   ├── policy/              # Deterministic rules and decision records
│   │   ├── services/            # Complaints, incidents, assignment, resolution
│   │   ├── intelligence/        # RAG, duplicates, SLA, priority
│   │   ├── integrations/        # LLM, embeddings, transcription, webhooks
│   │   ├── notifications/       # Channel-independent notification service
│   │   ├── observability/       # Trace helpers and audit correlation
│   │   └── worker/              # Background and scheduled jobs
│   ├── alembic/
│   └── tests/
├── 01_Source_Code/Frontend/
│   └── src/
│       ├── app/
│       ├── components/
│       ├── features/
│       │   ├── citizen/
│       │   ├── complaints/
│       │   ├── department/
│       │   ├── incidents/
│       │   ├── analytics/
│       │   └── observability/
│       ├── lib/                 # API client, schemas, utilities
│       └── tests/
├── 01_Source_Code/Database/datasets/
│   └── official/                # Original organiser-provided assets
├── 01_Source_Code/Other_Files/scripts/                     # Import, embedding, evaluation, demo seed
├── 02_Documentation/Project_Docs/
│   ├── architecture/
│   ├── api/
│   ├── decisions/
│   └── demo/
├── docker-compose.yml
├── .env.example
├── AGENTS.md
└── README.md
```

------------------------------------------------------------------------

## 5. Core product workflows

### 5.1 Citizen complaint intake

1.  Citizen starts a conversation in Telegram or opens the web chat.
2.  The system detects or asks for the preferred language: Marathi,
    Hindi, or English.
3.  Text is accepted directly. Voice messages are transcribed, with the
    original audio reference retained only as required.
4.  Intake agent extracts:
    -   category/subcategory candidate;
    -   complaint description;
    -   location/taluka/locality;
    -   urgency;
    -   affected people/population if stated;
    -   missing information;
    -   language and channel.
5.  If required information is missing, ask a concise follow-up
    question.
6.  Show a structured summary to the citizen in their language.
7.  Citizen confirms or edits the draft.
8.  Only after confirmation does the backend create a grievance and
    issue a unique reference number.
9.  The system acknowledges receipt and explains the next step.

**Important:** A model-generated category is a candidate. The final
category and department must be validated against the official master
data.

### 5.2 Classification, policy and routing

1.  Retrieve valid categories and department mappings from the official
    master data.
2.  Run classification and calculate confidence.
3.  Retrieve relevant historical cases.
4.  Run deterministic policy evaluation using:
    -   category `Sensitive` flag;
    -   category `Identity-Hiding` flag;
    -   classification confidence threshold;
    -   missing/contradictory information;
    -   any configured manual-review rules.
5.  Persist the policy decision and explanation.
6.  Route eligible routine cases to the mapped department/assignee.
7.  Route sensitive, uncertain, or otherwise restricted cases to human
    review.
8.  Create a work-order event and notification through the integration
    layer.

**Policy is not an LLM prompt.** It is versioned application logic with
tests. Agents may propose; they cannot override it.

### 5.3 Department handling

-   Department queue shows new, assigned, in-progress, waiting,
    escalated, and resolved cases.
-   Default queue is scoped to the selected demo department.
-   A demo supervisor can switch to an all-department view.
-   Officer can inspect complaint details, redacted identity, AI
    summary, similar cases, duplicate group, SLA, and policy reason.
-   Officer can accept/modify assignment, add an investigation note,
    update status, and propose a resolution.
-   Every mutation uses a backend service and produces an audit event.
-   Sensitive cases remain under human control and cannot be
    auto-closed.

### 5.4 Citizen resolution and dispute loop

1.  Department submits a proposed resolution with evidence/notes.
2.  Citizen receives a notification and can view the proposal.
3.  Citizen chooses **Confirm resolved** or **Dispute resolution**.
4.  Confirmation closes only cases eligible under policy; sensitive
    cases require the prescribed human/supervisor closure.
5.  Dispute automatically reopens the case, records the reason, notifies
    the department, and returns it to the active queue.
6.  All actions remain visible in the timeline.

### 5.5 Duplicate and incident workflow

-   Compare new grievances using semantic similarity, location
    compatibility, and configurable time windows.
-   Suggest a possible incident group with a similarity explanation.
-   Use conservative thresholds and allow a human to confirm uncertain
    groupings.
-   Never delete, merge away, or replace an individual grievance.
-   Maintain a root incident/group record with links to each individual
    complaint.
-   Every linked citizen receives updates against their own ticket.
-   Priority is based on severity, urgency, and affected population, not
    simply duplicate count.

### 5.6 Predictive SLA workflow

-   Calculate due date from the official category/department SLA
    configuration.
-   Use historical resolution duration and current case signals to
    estimate breach risk.
-   Identify recurrence patterns and department bottlenecks.
-   Run scheduled checks and event-triggered recalculations.
-   Raise an alert before a likely breach, not only after the deadline.
-   Record model/version, score, confidence, reason/features, and alert
    timestamp.
-   Show due date, remaining time, risk level, and recommended next
    action.
-   Keep prediction advisory: policy/workflow rules determine actual
    escalation actions.

------------------------------------------------------------------------

## 6. Agent design and boundaries

Build agents as focused capabilities coordinated by one orchestrator.
Avoid a collection of agents that all have unrestricted database access.

  --------------------------------------------------------------------------
  Agent / component       Responsibility             Allowed output
  ----------------------- -------------------------- -----------------------
  Intake Agent            Understand text/audio,     Draft and follow-up
                          language, fields, missing  question
                          information                

  Classification Agent    Suggest                    Structured
                          category/subcategory,      classification proposal
                          urgency, location,         
                          confidence                 

  Retrieval Agent         Find top-k relevant        Case references,
                          historical grievances      similarity, evidence
                                                     summary

  Duplicate Agent         Identify potential         Candidate links and
                          duplicate/incident         explanation
                          relationships              

  Policy Engine           Enforce master-sheet flags Deterministic allow /
                          and                        review / deny-action
                          confidence/manual-review   decision
                          rules                      

  Priority & SLA          Estimate                   Advisory scores and
  Predictor               severity/urgency/impact    alerts
                          and breach/recurrence risk 

  Resolution Assistant    Draft a possible           Resolution proposal for
                          resolution using           review/confirmation
                          department context and     
                          precedents                 

  Action Executor         Invoke typed backend       Assignment, work order,
                          services after             notification, status
                          authorization/policy       event
                          checks                     
  --------------------------------------------------------------------------

### Agent safety contract

-   Agents do not execute arbitrary SQL.
-   Agents do not directly mutate core records.
-   All write operations go through typed application services.
-   The policy engine runs before restricted actions.
-   Tool calls have validated schemas and explicit allowed operations.
-   Every tool call is correlated to a complaint ID, trace ID, and audit
    event.
-   Retry-safe operations use idempotency keys.
-   Failed actions are visible and retryable; they must not silently
    disappear.
-   No automated rejection, legal-liability decision, or sensitive-case
    auto-closure.

### Explainability and observability

The problem statement requests visibility into agent interactions and
decision reasoning. Implement **decision-level explanations and trace
data**, not exposure of private model chain-of-thought.

A trace should show:

-   intake received and language detected;
-   extracted fields and missing details;
-   retrieval query and returned case IDs/similarity values;
-   classification proposal and confidence;
-   policy rules evaluated and the exact rule outcome;
-   duplicate candidates;
-   predictive risk result;
-   tool calls, arguments with sensitive fields redacted, results,
    retries, and errors;
-   final state transition and notification event.

Each AI audit event should include:

``` json
{
  "actor": "AI_SYSTEM",
  "model": "provider/model-or-mock",
  "confidence": 0.0,
  "timestamp": "ISO-8601",
  "reasoning": "Short, user-safe explanation of the decision",
  "trace_id": "trace identifier",
  "complaint_id": "complaint reference",
  "action": "classification_proposed"
}
```

Do not label generated explanations as verified facts. Clearly mark
AI-generated content and experimental scores.

------------------------------------------------------------------------

## 7. Data model and source-of-truth rules

Use the organiser-provided assets as the authoritative source for
categories, departments, jurisdiction, SLA values, and policy flags. Do
not hardcode these values in prompts or frontend components.

### Core entities

-   `departments`
-   `department_jurisdictions`
-   `grievance_categories`
-   `grievances`
-   `citizen_channels` / `channel_identities`
-   `conversation_sessions`
-   `intake_drafts`
-   `historical_cases`
-   `case_embeddings`
-   `incidents`
-   `incident_grievances`
-   `assignments`
-   `work_orders`
-   `resolution_proposals`
-   `status_events`
-   `audit_events`
-   `policy_decisions`
-   `sla_predictions`
-   `escalation_alerts`
-   `notification_outbox`
-   `webhook_deliveries`
-   `agent_runs` / trace correlation records

### Data rules

-   Preserve official CSV files unchanged and document their
    checksums/version.
-   Validate import counts and foreign-key mappings.
-   Use stable IDs and explicit joins such as `category_id` and
    `department_id`.
-   Make dataset import idempotent.
-   Store source language and normalized text separately where
    appropriate.
-   Store embeddings with model name/version and vector dimension.
-   Keep PII separate from operational complaint content where
    practical.
-   Redact identity from department views when the category's
    identity-hiding flag requires it.
-   Record all status transitions; do not overwrite history.
-   Use migrations for schema changes.
-   Synthetic historical data is for development and local evaluation
    only. The final system must work on unseen complaints and must not
    rely on memorizing the sample dataset.

------------------------------------------------------------------------

## 8. Web dashboard redesign

The dashboard should be operational, not a collection of decorative
charts. Every visible action must call a real API and update persisted
state.

### 8.1 Main dashboard / command centre

Show:

-   total open grievances;
-   new / unassigned / in-progress / waiting / resolved counts;
-   sensitive cases awaiting review;
-   SLA at-risk and overdue cases;
-   high-priority cases;
-   active incident/duplicate groups;
-   department workload and bottlenecks;
-   recent actions and alerts.

Every metric should link to the corresponding filtered records. Avoid
fake metrics and hardcoded chart data.

### 8.2 Complaint queue

-   Search by reference number, text, location, and category.
-   Filter by department, status, category, sensitivity, priority, SLA
    risk, and date.
-   Sort by priority, deadline, newest, and oldest.
-   Support pagination or cursor-based loading.
-   Show clear loading, empty, error, and retry states.
-   Preserve filters when opening a complaint and returning to the
    queue.

### 8.3 Complaint detail workspace

This is the most important dashboard screen.

Include:

-   complaint reference and current status;
-   citizen-submitted content and language;
-   AI summary clearly labelled as generated;
-   category and department mapping;
-   location and jurisdiction;
-   urgency, severity, affected population, and priority explanation;
-   confidence and policy-gate decision;
-   sensitive / identity-hiding indicators;
-   retrieved similar historical cases;
-   duplicate/incident relationships;
-   SLA due date and predicted risk;
-   assignment and work-order status;
-   officer notes and resolution proposal;
-   citizen confirmation/dispute status;
-   chronological audit/event timeline;
-   observability trace link.

### 8.4 Department workspace

-   Department-scoped queue.
-   Case assignment and reassignment.
-   Investigation notes.
-   Status transitions.
-   Work-order details and dispatch status.
-   Resolution proposal.
-   Escalation actions.
-   Department workload and SLA performance.

No login screen is required for the prototype. Use a visible **Prototype
department selector** and a separate **Supervisor / all departments**
context. Do not present this as secure production authentication.

### 8.5 Admin / system workspace

-   Category and department master-data inspection.
-   Dataset import status and row counts.
-   Policy configuration/version visibility.
-   AI provider and embedding provider health.
-   Worker/job status.
-   Webhook delivery history.
-   Notification outbox and failures.
-   Observability links.
-   Demo data reset/seed controls protected from accidental use.

### 8.6 Citizen portal

-   Chat-style complaint submission.
-   Text and voice input.
-   Language selection and language-aware replies.
-   Draft preview/edit/confirm.
-   Complaint reference and status tracking.
-   Timeline of updates.
-   Proposed resolution with confirm/dispute actions.
-   Similar-incident information only where privacy permits.
-   Clear department and expected SLA information when safe to disclose.

### 8.7 Frontend quality rules

-   Mobile-first responsive layouts; test narrow phone and desktop
    widths.
-   Consistent design system, spacing, typography, forms, tables,
    dialogs, and status labels.
-   Accessible labels, keyboard navigation, and readable contrast.
-   No dead buttons, placeholder links, fake loading states, or
    hardcoded dashboard values.
-   API failures must show useful messages and a retry path.
-   Prevent duplicate submissions with idempotency and
    disabled-in-flight controls.
-   Use one typed API client and shared response/error schemas.
-   Add tests for critical flows, not only component rendering.

------------------------------------------------------------------------

## 9. Telegram bot rebuild/integration

The existing Telegram bot has already been created. Do not create a
second bot unless the existing bot credentials or ownership are
unavailable.

### Required behaviour

-   `/start` explains the service and supported languages.
-   Language selection or language detection.
-   Natural-language complaint conversation.
-   Text message intake.
-   Voice message intake and transcription.
-   Follow-up questions for missing location/details.
-   Draft summary and category confirmation.
-   Explicit citizen confirmation before ticket creation.
-   Unique grievance reference returned after submission.
-   `/status <reference>` or an equivalent guided tracking flow.
-   Status notifications when assigned, updated, escalated, or awaiting
    citizen response.
-   Resolution confirmation/dispute flow.
-   Helpful handling for unknown commands, invalid references, provider
    outages, and interrupted conversations.

### Implementation rules

-   Telegram handlers are an adapter, not the business logic layer.
-   Call the same intake and complaint services used by the web
    application.
-   Store Telegram `update_id` and use idempotency to prevent duplicate
    ticket creation on retries.
-   Persist conversation state so a process restart does not lose an
    active intake.
-   Use webhook or long polling consistently; document the selected
    mode.
-   Never commit bot tokens. Use environment variables/secrets.
-   Log failures without logging bot tokens or unnecessary personal
    data.
-   Add integration tests using mocked Telegram updates and at least one
    live end-to-end test before demo day.

------------------------------------------------------------------------

## 10. Integrations and external actions

### 10.1 AI and language providers

Use provider interfaces so the system can run in two modes:

-   **Mock/local mode:** deterministic responses for repeatable
    development and demo.
-   **Live mode:** configured LLM, embeddings, and speech-to-text
    provider.

Do not let the mock provider pretend to be a real model. Display the
active provider in admin/observability views.

### 10.2 Webhooks and work orders

Implement a real mock webhook receiver/sink that records:

-   event ID;
-   department;
-   complaint reference;
-   event type;
-   payload;
-   timestamp;
-   delivery attempt;
-   response status;
-   retry/error information.

Trigger events for assignment, work-order creation, escalation, and
resolution proposal as appropriate. The prototype must demonstrate a
completed dispatch to the mock sink, not merely display a configured
webhook URL.

### 10.3 Notifications

Use a notification outbox with adapters for:

-   Telegram;
-   simulated email;
-   simulated WhatsApp;
-   optional real provider only when credentials and consent are
    available.

The problem statement's sample contact channels and webhook IDs are
placeholders. Never contact them as if they were real recipients.

### 10.4 Observability

-   Integrate Langfuse or LangSmith.
-   Trace each end-to-end complaint flow.
-   Capture agent spans, retrieval, policy outcomes, tool calls, and
    failures.
-   Redact PII and secrets.
-   Add a trace ID to complaint detail and audit timeline.
-   Configure a publicly accessible, read-only demo trace view as
    required for submission.
-   Verify the public link from a separate browser/session.

------------------------------------------------------------------------

## 11. Implementation phases and acceptance criteria

Build in vertical slices. Each phase must end with a working, testable
application rather than disconnected modules.

### Phase 0 --- Repository recovery and baseline audit

**Goal:** Know exactly what works before changing it.

Tasks: - Clone the current repository into a clean working branch. -
Inspect `README.md`, `progress.md`, `02_Documentation/Project_Docs/`, `AGENTS.md`, migrations,
backend modules, frontend pages, Telegram code, and tests. - Check Git
history and uncommitted/local-only work before cleanup. - Confirm
`.env`, bot token, provider keys, and other secrets are excluded from
Git. - Start PostgreSQL, backend, worker, frontend, and existing bot
independently. - Run backend lint/type/tests and frontend
lint/type/tests/build. - Record failures and classify them as blocker,
regression, or known gap. - Capture current API contracts and database
schema. - Create a reuse/rebuild decision register.

**Acceptance:** - Reproducible local setup documented. - Existing tests
and their pass/fail state recorded. - No secrets committed. - A tested
baseline and prioritized bug list exist.

### Phase 1 --- Domain model, source data and API foundation

**Goal:** Establish a reliable backend that every channel uses.

Tasks: - Validate and import the official category, department, and
historical datasets. - Verify IDs, mappings, jurisdiction, SLA values,
sensitive flags, and identity-hiding flags. - Review complaint,
incident, assignment, audit, and status-event schema. - Add missing
constraints, indexes, and migrations. - Standardize API response/error
formats and request validation. - Add idempotency for complaint creation
and state-changing endpoints. - Create typed service functions for all
mutations.

**Acceptance:** - Dataset import is repeatable and verifiable. - API
returns correct master data. - A complaint can be created, retrieved,
assigned, and updated through the API. - State transitions and audit
events persist correctly. - Integration tests run against PostgreSQL.

### Phase 2 --- Telegram and web conversational intake

**Goal:** Deliver the citizen-facing entry point.

Tasks: - Reconnect the existing Telegram bot through a clean adapter. -
Implement persistent conversation sessions. - Build the web chat using
the same intake service. - Add Marathi, Hindi, and English language
handling. - Extract category, description, location, urgency, and
missing details. - Add follow-up questions and draft correction. - Add
voice upload/transcription path. - Require explicit citizen confirmation
before creating a grievance. - Return and display a unique complaint
reference.

**Acceptance:** - Telegram and web create records through the same
backend service. - Text intake works in all three languages. - Voice is
transcribed and converted into a draft. - A draft is not submitted until
confirmed. - Duplicate Telegram updates or browser retries do not create
duplicate grievances. - Conversation survives a 01_Source_Code/Backend/bot restart.

### Phase 3 --- Agent orchestration, RAG and policy gate

**Goal:** Make complaint decisions evidence-based and safe.

Tasks: - Implement focused intake/classification/retrieval agents. -
Generate and store embeddings for historical cases. - Retrieve top-k
similar cases with source references. - Return concise precedent
summaries and similarity values. - Enforce official category master
data. - Implement deterministic sensitive, identity-hiding, and
confidence rules. - Route uncertain and sensitive cases to human
review. - Persist AI_SYSTEM audit events and policy decision records. -
Add trace spans for each stage.

**Acceptance:** - New complaints retrieve relevant historical cases. -
Retrieved evidence is visible to officers and not treated as a final
decision. - Sensitive cases cannot be auto-closed, including through API
edge cases. - Low-confidence cases go to human review. - Invalid
category/department mappings are rejected by validation. - Every AI
proposal and policy decision is auditable.

### Phase 4 --- Department dashboard and case lifecycle

**Goal:** Make the operational workflow usable end to end.

Tasks: - Rebuild the department queue and complaint detail workspace. -
Add prototype department selector and supervisor/all-department
context. - Implement assignment, investigation notes, status changes,
and resolution proposal. - Add audit timeline and policy/evidence
panels. - Add backend-enforced department scoping. - Implement citizen
confirm/dispute loop and sensitive-case closure restrictions. - Ensure
all dashboard controls call real backend APIs.

**Acceptance:** - A department can process a complaint from new to
proposed resolution. - All changes persist and appear in the timeline. -
A citizen dispute reopens the case and returns it to the queue. -
Sensitive cases remain under required human/supervisor control. -
Department switching changes backend data scope, not just frontend
labels. - No dead controls or fabricated metrics remain.

### Phase 5 --- Duplicate detection and incident management

**Goal:** Group related complaints without losing individual tickets.

Tasks: - Combine semantic similarity, location compatibility, and time
windows. - Add candidate incident grouping and confidence/explanation. -
Add human confirmation for uncertain groupings. - Preserve one grievance
record and reference per citizen. - Add incident-level view and
individual status tracking. - Notify each affected citizen individually.

**Acceptance:** - Similar complaints can be grouped into an incident. -
Every complaint retains its unique ID and history. - A group update does
not silently overwrite individual ticket states. - Priority is not
calculated from raw duplicate count alone. - False-positive grouping can
be corrected.

### Phase 6 --- Predictive intelligence and proactive escalation

**Goal:** Identify risk before SLA deadlines are missed.

Tasks: - Calculate due dates from master-data SLA values. - Analyze
historical resolution durations. - Build and evaluate SLA breach and
recurrence predictions. - Add severity, urgency, and affected-population
inputs to priority. - Schedule periodic risk checks. - Create
pre-deadline alerts and department bottleneck summaries. - Display
prediction confidence and limitations.

**Acceptance:** - At-risk cases are identified before the due date. -
Alerts are persisted, deduplicated, and visible in the dashboard. -
Predictions can be reproduced and explained. - Priority reflects
severity, urgency, and affected population. - A model score alone cannot
reject or close a grievance.

### Phase 7 --- Work orders, notifications and resolution assistant

**Goal:** Prove real backend action execution.

Tasks: - Implement typed work-order creation. - Implement mock webhook
receiver and delivery history. - Add retry-safe notification outbox. -
Send Telegram status updates. - Add simulated email/WhatsApp events
where real providers are unavailable. - Add resolution assistant for
routine cases using department context and retrieved precedents. -
Require the appropriate human/citizen confirmation before closure. - Add
failure handling and retry visibility.

**Acceptance:** - Assignment/escalation/work-order events reach the mock
sink. - Delivery attempts and failures are visible. - Notifications are
linked to the correct grievance. - Resolution suggestions are labelled
as AI-generated. - No sensitive case is auto-closed. - Retrying an
action does not create duplicate work orders or notifications.

### Phase 8 --- Observability, public trace and final UI polish

**Goal:** Make the system inspectable and demo-ready.

Tasks: - Complete Langfuse/LangSmith integration. - Correlate traces,
audit events, complaint IDs, and tool executions. - Redact secrets and
sensitive personal information. - Add trace links to the complaint
detail workspace. - Create a read-only public observability view for
judging. - Finish mobile responsiveness, accessibility,
empty/error/loading states. - Add citizen-facing SLA/department details
where safe. - Verify dashboard metrics against database queries.

**Acceptance:** - A complete complaint flow has a trace from intake
through action. - Public trace access works without exposing
secrets/PII. - The dashboard works on phone and desktop. - Metrics match
persisted records. - No placeholder buttons or fake data remain in the
demo path.

### Phase 9 --- Hardening, deployment and judging rehearsal

**Goal:** Deliver a reproducible and reliable prototype.

Tasks: - Fix Docker build and health checks. - Verify startup order,
migrations, worker, frontend, and Telegram adapter. - Add database
backup/restore rehearsal. - Run security and privacy checks. - Run
backend and frontend automated tests. - Test unseen complaint scenarios,
including colloquial language and ambiguous inputs. - Test provider
outages, Telegram retries, webhook failures, and worker restarts. -
Prepare synthetic demo fixtures and reset procedure. - Record the
required 2--5 minute walkthrough.

**Acceptance:** - Clean environment can start the complete system from
documented instructions. - Database migrations and seed/import scripts
work from scratch. - Critical end-to-end scenarios pass. - No secrets or
real personal data appear in logs/traces. - Public observability link is
available. - Demo video includes all three required scenarios.

------------------------------------------------------------------------

## 12. Required demonstration scenarios

These three scenarios must be rehearsed and reliable.

### Scenario A --- Routine grievance eligible for automated handling

1.  Citizen submits a routine complaint in Marathi/Hindi/English through
    Telegram or web.
2.  Intake asks for missing location/detail.
3.  Citizen confirms the structured draft.
4.  System creates a ticket and returns its reference.
5.  RAG retrieves similar historical cases.
6.  Policy engine confirms the category is eligible for the permitted
    routine workflow.
7.  System routes the case and creates a mock work order.
8.  Department/citizen views show the status and trace.
9.  Citizen confirms resolution where policy permits.

### Scenario B --- Sensitive grievance requiring human review

1.  Citizen submits a sensitive complaint.
2.  Intake creates a draft and citizen confirms it.
3.  Policy engine reads the official sensitive flag.
4.  System masks identity where the master data requires it.
5.  Case enters the human-review queue.
6.  No AI or automated service closes it.
7.  Officer/supervisor handles the case and the audit timeline records
    the decision.

### Scenario C --- Duplicate incident or proactive escalation

1.  Submit two or more related complaints from the same/nearby location
    within a relevant time window.
2.  Duplicate engine identifies a candidate incident.
3.  Each citizen keeps a separate grievance reference.
4.  Incident view groups the records without deleting individual
    tickets.
5.  Show the priority calculation using severity, urgency, and affected
    population.
6.  Alternatively/also, demonstrate an SLA-risk alert generated before
    the deadline.
7.  Show the escalation/work-order event and observability trace.

------------------------------------------------------------------------

## 13. Testing strategy

### Backend

-   Unit tests for policy rules, classification validation, priority,
    duplicate scoring, SLA calculations, and state transitions.
-   PostgreSQL integration tests for repositories, migrations, vector
    retrieval, audit records, and idempotency.
-   API contract tests for every citizen and department workflow.
-   Security tests for department scoping, identity masking, and
    forbidden sensitive-case closure.
-   Worker tests for retry, duplicate job prevention, and failure
    recovery.
-   Telegram adapter tests for text, voice, callback, retry, and restart
    behaviour.

### Frontend

-   Component tests for forms, queues, status badges, timelines, and
    dialogs.
-   Integration tests for complaint creation, filtering, assignment,
    resolution, and dispute.
-   End-to-end tests for the three judging scenarios.
-   Responsive tests at approximately 390px mobile and 1440px desktop
    widths.
-   Accessibility checks for keyboard operation, labels, focus, and
    contrast.

### AI and evaluation

Create an evaluation set separate from the training/reference history.
Include:

-   Marathi, Hindi, and English complaints;
-   colloquial, misspelled, incomplete, and ambiguous complaints;
-   sensitive and identity-hiding categories;
-   low-confidence and out-of-scope complaints;
-   near-duplicate and false-positive pairs;
-   conflicting locations;
-   urgent/high-impact and low-impact cases;
-   cases likely to breach SLA;
-   unseen categories/wording that should be handled safely.

Track classification accuracy, retrieval relevance, duplicate
precision/recall, language quality, policy violations, false
auto-routing, SLA prediction calibration, and tool execution success.
Never optimize only for a high automation rate; safe escalation is a
correct outcome.

------------------------------------------------------------------------

## 14. Prototype configuration and environment

Maintain a documented `.env.example` with placeholders for:

``` dotenv
APP_ENV=development
DATABASE_URL=
TELEGRAM_BOT_TOKEN=
TELEGRAM_MODE=polling
LLM_PROVIDER=mock
LLM_API_KEY=
EMBEDDING_PROVIDER=mock
EMBEDDING_API_KEY=
SPEECH_PROVIDER=mock
SPEECH_API_KEY=
OBSERVABILITY_PROVIDER=disabled
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=
DEMO_MODE=true
```

Names should be reconciled with the existing settings implementation
rather than introducing duplicate configuration variables.

Rules: - Never commit `.env` or credentials. - Keep mock mode available
for local repeatable testing. - Make provider selection explicit in
logs/admin status. - Do not send organiser placeholder contacts or
webhook endpoints real traffic. - Add health endpoints for API,
database, worker, Telegram adapter, and integrations. - Keep the
department demo mode clearly separated from production authentication.

------------------------------------------------------------------------

## 15. Definition of done

The prototype is complete only when all of the following are true:

-   [ ] Telegram bot works with the existing bot identity.
-   [ ] Web chat and Telegram share the same complaint/intake services.
-   [ ] Marathi, Hindi, and English text intake work.
-   [ ] Voice complaint intake is implemented and tested.
-   [ ] Citizen confirms the structured draft before submission.
-   [ ] Official category and department datasets are the source of
    truth.
-   [ ] Sensitive and identity-hiding rules are enforced by
    deterministic backend logic.
-   [ ] Sensitive cases can never be auto-closed.
-   [ ] Low-confidence cases go to human review.
-   [ ] RAG retrieves and displays relevant historical cases.
-   [ ] Duplicate detection groups incidents without losing individual
    grievances.
-   [ ] Severity, urgency, and affected population influence priority.
-   [ ] SLA breach and recurrence predictions create proactive alerts.
-   [ ] Department dashboard supports real assignment and case lifecycle
    actions without department login.
-   [ ] Backend enforces the selected demo department scope.
-   [ ] Work orders and mock webhooks are actually dispatched and
    recorded.
-   [ ] Notifications are generated and delivery failures are visible.
-   [ ] Citizen can confirm or dispute a resolution; dispute reopens the
    case.
-   [ ] AI_SYSTEM audit records exist for AI actions.
-   [ ] Observability captures the end-to-end agent/tool/policy flow.
-   [ ] Public read-only trace access is available for judging.
-   [ ] Citizen and department dashboards show real persisted data.
-   [ ] No dead buttons, fake metrics, or silent failures exist in the
    demo path.
-   [ ] Three judging scenarios pass end to end.
-   [ ] Clean setup, tests, Docker deployment, and demo instructions are
    documented.

------------------------------------------------------------------------

## 16. Build order and working rules

1.  **Audit before deleting.** Do not remove existing modules until
    their responsibilities, dependencies, and tests are understood.
2.  **Keep the existing repository as the source baseline.** Use a new
    branch for the rebuild and preserve a known-good commit.
3.  **Build backend contracts before dashboard pages.** The frontend
    must consume stable APIs, not invent its own business rules.
4.  **One workflow at a time.** Finish intake → persistence → policy →
    routing → department action → citizen feedback before moving to the
    next vertical slice.
5.  **No fake functionality.** If an integration is mocked, it must be a
    functioning mock with persisted events and visible delivery results.
6.  **No direct database writes from agents or frontend.** Use backend
    services.
7.  **Never bypass policy for a demo.** The three judging scenarios must
    demonstrate the actual safety rules.
8.  **Keep migrations immutable.** Add new migrations for schema
    changes.
9.  **Keep secrets out of Git and traces.**
10. **Update `progress.md` after every phase** with completed work, test
    results, known limitations, and next tasks.
11. **Do not mark a feature complete because its page exists.** It is
    complete only when its API, persistence, UI, audit, and tests work.
12. **Prefer a reliable end-to-end prototype over unnecessary
    microservices or visual complexity.**

## 17. Immediate next actions

Start with these tasks, in order:

1.  Create a rebuild branch and tag the current baseline.
2.  Audit the existing Telegram bot code and verify the bot token is
    available locally without exposing it.
3.  Run the existing project from a clean environment and record the
    actual test/build results.
4.  Map every problem-statement requirement to an existing module, test,
    and current status.
5.  Inspect the dashboard routes and identify which screens/components
    can be retained versus rebuilt.
6.  Verify the official CSV assets and database import.
7.  Publish a short architecture decision record and a phase-by-phase
    issue list.
8.  Begin Phase 1 only after the audit identifies the safe reuse
    boundaries.

**First milestone:** one complaint submitted through the existing
Telegram bot, confirmed by the citizen, persisted in PostgreSQL,
classified against the official master data, evaluated by the
deterministic policy engine, and visible in a newly rebuilt department
queue with an audit trail.

That vertical slice becomes the foundation for every subsequent feature.
