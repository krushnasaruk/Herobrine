# Architecture

## 1. Overview

```text
Citizen: web, app, WhatsApp, phone       Staff: officer to collector, admin
              |                                       |
              v                                       v
        Channel adapters                      Next.js portal
              \_______________  ______________________/
                              \/
                        FastAPI  /api/v1
      +---------------+---------------+----------------+
      |  AI triage    |  Policy       |  Case workflow |
      |  (LangGraph)  |  engine       |  services      |
      +---------------+---------------+----------------+
      |  Case memory, duplicates, SLA prediction        |
      +--------------------------------------------------+
                              |
         Supabase PostgreSQL + pgvector  <---  Worker
```

One backend serves all channels. The worker is a second process on the same code.

## 2. Execution rule

**AI recommends, the policy engine evaluates, an authorised service executes.** AI code has no path that writes a status, a department or a closure.

## 3. Components

| Component | Location (`01_Source_Code/Backend/app/`) | Responsibility |
|---|---|---|
| API | `api/` | Routes, roles, dependency wiring (`container.py`) |
| Channels | `channels/` | Turn chat messages into one common format; `UnifiedChannelIntakeService` |
| AI triage | `ai/` | Workflow, providers, prompts, output checks |
| Policy | `policy/`, `services/policy_service.py` | Fixed rules, stored decisions |
| Complaints | `services/complaint_service.py` | Create, look up, category list |
| Workflow | `services/complaint_workflow_service.py` | Assign, clarify, propose, confirm, dispute, escalate |
| Master data | `master_data/`, `services/master_data_service.py` | Official file adapter, CSV checks, import |
| Case memory | `historical/`, `embeddings/` | Past cases, vectors, duplicates, incidents |
| Prediction | `prediction/` | SLA risk, trends, workload, recommendations |
| Notifications | `notifications/` | In-app, Telegram, WhatsApp, SMS; retries |
| Repair photo checks | `services/evidence_assessment.py`, `ai/photo_comparison.py` | Reuse, cut-outs, time, GPS, same place. Advice only |
| Area from text | `services/area_inference.py` | Finds the area for hotspots, local rules and the authority head. Never stored, gives no access |
| District and team view | `api/v1/district.py`, `services/district_overview.py` | Work of the levels below; instructions, human help queue, collector sign-off |
| Location checks | `services/location_signals.py` | Repeated places, impossible travel, photos from outside. Advice only |
| Citizen app | `api/v1/citizen_community.py`, `infrastructure/postgres_community_repository.py`, `core/photos.py` | Area feed, votes, photos, staff ranking. PostgreSQL only |
| Live updates | `realtime/` | Server-sent events and WebSocket |
| Observability | `services/observability_service.py`, `infrastructure/observability.py` | Step records, optional Langfuse export |
| Worker | `worker.py` | Retries, recommendation refresh, heartbeat |

Dependencies point inward: `api` and `channels` use services, services use `interfaces`, and `infrastructure` implements them with PostgreSQL or memory.

The frontend (`01_Source_Code/Frontend/src/`) has the pages in `app/`, shared parts in `components/`, and the API client, session and live updates in `lib/`. The Flutter app (`01_Source_Code/Other_Files/mobile/lib/`) uses the same API; see [COMMUNITY.md](COMMUNITY.md).

## 4. Main flows

### New complaint

1. The citizen writes text. `POST /ai/triage` returns a suggested draft. No complaint exists yet.
2. The citizen corrects and confirms. `POST /complaints` creates it.
3. In the same transaction the policy engine stores a decision with the selected department. A fixed rule picks the least busy officer of that department and place, if there is one. `assigned_department_code` stays empty until staff assign it.
4. An event and a notification go out.

### Work and closure

1. The officer opens the case. Similar cases, duplicates and SLA risk are read-only advice.
2. The officer proposes a fix.
3. The citizen confirms or disputes. A dispute reopens the case.
4. A sensitive case also needs supervisor sign-off.

### Master data

`01_Source_Code/Database/datasets/official/*.csv` to the adapter, to `MasterDataService` and `HistoricalImportService`, to PostgreSQL. The admin page uses the same services. Triage reads the active categories on each run, so new data takes effect at once.

