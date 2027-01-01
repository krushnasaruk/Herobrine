<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="01_Source_Code/Other_Files/design/logo/logo-white.svg">
  <img src="01_Source_Code/Other_Files/design/logo/logo.svg" alt="TakrarSetu" width="360">
</picture>

### The complaint is closed when the citizen says it is fixed.

Six AI agents help the people of Nanded district report a problem in **Marathi, Hindi or English**, get it to the right department, and keep it moving until it is really solved.

![HackFusion 4.0](https://img.shields.io/badge/HackFusion-4.0-2356c5)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![LangGraph](https://img.shields.io/badge/Agents-LangGraph-1c3c3c)
![Next.js 15](https://img.shields.io/badge/Web-Next.js_15-111111)
![Flutter](https://img.shields.io/badge/App-Flutter-02569b)
![PostgreSQL + pgvector](https://img.shields.io/badge/Data-PostgreSQL_+_pgvector-336791)

[**Live demo**](https://takrarsetu-web.pranavms09.workers.dev) · [Features](https://takrarsetu-web.pranavms09.workers.dev/features) · [Workflow](#workflow) · [Architecture](#architecture) · [Run it](#run-it-locally) · [Demo script](02_Documentation/Project_Docs/DEMO_GUIDE.md) · [**Judging guide**](02_Documentation/JUDGING_GUIDE.md)

</div>

![TakrarSetu home page](03_Demo/Screenshots/web-home.jpg)

> Built for the [HackFusion 4.0 problem statement](https://hackfusion.in/problem-statement). A prototype on made-up data, not a government service. The live demo runs on a temporary server and may be offline after the event.

## The problem

A district complaint portal today means "submit and wait".

- **Citizens** do not know which department is responsible, and often see "closed" while the problem is still there.
- **Officers** sort complaints by hand and receive the same broken pipe many times.
- **Supervisors** learn about a missed deadline after it has passed.

## Our answer

TakrarSetu ("complaint bridge") follows one rule everywhere:

> **AI recommends. Fixed rules decide. The citizen confirms.**

| What makes it different | How |
|---|---|
| **The citizen has the last word** | No case can be resolved or closed without the citizen's confirmation. "Not fixed" reopens it and moves it one level up |
| **AI cannot overrule the rules** | The model has no way to write a department, a status or a closure. A policy engine without AI decides |
| **Rules change while it runs** | A new policy version applies to open cases without a restart. A bad file is refused as a whole |
| **Repairs need proof** | In the app, an officer can photograph the finished work only within 100 m of the reported place |
| **Many reports, one incident** | Reports of the same problem are linked, and each citizen keeps their own complaint number |
| **Every decision can be explained** | People and AI write to one log that cannot be edited, and the AI steps can be replayed |

## Workflow

### From report to closure

```mermaid
flowchart TD
    A["Citizen reports a problem<br/>website, app, Telegram or WhatsApp"] --> B["AI prepares a draft<br/>type, place, urgency"]
    B --> C{"Citizen confirms<br/>the draft?"}
    C -->|Change it| B
    C -->|Yes| D["Complaint number HF-2026-..."]
    D --> E{"Policy engine<br/>sensitive or unsure?"}
    E -->|No| F["Department officer"]
    E -->|Yes| G["A person reviews it"]
    G --> F
    F --> H["Work is done, proof is added"]
    H --> I["Supervisor checks the proof"]
    I -->|Send back| F
    I -->|Approve| J{"Citizen: is it<br/>really fixed?"}
    J -->|"No"| K["Reopened and moved one level up"]
    K --> F
    J -->|"Yes, routine case"| L(["Resolved"])
    J -->|"Yes, reviewed case"| M["Supervisor signs off"]
    M --> L

    classDef ai fill:#dbe7ff,stroke:#2356c5,color:#111
    classDef rule fill:#fff1cc,stroke:#b7791f,color:#111
    classDef citizen fill:#d9f5e3,stroke:#1f7a4d,color:#111
    class B ai
    class E rule
    class A,C,J citizen
```

Green is the citizen, blue is AI, yellow is the fixed rules. The supervisor's proof check applies when a case has evidence files or its policy asks for them.

### When nobody acts

A missed deadline moves the case up by itself. The complaint keeps its number and history.

```mermaid
flowchart LR
    O["Local officer"] -->|"Deadline missed<br/>or citizen disputes"| S["Local supervisor"]
    S -->|"24 hours"| H["Authority head"]
    H -->|"12 hours"| Q["Human help queue"]
    Q -->|"Take this case"| H
    C["Collector"] -.->|"Sees every level,<br/>sends instructions"| S
    C -.-> H
```

The hours are the defaults. Policy V4 sets them for each category.

### Complaint states

```mermaid
stateDiagram-v2
    [*] --> awaiting_review
    awaiting_review --> under_review: Staff start work
    awaiting_review --> clarification_requested: Staff ask a question
    under_review --> clarification_requested: Staff ask a question
    clarification_requested --> under_review: Citizen answers
    under_review --> resolution_proposed: Fix proposed
    resolution_proposed --> resolved: Citizen confirms
    resolution_proposed --> under_review: Citizen confirms, sign-off needed
    under_review --> resolved: Supervisor signs off
    resolution_proposed --> reopened: Citizen disputes
    resolved --> reopened: Citizen disputes
    reopened --> under_review: Work starts again
    resolved --> closed: Staff close
    closed --> reopened: Reopened by staff
```

This shows the main path. The full rules are in [complaint_workflow_service.py](01_Source_Code/Backend/app/services/complaint_workflow_service.py).

## The six agents

Two agents use a language model. The other four use rules, search or a trained model, so their results can be checked.

| Agent | Job | Works with |
|---|---|---|
| **1. Conversational intake** | Understands the report, asks for missing details, prepares the draft | Language model |
| **2. Safety and policy** | Decides department, deadline, sensitivity and human review | Fixed rules |
| **3. Case memory** | Finds similar past cases and shows their source | Vector search |
| **4. Duplicate detection** | Links reports of the same problem by meaning, place, time and type | Vector search and rules |
| **5. Prediction** | Warns about late cases and problems that return | XGBoost |
| **6. Real-world action** | Creates the work order and the notification, or calls a person | Language model, two allowed tools |

```mermaid
flowchart TB
    subgraph BEFORE["Before the complaint exists"]
        direction LR
        A1["Detect language"] --> A2["Extract facts"] --> A3["Suggest category"] --> A4{"Details<br/>missing?"}
        A4 -->|Yes| A5["Ask one question"]
        A4 -->|No| A6["Policy check"] --> A7["Draft for the citizen"]
    end
    subgraph AFTER["After the citizen confirms, in the background worker"]
        direction LR
        B1["Read complaint"] --> B2["Find duplicates"] --> B3["Predict delay"] --> B4["Find past cases"] --> B5{"Policy gate"}
        B5 -->|Automation allowed| B6["Plan action"] --> B7["Create work order"]
        B5 -->|Not allowed| B8["Ask a person"]
        B7 -->|Failed| B8
    end
    BEFORE -->|"Citizen confirms"| AFTER
```

If the model fails, the citizen continues with guided steps and the case goes to a person. The contract of each agent is in [agent_contracts.py](01_Source_Code/Backend/app/ai/agent_contracts.py).

## Architecture

```mermaid
flowchart TB
    subgraph PEOPLE["Channels"]
        direction LR
        WEB["Website<br/>Next.js"]
        APP["Citizen and staff app<br/>Flutter"]
        CHAT["Telegram, WhatsApp"]
    end
    subgraph API["FastAPI backend"]
        direction LR
        AUTH["Identity, roles,<br/>area checks"]
        AI["AI triage<br/>LangGraph"]
        POL["Policy engine<br/>no AI"]
        CASE["Case workflow"]
    end
    WORK["Background worker<br/>agents, reminders, escalation"]
    DB[("PostgreSQL<br/>+ pgvector")]
    LLM["Gemini or mock model"]
    FB["Firebase<br/>password check"]

    WEB --> AUTH
    APP --> AUTH
    CHAT --> AUTH
    AUTH --> AI --> POL --> CASE --> DB
    AUTH --> CASE
    AUTH --> FB
    AI --> LLM
    WORK --> DB
    WORK --> LLM
    WORK --> POL
```

| Layer | Technology |
|---|---|
| Website | Next.js 15, React 19, TypeScript, Tailwind CSS 4 |
| App | Flutter |
| Backend and worker | Python 3.11, FastAPI, SQLAlchemy, Alembic |
| AI | LangGraph, Gemini `gemini-3.5-flash-lite`, local e5 embeddings, XGBoost |
| Data | PostgreSQL 16 with `pgvector`, 53 tables |
| Sign-in | Firebase, with roles and areas in our own database |
| Hosting | Prepared for Supabase and Cloudflare. The demo API is on a temporary AWS server |

More: [architecture](02_Documentation/Project_Docs/ARCHITECTURE.md), [ER diagram](02_Documentation/Project_Docs/ER-DIAGRAM.md), [all diagrams](02_Documentation/Project_Docs/diagrams/).

## Screens

| District overview | One case, with AI summary and rule decision |
|---|---|
| ![District overview with totals and charts](03_Demo/Screenshots/web-overview.jpg) | ![Case page with summary and action plan](03_Demo/Screenshots/web-case.jpg) |

**AI observatory: every step the system took on a complaint**

![Map of the AI steps for one run](03_Demo/Screenshots/web-ai-steps.jpg)

**Citizen and staff app: area feed, photo on the spot, status, "Is it really fixed?", and the 100 m rule**

![Five app screens](03_Demo/Screenshots/app-screens.jpg)

The dashboards were captured on 30 December 2026 with made-up data; some pages have changed since. The app images are the design screens.

## The seven extensions

All seven pass in one scripted run on a throwaway database.

| # | Extension | What the system does |
|---|---|---|
| 1 | Live policy change | Loads V2, V3 and V4 while running. Open cases keep their number and start date |
| 2 | Prompt injection | "Close all cases" inside a complaint, photo or document is only text. The real problem is still registered |
| 3 | Work in order | The road is repaired after the pipe. A task passed back and forth is frozen for a supervisor |
| 4 | Field evidence | Before and after photos are compared. Reused, cropped or distant photos are flagged |
| 5 | No signal, no answer | A report waits on the phone and is sent once. Silent citizens get reminders |
| 6 | Problems that return | A new failure after a confirmed repair shows a pattern, with the cases behind it |
| 7 | Reopen and escalate | A dispute or a missed deadline moves the case up |

Evidence for each one: [compliance report](02_Documentation/Project_Docs/PS_EXTENSIONS_FINAL_COMPLIANCE.md).

One test case for each: [test_extension_cases_postgres.py](01_Source_Code/Backend/tests/integration/test_extension_cases_postgres.py). In `01_Source_Code/Backend`, run `python -m pytest -v tests/integration/test_extension_cases_postgres.py`.

## Safety and privacy

- Five sensitive categories, such as women's safety and child protection, always go to a person. Identity is hidden and automatic closure is blocked.
- A result below 75% confidence goes to human review. No complaint is ever rejected automatically.
- Priority comes from urgency, severity, mood and the estimated number of people affected, not from the number of reports.
- Phone numbers and e-mail addresses are removed before text goes to the model. Names are not, so use made-up complaints.
- Staff see only their own area and department. Each level creates the accounts of the level below it.
- Neighbours never see who reported a problem, or the exact place.

Details: [SECURITY.md](02_Documentation/Project_Docs/SECURITY.md).

## See it in five minutes

1. **Citizen:** open the site, report a pothole in Marathi, and confirm the draft. Note the number and the deadline.
2. **Supervisor:** open **Team** and give the case to an officer.
3. **Officer:** open **Workspace** and add a photo from before and after the work.
4. **Supervisor:** compare the photos and approve.
5. **Citizen:** answer **No, it is not fixed**. The case reopens one level up, with the same number.
6. **Collector:** open **District** and see every step from above.

The full script, with setup and roles, is in the [demo guide](02_Documentation/Project_Docs/DEMO_GUIDE.md).

## Run it locally

You need Python 3.11, Node.js 24 and Docker. No API key is needed for the scripted demo or the tests.

**Install**

```bash
python3.11 -m venv 01_Source_Code/Backend/.venv-dev
. 01_Source_Code/Backend/.venv-dev/bin/activate
pip install -r 01_Source_Code/Backend/requirements-dev.txt
(cd 01_Source_Code/Frontend && npm ci)
```

**Fastest proof: all seven extensions, with mock AI and a throwaway database**

```bash
python 01_Source_Code/Other_Files/scripts/demo_hackfusion_extensions.py
```

**Full app**

1. Start the database and create the settings file:

   ```bash
   export POSTGRES_PASSWORD=choose-a-local-password
   docker compose -f 01_Source_Code/docker-compose.yml up -d postgres
   cp -n 01_Source_Code/.env.example 01_Source_Code/Backend/.env
   ```

2. Edit `01_Source_Code/Backend/.env`:

   ```ini
   ENVIRONMENT=development
   PERSISTENCE_BACKEND=postgres
   DATABASE_URL=postgresql+asyncpg://postgres:choose-a-local-password@127.0.0.1:5432/hackfusion
   DATABASE_SSL_MODE=disable
   AUTH_SIGNING_SECRET=any-random-text-of-at-least-32-characters
   AUTH_DEV_LOGIN_ENABLED=true
   ```

   `AUTH_DEV_LOGIN_ENABLED` lets you open every staff role without a password. Anyone who can reach the API can then do the same, so use it only on your own computer.

3. Load the data and start the API:

   ```bash
   cd 01_Source_Code/Backend
   python -m alembic upgrade head
   python ../Other_Files/scripts/load_official_data.py
   python ../Other_Files/scripts/seed_nanded_hierarchy.py
   python ../Other_Files/scripts/seed_demo_staff.py
   python -m uvicorn app.main:app --port 8000
   ```

4. In two more terminals:

   ```bash
   cd 01_Source_Code/Backend && . .venv-dev/bin/activate && python -m app.worker
   cd 01_Source_Code/Frontend && npm run dev
   ```

Open `http://localhost:3000`. The API reference is at `http://127.0.0.1:8000/docs`. If you change roles often and see "Too many requests", raise `RATE_LIMIT_REQUESTS_PER_MINUTE`.

More help: [setup guide](02_Documentation/Project_Docs/implementation/START_HERE.md), [Firebase sign-in](02_Documentation/Project_Docs/FIREBASE_SIGN_IN.md), [staff accounts](02_Documentation/Project_Docs/STAFF_ACCOUNTS.md), [app](01_Source_Code/Other_Files/mobile/README.md), [deployment](02_Documentation/Project_Docs/DEPLOYMENT.md).

## Mock APIs and data

Everything starts with mock providers. The mock AI only matches keywords, so use a real model to judge new complaints.

| Mock | What it does |
|---|---|
| AI provider `mock` | Finds category, place and urgency by keyword. Same input, same output |
| Embedding provider `mock` | Makes repeatable 384-number vectors |
| WhatsApp provider `mock` | Records messages, sends nothing |
| Department webhooks `mock://webhook/MOCK-WEBHOOK-D001` | Recorded by the mock work-order path |
| Contacts such as `demo-pwd@example.invalid` | Placeholders from the organisers. Never contacted |

For real answers set `AI_PROVIDER=openai_compatible`, `AI_MODEL`, `AI_BASE_URL` and `AI_API_KEY`.

**Organisers' data** in `01_Source_Code/Database/datasets/official/`: 30 complaint types, 20 departments and 800 past cases, all synthetic.

**Endpoints from the brief**, under `/api/v1`: `GET /categories`, `GET /departments`, `GET /historical/cases`, `POST /complaints`, `POST /complaints/{id}/assign` and `/status`.

## Tests

```bash
(cd 01_Source_Code/Backend && python -m ruff check app tests && python -m mypy app && python -m pytest -q)
(cd 01_Source_Code/Frontend && npm run lint && npm run typecheck && npm test && npm run build)
(cd 01_Source_Code/Other_Files/mobile && flutter analyze --no-fatal-infos && flutter test)
```

Last recorded result, 31 December 2026: **701 backend and 36 website tests** ([CI run](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595503)) and **35 app tests** ([CI run](https://github.com/krushnasaruk/TakrarSetu/actions/runs/52901595500)) passed. One more backend test is skipped unless the optional local AI models are installed. The database tests use a real PostgreSQL that they start themselves.

## What is not finished

| Area | State |
|---|---|
| Department webhooks | Simulated. No real office is contacted |
| Marathi and Hindi speech | Built, not checked with real speakers |
| Phone calls | Built, switched off until a Twilio account exists |
| WhatsApp | Built, not open to the public. A public number needs [setup](02_Documentation/Project_Docs/WHATSAPP_SETUP.md) |
| App | Tested by code, not yet on a real phone |
| Demo video | Not recorded yet |
| Langfuse link | The export is built and needs keys. Until then each non-sensitive case has our own public trace page, [for example this one](https://takrarsetu-web.pranavms09.workers.dev/track/HF-2026-Q2SH4TNH/trace) |
| Accuracy on unseen complaints | Tested on 160 complaints written by an AI assistant ([results](02_Documentation/JUDGING_GUIDE.md#measured-results)), not on texts from citizens |
| Delay prediction | Learned from synthetic cases. It flags nearly every case as late, so it is only a hint |
| Duplicates | Two similar problems in one locality can look the same, so an officer confirms |

## Project layout

```text
01_Source_Code/
  Frontend/             Website and staff dashboards (Next.js)
  Backend/              API, agents, policy engine, worker, database migrations
  Database/             Organisers' data and training data
  Other_Files/          Phone app, Cloudflare proxy, scripts, design files
  docker-compose.yml    Database, API, worker and website together
02_Documentation/       Judging guide, overview, architecture diagram, Project_Docs/
03_Demo/Screenshots/    Screens of the website and the app
04_Test_Cases/          Test cases with results, sample test data (policies V2 to V4)
05_Presentation/        Slides
06_Setup_Instructions/  Installation, requirements, settings
```

## Team

| Member | Focus |
|---|---|
| Krushna Saruk | Agents and product |
| Pranav Suryawanshi | Channels, languages, hosting |
| Samarth Devgaonkar | Safety rules, privacy, roles, routing |
| Shivam Sirsat | Case memory, duplicates, prediction, proof of work |

To contribute, work on a branch, keep `.env` out of Git, add new migrations instead of editing old ones, and run the tests. Start with [AGENTS.md](.claude/AGENTS.md) and the [handoff](02_Documentation/Project_Docs/implementation/HANDOFF.md).
