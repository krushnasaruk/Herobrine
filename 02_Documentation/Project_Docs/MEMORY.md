# Project Memory

**Product:** TakrarSetu, a citizen grievance system for Nanded district (HackFusion 4.0). The college and hostel version is dropped.

## Decisions

- Official files in `01_Source_Code/Database/datasets/official/` are the source of categories, departments and policy. One category code per sheet row (`c001` to `c030`).
- Six logical agents share one model (`01_Source_Code/Backend/app/ai/agent_contracts.py`). Since 2026-12-30 the owner uses Gemini (`gemini-3.5-flash-lite`, `AI_PROVIDER=openai_compatible`). The Qwen/Ollama path was removed. Phone numbers and e-mails are removed before text is sent. The model only proposes; backend tools decide. Closure needs citizen confirmation.
- All channels share the complaint workflow. WhatsApp runs the Telegram conversation (`TelegramUpdateHandler`).
- Phone calls: Twilio keypad webhooks, or a Sarvam voice agent using the web chat API. Both are paid.
- Identifiers keep `hackfusion`; complaint IDs `HF-`.
- All pages share the landing page design ([UI-UX.md](UI-UX.md)).
- Citizen app (`01_Source_Code/Other_Files/mobile/`): public posts and photos follow [COMMUNITY.md](COMMUNITY.md). Photos come from the app's camera only; only officers see the place.
- Never edit applied migrations.
- Place spellings: `app/master_data/place_spellings.py`, no reseed needed.
- Sign-in: [Firebase](FIREBASE_SIGN_IN.md). Staff: [accounts from the level above](STAFF_ACCOUNTS.md).
- Hosting: database on Supabase, FastAPI and worker on Cloudflare Containers, Next.js on Cloudflare Workers.

## Constraints

- Judging uses unseen complaints. Never hard-code categories or tune to supplied history.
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
- `01_Source_Code/Database/datasets/mock_grievance_history.csv` (old, for tests) differs from the file in `01_Source_Code/Database/datasets/official/`.
- `setup-hackfusion.ps1` is outdated. Never run.

## Where to look

- Status and next tasks: [progress.md](progress.md), [STATUS.md](implementation/STATUS.md), [HANDOFF.md](implementation/HANDOFF.md), [TASKS.md](implementation/TASKS.md)
- Setup and requirements: [START_HERE.md](implementation/START_HERE.md), [REQUIREMENTS.md](implementation/REQUIREMENTS.md)
- Documents: [README.md](README.md), [ARCH.md](ARCH.md). Rules: [AGENTS.md](../../.claude/AGENTS.md)
