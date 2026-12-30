# Progress

Updated: 2026-12-30

Details: [HANDOFF.md](docs/implementation/HANDOFF.md), [STATUS.md](docs/implementation/STATUS.md), [TASKS.md](docs/implementation/TASKS.md). Personal logs: [pranav.md](pranav.md), [samarth.md](samarth.md).

## Objective

Run the six-agent workflow on one shared model for Telegram and the web, with the merged extensions, citizen app and phone channel.

## Completed

- **Rebuild and extensions**: Nanded data, routing, six roles, resolution evidence and review, runtime policy, task plans, escalations, WhatsApp drafts, incident community.
- **Phone, Sarvam agent, citizen app, Cloudflare config**: merged from `main`. Phone is off until credentials are set.
- **Six agents**: one shared model (Gemini, by the owner's decision), local e5 embeddings, durable `agent_jobs`, policy check before every action, honest delivery status. See [ARCH.md](ARCH.md).
- **Merge of both lines**: migrations joined by `0025_merge_agent_heads`; one work-order service for officers and Agent 6.
- **PRs #5 to #8**: merged. #8 adds task owners, loop alerts, photo checks, automatic resend, dated hotspots, area from text, demo staff (`scripts/seed_demo_staff.py`), Marathi and Hindi in the app.
- **Extension gaps closed** (branch `feat/community-photos-follows`): same-issue choice, reviewed incident photos, follow messages, recurrence explanations, one demo for all seven. Migration `0028_community_photos_follows`.
- **Citizen proofs** (photo, video, voice; `0026`): protected cases hide their story in reports, proof lists and audit logs.
- **Audit fixes**: status locking, department scope, sends, worker.
- **Database connections**: limited to 13; Supabase allows 15.
- **Owner's database**: at `0027_proof_constraint_names`, with e5 index, offices and demo staff; needs `alembic upgrade head`. Policy V2 is not loaded; afterwards rerun the staff script.

## Verified

- Backend: 459 unit, 114 integration tests, `ruff` pass. One unit test fails, one is skipped and `mypy` reports 9 errors, because this machine lacks `av`, `huggingface_hub` and `faster_whisper`.
- Frontend: types, lint, 14 tests and production build pass.
- App: `flutter analyze`, 14 tests and the debug APK build pass.
- Before this merge, live with Gemini: all seven demos, offline resend, photo comparison, intake, proofs.

## Limits

- Photos do not affect the pre-submission duplicate check.
- Department webhooks are simulated only. Real Telegram bot: one complaint sent; voice and closing untested.
- Marathi and Hindi speech is not verified.
- Sarvam agent: committed, not deployed, no phone number. Marathi passed by voice; Hindi and English by text only.
- Gemini receives complaint text and photos, sensitive cases included, without phone numbers and e-mails. Names are not removed, so use made-up complaints.
- e5 cannot separate two similar problems in one locality; an officer confirms.
- First-time web citizens have no production sign-in. The SLA backlog feature is always 0.
- A repair counts for hotspots only after every linked citizen confirms it. Differently worded places are not joined.
- Not run: Twilio calls, app on phone. Demo: `https://takrarsetu-web.pranavms09.workers.dev`, API on temporary AWS server `https://16-112-79-200.sslip.io`.
- Hosting the API on Cloudflare needs the Workers Paid plan.

## Next

1. Owner tests, reviews the diff and commits.
2. Record Marathi and Hindi voice samples; test Sarvam voice in Hindi and English.
3. Deploy ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6), disable the Supabase Data API, set the Gemini key as a Cloudflare secret.
