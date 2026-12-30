# Progress

Updated: 2026-12-30

Details: [HANDOFF.md](docs/implementation/HANDOFF.md), [STATUS.md](docs/implementation/STATUS.md), [TASKS.md](docs/implementation/TASKS.md).

## Objective

Run the six-agent workflow on one shared model for Telegram and the web, with extensions, citizen app and phone channel.

## Completed

- **Rebuild and extensions**: Nanded data, routing, six roles, resolution evidence and review, runtime policy, task plans, escalations, WhatsApp drafts, incident community.
- **Phone, Sarvam agent, citizen app, Cloudflare config**: merged from `main`. Phone is off until credentials are set.
- **Six agents**: one shared model (Gemini, by the owner's decision), local e5 embeddings, durable `agent_jobs`, policy check before every action, honest delivery status. See [ARCH.md](ARCH.md).
- **PRs #5 to #9**: merged; incident photos, follows, demo staff.
- **App redesign** (`feat/app-redesign`): role choice, village from position, area numbers, neighbours check fixes, staff app with 100 m rule, geotag on photos. Migration `0029_fix_checks`. See [COMMUNITY.md](docs/COMMUNITY.md).
- **Citizen proofs** (photo, video, voice; `0026`): protected cases hide their story in reports, proof lists and audit logs.
- **Audit fixes**: status locking, department scope, sends, worker.
- **Database**: faster reads; 13 of 15 Supabase connections.
- **New web design** ([tokens](docs/DESIGN-TOKENS.md)); practice data hidden.
- **Telegram**: AI chat, proof, voice; grounded summaries.
- **WhatsApp**: same conversation as Telegram; sign-in codes. Tested without Meta.
- **Owner's database**: at `0027_proof_constraint_names`, with demo staff; 18 test complaints deleted after a backup; needs `alembic upgrade head`. Policy V2 is not loaded.

## Verified

- Backend: 475 unit, 125 integration tests, `ruff` pass; one unit test needs `av`, one skipped. `mypy`: 9 errors, optional packages missing.
- Frontend: types, lint, 14 tests, production build pass.
- App: `flutter analyze`, 29 tests, debug APK; pages rendered against a local server.
- Live with Gemini: seven demos, photo comparison, intake, proofs.

## Limits

- Photos do not affect the pre-submission duplicate check.
- Department webhooks are simulated only. Real Telegram bot: one complaint sent; voice and closing untested.
- Marathi and Hindi speech is not verified.
- Sarvam agent: committed, not deployed, no phone number. Marathi passed by voice; Hindi and English by text only.
- Gemini receives complaint text and photos, sensitive cases included, without phone numbers and e-mails. Names are not removed; use made-up complaints.
- e5 cannot separate two similar problems in one locality; an officer confirms.
- First-time web citizens have no production sign-in. The SLA backlog feature is always 0.
- A repair counts for hotspots only after every linked citizen confirms it. Differently worded places are not joined.
- Not run: Twilio calls, live WhatsApp, app on phone. Demo: `https://takrarsetu-web.pranavms09.workers.dev`, API on temporary AWS server `https://16-112-79-200.sslip.io`.
- Hosting the API on Cloudflare needs the Workers Paid plan.

## Next

1. Try the app on a real phone (camera, position, sharing).
2. Finish the [automatic deployment](docs/DEPLOYMENT.md) setup (section 6); never run yet.
3. Record Marathi and Hindi voice samples; test Sarvam voice in Hindi and English.
4. Deploy ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6), disable the Supabase Data API, set the Gemini key as a Cloudflare secret.