**Database distance:** each query is one round trip, about 150 ms from India to the current region (Tokyo). GET requests and read sessions therefore use autocommit (`01_Source_Code/Backend/app/database/engine.py`), and independent lookups go through `gather_reads`. Writes keep real transactions. The website shows its last answer at once (`onCached` in `01_Source_Code/Frontend/src/lib/api.ts`) and then refreshes it.

## 5. Trust boundaries

| Boundary | Control |
|---|---|
| Browser to API | Signed token, role check, department or owner check |
| Chat provider to API | Secret header (Telegram) or HMAC signature (WhatsApp, Twilio), repeat check |
| API to AI provider | Text only, timeout, limited retries, output checked before use |
| Past cases into AI or staff views | Treated as data, cleaned, sensitive text hidden |
| Model files | Checksum before loading |
| Application to audit tables | Insert only; triggers refuse changes |
| Internet to Supabase | Only the API and worker connect, over TLS. The Data API stays off |

Citizens authenticate through Firebase (Google, or email and password), or with a one-time code tied to one complaint. The API swaps the Firebase token for its own ([FIREBASE_SIGN_IN.md](FIREBASE_SIGN_IN.md)). Staff use the account that the level above made ([STAFF_ACCOUNTS.md](STAFF_ACCOUNTS.md)); the administrator comes from the settings. Details: [SECURITY.md](SECURITY.md).

## 6. Data

Tables are in [DB-SCHEMA.md](DB-SCHEMA.md). Points that shape the design:

- Policy decisions and complaint creation share one transaction.
- Database locks keep incident linking and assignment safe when two people act at once.
- Vectors have a fixed size of 384. Changing the embedding model means rebuilding them (`POST /admin/embeddings/rebuild`).
- `PERSISTENCE_BACKEND=memory` exists for tests and is refused in production.

## 7. Integrations

| Integration | State |
|---|---|
| AI model, `openai_compatible` | Code ready, needs a key |
| Embedding model | Code ready, needs a key and 384 dimensions |
| Telegram | Code ready, not registered; WhatsApp replaces it |
| WhatsApp Cloud API | Code ready, same conversation code as Telegram; needs a number and Meta credentials |
| Twilio voice and SMS | Code ready, needs a paid account and a live test |
| Langfuse | Code ready, off |
| Department webhooks | Address stored, no sender |
| Email | Not built |

## 8. Deployment shape

| Part | Runs on |
|---|---|
| PostgreSQL with `pgvector` | Supabase |
| Backend and worker | Two Cloudflare Containers behind a small Worker (`01_Source_Code/Other_Files/cloudflare/`) |
| Frontend | Cloudflare Workers, through OpenNext |

The backend cannot run on Supabase Edge Functions or as a plain Cloudflare Worker because of Python, native ML libraries and long connections. `docker-compose.yml` runs all four parts with a local database, but the images have not been built or started yet. See [DEPLOYMENT.md](DEPLOYMENT.md).

Host the backend in or near the Supabase region. From a distant machine each query took about 400 to 650 ms.

Run one API process for now. Live-update events and rate limits are kept in its memory.

## 9. Diagrams

| File | Shows |
|---|---|
| [01-overall-architecture](diagrams/01-overall-architecture.mmd) | Components |
| [02-grievance-lifecycle](diagrams/02-grievance-lifecycle.mmd) | Sequence from report to closure |
| [03-multi-agent-ai-flow](diagrams/03-multi-agent-ai-flow.mmd) | AI workflow |
| [04-deterministic-policy](diagrams/04-deterministic-policy.mmd) | Policy checks |
| [05-department-routing](diagrams/05-department-routing.mmd) | Routing |
| [06-resolution-confirmation-lifecycle](diagrams/06-resolution-confirmation-lifecycle.mmd) | Complaint states |
| [ER-DIAGRAM.md](ER-DIAGRAM.md) | All tables and keys, generated from the code |

## 10. HackFusion 4.0 trust boundary changes

The public trace projects allowlisted lifecycle events and execution states.
Sensitive and identity-hidden cases have no public trace. Nearby aggregates use
active administrative records and omit unidentified and protected cases.
Existing-complaint policy requests return the recorded decision after case
authorization and fact matching. Intake and authorized backend operations
write authoritative decisions.
