# TakrarSetu onboarding

Use this guide from the TakrarSetu repository root, which contains `01_Source_Code/Backend/` and `01_Source_Code/Frontend/`. TakrarSetu is the Nanded grievance app. FastAPI and PostgreSQL with pgvector own case state, Next.js renders the portal, and a Python worker handles timed work and notifications. AI suggests facts, deterministic policy makes decisions, and an authorized service applies state changes.

## Before making changes

1. Read [AGENTS.md](../../../.claude/AGENTS.md). Run `git status --short --branch` and `git log -1 --oneline`. Preserve existing tracked and untracked work.
2. Read [HANDOFF.md](HANDOFF.md), [STATUS.md](STATUS.md), [TASKS.md](TASKS.md), and [DECISIONS.md](DECISIONS.md). Use [REQUIREMENTS.md](REQUIREMENTS.md) for acceptance details and [architecture](../ARCHITECTURE.md) for unfamiliar components.
3. Confirm that the checkout contains the working files listed in the checkpoint. If handed only an older commit, obtain the existing worktree or a user-approved Git revision containing those changes before implementing from that checkpoint.
4. Select the next eligible task, inspect its code, and mark it **IN PROGRESS**. Run the focused tests before marking it **COMPLETE**. Update TASKS, STATUS and HANDOFF immediately. Complete one task at a time within the user's requested scope.

[AGENTS.md](../../../.claude/AGENTS.md) applies regardless of the agent or editor. No special setup generator is needed. `setup-hackfusion.ps1` can overwrite existing agent instructions and is for the legacy specialist setup.

## Local environment

Use CPython 3.11 and Node.js 24 for the verified development path. The macOS system Python can be older than the backend minimum. The commands below use a POSIX shell. On Windows, use a compatible Linux or WSL environment for disposable PostgreSQL tests, or use the equivalent local Python environment if `pgserver` is supported.

From the repository root:

```sh
python3.11 -m venv 01_Source_Code/Backend/.venv-dev
. 01_Source_Code/Backend/.venv-dev/bin/activate
python --version
python -m pip install -r 01_Source_Code/Backend/requirements-dev.txt
(cd 01_Source_Code/Frontend && npm ci)
```

Choose an existing compatible interpreter if `python3.11` is under a different name. Reuse an existing virtual environment only after checking its Python version. If importing XGBoost on macOS reports a missing `libomp.dylib`, install a matching OpenMP runtime. With Homebrew-installed libomp, `export DYLD_LIBRARY_PATH="$(brew --prefix libomp)/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"` makes that runtime available to the current shell.

### Run tests without starting the app

Use the activated environment from the preceding step. The integration fixtures create their own PostgreSQL databases with `pgserver`; no Docker daemon, production database, project `.env` or real provider credentials are needed for these checks.

```sh
(cd 01_Source_Code/Backend && python -m ruff check app tests && python -m mypy app)
(cd 01_Source_Code/Backend && python -m pytest -q -p no:cacheprovider)
(cd 01_Source_Code/Frontend && npm run lint && ./node_modules/.bin/tsc --noEmit --incremental false && npm test)
(cd 01_Source_Code/Frontend && npm run build)
python 01_Source_Code/Other_Files/scripts/demo_runtime_policy.py
```

For the current recurrence task, run `(cd 01_Source_Code/Backend && python -m pytest -q tests/unit/test_prediction_services_and_scenarios.py)`. Acceptance checks for each task are listed in [TASKS.md](TASKS.md). Record any platform or dependency failure in the handoff and distinguish it from a failing product behavior.

The bundled [organizer files](../../../04_Test_Cases/Sample_Test_Data/policy_updates/README.txt) are synthetic. The demo uses the four configuration CSVs per version, in V2 → V3 → V4 order. It uses the four malformed V3 fixtures to verify atomic rejection. The `policy_cases.csv` files contain independent evaluator cases and should be read as test inputs, never imported as policy or complaint history. To test a separate approved copy, pass its directory as the script's only positional argument.

### Run the local app

For live UI work, use a dedicated disposable or local PostgreSQL 16 database with pgvector. One option is `docker compose up -d postgres` from `01_Source_Code/`, using the matching local password and database name from [Compose](../../../01_Source_Code/docker-compose.yml). Confirm the target before migrating or seeding.

From `01_Source_Code/Backend/`, copy the [environment template](../../../01_Source_Code/.env.example) to `.env` if it does not already exist. Configure `ENVIRONMENT=development`, `PERSISTENCE_BACKEND=postgres`, a loopback `DATABASE_URL`, `DATABASE_SSL_MODE=disable` for a loopback server without TLS, and a local `AUTH_SIGNING_SECRET` of at least 32 characters. Keep the AI, embeddings and WhatsApp providers set to `mock`. Set up [Firebase sign-in](../FIREBASE_SIGN_IN.md) and `SYSTEM_ADMIN_USERNAME` to add staff ([STAFF_ACCOUNTS.md](../STAFF_ACCOUNTS.md)). If needed, enable `AUTH_DEV_LOGIN_ENABLED=true` for loopback-only development access.

```sh
# In 01_Source_Code/Backend/, using the activated development environment
python -m alembic upgrade head
python ../Other_Files/scripts/load_official_data.py
python ../Other_Files/scripts/seed_nanded_hierarchy.py
python ../Other_Files/scripts/seed_demo_staff.py   # made-up officers; run again after V2 adds departments
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run `python -m app.worker` in another activated terminal from `01_Source_Code/Backend/` when exercising reminders or escalation. Run `npm run dev` from `01_Source_Code/Frontend/` and open `http://localhost:3000`. The API reference is at `http://127.0.0.1:8000/docs`. For mock verified WhatsApp links, set the local `WHATSAPP_EVIDENCE_ORIGIN` and a synthetic `WHATSAPP_APP_SECRET` and keep signature validation enabled. The PostgreSQL integration tests show how to send synthetic signed webhooks. `DEMO_CLOCK_FILE` can point both the backend and worker at the same ISO-8601 UTC timestamp file in development only.

## Hand the project to another agent

Open this same checkout in the other agent. If the agent will use a separate clone, first give it a revision or private workspace snapshot that includes all intended local source, docs, fixtures and tests. A Git clone does not copy uncommitted or untracked files. Exclude credentials, virtual environments, database contents and caches.

A sufficient starting instruction is:

> Read .claude/AGENTS.md and 02_Documentation/Project_Docs/implementation/START_HERE.md. Follow HANDOFF.md and work on the next unblocked task in TASKS.md. Run the focused checks and update TASKS.md, STATUS.md, and HANDOFF.md immediately. Preserve existing changes. Ask before committing or pushing.
