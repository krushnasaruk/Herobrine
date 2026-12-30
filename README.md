# TakrarSetu

TakrarSetu ("complaint bridge") is an AI-assisted system for citizen complaints in Nanded district, built for the [HackFusion 4.0 problem statement](https://hackfusion.in/problem-statement). Citizens report a problem in Marathi, Hindi or English. The system prepares the complaint, finds the responsible department, warns officers about deadlines, and closes a case only when the citizen agrees.

> **AI recommends. A fixed policy decides. An authorised service acts.**

This is a hackathon prototype on synthetic data. It is not an official government service.

## What works today

| Capability | Today |
|---|---|
| Complaint in three languages, with a draft to confirm | Web form and chat channel |
| Official data: 30 categories, 20 departments, 800 past cases | Loaded from the organisers' files |
| Safety policy: sensitive cases always go to a person, identity is hidden | Yes |
| Similar past cases for officers | Yes |
| Duplicate groups where each complaint keeps its ID | Yes |
| Deadline risk and recurrence alerts | Yes, with an experimental model |
| Citizen confirms or disputes; a dispute reopens the case | Yes |
| Audit log of every AI decision, and a step-by-step view | Yes |
| Collector and senior officer view, false-location checks | Yes |
| All seven extensions, shown on `/features` | Yes, see the [compliance report](docs/PS_EXTENSIONS_FINAL_COMPLIANCE.md) |
| Sign in with Google | Needs a [client ID](docs/GOOGLE_SIGN_IN.md) |

**Continuing development?** Open the [fresh-agent setup](docs/implementation/START_HERE.md), then read the [handoff](docs/implementation/HANDOFF.md) for the next task and the [status](docs/implementation/STATUS.md) for verified extension behavior.

By default the AI, the embeddings and WhatsApp run on **mock providers**, so no key is needed. The mock AI matches keywords. Use a real model to judge results on new complaints.

## How it works

```mermaid
flowchart LR
    C["Citizen: web or chat"] --> T["AI triage: draft, category, place"]
    T --> OK{"Citizen confirms"}
    OK --> P["Policy engine: sensitive? confident? which department?"]
    P -->|Routine| D["Department officer"]
    P -->|Sensitive or unsure| H["Human review"]
    H --> D
    D --> R["Proposed fix"]
    R --> Q{"Citizen: is it fixed?"}
    Q -->|Yes| Z["Resolved"]
    Q -->|No| D
```

More diagrams are in [docs/diagrams/](docs/diagrams/), and the tables in the [ER diagram](docs/ER-DIAGRAM.md).

## Run it locally

Follow the [local setup and checks](docs/implementation/START_HERE.md#local-environment) for Python, PostgreSQL with pgvector, and the Next.js frontend. The disposable PostgreSQL tests and bundled policy demo do not require a running server or provider credentials.

### Demo accounts

For development only. Set `AUTH_DEMO_ACCOUNTS_ENABLED=true` and choose `AUTH_DEMO_PASSWORD` in `backend/.env`.

On `/login`, open **Staff**, choose a role (officer, supervisor, senior officer, district collector, administrator) and a department, then enter that password.

The API and the officers' app also take these user names with the same password:

| Username | Role | Sees |
|---|---|---|
| `officer` | Officer | All departments |
| `officer_roads` | Officer | Public Works Department |
| `officer_water` | Officer | Water Supply Department |
| `supervisor` | Supervisor | All departments |
| `supervisor_roads` | Supervisor | Public Works Department |
| `supervisor_water` | Supervisor | Water Supply Department |
| `authority_head`, `collector` | Senior officer, collector | Their area |
| `admin` | Admin | Data loading, policy, AI runs |

**Sign in without a password.** Set `AUTH_DEV_LOGIN_ENABLED=true` in `backend/.env` and run the site with `npm run dev`. The Staff tab then shows "Continue without a password". Anyone who can reach the API can use any role while this is on, so keep it on your own computer. The API refuses to start with it outside development.

If you change roles often, you may see "Too many requests". Raise `RATE_LIMIT_REQUESTS_PER_MINUTE` in `backend/.env`.

Citizens make an account on `/login` with an email address or phone number, or track one complaint with a code.

## Mock APIs and data

| Mock | What it does |
|---|---|
| AI provider `mock` | Finds category, place and urgency by keyword. Same input, same output |
| Embedding provider `mock` | Makes repeatable 384-number vectors |
| WhatsApp provider `mock` | Records messages, sends nothing |
| Department webhooks `mock://webhook/MOCK-WEBHOOK-D001` | Recorded by the mock work-order dispatch path |
| Contacts such as `demo-pwd@example.invalid` | Placeholders from the organisers. Never contacted |

The brief's suggested endpoints map to: `GET /api/v1/categories`, `GET /api/v1/departments`, `GET /api/v1/historical/cases`, `POST /api/v1/complaints`, `POST /api/v1/complaints/{id}/assign` and `/status`. Staff work-order routes and the privacy-filtered public trace are listed in the API reference.

## Checks

```bash
(cd backend && python -m ruff check app tests && python -m mypy app && python -m pytest -q)
(cd frontend && npm run lint && npm run typecheck && npm test && npm run build)
```

## Project layout

```text
backend/app/        API, AI workflow, policy, services, channels
backend/alembic/    Database migrations
frontend/src/       Next.js portal
mobile/             Flutter app for citizens (mobile/README.md)
datasets/official/  Original organiser data
datasets/policy_updates/  V2–V4 organiser bundles and invalid fixtures
scripts/            Data loader, model training, benchmarks
docs/               Specifications (start at docs/README.md)
```

## Contributing

Work on a branch, keep `.env` out of Git, add new migrations instead of editing old ones, and run the checks above. Rules for people and AI agents are in [AGENTS.md](AGENTS.md).
