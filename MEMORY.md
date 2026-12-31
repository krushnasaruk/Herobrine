# Project Memory

**Product:** TakrarSetu, a citizen grievance system for Nanded district (HackFusion 4.0). The college and hostel version is dropped.

## Decisions

- Official files in `datasets/official/` are the source of categories, departments and policy. One category code per sheet row (`c001` to `c030`).
- Six logical agents share one model (`backend/app/ai/agent_contracts.py`). Since 2026-12-30 the owner uses Gemini (`gemini-3.5-flash-lite`, `AI_PROVIDER=openai_compatible`). The Qwen/Ollama path was removed. Phone numbers and e-mails are removed before text is sent. The model only proposes; backend tools decide. Closure needs citizen confirmation.
- All channels share the complaint workflow. WhatsApp runs the Telegram conversation (`TelegramUpdateHandler`).
- Phone calls: Twilio keypad webhooks, or a Sarvam voice agent using the web chat API. Both need paid accounts.
- Technical identifiers keep `hackfusion`. Complaint IDs keep `HF-`.
- All pages share the landing page design ([docs/UI-UX.md](docs/UI-UX.md)).
- Citizen app (`mobile/`): public posts and photos follow [docs/COMMUNITY.md](docs/COMMUNITY.md). Photos come from the app's camera only; only officers see the place.
- Applied migrations are never edited.
- Sign-in: [Firebase](docs/FIREBASE_SIGN_IN.md). Staff: [accounts from the level above](docs/STAFF_ACCOUNTS.md).
- Hosting: database on Supabase, FastAPI and worker on Cloudflare Containers, Next.js on Cloudflare Workers.

## Constraints

- Judging uses unseen complaints. Do not hard-code categories or tune to the supplied history.
- Keep the Supabase Data API off: the migrations do not enable row level security.
- Emails and webhook IDs in the official files are placeholders. Never contact them. Department webhooks are simulated and labelled so.

## Traps

- Supabase allows 15 connections for all programs together; API 7, worker 3, bot 3.
- Run `alembic upgrade head` before starting new code on any database.
- e5 cannot separate two similar problems in one locality; no threshold fixes this, so an officer confirms.
- `complaints.administrative_unit_id` stays empty when only text is given: storing the inferred area would lock officers out of evidence.
- Changing the embedding provider needs `python -m app.historical.reindex`.
- `student` is the stored role value for a citizen. Show "Citizen".
- `ai_execution_traces.status` accepts five values only. Other values lose the trace, with just a log warning.
- Live-update events must stay unnamed, or the browser ignores them.
- `datasets/mock_grievance_history.csv` (old, for tests) differs from the file in `datasets/official/`.
- `setup-hackfusion.ps1` overwrites `AGENTS.md`.

## Where to look

- Status and next tasks: [progress.md](progress.md), [STATUS.md](docs/implementation/STATUS.md), [HANDOFF.md](docs/implementation/HANDOFF.md), [TASKS.md](docs/implementation/TASKS.md)
- Setup and requirements: [START_HERE.md](docs/implementation/START_HERE.md), [REQUIREMENTS.md](docs/implementation/REQUIREMENTS.md)
- Documents: [docs/README.md](docs/README.md), [ARCH.md](ARCH.md). Rules: [AGENTS.md](AGENTS.md)
