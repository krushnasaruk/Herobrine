# Progress

Updated: 2026-12-30

Details: [HANDOFF.md](docs/implementation/HANDOFF.md), [STATUS.md](docs/implementation/STATUS.md), [TASKS.md](docs/implementation/TASKS.md).

## Objective

Run the six-agent workflow on one shared model for both Telegram and the web, on top of the merged extensions, citizen app and phone channel.

## Completed

- **Rebuild and extensions**: Nanded data, routing, six roles, resolution evidence and review, runtime policy, task plans, escalations, WhatsApp drafts, incident community.
- **Phone, Sarvam agent, citizen app, Cloudflare config**: merged from `main`. Phone is off until credentials are set.
- **Six agents**: one shared model (Gemini, by the owner's decision; the Qwen/Ollama code is removed), local e5 embeddings, durable `agent_jobs`, policy check before every action, honest delivery status. See [ARCH.md](ARCH.md).
- **Merge of both lines**: migrations joined by `0025_merge_agent_heads`.
- **Fixed after the merge**: `tzdata` was missing, so the API could not start on Windows; time spent waiting for the shared model no longer counts against a citizen's time limit; a second web-chat complaint gets its own number.
- **PRs #5 to #7**: merged.
- **Seven PDF extensions** (branch `feat/complete-seven-extensions`, not committed): task owners, loop alerts, stronger photo checks, automatic resend, dated hotspots, area from text, demo staff (`scripts/seed_demo_staff.py`).
- **Citizen proofs** (photo, video, voice; `0026`): protected cases no longer show their story in the report, proof list or audit log.
- **New web design** (not committed): one design system ([tokens](docs/DESIGN-TOKENS.md)). Screenshots: `design/web-dashboard/`.
- **Not committed**: faster reads (13 of 15 Supabase connections); Telegram talks with the AI after `/start`, asks for proof, reads voice; grounded summaries; incident grouping example tab.
- **Owner's database**: at `0027_proof_constraint_names`, e5 index, demo staff added; 18 test complaints deleted after a backup. Policy V2 is not loaded; run the staff script again after loading it.

## Verified after the merge

- Backend: 465 unit and 114 integration tests and `mypy app` pass. `ruff` reports one old import-order note in migration `0010`.
- Frontend: types, lint, 14 tests and production build pass.
- Live, on a throwaway PostgreSQL with real Gemini: all seven extension demos, offline resend in the browser, and one repair photo comparison each for good and bad pairs.

## Limits

- Department webhooks are simulated only. One complaint went through the real Telegram bot; its voice and closing steps are untested.
- Marathi and Hindi speech is not verified.
- Gemini receives complaint text and photos, sensitive cases included, without phone numbers and e-mails. Names are not removed. Use made-up complaints until this is decided.
- e5 cannot separate two similar problems in one locality; an officer confirms.
- First-time web citizens have no production sign-in. The SLA backlog feature is always 0.
- A repair counts for hotspots only after an officer closes the case. Differently worded places are not joined.
- Not run: phone calls with Twilio, the app on a phone, the container image. Nothing is deployed.

## Next

1. Owner reviews and commits.
2. Record Marathi and Hindi voice samples.
3. Deploy ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6), turn off the Supabase Data API, and set the Gemini key as a Cloudflare secret.
