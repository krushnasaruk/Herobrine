# Progress

Updated: 2026-12-30

Details: [HANDOFF.md](docs/implementation/HANDOFF.md), [STATUS.md](docs/implementation/STATUS.md), [TASKS.md](docs/implementation/TASKS.md). Personal logs: [pranav.md](pranav.md), [samarth.md](samarth.md).

## Objective

Run the six-agent workflow on one shared model for both Telegram and the web, on top of the merged extensions, citizen app and phone channel.

## Completed

- **Rebuild and extensions**: Nanded data, routing, six roles, resolution evidence and review, runtime policy, task plans, escalations, WhatsApp drafts, incident community.
- **Phone, Sarvam agent, citizen app, Cloudflare config**: merged from `main`. Phone is off until credentials are set.
- **Six agents**: one shared model (Gemini, by the owner's decision; the Qwen/Ollama code is removed), local e5 embeddings, durable `agent_jobs`, policy check before every action, honest delivery status. See [ARCH.md](ARCH.md).
- **Merge of both lines** (not committed): work orders keep task plans, scoping and one service for officers and Agent 6. Migrations joined by `0025_merge_agent_heads`.
- **Fixed after the merge**: `tzdata` was missing, so the API could not start on Windows; time spent waiting for the shared model no longer counts against a citizen's time limit; a second complaint in one web chat gets its own number.
- **PR #5 (35 extension tasks)**: merged. Five product bugs were fixed.
- **PR #6**: merged, not committed.
- **Citizen proofs** (photo, video, voice; `0026`): protected cases no longer show their story in the report, proof list or audit log.
- **Database connections**: limited to 13, because Supabase allows 15.
- **Owner's database**: at `0027_proof_constraint_names`, search index rebuilt with e5.

## Verified after the merge

- Backend: 394 unit and 105 integration tests, `mypy app` and `ruff check app tests` pass.
- Frontend: types, lint, 13 tests and production build pass.
- Live, on a throwaway PostgreSQL and a local stand-in for Telegram. Gemini: intake 17 of 17, dashboard and agents 30 of 30, photo and voice proof 9 of 9, browser 15 of 15. Before PR #6: wrong key and no connection fall back to manual.

## Limits

- Department webhooks are simulated only. One complaint went through the real Telegram bot; its voice and closing steps are untested.
- Marathi and Hindi speech is not verified.
- Gemini receives complaint text and photos, sensitive cases included, without phone numbers and e-mails. Names are not removed. Use made-up complaints until this is decided.
- e5 cannot separate two similar problems in one locality; an officer confirms.
- First-time web citizens have no production sign-in. The SLA backlog feature is always 0.
- Not run: phone calls with Twilio, the app on a phone, the container image. Nothing is deployed.

## Next

1. Owner tests by hand, reviews the diff and commits.
2. Record Marathi and Hindi voice samples.
3. Deploy ([DEPLOYMENT.md](docs/DEPLOYMENT.md), section 6), turn off the Supabase Data API, and set the Gemini key as a Cloudflare secret.
